import json

CONTRACT = "contracts/hotelbookingrefundreview.py"

ARGS = [
    "case-001",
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


def _register(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    contract.register_case(*ARGS)
    return contract


def test_register_and_read(direct_vm, direct_deploy, direct_alice):
    contract = _register(direct_vm, direct_deploy, direct_alice)
    case = contract.get_case("case-001")
    assert case["hotel_name"].startswith("Sea Pearl")
    assert case["status"] == "pending"
    assert case["verdict"] == "unreviewed"
    assert case["amount_paid_usd"] == 450
    assert int(contract.get_case_count()) == 1
    assert list(contract.get_case_ids()) == ["case-001"]


def test_duplicate_rejected(direct_vm, direct_deploy, direct_alice):
    contract = _register(direct_vm, direct_deploy, direct_alice)
    with direct_vm.expect_revert("already exists"):
        contract.register_case(*ARGS)


def test_empty_fields_rejected(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    bad = list(ARGS)
    bad[1] = "  "
    with direct_vm.expect_revert("hotel_name"):
        contract.register_case(*bad)


def test_evidence_required(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    bad = list(ARGS)
    bad[9] = ""
    bad[10] = ""
    with direct_vm.expect_revert("Evidence"):
        contract.register_case(*bad)


def test_review_refund(direct_vm, direct_deploy, direct_alice):
    contract = _register(direct_vm, direct_deploy, direct_alice)
    direct_vm.mock_llm(
        r".*Hotel booking refund dispute review.*",
        json.dumps(json.dumps({
            "verdict": "refund",
            "evidence_score": 92,
            "hotel_fault_score": 95,
            "refund_fairness_score": 88,
            "rationale": "Documented overbooking and no water; two of "
                         "three nights lost, $300 of $450 is fair.",
        })),
    )
    result = contract.review_case("case-001")
    assert result["verdict"] == "refund"
    assert result["total_score"] == 275
    case = contract.get_case("case-001")
    assert case["status"] == "reviewed"
    assert case["total_score"] == 275


def test_review_no_refund_band(direct_vm, direct_deploy, direct_alice):
    contract = _register(direct_vm, direct_deploy, direct_alice)
    direct_vm.mock_llm(
        r".*Hotel booking refund dispute review.*",
        json.dumps(json.dumps({
            "verdict": "bogus",
            "evidence_score": 40,
            "hotel_fault_score": 30,
            "refund_fairness_score": 35,
            "rationale": "Weak evidence.",
        })),
    )
    result = contract.review_case("case-001")
    assert result["verdict"] == "no_refund"
    assert result["total_score"] == 105


def test_withdraw_only_submitter(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract = _register(direct_vm, direct_deploy, direct_alice)
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("Only the submitter"):
        contract.withdraw_case("case-001")
    direct_vm.sender = direct_alice
    contract.withdraw_case("case-001")
    assert contract.get_case("case-001")["status"] == "withdrawn"
    with direct_vm.expect_revert("withdrawn"):
        contract.review_case("case-001")


def test_close_only_owner(direct_vm, direct_deploy, direct_alice, direct_bob):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    contract.register_case(*ARGS)
    # direct_deploy deploys as owner fixture account; alice is not owner
    # unless she deployed. Try bob close -> must revert if not owner.
    direct_vm.sender = direct_bob
    with direct_vm.expect_revert("Only owner"):
        contract.close_case("case-001")


def test_unknown_case(direct_vm, direct_deploy, direct_alice):
    contract = direct_deploy(CONTRACT)
    direct_vm.sender = direct_alice
    with direct_vm.expect_revert("Unknown case"):
        contract.get_case("nope")
