"""
Shaadi Seating Solver — Constraint-aware wedding seating engine.
Works both locally (FastAPI) and on AWS Lambda (orchestrated by Step Functions).

Constraints handled:
  Hard:
    1. Elderly-first warm zone (grandparents / elders away from draughts)
    2. Wheelchair-accessible tables with clear routes from entrance
    3. Conflict separation (guests marked as conflicts never share a table)
    4. Table capacity limits
  Soft (optimised):
    5. Family grouping (keep same family together)
    6. Dietary proximity (Veg / Non-veg / Jain grouping)
    7. Balanced table occupancy
    8. Minimal disruption on RSVP re-solve (keeps previous seats where still valid)
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

DEFAULT_TABLES: list[dict[str, Any]] = [
    {"id": "T1", "label": "T1", "capacity": 50, "zone": "warm", "wheelchair_accessible": False, "x": 16, "y": 24},
    {"id": "T2", "label": "T2", "capacity": 50, "zone": "warm", "wheelchair_accessible": False, "x": 18, "y": 54},
    {"id": "T3", "label": "T3", "capacity": 50, "zone": "warm", "wheelchair_accessible": True,  "x": 16, "y": 80},
    {"id": "T4", "label": "T4", "capacity": 50, "zone": "center", "wheelchair_accessible": False, "x": 40, "y": 38},
    {"id": "T5", "label": "T5", "capacity": 50, "zone": "center", "wheelchair_accessible": True,  "x": 40, "y": 72},
    {"id": "T6", "label": "T6", "capacity": 50, "zone": "center", "wheelchair_accessible": False, "x": 60, "y": 38},
    {"id": "T7", "label": "T7", "capacity": 50, "zone": "draught", "wheelchair_accessible": False, "x": 82, "y": 78},
    {"id": "T8", "label": "T8", "capacity": 50, "zone": "draught", "wheelchair_accessible": True,  "x": 82, "y": 24},
]

DIETS = ["Veg", "Non-Veg", "Jain"]
CONSTRAINT_KEYS = {
    "elders_warm_zone",
    "wheelchair_access",
    "conflict_separation",
    "dietary_grouping",
    "family_grouping",
}


def validate_constraints(constraints: dict[str, bool] | None) -> None:
    if constraints is None:
        return
    if not isinstance(constraints, dict):
        raise ValueError("Constraints must be an object")
    if any(
        key not in CONSTRAINT_KEYS or not isinstance(value, bool)
        for key, value in constraints.items()
    ):
        raise ValueError("Constraints must contain only known boolean settings")


def validate_guests(guests: list[dict[str, Any]]) -> None:
    if not isinstance(guests, list) or len(guests) > 1000:
        raise ValueError("Guests must be a list of no more than 1000 records")

    guest_ids: set[str] = set()
    for guest in guests:
        if not isinstance(guest, dict):
            raise ValueError("Each guest must be an object")
        for field in ("id", "name", "family"):
            value = guest.get(field)
            if not isinstance(value, str) or not value.strip() or len(value) > 160:
                raise ValueError(f"Guest {field} must be a non-empty string of at most 160 characters")
        if guest["id"] in guest_ids:
            raise ValueError("Guest IDs must be unique")
        guest_ids.add(guest["id"])
        if guest.get("diet") not in DIETS:
            raise ValueError("Guest diet must be Veg, Non-Veg, or Jain")
        for field in ("elderly", "wheelchair"):
            if field in guest and not isinstance(guest[field], bool):
                raise ValueError(f"Guest {field} must be a boolean")
        conflicts = guest.get("conflict_with", [])
        if not isinstance(conflicts, list) or any(not isinstance(item, str) for item in conflicts):
            raise ValueError("Guest conflict_with must be a list of guest IDs")
        if guest["id"] in conflicts:
            raise ValueError("A guest cannot conflict with themselves")
        if guest.get("rsvp", "confirmed") not in ("confirmed", "cancelled"):
            raise ValueError("Guest rsvp must be confirmed or cancelled")

    for guest in guests:
        if any(conflict_id not in guest_ids for conflict_id in guest.get("conflict_with", [])):
            raise ValueError("Guest conflicts must reference guests in this event")


def solve_seating(
    guests: list[dict[str, Any]] | None = None,
    tables: list[dict[str, Any]] | None = None,
    constraints: dict[str, bool] | None = None,
    previous_assignments: dict[str, str] | None = None,
) -> dict[str, Any]:
    guest_records = guests or []
    validate_guests(guest_records)
    validate_constraints(constraints)
    guests = [g for g in guest_records if g.get("rsvp", "confirmed") != "cancelled"]
    tables = tables or DEFAULT_TABLES
    c = {
        "elders_warm_zone": True,
        "wheelchair_access": True,
        "conflict_separation": True,
        "dietary_grouping": True,
        "family_grouping": True,
        **(constraints or {}),
    }
    previous_assignments = previous_assignments or {}

    table_map = {t["id"]: t for t in tables}
    table_guests: dict[str, list[dict[str, Any]]] = {t["id"]: [] for t in tables}
    assignments: dict[str, str] = {}
    moved_guests: list[str] = []

    def can_place(guest: dict[str, Any], tid: str) -> bool:
        t = table_map[tid]
        if len(table_guests[tid]) >= t["capacity"]:
            return False
        if c["elders_warm_zone"] and guest.get("elderly") and t["zone"] != "warm":
            return False
        if c["wheelchair_access"] and guest.get("wheelchair") and not t["wheelchair_accessible"]:
            return False
        if c["conflict_separation"]:
            conflicts = set(guest.get("conflict_with", []))
            for other in table_guests[tid]:
                if other["id"] in conflicts or guest["id"] in set(other.get("conflict_with", [])):
                    return False
        return True

    def score_table(guest: dict[str, Any], tid: str) -> float:
        t = table_map[tid]
        occupants = table_guests[tid]
        score = 0.0
        # Prefer keeping previous assignment to minimize disruption
        if previous_assignments.get(guest["id"]) == tid:
            score += 50.0
        # Family grouping bonus
        if c["family_grouping"]:
            fam_count = sum(1 for o in occupants if o["family"] == guest["family"])
            score += fam_count * 4.0
        # Dietary grouping bonus
        if c["dietary_grouping"]:
            diet_count = sum(1 for o in occupants if o["diet"] == guest["diet"])
            score += diet_count * 2.0
        # Prefer keeping non-elders out of warm zone if space exists elsewhere
        if c["elders_warm_zone"] and not guest.get("elderly") and t["zone"] == "warm":
            score -= 10.0
        # Balance occupancy slightly
        score -= (len(occupants) / max(1, t["capacity"])) * 5.0
        return score

    # Sort hardest-to-place guests first: conflicts, wheelchair, elderly, then by family
    def priority(g: dict[str, Any]) -> tuple:
        return (
            0 if g.get("conflict_with") else 1,
            0 if g.get("wheelchair") else 1,
            0 if g.get("elderly") else 1,
            g.get("family", ""),
            g.get("id", ""),
        )

    unplaced: list[dict[str, Any]] = []
    for g in sorted(guests, key=priority):
        candidates = [t["id"] for t in tables if can_place(g, t["id"])]
        if not candidates:
            # Soft fallback: relax zone/access if totally full, still respect capacity
            candidates = [t["id"] for t in tables if len(table_guests[t["id"]]) < table_map[t["id"]]["capacity"]]
        if not candidates:
            unplaced.append(g)
            continue
        best_tid = max(candidates, key=lambda tid: score_table(g, tid))
        table_guests[best_tid].append(g)
        assignments[g["id"]] = best_tid
        if previous_assignments and g["id"] in previous_assignments and previous_assignments[g["id"]] != best_tid:
            moved_guests.append(g["id"])

    # Compute audit insights
    elders_total = sum(1 for g in guests if g.get("elderly"))
    elders_in_warm = sum(1 for g in guests if g.get("elderly") and table_map[assignments[g["id"]]]["zone"] == "warm")
    wheelchair_total = sum(1 for g in guests if g.get("wheelchair"))
    wheelchair_ok = sum(1 for g in guests if g.get("wheelchair") and table_map[assignments[g["id"]]]["wheelchair_accessible"])
    conflict_pairs = {
        tuple(sorted((guest["id"], conflict_id)))
        for guest in guests
        for conflict_id in guest.get("conflict_with", [])
        if guest["id"] in assignments and conflict_id in assignments
    }
    separated_conflict_pairs = sum(
        assignments[guest_id] != assignments[conflict_id]
        for guest_id, conflict_id in conflict_pairs
    )

    diet_counts_by_table = {
        tid: {
            d: sum(1 for g in gs if g["diet"] == d)
            for d in DIETS
        }
        for tid, gs in table_guests.items()
    }

    table_summaries = []
    for t in tables:
        gs = table_guests[t["id"]]
        fam_counts: dict[str, int] = defaultdict(int)
        for g in gs:
            fam_counts[g["family"]] += 1
        top_families = sorted(fam_counts.items(), key=lambda kv: -kv[1])[:3]
        table_summaries.append({
            **t,
            "occupied": len(gs),
            "elderly_count": sum(1 for g in gs if g.get("elderly")),
            "wheelchair_count": sum(1 for g in gs if g.get("wheelchair")),
            "diet_counts": diet_counts_by_table[t["id"]],
            "top_families": [f"{k} ({v})" for k, v in top_families],
            "guests": [
                {
                    "id": g["id"], "name": g["name"], "family": g["family"],
                    "diet": g["diet"], "elderly": g.get("elderly", False),
                    "wheelchair": g.get("wheelchair", False),
                }
                for g in gs
            ],
        })

    all_hard_ok = (
        len(unplaced) == 0
        and (not c["elders_warm_zone"] or elders_in_warm == elders_total)
        and (not c["wheelchair_access"] or wheelchair_ok == wheelchair_total)
        and (not c["conflict_separation"] or separated_conflict_pairs == len(conflict_pairs))
    )

    return {
        "total_guests": len(guests),
        "total_tables": len(tables),
        "all_hard_constraints_satisfied": all_hard_ok,
        "unplaced_count": len(unplaced),
        "moved_count": len(moved_guests),
        "constraints_applied": c,
        "insights": {
            "elderly_total": elders_total,
            "elderly_in_warm": elders_in_warm,
            "wheelchair_total": wheelchair_total,
            "wheelchair_ok": wheelchair_ok,
            "wheelchair_tables": sum(1 for t in tables if t["wheelchair_accessible"]),
            "conflict_pairs": len(conflict_pairs),
            "conflicts_separated": separated_conflict_pairs,
            "avg_fill": round(len(guests) / max(1, len(tables)), 1),
        },
        "tables": table_summaries,
        "assignments": assignments,
    }
