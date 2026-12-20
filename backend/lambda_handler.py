"""Authenticated API and Step Functions task handler for the seating solver."""
from __future__ import annotations

import json
import os
import time
import uuid
from decimal import Decimal
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from solver import solve_seating, validate_guests

TABLE_NAME = os.environ.get("TABLE_NAME", "")
STATE_MACHINE_ARN = os.environ.get("STATE_MACHINE_ARN", "")
DEFAULT_CONSTRAINTS = {
    "elders_warm_zone": True,
    "wheelchair_access": True,
    "conflict_separation": True,
    "dietary_grouping": True,
    "family_grouping": True,
}


class StateConflict(Exception):
    """Raised when another request has changed the event state."""


def _dynamodb_table():
    if not TABLE_NAME:
        raise RuntimeError("TABLE_NAME must be configured for shared live state")
    import boto3
    return boto3.resource("dynamodb").Table(TABLE_NAME)


def _json_safe(value: Any) -> Any:
    if isinstance(value, Decimal):
        return int(value) if value % 1 == 0 else float(value)
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    return value


def _dynamodb_safe(value: Any) -> Any:
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        return {key: _dynamodb_safe(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_dynamodb_safe(item) for item in value]
    return value


def _load_state(event_id: str) -> dict[str, Any]:
    response = _dynamodb_table().get_item(
        Key={"pk": f"EVENT#{event_id}", "sk": "STATE"},
        ConsistentRead=True,
    )
    item = response.get("Item")
    if not item:
        return {
            "event_id": event_id,
            "guests": [],
            "constraints": DEFAULT_CONSTRAINTS.copy(),
            "assignments": {},
            "result": solve_seating(guests=[], constraints=DEFAULT_CONSTRAINTS),
            "version": 0,
            "updated_at": None,
        }
    return _json_safe({
        "event_id": event_id,
        "guests": item.get("guests", []),
        "constraints": item.get("constraints", DEFAULT_CONSTRAINTS),
        "assignments": item.get("assignments", {}),
        "result": item.get("result")
        or solve_seating(
            guests=item.get("guests", []),
            constraints=item.get("constraints", DEFAULT_CONSTRAINTS),
            previous_assignments=item.get("assignments", {}),
        ),
        "version": item.get("version", 0),
        "updated_at": item.get("updated_at"),
    })


def _save_to_dynamodb(
    result: dict[str, Any],
    guests: list[dict[str, Any]],
    constraints: dict[str, bool],
    event_id: str,
    expected_version: int,
) -> int:
    table = _dynamodb_table()
    next_version = expected_version + 1
    updated_at = int(time.time() * 1000)
    plan_id = str(uuid.uuid4())
    state_item = _dynamodb_safe({
        "pk": f"EVENT#{event_id}",
        "sk": "STATE",
        "guests": guests,
        "constraints": constraints,
        "assignments": result["assignments"],
        "result": result,
        "version": next_version,
        "updated_at": updated_at,
    })
    plan_item = _dynamodb_safe({
        "pk": f"EVENT#{event_id}",
        "sk": f"PLAN#{updated_at}#{plan_id}",
        "plan_id": plan_id,
        "version": next_version,
        "total_guests": result["total_guests"],
        "total_tables": result["total_tables"],
        "all_hard_constraints_satisfied": result["all_hard_constraints_satisfied"],
        "insights": result["insights"],
        "assignments": result["assignments"],
        "created_at": updated_at,
    })
    from boto3.dynamodb.types import TypeSerializer

    serializer = TypeSerializer()
    condition = (
        "attribute_not_exists(pk)"
        if expected_version == 0
        else "#version = :expected_version"
    )
    state_put: dict[str, Any] = {
        "TableName": TABLE_NAME,
        "Item": {key: serializer.serialize(value) for key, value in state_item.items()},
        "ConditionExpression": condition,
    }
    if expected_version:
        state_put["ExpressionAttributeNames"] = {"#version": "version"}
        state_put["ExpressionAttributeValues"] = {
            ":expected_version": serializer.serialize(expected_version)
        }
    try:
        table.meta.client.transact_write_items(
            TransactItems=[
                {"Put": state_put},
                {
                    "Put": {
                        "TableName": TABLE_NAME,
                        "Item": {key: serializer.serialize(value) for key, value in plan_item.items()},
                    }
                },
            ]
        )
    except ClientError as exc:
        error_code = exc.response.get("Error", {}).get("Code")
        cancellations = exc.response.get("CancellationReasons", [])
        if error_code == "ConditionalCheckFailedException" or any(
            item.get("Code") == "ConditionalCheckFailed" for item in cancellations
        ):
            raise StateConflict() from exc
        raise
    return next_version


def _response(status_code: int, payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "statusCode": status_code,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(_json_safe(payload)),
    }


def _api_event(event: dict[str, Any]) -> bool:
    return isinstance(event, dict) and "requestContext" in event


def _api_method(event: dict[str, Any]) -> str:
    return event.get("requestContext", {}).get("http", {}).get("method", "")


def _api_path(event: dict[str, Any]) -> str:
    return event.get("rawPath", "")


def _authorized_event_id(event: dict[str, Any], requested_event_id: Any) -> str:
    claims = (
        event.get("requestContext", {})
        .get("authorizer", {})
        .get("jwt", {})
        .get("claims", {})
    )
    authorized_event_id = claims.get("custom:event_id")
    if not authorized_event_id or requested_event_id != authorized_event_id:
        raise PermissionError("The signed-in user is not authorized for this event")
    return str(authorized_event_id)


def _start_workflow(body: dict[str, Any]) -> dict[str, Any]:
    if not STATE_MACHINE_ARN:
        raise RuntimeError("STATE_MACHINE_ARN must be configured")
    import boto3

    response = boto3.client("stepfunctions").start_sync_execution(
        stateMachineArn=STATE_MACHINE_ARN,
        name=f"solve-{uuid.uuid4()}",
        input=json.dumps({"operation": "solve", "request": body}),
    )
    if response["status"] != "SUCCEEDED":
        if str(response.get("error", "")).endswith("StateConflict"):
            raise StateConflict()
        raise RuntimeError("Seating workflow failed")
    return json.loads(response["output"])


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    if not isinstance(event, dict):
        return _response(400, {"error": "Invalid request"})

    if event.get("operation") == "solve":
        request = event.get("request")
        if not isinstance(request, dict) or not request.get("event_id"):
            raise ValueError("A valid event_id is required")
        return _solve_and_persist(request)

    if not _api_event(event):
        return _response(400, {"error": "Unsupported invocation"})

    method = _api_method(event)
    path = _api_path(event)
    if method == "GET" and path.endswith("/state"):
        query = event.get("queryStringParameters") or {}
        try:
            event_id = _authorized_event_id(event, query.get("event_id"))
            return _response(200, _load_state(event_id))
        except PermissionError as exc:
            return _response(403, {"error": str(exc)})
        except (BotoCoreError, ClientError, RuntimeError) as exc:
            print(f"[dynamodb] failed to load live state: {exc}")
            return _response(500, {"error": "Unable to load shared live state"})

    if method != "POST" or not path.endswith("/solve"):
        return _response(404, {"error": "Route not found"})

    try:
        raw_body = event.get("body") or "{}"
        body = json.loads(raw_body) if isinstance(raw_body, str) else raw_body
    except json.JSONDecodeError:
        return _response(400, {"error": "Invalid request body"})
    if not isinstance(body, dict):
        return _response(400, {"error": "Invalid request body"})
    try:
        _authorized_event_id(event, body.get("event_id"))
    except PermissionError as exc:
        return _response(403, {"error": str(exc)})
    expected_version = body.get("expected_version")
    if (
        not isinstance(expected_version, int)
        or isinstance(expected_version, bool)
        or expected_version < 0
    ):
        return _response(422, {"error": "expected_version must be a non-negative integer"})
    if body.get("guests") is not None:
        try:
            validate_guests(body["guests"])
        except ValueError as exc:
            return _response(422, {"error": str(exc)})
    try:
        result = _start_workflow(body)
        return _response(200, result)
    except StateConflict:
        return _response(409, {"error": "Live state changed; refresh and retry"})
    except (BotoCoreError, ClientError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"[workflow] failed to solve seating: {exc}")
        return _response(500, {"error": "Unable to solve and save seating plan"})


def _solve_and_persist(request: dict[str, Any]) -> dict[str, Any]:
    event_id = request["event_id"]
    current_state = _load_state(event_id)
    expected_version = request.get("expected_version", current_state["version"])
    if expected_version != current_state["version"]:
        raise StateConflict()

    guests = request.get("guests", current_state["guests"])
    constraints = request.get("constraints", current_state["constraints"])
    result = solve_seating(
        guests=guests,
        constraints=constraints,
        previous_assignments=request.get("previous_assignments")
        or current_state["assignments"],
    )
    result["state_version"] = _save_to_dynamodb(
        result, guests, constraints, event_id, int(expected_version)
    )
    return result
