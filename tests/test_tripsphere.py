"""TripSphere reservation invariants and lifecycle tests."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from conftest import make_rt
from engine.auth import Principal
from engine.tools import ToolError


def principal(rt, role, user, tenant="acme"):
    return Principal(tenant, user, role, frozenset(rt.pack.role_scopes[role]))


def approve(rt, proposal, role="property_manager", user="manager-1"):
    return rt.tools.decide(principal(rt, role, user), proposal["approval_id"], True, "reviewed TripSphere action")


def hold_args(start="2027-02-10", end="2027-02-12"):
    return {"property_id": "PROP-1001", "room_type_id": "ROOM-1001",
            "check_in": start, "check_out": end, "guests": 2}


def test_trip_sphere_pack_search_and_availability():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    assert rt.pack.spec.title == "TripSphere"
    found = rt.tools.propose(principal(rt, "traveler", "traveler-1"), "search_properties", {"city": "Bhopal", "guests": 2})
    assert found["result"]["properties"][0]["property_id"] == "PROP-1001"
    availability = rt.tools.propose(principal(rt, "traveler", "traveler-1"), "check_availability", hold_args())
    assert availability["result"]["available"] is True
    assert availability["result"]["nights"] == 2


def test_failed_sandbox_payment_never_confirms_reservation():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "traveler-1")
    proposal = rt.tools.propose(traveler, "create_inventory_hold", hold_args())
    assert approve(rt, proposal)["status"] == "executed"
    hold_id = "HLD-" + proposal["approval_id"][:12].upper()
    confirm = rt.tools.propose(traveler, "confirm_reservation", {"hold_id": hold_id, "payment_outcome": "failed"})
    result = approve(rt, confirm)
    assert result["status"] == "executed"
    assert result["result"]["status"] == "payment_failed"
    assert rt.store.entity_get("acme", "inventory_hold", hold_id)["status"] == "payment_failed"
    assert rt.store.entity_get("acme", "reservation", "RSV-" + hold_id.removeprefix("HLD-")) is None


def test_concurrent_overlapping_holds_cannot_consume_the_last_room():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    first = rt.tools.propose(principal(rt, "traveler", "traveler-1"), "create_inventory_hold", hold_args())
    second = rt.tools.propose(principal(rt, "traveler", "traveler-2"), "create_inventory_hold", hold_args("2027-02-11", "2027-02-13"))

    def decide(proposal, manager):
        return rt.tools.decide(principal(rt, "property_manager", manager), proposal["approval_id"], True, "concurrency test")

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda pair: decide(*pair), [(first, "manager-1"), (second, "manager-2")]))
    assert sorted(x["status"] for x in results) == ["executed", "failed"]
    assert [x.get("error") for x in results if x["status"] == "failed"] == ["sold_out"]


def test_inventory_hold_allows_non_overlapping_dates():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "traveler-1")
    first = rt.tools.propose(traveler, "create_inventory_hold", hold_args())
    assert approve(rt, first)["status"] == "executed"
    second = rt.tools.propose(principal(rt, "traveler", "traveler-2"), "create_inventory_hold",
                              hold_args("2027-02-12", "2027-02-14"))
    assert approve(rt, second)["status"] == "executed"


def test_traveler_cannot_read_or_cancel_another_travelers_reservation():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "intruder")
    with pytest.raises(ToolError) as exc:
        rt.tools.propose(traveler, "get_reservation", {"reservation_id": "RSV-DEMO-1001"})
    assert exc.value.code == "forbidden"
    proposal = rt.tools.propose(traveler, "cancel_reservation", {"reservation_id": "RSV-DEMO-1001"})
    result = approve(rt, proposal)
    assert result["status"] == "failed" and result["error"] == "forbidden"


def test_confirmed_booking_can_be_cancelled_and_refunded_in_sandbox():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "traveler-demo")
    cancel = rt.tools.propose(traveler, "cancel_reservation", {"reservation_id": "RSV-DEMO-1001"})
    assert approve(rt, cancel)["result"]["status"] == "cancelled"
    refund = rt.tools.propose(principal(rt, "booking_support_agent", "support-1"), "issue_refund",
                              {"reservation_id": "RSV-DEMO-1001"})
    result = approve(rt, refund, role="finance_agent")
    assert result["status"] == "executed"
    assert result["result"]["refund_status"] == "refunded"


def test_property_room_mismatch_and_guest_overflow_are_rejected():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "traveler-1")
    bad_room = dict(hold_args(), room_type_id="ROOM-3001")
    with pytest.raises(ToolError, match="room combination"):
        rt.tools.propose(traveler, "check_availability", bad_room)
    too_many = dict(hold_args(), guests=5)
    with pytest.raises(ToolError, match="guest count"):
        rt.tools.propose(traveler, "check_availability", too_many)

    
def test_expired_hold_does_not_block_inventory():
    rt = make_rt("tripsphere", ai_enabled=False, agent_enabled=False)
    traveler = principal(rt, "traveler", "traveler-1")
    first = rt.tools.propose(traveler, "create_inventory_hold", hold_args())
    assert approve(rt, first)["status"] == "executed"
    hold_id = "HLD-" + first["approval_id"][:12].upper()
    expired = rt.store.entity_get("acme", "inventory_hold", hold_id)
    expired["expires_at"] = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    rt.store.entity_put("acme", "inventory_hold", hold_id, expired)

    second = rt.tools.propose(principal(rt, "traveler", "traveler-2"), "create_inventory_hold", hold_args())
    assert approve(rt, second)["status"] == "executed"
