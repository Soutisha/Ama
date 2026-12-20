# Shaadi Seating Solver — AWS Hackathon

A smart, constraint-aware seating planner for large winter weddings (400+ guests) built on **AWS Amplify**, **AWS Step Functions**, **AWS Lambda**, and **Amazon DynamoDB**.

## Features
- **No Seeded Demo Data:** Starts empty and uses only guests entered live or supplied by the API.
- **Shared Live RSVP Sync:** Guests, constraints, and seat assignments persist in DynamoDB and sync between users every two seconds.
- **Elderly-First Warm Zone:** Keeps grandparents/elders in the warm zone away from draughts.
- **Wheelchair Accessibility:** Reserves accessible tables with clear routes from the entrance.
- **Conflict Management:** Mark real guest conflicts when adding attendees and keep those guests at separate tables.
- **Family & Dietary Grouping:** Groups families and Veg / Non-Veg / Jain diets together while balancing fill.
- **Live RSVP Re-solve:** Recalculates seating after a late RSVP with minimal disruption to existing assignments.
- **Interactive Floor Plan:** Click any table (`T1`–`T8`) to inspect occupancy, zones, accessibility, and dietary mix.

## Architecture (Built on AWS)
```
AWS Amplify (React + Vite UI)
    → API Gateway HTTP API (/solve and /state)
    → AWS Lambda (Python Constraint Solver and live-state API)
    → Amazon DynamoDB (Shared Guest List, Constraints & Seating Plans)
```

## Run Locally
### Frontend
```bash
cd frontend
npm install
npm run dev
```
### Backend (local development; in-memory state is shared only by clients using this server)
```bash
cd backend
pip install fastapi uvicorn pydantic
uvicorn app:app --reload --port 8001
```

## Deploy to AWS (Free Tier)
### 1. Backend (DynamoDB + Lambda + Step Functions + HTTP API)
Using AWS CloudShell or AWS CLI with SAM:
```bash
sam build --template-file infra/template.yaml
sam deploy --guided
```
Copy the output `ApiEndpoint`.

> **Security:** The live API currently has no authentication. `VITE_EVENT_ID` separates event records but is not access control; do not enter real guest personal information until authentication and event-specific authorization are configured.

### 2. Frontend (AWS Amplify)
1. Open **AWS Amplify Console** and connect this repository.
2. Set `VITE_API_URL` to the deployed `ApiEndpoint` output and `VITE_EVENT_ID` to an event identifier. This enables cross-device shared live state; without the API URL, the app is local-only.
3. Deploy or redeploy the frontend. Clients poll `/state` every two seconds and persist edits through `/solve`.
