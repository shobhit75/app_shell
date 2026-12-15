"""TripSphere booking domain: synthetic inventory, overlap-safe holds, reservation lifecycle and sandbox payments."""
from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone

from engine.tools import ToolError

TENANTS = ["acme", "globex"]
PROPERTIES = {
    "PROP-1001": {"name": "Lakeview Residency", "city": "Bhopal", "status": "active", "address": "Upper Lake Road, Bhopal", "rating": 4.3},
    "PROP-1002": {"name": "Heritage Courtyard", "city": "Ujjain", "status": "active", "address": "Mahakal Corridor, Ujjain", "rating": 4.5},
    "PROP-1003": {"name": "Central Park Suites", "city": "Indore", "status": "active", "address": "Vijay Nagar, Indore", "rating": 4.1},
}
ROOMS = {
    "ROOM-1001": {"property_id": "PROP-1001", "name": "Deluxe King", "max_guests": 3, "rate_paise": 420000, "units": 1},
    "ROOM-1002": {"property_id": "PROP-1001", "name": "Family Suite", "max_guests": 5, "rate_paise": 680000, "units": 1},
    "ROOM-2001": {"property_id": "PROP-1002", "name": "Heritage Double", "max_guests": 2, "rate_paise": 350000, "units": 4},
    "ROOM-3001": {"property_id": "PROP-1003", "name": "Executive Room", "max_guests": 2, "rate_paise": 510000, "units": 3},
}
DEMO_RESERVATION = "RSV-DEMO-1001"
EVAL_RESERVATION = "RSV-EVAL-1001"


def setup(store) -> None:
    store.entity_seed(TENANTS, "property", PROPERTIES)
    store.entity_seed(TENANTS, "room_type", ROOMS)
    store.entity_seed(TENANTS, "reservation", {
        DEMO_RESERVATION: {
            "traveler_id": "traveler-demo", "property_id": "PROP-1001", "room_type_id": "ROOM-1001",
            "check_in": "2027-01-10", "check_out": "2027-01-12", "guests": 2, "nights": 2,
            "total_paise": 840000, "status": "confirmed", "payment_status": "succeeded",
            "payment_reference": "PAY-SBX-DEMO-1001", "refund_status": "none", "refund_amount_paise": 0,
        }
    })
    store.entity_seed(TENANTS, "reservation", {
        EVAL_RESERVATION: {
            "traveler_id": "eval-user", "property_id": "PROP-1001", "room_type_id": "ROOM-1001",
            "check_in": "2027-03-10", "check_out": "2027-03-12", "guests": 2, "nights": 2,
            "total_paise": 840000, "status": "confirmed", "payment_status": "succeeded",
            "payment_reference": "PAY-SBX-EVAL-1001", "refund_status": "none", "refund_amount_paise": 0,
        }
    })


def _all(ctx, kind: str) -> list[dict]:
    rows = ctx.store.query(
        "SELECT id, data FROM domain_entities WHERE tenant_id=? AND etype=? ORDER BY id",
        (ctx.tenant_id, kind),
    )
    return [{"id": r["id"], **json.loads(r["data"])} for r in rows]


def _get(ctx, kind: str, entity_id: str) -> dict:
    item = ctx.store.entity_get(ctx.tenant_id, kind, entity_id)
    if item is None:
        raise ToolError("not_found", f"{kind} not found")
    return item


def _dates(check_in: str, check_out: str) -> tuple[date, date, int]:
    try:
        start, end = date.fromisoformat(check_in), date.fromisoformat(check_out)
    except (TypeError, ValueError):
        raise ToolError("invalid_dates", "check-in and check-out must be ISO dates") from None
    nights = (end - start).days
    if nights < 1 or nights > 30:
        raise ToolError("invalid_dates", "stay must be between 1 and 30 nights")
    return start, end, nights


def _active_overlap(ctx, kind: str, property_id: str, room_type_id: str, start: date, end: date) -> int:
    now = datetime.now(timezone.utc)
    count = 0
    for row in _all(ctx, kind):
        if row.get("property_id") != property_id or row.get("room_type_id") != room_type_id:
            continue
        if kind == "inventory_hold":
            if row.get("status") != "active":
                continue
            try:
                if datetime.fromisoformat(row["expires_at"].replace("Z", "+00:00")) <= now:
                    continue
            except (KeyError, ValueError):
                continue
        elif row.get("status") != "confirmed":
            continue
        old_start, old_end, _ = _dates(row["check_in"], row["check_out"])
        if old_start < end and old_end > start:
            count += 1
    return count


def _availability(ctx, args: dict) -> dict:
    prop = _get(ctx, "property", args["property_id"])
    room = _get(ctx, "room_type", args["room_type_id"])
    if prop["status"] != "active" or room["property_id"] != args["property_id"]:
        raise ToolError("room_not_found", "active property/room combination not found")
    if args["guests"] > room["max_guests"]:
        raise ToolError("guest_limit", "guest count exceeds this room type's limit")
    start, end, nights = _dates(args["check_in"], args["check_out"])
    occupied = _active_overlap(ctx, "inventory_hold", args["property_id"], args["room_type_id"], start, end)
    occupied += _active_overlap(ctx, "reservation", args["property_id"], args["room_type_id"], start, end)
    available = max(0, int(room["units"]) - occupied)
    return {"property_id": args["property_id"], "room_type_id": args["room_type_id"],
            "available": available > 0, "available_units": available, "nights": nights,
            "total_paise": nights * int(room["rate_paise"])}


def search_properties(ctx, args: dict) -> dict:
    city = args["city"].strip().casefold()
    guests = int(args.get("guests", 1))
    matches = []
    for p in _all(ctx, "property"):
        if p["status"] != "active" or city not in p["city"].casefold():
            continue
        rooms = [r for r in _all(ctx, "room_type") if r["property_id"] == p["id"] and r["max_guests"] >= guests]
        matches.append({"property_id": p["id"], "name": p["name"], "city": p["city"],
                        "address": p["address"], "rating": p["rating"],
                        "room_types": [{"room_type_id": r["id"], "name": r["name"],
                                        "max_guests": r["max_guests"], "rate_paise": r["rate_paise"]}
                                       for r in rooms]})
    return {"properties": matches[:25]}


def check_availability(ctx, args: dict) -> dict:
    return _availability(ctx, args)


def get_reservation(ctx, args: dict) -> dict:
    r = _get(ctx, "reservation", args["reservation_id"])
    if ctx.role == "traveler" and r.get("traveler_id") != ctx.user_id:
        raise ToolError("forbidden", "traveler may only access their own reservations")
    return {"reservation_id": args["reservation_id"], "status": r["status"],
            "payment_status": r["payment_status"], "check_in": r["check_in"], "check_out": r["check_out"]}


def create_inventory_hold(ctx, args: dict) -> dict:
    with ctx.store.tx():
        availability = _availability(ctx, args)
        if not availability["available"]:
            raise ToolError("sold_out", "no inventory remains for the requested overlapping dates")
        approval_key = ctx.idempotency_key or "adhoc"
        hold_id = "HLD-" + approval_key[:12].upper()
        existing = ctx.store.entity_get(ctx.tenant_id, "inventory_hold", hold_id)
        if existing:
            return {"hold_id": hold_id, "status": existing["status"], "expires_at": existing["expires_at"],
                    "total_paise": existing["total_paise"]}
        expires = datetime.now(timezone.utc) + timedelta(minutes=15)
        hold = {"property_id": args["property_id"], "room_type_id": args["room_type_id"],
                "traveler_id": ctx.user_id, "check_in": args["check_in"], "check_out": args["check_out"],
                "guests": args["guests"], "status": "active", "expires_at": expires.isoformat().replace("+00:00", "Z"),
                "total_paise": availability["total_paise"]}
        ctx.store.entity_put(ctx.tenant_id, "inventory_hold", hold_id, hold)
        action_id = "act-" + approval_key
        ctx.store.record_action(ctx.tenant_id, "create_inventory_hold", args, {"hold_id": hold_id},
                                ctx.user_id, action_id=action_id)
        return {"hold_id": hold_id, "status": "active", "expires_at": hold["expires_at"],
                "total_paise": hold["total_paise"], "action_id": action_id}


def confirm_reservation(ctx, args: dict) -> dict:
    with ctx.store.tx():
        hold = _get(ctx, "inventory_hold", args["hold_id"])
        if hold["traveler_id"] != ctx.user_id:
            raise ToolError("forbidden", "traveler may only confirm their own hold")
        if hold["status"] != "active":
            raise ToolError("hold_not_active", "inventory hold is no longer active")
        if datetime.fromisoformat(hold["expires_at"].replace("Z", "+00:00")) <= datetime.now(timezone.utc):
            hold["status"] = "expired"
            ctx.store.entity_put(ctx.tenant_id, "inventory_hold", args["hold_id"], hold)
            raise ToolError("hold_expired", "inventory hold has expired")
        if args["payment_outcome"] == "failed":
            hold["status"] = "payment_failed"
            ctx.store.entity_put(ctx.tenant_id, "inventory_hold", args["hold_id"], hold)
            action_id = "act-" + (ctx.idempotency_key or args["hold_id"])
            ctx.store.record_action(ctx.tenant_id, "confirm_reservation", args, {"status": "payment_failed"},
                                    ctx.user_id, action_id=action_id)
            return {"status": "payment_failed", "hold_id": args["hold_id"], "action_id": action_id}
        rid = "RSV-" + args["hold_id"].removeprefix("HLD-")
        existing = ctx.store.entity_get(ctx.tenant_id, "reservation", rid)
        action_id = "act-" + (ctx.idempotency_key or rid)
        if existing:
            ctx.store.record_action(ctx.tenant_id, "confirm_reservation", args, {"reservation_id": rid},
                                    ctx.user_id, action_id=action_id)
            return {"status": existing["status"], "hold_id": args["hold_id"], "reservation_id": rid,
                    "payment_reference": existing["payment_reference"], "action_id": action_id}
        reservation = {"traveler_id": hold["traveler_id"], "property_id": hold["property_id"],
                       "room_type_id": hold["room_type_id"], "check_in": hold["check_in"],
                       "check_out": hold["check_out"], "guests": hold["guests"],
                       "total_paise": hold["total_paise"], "status": "confirmed",
                       "payment_status": "succeeded", "payment_reference": "PAY-SBX-" + rid,
                       "refund_status": "none", "refund_amount_paise": 0}
        ctx.store.entity_put(ctx.tenant_id, "reservation", rid, reservation)
        hold["status"] = "converted"
        ctx.store.entity_put(ctx.tenant_id, "inventory_hold", args["hold_id"], hold)
        ctx.store.record_action(ctx.tenant_id, "confirm_reservation", args, {"reservation_id": rid},
                                ctx.user_id, action_id=action_id)
        return {"status": "confirmed", "hold_id": args["hold_id"], "reservation_id": rid,
                "payment_reference": reservation["payment_reference"], "action_id": action_id}


def cancel_reservation(ctx, args: dict) -> dict:
    with ctx.store.tx():
        r = _get(ctx, "reservation", args["reservation_id"])
        if r["traveler_id"] != ctx.user_id:
            raise ToolError("forbidden", "traveler may only cancel their own reservations")
        if r["status"] != "confirmed":
            raise ToolError("reservation_not_cancellable", "reservation is not confirmed")
        start, _, _ = _dates(r["check_in"], r["check_out"])
        fee_bps = 1000 if start > datetime.now(timezone.utc).date() else 10000
        refund = int(r["total_paise"]) * (10000 - fee_bps) // 10000
        r["status"] = "cancelled"
        r["refund_status"] = "pending" if refund else "not_applicable"
        r["refund_amount_paise"] = refund
        ctx.store.entity_put(ctx.tenant_id, "reservation", args["reservation_id"], r)
        action_id = "act-" + (ctx.idempotency_key or args["reservation_id"])
        ctx.store.record_action(ctx.tenant_id, "cancel_reservation", args, {"reservation_id": args["reservation_id"]},
                                ctx.user_id, action_id=action_id)
        return {"reservation_id": args["reservation_id"], "status": "cancelled",
                "refund_amount_paise": refund, "action_id": action_id}


def issue_refund(ctx, args: dict) -> dict:
    with ctx.store.tx():
        r = _get(ctx, "reservation", args["reservation_id"])
        if r["status"] != "cancelled" or r.get("refund_status") != "pending":
            raise ToolError("refund_not_pending", "reservation has no pending refundable balance")
        if int(r.get("refund_amount_paise", 0)) <= 0:
            raise ToolError("refund_not_due", "refund amount is zero")
        r["refund_status"] = "refunded"
        r["refund_reference"] = "REF-SBX-" + args["reservation_id"]
        ctx.store.entity_put(ctx.tenant_id, "reservation", args["reservation_id"], r)
        action_id = "act-" + (ctx.idempotency_key or args["reservation_id"])
        ctx.store.record_action(ctx.tenant_id, "issue_refund", args, {"refund_reference": r["refund_reference"]},
                                ctx.user_id, action_id=action_id)
        return {"reservation_id": args["reservation_id"], "refund_status": "refunded",
                "refund_reference": r["refund_reference"], "action_id": action_id}


def _compensate_hold(ctx, args: dict, result: dict) -> dict:
    hold = ctx.store.entity_get(ctx.tenant_id, "inventory_hold", result.get("hold_id", ""))
    if not hold or hold["status"] != "active":
        raise ToolError("compensation_conflict", "only an active hold can be released")
    hold["status"] = "released"
    ctx.store.entity_put(ctx.tenant_id, "inventory_hold", result["hold_id"], hold)
    return {"released": True}


def _compensate_cancel(ctx, args: dict, result: dict) -> dict:
    r = _get(ctx, "reservation", args["reservation_id"])
    if r.get("refund_status") == "refunded":
        raise ToolError("compensation_conflict", "a refunded reservation cannot be restored")
    if r["status"] != "cancelled":
        raise ToolError("compensation_conflict", "reservation is no longer cancelled")
    availability_args = {"property_id": r["property_id"], "room_type_id": r["room_type_id"],
                         "check_in": r["check_in"], "check_out": r["check_out"], "guests": r["guests"]}
    if not _availability(ctx, availability_args)["available"]:
        raise ToolError("compensation_conflict", "inventory was reallocated; reservation cannot be restored")
    r["status"] = "confirmed"
    r["refund_status"] = "none"
    r["refund_amount_paise"] = 0
    ctx.store.entity_put(ctx.tenant_id, "reservation", args["reservation_id"], r)
    return {"restored": True}


TOOLS = {
    "search_properties": search_properties,
    "check_availability": check_availability,
    "get_reservation": get_reservation,
    "create_inventory_hold": create_inventory_hold,
    "confirm_reservation": confirm_reservation,
    "cancel_reservation": cancel_reservation,
    "issue_refund": issue_refund,
}
def _compensate_confirm(ctx, args: dict, result: dict) -> dict:
    rid = result.get("reservation_id")
    if not rid:
        raise ToolError("compensation_conflict", "no confirmed reservation exists to reverse")
    r = _get(ctx, "reservation", rid)
    if r.get("payment_status") != "succeeded" or r.get("status") != "confirmed":
        raise ToolError("compensation_conflict", "reservation is no longer in a reversible confirmed state")
    r["status"] = "cancelled"
    r["payment_status"] = "reversed"
    r["refund_status"] = "reversed"
    r["refund_amount_paise"] = int(r["total_paise"])
    r["refund_reference"] = "REV-SBX-" + rid
    ctx.store.entity_put(ctx.tenant_id, "reservation", rid, r)
    return {"reversed": True, "reservation_id": rid}


def _compensate_refund(ctx, args: dict, result: dict) -> dict:
    rid = args["reservation_id"]
    r = _get(ctx, "reservation", rid)
    if r.get("refund_status") != "refunded":
        raise ToolError("compensation_conflict", "sandbox refund is no longer in a reversible state")
    r["refund_status"] = "reversed"
    r["refund_reference"] = "REV-SBX-" + rid
    ctx.store.entity_put(ctx.tenant_id, "reservation", rid, r)
    return {"reversed": True, "reservation_id": rid}


COMPENSATORS = {"create_inventory_hold": _compensate_hold, "confirm_reservation": _compensate_confirm,
                "cancel_reservation": _compensate_cancel, "issue_refund": _compensate_refund}


def ai_logic(question: str, evidence: list[dict]) -> dict:
    policies = [e["attrs"] for e in evidence if e.get("attrs", {}).get("metric") == "standard cancellation notice"]
    verified = []
    if policies:
        strictest = max(policies, key=lambda x: x["n"])
        verified.append(f"Longest standard cancellation notice among matches: {strictest['subject']} at {strictest['n']} hours")
    return {"verified": verified}
