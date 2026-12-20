"""Local FastAPI server wrapping the same solve_seating() engine used by AWS Lambda."""
from __future__ import annotations

from typing import Any
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from solver import generate_sample_guests, solve_seating

app = FastAPI(title="Shaadi Seating Solver API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATE: dict[str, Any] = {
    "guests": generate_sample_guests(400),
    "last_assignments": {},
}


class SolveRequest(BaseModel):
    constraints: dict[str, bool] | None = None
    event_id: str = "winter-shaadi-2026"


class RsvpUpdateRequest(BaseModel):
    name: str = "Late Family Guest"
    family: str = "Sharma"
    diet: str = "Veg"
    elderly: bool = False
    wheelchair: bool = False
    constraints: dict[str, bool] | None = None


@app.get("/health")
def health():
    return {"status": "ok", "service": "shaadi-seating-solver"}


@app.post("/solve")
def solve(req: SolveRequest):
    result = solve_seating(
        guests=STATE["guests"],
        constraints=req.constraints,
        previous_assignments=STATE["last_assignments"],
    )
    STATE["last_assignments"] = result["assignments"]
    return result


@app.post("/rsvp-resolve")
def rsvp_resolve(req: RsvpUpdateRequest):
    new_id = f"G{len(STATE['guests']) + 1:03d}"
    STATE["guests"].append({
        "id": new_id,
        "name": req.name,
        "family": req.family,
        "age_group": "elder" if req.elderly else "adult",
        "elderly": req.elderly,
        "wheelchair": req.wheelchair,
        "diet": req.diet,
        "conflict_with": [],
        "rsvp": "confirmed",
    })
    result = solve_seating(
        guests=STATE["guests"],
        constraints=req.constraints,
        previous_assignments=STATE["last_assignments"],
    )
    STATE["last_assignments"] = result["assignments"]
    result["added_guest_id"] = new_id
    return result


@app.post("/reset")
def reset():
    STATE["guests"] = generate_sample_guests(400)
    STATE["last_assignments"] = {}
    return solve_seating(guests=STATE["guests"])
