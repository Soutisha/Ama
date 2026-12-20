# Shaadi Seating Solver — AWS Hackathon

A smart, constraint-aware seating planner for large winter weddings (400+ guests) built on **AWS Amplify**, **AWS Step Functions**, **AWS Lambda**, and **Amazon DynamoDB**.

## Features
- **No Seeded Demo Data:** Starts empty and uses only guests entered live or supplied by the API.
- **Elderly-First Warm Zone:** Keeps grandparents/elders in the warm zone away from draughts.
- **Wheelchair Accessibility:** Reserves accessible tables with clear routes from the entrance.
- **Conflict Management:** Separates conflicting guests (e.g., Uncle A and Uncle B) across tables.
- **Family & Dietary Grouping:** Groups families and Veg / Non-Veg / Jain diets together while balancing fill.
- **Live RSVP Re-solve:** Recalculates seating after a late RSVP with minimal disruption to existing assignments.
- **Interactive Floor Plan:** Click any table (`T1`–`T8`) to inspect occupancy, zones, accessibility, and dietary mix.

## Architecture (Built on AWS)
```
AWS Amplify (React + Vite UI)
    → API Gateway HTTP API (/solve)
    → AWS Step Functions (Workflow Orchestration)
    → AWS Lambda (Python Constraint Solver)
    → Amazon DynamoDB (Guests, Constraints & Seating Plan Versions)
```

## Run Locally
### Frontend
```bash
cd frontend
npm install
npm run dev
```
### Backend (optional — frontend also runs deterministic solver standalone)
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

### 2. Frontend (AWS Amplify)
1. Push this repository to a new GitHub repo.
2. Open **AWS Amplify Console** → **Create new app** → Connect your GitHub repo.
3. Amplify auto-detects `amplify.yml`.
4. (Optional) Add environment variable `VITE_API_URL` set to your `ApiEndpoint` output.
5. Deploy!
