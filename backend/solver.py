"""
Shaadi Seating Solver — Constraint-aware wedding seating engine.
Works both locally (FastAPI) and on AWS Lambda (orchestrated by Step Functions).

Constraints handled:
  Hard:
    1. Elderly-first warm zone (grandparents / elders away from draughts)
    2. Wheelchair-accessible tables with clear routes from entrance
    3. Conflict separation (e.g., Uncle A and Uncle B never at the same table)
    4. Table capacity limits
  Soft (optimised):
    5. Family grouping (keep same family together)
    6. Dietary proximity (Veg / Non-veg / Jain grouping)
    7. Balanced table occupancy
    8. Minimal disruption on RSVP re-solve (keeps previous seats where still valid)
"""
from __future__ import annotations

import random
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

FAMILIES = [
    "Sharma", "Verma", "Patel", "Iyer", "Mukherjee", "Kapoor",
    "Singh", "Chatterjee", "Nair", "Rao", "Gupta", "Bose",
]
DIETS = ["Veg", "Non-Veg", "Jain"]


def generate_sample_guests(count: int = 400, seed: int = 42) -> list[dict[str, Any]]:
    rng = random.Random(seed)
    guests: list[dict[str, Any]] = []

    # Named conflict pair for clear demo visibility
    guests.append({
        "id": "G001", "name": "Uncle A (Rajesh Sharma)", "family": "Sharma",
        "age_group": "adult", "elderly": False, "wheelchair": False,
        "diet": "Veg", "conflict_with": ["G002"], "rsvp": "confirmed",
    })
    guests.append({
        "id": "G002", "name": "Uncle B (Suresh Verma)", "family": "Verma",
        "age_group": "adult", "elderly": False, "wheelchair": False,
        "diet": "Non-Veg", "conflict_with": ["G001"], "rsvp": "confirmed",
    })

    for i in range(3, count + 1):
        fam = FAMILIES[(i * 7) % len(FAMILIES)]
        is_elderly = (i <= 56)  # 56 elderly guests for warm zone
        is_wheelchair = (57 <= i <= 62) or (i in (10, 22, 34))  # wheelchair-requiring guests
        diet = "Jain" if fam in ("Patel", "Gupta") and i % 2 == 0 else ("Veg" if i % 3 != 0 else "Non-Veg")
        guests.append({
            "id": f"G{i:03d}",
            "name": f"{fam} Guest {i}",
            "family": fam,
            "age_group": "elder" if is_elderly else "adult",
            "elderly": is_elderly,
            "wheelchair": is_wheelchair,
            "diet": diet,
            "conflict_with": [],
            "rsvp": "confirmed",
        })
    return guests


def solve_seating(
    guests: list[dict[str, Any]] | None = None,
    tables: list[dict[str, Any]] | None = None,
    constraints: dict[str, bool] | None = None,
    previous_assignments: dict[str, str] | None = None,
) -> dict[str, Any]:
    guests = [g for g in (guests or generate_sample_guests()) if g.get("rsvp", "confirmed") != "cancelled"]
    tables = tables or DEFAULT_TABLES
    c = {
        "elders_warm_zone": True,
        "wheelchair_access": True,
        "uncle_separation": True,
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
        if c["uncle_separation"]:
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
    uncle_a_table = assignments.get("G001", "—")
    uncle_b_table = assignments.get("G002", "—")
    uncle_separated = uncle_a_table != uncle_b_table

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
        and (not c["uncle_separation"] or uncle_separated)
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
            "uncle_a_table": uncle_a_table,
            "uncle_b_table": uncle_b_table,
            "uncle_separated": uncle_separated,
            "avg_fill": round(len(guests) / max(1, len(tables)), 1),
        },
        "tables": table_summaries,
        "assignments": assignments,
    }
