# Shaadi Seating Solver

A live seating planner with a React frontend, FastAPI/SQLite local service, and an AWS deployment using API Gateway, Cognito, Step Functions, Lambda, and DynamoDB.

## What is live

- The browser renders the server's persisted seating result; it does not calculate a fallback/demo plan.
- Guest, constraint, and seating edits are submitted to the API and saved before the UI reports success.
- The UI refreshes shared event state every two seconds and uses version checks to detect concurrent edits.
- Local development persists state in SQLite. AWS persists event state and plan history atomically in DynamoDB.
- AWS API access requires a Cognito ID token and verifies the token's `custom:event_id` claim against every requested event. The web client can read but cannot write this event assignment.

## Run locally

The local API is intended for development on the same machine and does not provide production authentication. It binds to loopback by default; do not expose it to a network or use it for real guest data.

```powershell
cd backend
python -m pip install -r requirements.txt
python -m uvicorn app:app --host 127.0.0.1 --port 8001
```

In another terminal:

```powershell
Copy-Item frontend\.env.example frontend\.env.local
cd frontend
npm ci
npm run dev
```

SQLite data is written to `backend\shaadi.sqlite3` by default. Set `STATE_DB_PATH` to choose another location. `VITE_LOCAL_API=true` uses this real API; it is not an in-browser simulation.

## Deploy to AWS

Install and configure AWS SAM CLI and AWS credentials, then deploy from the repository root:

```powershell
sam build --template-file infra\template.yaml
sam deploy --guided --parameter-overrides FrontendUrl=https://your-frontend.example.com CognitoDomainPrefix=your-globally-unique-prefix
```

Use the exact deployed frontend origin for `FrontendUrl` (HTTPS, no path or trailing slash). Local development uses the SQLite-backed API and does not use Cognito.

The deployment provisions an Express Step Functions workflow, API Gateway JWT authorization, Cognito, and DynamoDB. The `/solve` API starts a synchronous workflow; its Lambda task solves and conditionally writes both the current event state and a plan-history item in one DynamoDB transaction. `/state` reads the persisted record. The API accepts only the event ID carried in the authenticated Cognito token.

Create one Cognito user per authorized event member and set its event attribute using an administrator account:

```powershell
aws cognito-idp admin-update-user-attributes `
  --user-pool-id YOUR_USER_POOL_ID `
  --username attendee@example.com `
  --user-attributes Name=custom:event_id,Value=YOUR_EVENT_ID
```

Grant user creation and event assignment only to trusted event administrators. Never put AWS credentials, user passwords, or event access secrets in the frontend.

Set these frontend build variables in Amplify (or your hosting build):

| Variable | Value |
| --- | --- |
| `VITE_API_URL` | `ApiEndpoint` output |
| `VITE_EVENT_ID` | Event ID assigned to the signed-in user's `custom:event_id` |
| `VITE_COGNITO_DOMAIN` | `CognitoHostedUi` output |
| `VITE_COGNITO_CLIENT_ID` | `CognitoClientId` output |
| `VITE_AUTH_REDIRECT_URI` | Exact frontend origin, including `/` |

For Amplify, set `FrontendUrl` to the final Amplify URL and redeploy the backend if that origin changes. No guest information should be entered until the API and event users are configured.

## Validation

```powershell
cd frontend
npm run build
```

AWS deployment and live DynamoDB/Cognito behavior require an AWS account and deployed stack; they cannot be verified by a local build alone.
