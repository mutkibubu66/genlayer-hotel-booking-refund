# HotelBookingRefundReview — GenLayer Intelligent Contract

Hotel booking refund dispute review by GenLayer consensus. A guest whose
hotel stay went wrong (room not as booked, overbooking, no water/power,
promised amenities missing, forced early checkout) wants an impartial
judgement on whether a refund is owed before disputing the charge.
Anyone registers a case with the hotel name, booking reference, stay
dates/room, nights booked and stayed, amount paid and refund claimed in
whole USD, a problem description, and evidence text and/or a URL
(booking confirmation, photos, hotel messages). Anyone triggers a
review. The leader gathers the evidence (stored text, plus the linked
page when a URL is given) and an LLM reviews the case, returning strict
JSON with a verdict (`refund` / `partial_refund` / `no_refund`), scores
0-100 for evidence strength, hotel fault and refund fairness, and a
short rationale; the total is the deterministic sum of the three scores
(0-300). Every validator independently re-fetches the same evidence and
re-runs the review; consensus accepts only when the verdict matches
exactly **and** the total scores agree within ±10 points, so no single
leader can set a verdict alone. The owner can close a case; the
submitter can withdraw their own open case. No money moves in this
contract — no GEN transfers, no payments.

## Deployed on StudioNet

- **Contract address:** `0x5E8b9F71D81666002D7BB59Af03ec3F9990c9D8D`
- **Deploy tx hash:** `0x33c05ac5494614a711768b4bfebb796ff416d9f54c4178c25fa750725b4c8eca`
- **Consensus:** ACCEPTED
- **Deployer:** `genlayer-builder` (`0x964a26EAE6b98B0B14de7e42175110F50d6e5559`)
- **Deployed:** 2026-12-13 (GenLayer StudioNet, runner
  `py-genlayer:kzybg95x1gn21dw72m7hyg0maaap04n4nx55j9yt6fkdqxtz6bz0`)

## Live consensus proof (2026-12-13)

Case `case-live-001` (Sea Pearl Beach Resort, Cox's Bazar, booking
BK-88412, 2026-12-05 to 2026-12-08, deluxe sea-view double room; 3
nights booked, 1 stayed; $450 paid, $300 refund claimed; no running
water on night 1 and the booked sea-view room given to another guest,
no alternative offered) was registered and reviewed on-chain:

- Register tx
  (`0x73bc812731ff0f1904e0dd7e16aad45daa9e4cc0adfaae1a0573f763581ce6e8`)
  — consensus ACCEPTED, execution successful.
- Review tx
  (`0x938e3a49653f6a6b7a927126cdaf7c3d43d8d23c3d4a536146bdaa6e9aa18581`)
  — consensus ACCEPTED: **verdict `refund`, total 275 / 300**
  (evidence 90, hotel fault 95, refund fairness 90), stored on-chain
  with the leader's rationale.

## How it works

- `register_case(...)` — register a hotel refund case with 11 fields
  (case id, hotel name, booking reference, stay info, nights booked,
  nights stayed, amount paid in whole USD, refund claimed in whole
  USD, problem description, evidence text, evidence URL).
- `review_case(case_id)` — run the consensus review; stores the
  verdict, the three scores, the total and the rationale, and marks
  the case `reviewed`.
- `close_case(case_id)` — owner only; closes a case so it can no
  longer be reviewed.
- `withdraw_case(case_id)` — submitter only, while the case is still
  open (`pending`).
- `get_case(case_id)` / `get_case_count()` / `get_case_ids()` — read
  methods.

## Validation

- genvm-lint: AST checks 3/3 passed. Validation reports E101 on the
  runner (known false failure: genvm-lint expects a `.tar` runner
  bundle, GenVM v0.6 runners are `.zip`).
- Direct tests: 9/9 passing (`pytest tests/direct/`).
- GLSim integration tests: 5/5 passing (`gltest tests/integration/`),
  including a full-consensus review driven through GLSim's
  per-transaction LLM mock. Note: a fresh install of
  genlayer-test[sim]==0.30.2 needs the calldata patch applied to the
  installed glsim package (`cd.get("method") or cd.get("")` in
  `glsim/engine.py` and `glsim/server.py`) — v0.6 calldata puts the
  method name under the `""` key.

## Project layout

- `contracts/hotelbookingrefundreview.py` — the Intelligent Contract
- `tests/direct/` — fast direct-mode tests (mocked LLM)
- `tests/integration/` — GLSim full-consensus tests
- `live_review.cjs` — live on-chain register/review driver (StudioNet;
  fees from `estimateTransactionFeesForWrite`)
- `deploy-result.json` / `live-review-result.json` — deploy and
  live-review receipts
