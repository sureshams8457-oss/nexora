# NEXORA Operations
A React and TypeScript operations workspace backed by FastAPI and SQLite. The first API startup seeds a demonstration dataset. Changes persist in backend/nexora.db. Set NEXORA_DB to use another database file.

## Run locally
From this directory, start the API in one terminal.

    python3 -m venv .venv
    source .venv/bin/activate
    python -m pip install -r backend/requirements.txt
    cd backend
    uvicorn app:app --reload --port 8000

In a second terminal

    cd frontend
    npm install
    npm run dev

Open http://localhost:5173. API documentation is at http://localhost:8000/docs.

## Workflow
Create a customer, create an order using available inventory, then complete it in Orders. Stock is deducted at order creation in the same transaction. Adjust stock from Inventory to trigger an alert. Use Attendance to check in and out. The dashboard polls every ten seconds.

## Scope
This is a single-workspace hackathon demonstration. It has no login, multi-tenant isolation, deployment configuration or production operations setup. Keep it on a trusted local machine. Supplier names and product categories are stored on products. SQLite is intended for local use.

## Render deployment
The Dockerfile builds the React interface and serves it alongside the FastAPI API. Deploy as a Render Docker web service with the repository root as the build context. The health endpoint is /healthz.

The free demo uses the container's SQLite filesystem. Records can be lost when the service restarts or redeploys. Use a persistent disk with NEXORA_DB pointing to a file on that disk for durable hosting. This demo has no user login and should not store private business data on a public deployment.
