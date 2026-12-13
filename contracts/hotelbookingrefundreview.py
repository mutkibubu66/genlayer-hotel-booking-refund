# { "Depends": "py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0" }

"""HotelBookingRefundReview - hotel booking refund dispute review by
GenLayer consensus.

A guest whose hotel stay went wrong (room not as booked, overbooking,
early checkout forced by conditions, promised amenities missing) wants
an impartial judgement on whether a refund is owed before disputing the
charge. Anyone registers a case with the hotel name, booking reference,
stay dates, nights booked and stayed, amount paid and refund claimed in
whole USD, a description of the problem, and evidence text and/or a URL
(booking confirmation, photos, messages with the hotel). Anyone triggers
a review. The leader gathers the evidence (stored text, plus the linked
page when a URL is given) and an LLM reviews the case, returning strict
JSON with a verdict (refund / partial_refund / no_refund), scores 0-100
for evidence strength, hotel fault and refund fairness, and a short
rationale; the total is the deterministic sum of the three scores
(0-300). Every validator independently re-fetches the same evidence and
re-runs the review; consensus accepts only when the verdict matches
exactly AND the total scores agree within +/-10 points, so no single
leader can set a verdict alone. The owner can close a case; the
submitter can withdraw their own open case. No money moves in this
contract - no GEN transfers, no payments.

Written for the GenLayer v0.6 SDK (py-genlayer:kzybg95x...): storage
types and the storage decorator come from genlayer.storage, the sender
is gl.message.sender_address, and consensus uses gl.vm.run_nondet.
"""

import json
import re
from dataclasses import dataclass

import genlayer as gl
from genlayer import Address, u256
from genlayer.storage import DynArray, TreeMap, allow as allow_storage

ERROR_EXPECTED = "[EXPECTED]"
ERROR_EXTERNAL = "[EXTERNAL]"
ERROR_TRANSIENT = "[TRANSIENT]"
ERROR_LLM = "[LLM_ERROR]"

MAX_EVIDENCE_CHARS = 6000
PAGE_CHARS = 6000

VERDICTS = ("refund", "partial_refund", "no_refund")


def _verdict_band(total: int) -> str:
    if total >= 240:
        return "refund"
    if total >= 150:
        return "partial_refund"
    return "no_refund"


def _clamp(value: int) -> int:
    return max(0, min(100, value))


def _score(analysis: dict, key: str, alts: tuple) -> int:
    raw = analysis.get(key)
    if raw is None:
        for alt in alts:
            if alt in analysis:
                raw = analysis[alt]
                break
    if raw is None:
        raise gl.vm.UserError(f"{ERROR_LLM} Missing '{key}'. Keys: {list(analysis.keys())}")
    try:
        return _clamp(int(round(float(str(raw).strip()))))
    except (ValueError, TypeError):
        raise gl.vm.UserError(f"{ERROR_LLM} Non-numeric '{key}': {raw}")


def _parse_review(analysis) -> dict:
    if isinstance(analysis, str):
        first, last = analysis.find("{"), analysis.rfind("}")
        if first < 0 or last <= first:
            raise gl.vm.UserError(f"{ERROR_LLM} LLM returned no JSON object")
        text = re.sub(r",(?!\s*?[\{\[\"\'\w])", "", analysis[first : last + 1])
        try:
            analysis = json.loads(text)
        except Exception as e:
            raise gl.vm.UserError(f"{ERROR_LLM} LLM JSON unparseable: {e}")
    if not isinstance(analysis, dict):
        raise gl.vm.UserError(f"{ERROR_LLM} Non-dict LLM response: {type(analysis)}")
    evidence = _score(analysis, "evidence_score", ("evidence", "evidence_strength"))
    fault = _score(analysis, "hotel_fault_score", ("fault", "hotel_fault", "responsibility"))
    fairness = _score(analysis, "refund_fairness_score", ("fairness", "refund_fairness"))
    total = evidence + fault + fairness
    verdict = str(analysis.get("verdict") or "").strip().lower()
    if verdict not in VERDICTS:
        verdict = _verdict_band(total)
    rationale = str(analysis.get("rationale") or "")[:500]
    return {
        "verdict": verdict,
        "evidence_score": evidence,
        "hotel_fault_score": fault,
        "refund_fairness_score": fairness,
        "total_score": total,
        "rationale": rationale,
    }


def _result_message(res) -> str:
    if hasattr(res, "data"):
        return str(res.data)
    if hasattr(res, "message"):
        return str(res.message)
    return str(res)


def _handle_leader_error(leaders_res, leader_fn) -> bool:
    leader_msg = _result_message(leaders_res)
    try:
        leader_fn()
        return False
    except gl.vm.UserError as e:
        validator_msg = str(e.data) if hasattr(e, "data") else str(e)
        if validator_msg.startswith(ERROR_EXPECTED) or validator_msg.startswith(ERROR_EXTERNAL):
            return validator_msg == leader_msg
        if validator_msg.startswith(ERROR_TRANSIENT) and leader_msg.startswith(ERROR_TRANSIENT):
            return True
        return False
    except Exception:
        return False


@allow_storage
@dataclass
class HotelCase:
    submitter: Address
    hotel_name: str
    booking_reference: str
    stay_info: str
    nights_booked: u256
    nights_stayed: u256
    amount_paid_usd: u256
    refund_claimed_usd: u256
    problem_description: str
    evidence_text: str
    evidence_url: str
    status: str
    verdict: str
    evidence_score: u256
    hotel_fault_score: u256
    refund_fairness_score: u256
    total_score: u256
    rationale: str


class HotelBookingRefundReview(gl.contract.Contract):
    owner: Address
    cases: TreeMap[str, HotelCase]
    case_ids: DynArray[str]
    case_count: u256

    def __init__(self):
        self.owner = gl.message.sender_address
        self.case_count = u256(0)

    def _fetch_page(self, url: str) -> str:
        res = gl.nondet.web.get(url)
        if res.status == 200:
            pass
        elif 400 <= res.status < 500:
            raise gl.vm.UserError(f"{ERROR_EXTERNAL} URL returned {res.status}: {url}")
        else:
            raise gl.vm.UserError(f"{ERROR_TRANSIENT} URL returned {res.status}: {url}")
        try:
            return res.body.decode("utf-8", errors="ignore")[:PAGE_CHARS]
        except Exception:
            raise gl.vm.UserError(f"{ERROR_TRANSIENT} Page undecodable: {url}")

    @gl.public.write
    def register_case(
        self,
        case_id: str,
        hotel_name: str,
        booking_reference: str,
        stay_info: str,
        nights_booked: u256,
        nights_stayed: u256,
        amount_paid_usd: u256,
        refund_claimed_usd: u256,
        problem_description: str,
        evidence_text: str,
        evidence_url: str,
    ) -> str:
        if not case_id or case_id.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} case_id must not be empty")
        if not hotel_name or hotel_name.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} hotel_name must not be empty")
        if not problem_description or problem_description.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} problem_description must not be empty")
        if case_id in self.cases:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Case already exists: {case_id}")
        if evidence_text.strip() == "" and evidence_url.strip() == "":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Evidence text or evidence URL is required")
        self.cases[case_id] = HotelCase(
            submitter=gl.message.sender_address,
            hotel_name=hotel_name,
            booking_reference=booking_reference,
            stay_info=stay_info,
            nights_booked=nights_booked,
            nights_stayed=nights_stayed,
            amount_paid_usd=amount_paid_usd,
            refund_claimed_usd=refund_claimed_usd,
            problem_description=problem_description,
            evidence_text=evidence_text,
            evidence_url=evidence_url,
            status="pending",
            verdict="unreviewed",
            evidence_score=u256(0),
            hotel_fault_score=u256(0),
            refund_fairness_score=u256(0),
            total_score=u256(0),
            rationale="",
        )
        self.case_ids.append(case_id)
        self.case_count = self.case_count + u256(1)
        return case_id

    @gl.public.write
    def review_case(self, case_id: str) -> dict:
        if case_id not in self.cases:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown case: {case_id}")
        case = self.cases[case_id]
        if case.status in ("closed", "withdrawn"):
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Case is {case.status}: {case_id}")
        hotel_name = case.hotel_name
        booking_reference = case.booking_reference
        stay_info = case.stay_info
        nights_booked = case.nights_booked
        nights_stayed = case.nights_stayed
        amount_paid_usd = case.amount_paid_usd
        refund_claimed_usd = case.refund_claimed_usd
        problem_description = case.problem_description
        evidence_text = case.evidence_text
        evidence_url = case.evidence_url

        def leader_fn():
            parts = [
                "HOTEL:\n" + hotel_name[:MAX_EVIDENCE_CHARS],
                "BOOKING REFERENCE:\n" + booking_reference[:MAX_EVIDENCE_CHARS],
                "STAY DATES / ROOM BOOKED:\n" + stay_info[:MAX_EVIDENCE_CHARS],
                "NIGHTS BOOKED:\n" + str(int(nights_booked)),
                "NIGHTS ACTUALLY STAYED:\n" + str(int(nights_stayed)),
                "AMOUNT PAID (USD):\n" + str(int(amount_paid_usd)),
                "REFUND CLAIMED (USD):\n" + str(int(refund_claimed_usd)),
                "PROBLEM DESCRIPTION:\n" + problem_description[:MAX_EVIDENCE_CHARS],
            ]
            if evidence_text.strip() != "":
                parts.append("EVIDENCE TEXT:\n" + evidence_text[:MAX_EVIDENCE_CHARS])
            if evidence_url.strip() != "":
                parts.append("EVIDENCE FETCHED FROM URL:\n" + self._fetch_page(evidence_url))
            evidence = "\n\n".join(parts)
            prompt = (
                "Hotel booking refund dispute review. Judge whether this "
                "guest is owed a refund by the hotel, using only the "
                "evidence below. Score each area 0-100. Evidence "
                "strength: a high score when the booking details, dates, "
                "nights and amounts are consistent and the problem is "
                "documented (confirmation, photos, hotel messages); a low "
                "score when details are missing or contradictory. Hotel "
                "fault: a high score when the problem was the hotel's "
                "doing (overbooking, room materially different from what "
                "was booked, no water/power, promised amenities absent, "
                "forced early checkout) and the hotel offered no remedy; "
                "a low score when the guest changed plans, broke house "
                "rules, or the hotel already fixed the problem or "
                "offered a fair alternative. Refund fairness: a high "
                "score when the refund claimed is proportionate to the "
                "nights lost or degraded and does not exceed the amount "
                "paid; a low score when the claim exceeds what was paid "
                "or the guest stayed the full booking in an acceptable "
                "room. Verdict: refund if the total is >= 240, "
                "partial_refund if >= 150, otherwise no_refund. Return "
                "ONLY strict JSON with the verdict, the three scores and "
                "a short rationale: "
                '{"verdict": "refund", "evidence_score": 0, '
                '"hotel_fault_score": 0, "refund_fairness_score": 0, '
                '"rationale": "..."}.\n\n'
                f"EVIDENCE:\n{evidence}"
            )
            # response_format="text" on purpose: _parse_review handles
            # both str and dict, identically against live LLM and mocks.
            return _parse_review(gl.nondet.exec_prompt(prompt, response_format="text"))

        def validator_fn(leaders_res: gl.vm.Result) -> bool:
            if not isinstance(leaders_res, gl.vm.Return):
                return _handle_leader_error(leaders_res, leader_fn)
            validator_result = leader_fn()
            leader_total = leaders_res.calldata["total_score"]
            validator_total = validator_result["total_score"]
            if abs(leader_total - validator_total) > 10:
                return False
            return leaders_res.calldata["verdict"] == validator_result["verdict"]

        result = gl.vm.run_nondet(leader_fn, validator_fn)
        case = self.cases[case_id]
        case.verdict = result["verdict"]
        case.evidence_score = u256(result["evidence_score"])
        case.hotel_fault_score = u256(result["hotel_fault_score"])
        case.refund_fairness_score = u256(result["refund_fairness_score"])
        case.total_score = u256(result["total_score"])
        case.rationale = result["rationale"]
        case.status = "reviewed"
        self.cases[case_id] = case
        return result

    @gl.public.write
    def close_case(self, case_id: str) -> None:
        if gl.message.sender_address != self.owner:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Only owner can close cases")
        if case_id not in self.cases:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown case: {case_id}")
        case = self.cases[case_id]
        if case.status == "closed":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Case already closed: {case_id}")
        case.status = "closed"
        self.cases[case_id] = case

    @gl.public.write
    def withdraw_case(self, case_id: str) -> None:
        if case_id not in self.cases:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown case: {case_id}")
        case = self.cases[case_id]
        if gl.message.sender_address != case.submitter:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Only the submitter can withdraw a case")
        if case.status != "pending":
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Only an open case can be withdrawn: {case_id}")
        case.status = "withdrawn"
        self.cases[case_id] = case

    @gl.public.view
    def get_case(self, case_id: str) -> dict:
        if case_id not in self.cases:
            raise gl.vm.UserError(f"{ERROR_EXPECTED} Unknown case: {case_id}")
        case = self.cases[case_id]
        return {
            "case_id": case_id,
            "submitter": case.submitter.as_hex,
            "hotel_name": case.hotel_name,
            "booking_reference": case.booking_reference,
            "stay_info": case.stay_info,
            "nights_booked": int(case.nights_booked),
            "nights_stayed": int(case.nights_stayed),
            "amount_paid_usd": int(case.amount_paid_usd),
            "refund_claimed_usd": int(case.refund_claimed_usd),
            "problem_description": case.problem_description,
            "evidence_text": case.evidence_text,
            "evidence_url": case.evidence_url,
            "status": case.status,
            "verdict": case.verdict,
            "evidence_score": int(case.evidence_score),
            "hotel_fault_score": int(case.hotel_fault_score),
            "refund_fairness_score": int(case.refund_fairness_score),
            "total_score": int(case.total_score),
            "rationale": case.rationale,
        }

    @gl.public.view
    def get_case_count(self) -> u256:
        return self.case_count

    @gl.public.view
    def get_case_ids(self) -> DynArray[str]:
        return self.case_ids
