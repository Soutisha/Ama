"""
AWS Lambda handler for Shaadi Seating Solver.
Triggered directly by API Gateway HTTP API or AWS Step Functions.
Persists seating plans to Amazon DynamoDB when TABLE_NAME is configured.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from typing import Any

from solver import solve_seating

TABLE_NAME = os.environ.get("TABLE_NAME", "")


def _dynamodb_table():
    if not TABLE_NAME:
        raise RuntimeError("TABLE_NAME must be configured for shared live state")
    import boto3
    return boto3.resource("dynamodb").Table(TABLE_NAME)


def _load_state(event_id: str) -> dict[str, Any]:
    response = _dynamodb_table().get_item(
        Key={"pk": f"EVENT#{event_id}", "sk": "STATE"}
    )
    item = response.get("Item")
    if not item:
        return {"guests": [], "constraints": {}, "assignments": {}, "version": 0}
    return {
        "guests": item.get("guests", []),
        "constraints": item.get("constraints", {}),
        "assignments": item.get("assignments", {}),
        "version": int(item.get("version", 0)),
        "updated_at": item.get("updated_at"),
    }


def _save_to_dynamodb(
    plan: dict[str, Any],
    guests: list[dict[str, Any]],
    constraints: dict[str, bool],
    event_id: str,
    expected_version: int,
) -> int:
    table = _dynamodb_table()
    next_version = expected_version + 1
    updated_at = int(time.time() * 1000)
    state_item = {
        "pk": f"EVENT#{event_id}",
        "sk": "STATE",
        "guests": guests,
        "constraints": constraints,
        "assignments": plan["assignments"],
        "version": next_version,
        "updated_at": updated_at,
    }
    if expected_version == 0:
        table.put_item(
            Item=state_item,
            ConditionExpression="attribute_not_exists(pk)",
        )
    else:
        table.put_item(
            Item=state_item,
            ConditionExpression="#version = :expected_version",
            ExpressionAttributeNames={"#version": "version"},
            ExpressionAttributeValues={":expected_version": expected_version},
        )
    table.put_item(
        Item={
            "pk": f"EVENT#{event_id}",
            "sk": f"PLAN#{updated_at}#{uuid.uuid4()}",
            "plan_id": str(uuid.uuid4()),
            "version": next_version,
            "total_guests": plan["total_guests"],
            "total_tables": plan["total_tables"],
            "all_hard_constraints_satisfied": plan["all_hard_constraints_satisfied"],
            "insights": json.dumps(plan["insights"]),
            "assignments": json.dumps(plan["assignments"]),
        }
    )
    return next_version


def _response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
        },
        "body": json.dumps(payload),
    }


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    # Support both API Gateway HTTP API proxy event and direct Step Functions payload
    body = event
    if isinstance(event, dict) and "body" in event and event["body"]:
        body = json.loads(event["body"]) if isinstance(event["body"], str) else event["body"]

    request_context = event.get("requestContext", {}) if isinstance(event, dict) else {}
    http = request_context.get("http", {})
    if http.get("method") == "GET":
        query = event.get("queryStringParameters") or {}
        event_id = query.get("event_id") or "live-shaadi"
        try:
            return _response(200, _load_state(event_id))
        except Exception:
            print("[dynamodb] failed to load live state")
            return _response(500, {"error": "Unable to load shared live state"})

    constraints = body.get("constraints") if isinstance(body, dict) else None
    guests = body.get("guests") if isinstance(body, dict) else None
    previous_assignments = body.get("previous_assignments") if isinstance(body, dict) else None
    event_id = (body.get("event_id") if isinstance(body, dict) else None) or "live-shaadi"
    current_state = {}
    if guests is None:
        current_state = _load_state(event_id)
        guests = current_state["guests"]
        constraints = constraints or current_state["constraints"]
    expected_version = (
        body.get("expected_version", current_state.get("version", 0))
        if isinstance(body, dict)
        else current_state.get("version", 0)
    )

    result = solve_seating(
        guests=guests,
        constraints=constraints,
        previous_assignments=previous_assignments or current_state.get("assignments"),
    )

    if "requestContext" in event:
        try:
            result["state_version"] = _save_to_dynamodb(
                result, guests, constraints or {}, event_id, int(expected_version)
            )
        except Exception as exc:
            error_response = getattr(exc, "response", {})
            error_code = error_response.get("Error", {}).get("Code")
            if error_code == "ConditionalCheckFailedException":
                return _response(409, {"error": "Live state changed; refresh and retry"})
            print(f"[dynamodb] failed to save live state: {exc}")
            return _response(500, {"error": "Unable to save shared live state"})
        return _response(200, result)
    return result
