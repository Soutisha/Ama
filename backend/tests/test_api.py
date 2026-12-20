import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from boto3.dynamodb.types import TypeDeserializer
from fastapi.testclient import TestClient

import app as local_api
import lambda_handler


class LocalApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        local_api.DATABASE_PATH = Path(self.temp_dir.name) / "event-state.sqlite3"
        self.client = TestClient(local_api.app)

    def tearDown(self):
        self.client.close()
        self.temp_dir.cleanup()

    def test_state_persists_and_rejects_stale_writes(self):
        initial = self.client.get("/state", params={"event_id": "wedding-a"}).json()
        self.assertEqual(initial["version"], 0)
        self.assertEqual(initial["result"]["total_guests"], 0)

        guest = {
            "id": "guest-1",
            "name": "Asha",
            "family": "Patel",
            "diet": "Veg",
            "elderly": True,
            "wheelchair": False,
            "conflict_with": [],
            "rsvp": "confirmed",
        }
        saved = self.client.post(
            "/solve",
            json={
                "event_id": "wedding-a",
                "guests": [guest],
                "constraints": {"elders_warm_zone": True},
                "expected_version": 0,
            },
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["state_version"], 1)

        loaded = self.client.get("/state", params={"event_id": "wedding-a"}).json()
        self.assertEqual(loaded["guests"], [guest])
        self.assertEqual(loaded["version"], 1)
        self.assertEqual(loaded["result"]["total_guests"], 1)
        other_event = self.client.get("/state", params={"event_id": "wedding-b"}).json()
        self.assertEqual(other_event["version"], 0)
        self.assertEqual(other_event["guests"], [])

        stale = self.client.post(
            "/solve",
            json={"event_id": "wedding-a", "guests": [], "expected_version": 0},
        )
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(
            self.client.get("/state", params={"event_id": "wedding-a"}).json()["guests"],
            [guest],
        )

    def test_invalid_guest_conflicts_do_not_change_state(self):
        response = self.client.post(
            "/solve",
            json={
                "event_id": "wedding-a",
                "guests": [{
                    "id": "guest-1",
                    "name": "Asha",
                    "family": "Patel",
                    "diet": "Veg",
                    "conflict_with": ["missing-guest"],
                }],
                "expected_version": 0,
            },
        )
        self.assertEqual(response.status_code, 422)
        state = self.client.get("/state", params={"event_id": "wedding-a"}).json()
        self.assertEqual(state["version"], 0)
        self.assertEqual(state["guests"], [])


class LambdaAuthorizationTests(unittest.TestCase):
    def _api_event(self, method, path, body=None, event_claim="wedding-a"):
        return {
            "rawPath": path,
            "body": json.dumps(body) if body is not None else None,
            "queryStringParameters": {"event_id": "wedding-a"},
            "requestContext": {
                "http": {"method": method},
                "authorizer": {
                    "jwt": {"claims": {"custom:event_id": event_claim}}
                },
            },
        }

    def test_event_claim_mismatch_is_forbidden(self):
        response = lambda_handler.handler(
            self._api_event("GET", "/state", event_claim="wedding-b"),
            None,
        )
        self.assertEqual(response["statusCode"], 403)

    def test_authenticated_solve_starts_workflow(self):
        body = {"event_id": "wedding-a", "expected_version": 0, "guests": []}
        with patch.object(lambda_handler, "_start_workflow", return_value={"state_version": 1}) as start:
            response = lambda_handler.handler(self._api_event("POST", "/solve", body), None)
        self.assertEqual(response["statusCode"], 200)
        self.assertEqual(json.loads(response["body"])["state_version"], 1)
        start.assert_called_once_with(body)

    def test_solve_cannot_target_another_event(self):
        body = {"event_id": "wedding-b", "expected_version": 0, "guests": []}
        with patch.object(lambda_handler, "_start_workflow") as start:
            response = lambda_handler.handler(self._api_event("POST", "/solve", body), None)
        self.assertEqual(response["statusCode"], 403)
        start.assert_not_called()

    def test_workflow_task_solves_and_saves_current_version(self):
        state = {
            "guests": [],
            "constraints": {"family_grouping": True},
            "assignments": {},
            "version": 4,
        }
        request = {"event_id": "wedding-a", "expected_version": 4}
        with patch.object(lambda_handler, "_load_state", return_value=state), patch.object(
            lambda_handler, "_save_to_dynamodb", return_value=5
        ) as save:
            result = lambda_handler._solve_and_persist(request)
        self.assertEqual(result["state_version"], 5)
        self.assertEqual(result["total_guests"], 0)
        save.assert_called_once()

    def test_dynamo_write_is_atomic_and_uses_version_condition(self):
        class FakeClient:
            request = None

            def transact_write_items(self, **request):
                self.request = request

        fake_client = FakeClient()
        table = SimpleNamespace(meta=SimpleNamespace(client=fake_client))
        plan = lambda_handler.solve_seating(guests=[])
        with patch.object(lambda_handler, "TABLE_NAME", "plans"), patch.object(
            lambda_handler, "_dynamodb_table", return_value=table
        ):
            version = lambda_handler._save_to_dynamodb(
                plan, [], {"family_grouping": True}, "wedding-a", 3
            )
        self.assertEqual(version, 4)
        writes = fake_client.request["TransactItems"]
        self.assertEqual(len(writes), 2)
        self.assertEqual(writes[0]["Put"]["ConditionExpression"], "#version = :expected_version")
        deserialize = TypeDeserializer().deserialize
        saved_version = deserialize(
            writes[0]["Put"]["ExpressionAttributeValues"][":expected_version"]
        )
        self.assertEqual(saved_version, 3)


if __name__ == "__main__":
    unittest.main()
