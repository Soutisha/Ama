"""Local FastAPI server wrapping the same solve_seating() engine used by AWS Lambda."""
from __future__ import annotations

import uuid
from typing import Any
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from solver import solve_seating

app = FastAPI(title="Shaadi Seating Solver API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

STATE: dict[str, Any] = {
    "guests": [],
    "last_assignments": {},
    "constraints": {},
    "version": 0,
}


class SolveRequest(BaseModel):
    constraints: dict[str, bool] | None = None
    event_id: str = "live-shaadi"
    guests: list[dict[str, Any]] | None = None
    previous_assignments: dict[str, str] | None = None
    expected_version: int | None = None


class RsvpUpdateRequest(BaseModel):
    name: str
    family: str
    diet: str
    elderly: bool = False
    wheelchair: bool = False
    constraints: dict[str, bool] | None = None
    expected_version: int | None = None


@app.get("/health")
def health():
    return {"status": "ok", "service": "shaadi-seating-solver"}


@app.get("/state")
def get_state():
    return {
        "guests": STATE["guests"],
        "constraints": STATE["constraints"],
        "assignments": STATE["last_assignments"],
        "version": STATE["version"],
    }


@app.post("/solve")
def solve(req: SolveRequest):
    if req.expected_version is not None and req.expected_version != STATE["version"]:
        raise HTTPException(status_code=409, detail="Live state changed; refresh and retry")
    if req.guests is not None:
        STATE["guests"] = req.guests
    if req.constraints is not None:
        STATE["constraints"] = req.constraints
    result = solve_seating(
        guests=STATE["guests"],
        constraints=STATE["constraints"],
        previous_assignments=req.previous_assignments or STATE["last_assignments"],
    )
    STATE["last_assignments"] = result["assignments"]
    STATE["version"] += 1
    result["state_version"] = STATE["version"]
    return result


@app.post("/rsvp-resolve")
def rsvp_resolve(req: RsvpUpdateRequest):
    if req.expected_version is not None and req.expected_version != STATE["version"]:
        raise HTTPException(status_code=409, detail="Live state changed; refresh and retry")
    new_id = f"G{uuid.uuid4()}"
    if req.constraints is not None:
        STATE["constraints"] = req.constraints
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
        constraints=STATE["constraints"],
        previous_assignments=STATE["last_assignments"],
    )
    STATE["last_assignments"] = result["assignments"]
    STATE["version"] += 1
    result["state_version"] = STATE["version"]
    result["added_guest_id"] = new_id
    return result


@app.post("/reset")
def reset():
    STATE["guests"] = []
    STATE["last_assignments"] = {}
    STATE["constraints"] = {}
    STATE["version"] += 1
    return solve_seating(guests=STATE["guests"])
