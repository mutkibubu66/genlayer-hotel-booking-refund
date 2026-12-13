import json

from gltest import get_contract_factory
from gltest.assertions import tx_execution_succeeded

# GLSim has no real LLM key here, so drive the review through GLSim's
# per-transaction mock. Prose-wrapped JSON: a bare JSON string is
# auto-parsed into a dict, which the v0.6 text decoder rejects.
MOCK_TEXT = "Review complete.\n" + json.dumps({
    "verdict": "refund",
    "evidence_score": 92,
    "hotel_fault_score": 95,
    "refund_fairness_score": 88,
    "rationale": "Hotel admitted overbooking and water failure; two of three nights lost, $300 of $450 is fair.",
}) + "\nEnd of review."
MOCK_CTX = {"validators": [{"provider": "glsim", "model": "direct", "config": {},
    "plugin": "glsim", "plugin_config": {"mock_response": {"response": {
        ".*otel booking refund dispute review.*": MOCK_TEXT}}}}]}

ARGS = [
    "case-int-001",
    "Sea Pearl Beach Resort, Cox's Bazar",
    "BK-88412",
    "2026-12-05 to 2026-12-08, deluxe sea-view double room",
    3,
    1,
    450,
    300,
    "Room had no running water on night 1 and the sea-view room booked "
    "was given to another guest; hotel offered no alternative, so we "
    "left after the first night.",
    "Booking confirmation shows deluxe sea-view room, 3 nights, $450 "
    "paid. Hotel message admits water pump failure and overbooking.",
    "",
]


def _deploy():
    factory = get_contract_factory("HotelBookingRefundReview")
    return factory.deploy(args=[])


def test_register_and_read():
    contract = _deploy()
    tx = contract.register_case(args=ARGS).transact()
    assert tx_execution_succeeded(tx)
    case = contract.get_case(args=["case-int-001"]).call()
    assert case["status"] == "pending"
    assert int(contract.get_case_count(args=[]).call()) == 1


def test_review_consensus():
    contract = _deploy()
    tx = contract.register_case(args=ARGS).transact()
    assert tx_execution_succeeded(tx)
    tx = contract.review_case(args=["case-int-001"]).transact(transaction_context=MOCK_CTX)
    assert tx_execution_succeeded(tx)
    case = contract.get_case(args=["case-int-001"]).call()
    assert case["status"] == "reviewed"
    assert case["verdict"] == "refund"
    assert case["total_score"] == 275


def test_withdraw():
    contract = _deploy()
    tx = contract.register_case(args=ARGS).transact()
    assert tx_execution_succeeded(tx)
    tx = contract.withdraw_case(args=["case-int-001"]).transact()
    assert tx_execution_succeeded(tx)
    assert contract.get_case(args=["case-int-001"]).call()["status"] == "withdrawn"


def test_duplicate_fails():
    contract = _deploy()
    tx = contract.register_case(args=ARGS).transact()
    assert tx_execution_succeeded(tx)
    tx = contract.register_case(args=ARGS).transact()
    assert not tx_execution_succeeded(tx)


def test_unknown_case_fails():
    contract = _deploy()
    tx = contract.review_case(args=["nope"]).transact()
    assert not tx_execution_succeeded(tx)
