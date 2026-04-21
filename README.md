# Mini Agent Discovery + Usage Platform

This project is a simple FastAPI service where agents can be registered, discovered, and tracked when they call each other.
It uses in-memory storage to keep the implementation compact and easy to run locally.

## Features Implemented

- `POST /agents` to add an agent
- `GET /agents` to list all agents
- `GET /search?q=...` for case-insensitive name/description matching
- `POST /usage` to log usage with idempotency via `request_id`
- `GET /usage-summary` to return total usage per target agent
- Validation errors for missing fields (FastAPI/Pydantic)
- Error on usage logs involving unknown caller/target agents
- Bonus logic: simple keyword extraction tags from description

## Local Run

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn main:app --reload
```

Open interactive docs at: `http://127.0.0.1:8000/docs`

## Quick API Examples

Create an agent:

```bash
curl -X POST "http://127.0.0.1:8000/agents" \
  -H "Content-Type: application/json" \
  -d "{\"name\":\"DocParser\",\"description\":\"Extracts structured data from PDFs\",\"endpoint\":\"https://api.example.com/parse\"}"
```

Search:

```bash
curl "http://127.0.0.1:8000/search?q=pdf"
```

Log usage (same `request_id` again is ignored):

```bash
curl -X POST "http://127.0.0.1:8000/usage" \
  -H "Content-Type: application/json" \
  -d "{\"caller\":\"DocParser\",\"target\":\"DocParser\",\"units\":10,\"request_id\":\"abc123\"}"
```

Usage summary:

```bash
curl "http://127.0.0.1:8000/usage-summary"
```

## Design Question Answers

### 1) How to support billing without double charging?

Use `request_id` as an idempotency key and enforce uniqueness at the billing-write layer.
Store each billable usage event in a durable table with a unique index on `(request_id, target)`.
Charge only when an insert succeeds; duplicate inserts become no-ops automatically.
Separate "event accepted" from "invoice generated" using an async billing job queue.
Keep immutable event records and a derived invoice table for auditability and corrections.
Add periodic reconciliation that replays events to verify invoice totals are consistent.

### 2) How to store data at larger scale (100K agents)?

Move agent and usage data from memory to a relational store like PostgreSQL.
Index searchable columns (`name`, `description`) and use full-text search (or Elasticsearch) for better relevance.
Store usage as append-only events and maintain pre-aggregated usage summaries per target.
Add Redis for hot cache of frequent reads (`GET /agents`, `GET /usage-summary`).
Run API workers statelessly behind a load balancer and rely on shared database/caches.
Introduce background workers for compaction, rollups, and analytics to keep request paths fast.
