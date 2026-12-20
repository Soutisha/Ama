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


def _save_to_dynamodb(plan: dict[str, Any], event_id: str) -> None:
    if not TABLE_NAME:
        return
    try:
        import boto3
        dynamodb = boto3.resource("dynamodb")
        table = dynamodb.Table(TABLE_NAME)
        table.put_item(
            Item={
                "pk": f"EVENT#{event_id}",
                "sk": f"PLAN#{int(time.time())}",
                "plan_id": str(uuid.uuid4()),
                "total_guests": plan["total_guests"],
                "total_tables": plan["total_tables"],
                "all_hard_constraints_satisfied": plan["all_hard_constraints_satisfied"],
                "insights": json.dumps(plan["insights"]),
                "assignments": json.dumps(plan["assignments"]),
            }
        )
    except Exception as exc:
        print(f"[dynamodb] skipped persistence: {exc}")


def handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    # Support both API Gateway HTTP API proxy event and direct Step Functions payload
    body = event
    if isinstance(event, dict) and "body" in event and event["body"]:
        body = json.loads(event["body"]) if isinstance(event["body"], str) else event["body"]

    constraints = body.get("constraints") if isinstance(body, dict) else None
    guests = body.get("guests") if isinstance(body, dict) else None
    previous_assignments = body.get("previous_assignments") if isinstance(body, dict) else None
    event_id = (body.get("event_id") if isinstance(body, dict) else None) or "winter-shaadi-2026"

    result = solve_seating(
        guests=guests,
        constraints=constraints,
        previous_assignments=previous_assignments,
    )
    _save_to_dynamodb(result, event_id)

    if isinstance(event, dict) and "requestContext" in event:
        return {
            "statusCode": 200,
            "headers": {
                "Content-Type": "application/json",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "Content-Type",
                "Access-Control-Allow-Methods": "POST,GET,OPTIONS",
            },
            "body": json.dumps(result),
        }
    return result
