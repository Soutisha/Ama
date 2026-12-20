"""Persistent local API for the Shaadi Seating Solver."""
from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from solver import solve_seating

DATABASE_PATH = Path(os.environ.get("STATE_DB_PATH", Path(__file__).with_name("shaadi.sqlite3")))
EVENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
DEFAULT_CONSTRAINTS = {
    "elders_warm_zone": True,
    "wheelchair_access": True,
    "conflict_separation": True,
    "dietary_grouping": True,
    "family_grouping": True,
}

app = FastAPI(title="Shaadi Seating Solver API", version="2.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get(
        "LOCAL_CORS_ORIGINS", "http://localhost:5174,http://127.0.0.1:5174"
    ).split(","),
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


class SolveRequest(BaseModel):
    constraints: dict[str, bool] | None = None
    event_id: str
    guests: list[dict[str, Any]] | None = None
    previous_assignments: dict[str, str] | None = None
    expected_version: int = Field(ge=0)


def _connect() -> sqlite3.Connection:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATABASE_PATH, timeout=10, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS event_state (
            event_id TEXT PRIMARY KEY,
            guests TEXT NOT NULL,
            constraints_json TEXT NOT NULL,
            assignments TEXT NOT NULL,
            result TEXT NOT NULL,
            version INTEGER NOT NULL,
            updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
        )
        """
    )
    return connection


def _validate_event_id(event_id: str) -> None:
    if not EVENT_ID_PATTERN.fullmatch(event_id):
        raise HTTPException(status_code=400, detail="Invalid event_id")


def _load_state(connection: sqlite3.Connection, event_id: str) -> dict[str, Any]:
    row = connection.execute(
        "SELECT guests, constraints_json, assignments, result, version, updated_at "
        "FROM event_state WHERE event_id = ?",
        (event_id,),
    ).fetchone()
    if row is None:
        result = solve_seating(guests=[], constraints=DEFAULT_CONSTRAINTS)
        return {
            "event_id": event_id,
            "guests": [],
            "constraints": DEFAULT_CONSTRAINTS.copy(),
            "assignments": {},
            "result": result,
            "version": 0,
            "updated_at": None,
        }
    return {
        "event_id": event_id,
        "guests": json.loads(row["guests"]),
        "constraints": json.loads(row["constraints_json"]),
        "assignments": json.loads(row["assignments"]),
        "result": json.loads(row["result"]),
        "version": row["version"],
        "updated_at": row["updated_at"],
    }


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "shaadi-seating-solver"}


@app.get("/state")
def get_state(event_id: str = Query(...)) -> dict[str, Any]:
    _validate_event_id(event_id)
    connection = _connect()
    try:
        return _load_state(connection, event_id)
    finally:
        connection.close()


@app.post("/solve")
def solve(req: SolveRequest) -> dict[str, Any]:
    _validate_event_id(req.event_id)
    connection = _connect()
    try:
        connection.execute("BEGIN IMMEDIATE")
        current = _load_state(connection, req.event_id)
        if req.expected_version != current["version"]:
            connection.rollback()
            raise HTTPException(status_code=409, detail="Live state changed; refresh and retry")

        guests = req.guests if req.guests is not None else current["guests"]
        constraints = req.constraints if req.constraints is not None else current["constraints"]
        try:
            result = solve_seating(
                guests=guests,
                constraints=constraints,
                previous_assignments=req.previous_assignments or current["assignments"],
            )
        except ValueError as exc:
            connection.rollback()
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        next_version = current["version"] + 1
        result["state_version"] = next_version
        connection.execute(
            """
            INSERT INTO event_state (
                event_id, guests, constraints_json, assignments, result, version, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
            ON CONFLICT(event_id) DO UPDATE SET
                guests = excluded.guests,
                constraints_json = excluded.constraints_json,
                assignments = excluded.assignments,
                result = excluded.result,
                version = excluded.version,
                updated_at = excluded.updated_at
            """,
            (
                req.event_id,
                json.dumps(guests),
                json.dumps(constraints),
                json.dumps(result["assignments"]),
                json.dumps(result),
                next_version,
            ),
        )
        connection.commit()
        return {**result, "state_version": next_version}
    except HTTPException:
        raise
    finally:
        connection.close()
