# SupportDesk

A small, runnable Python portfolio project demonstrating a support-ticket workflow with FastAPI, SQLite, authentication, authorization, and a responsive browser dashboard.

**Project status:** working local prototype and publicly hosted sandbox with synthetic data. This is an AI-assisted portfolio project by design; it is not a deployed commercial product or a claim of prior paid engineering work.

**Automated checks:** [GitHub Actions (11 tests passing)](https://github.com/shammas-mhmmd/supportdesk-api/actions/runs/52332647348) · [Validation record](VALIDATION.md) · [Interview walkthrough](INTERVIEW.md)

## Live demo

[Open the hosted SupportDesk sandbox](https://supportdesk-api-re3n.onrender.com/).

- Customer: `customer@example.test`
- Support agent: `agent@example.test`
- Public demo password for both: `SupportDesk-Demo`

Each browser gets its own disposable SQLite database, which expires after 30 minutes. Use fictional information only. The free Render instance may take a minute to wake up after inactivity.

The deployed entry point is `app.public_demo:app`, a bounded, per-browser sandbox around the same FastAPI API used locally. The additional automated isolation test checks that one visitor's token and tickets are inaccessible to another visitor. A separate local run still uses the seeded random-password workflow below.

### Try the support workflow (90 seconds)

1. Sign in as the support agent using the fictional credentials above.
2. Open **Menu image missing** and click **Claim ticket**.
3. Select **Move to In progress**. The assigned agent and status should update.
4. Check the activity timeline for both the **Claimed** and **Status changed** events.

Use this as an interview practice exercise: explain expected versus observed results, not just what the buttons do.

## Features

- Customer and support-agent roles. Customers can open tickets and read only their own requests.
- Agents can see all tickets, claim unassigned requests, and advance their workflow.
- Paginated list with search, priority and status filters.
- Server-side authorization, salted scrypt password hashes, expiring opaque session tokens and logout.
- Timestamped activity history for creation, assignment, comments and status transitions.
- Mobile-friendly, dependency-free frontend and interactive OpenAPI docs.
- Automated API tests and a GitHub Actions test workflow.

## Run locally

Requirements: Python 3.12 and a terminal. The following commands create an isolated environment and a fresh local database.

```bash
python -m venv .venv
```

Activate it:

- Windows PowerShell: `.\.venv\Scripts\Activate.ps1`
- macOS/Linux: `source .venv/bin/activate`

```bash
python -m pip install -r requirements.txt
python -m app.seed
python -m uvicorn app.main:app --reload
```

**Save the generated demo passwords printed by the seed command locally.** They are randomly generated, not hard-coded credentials. The seed command will refuse to overwrite an existing database. Open:

- Dashboard: http://127.0.0.1:8000
- Interactive API: http://127.0.0.1:8000/docs
- Health check: http://127.0.0.1:8000/health

The demo creates one customer (`customer@example.test`) and one agent (`agent@example.test`), three fictional tickets, and their initial audit events. Run the seed command only once per demo DB. To create another isolated DB, set the `SUPPORTDESK_DB` environment variable in your shell before both seed and serve. Do not commit the database or passwords.

## Architecture

```mermaid
flowchart LR
    B[Browser dashboard] -->|JSON + bearer token| A[FastAPI routes]
    A --> V[Pydantic validation]
    A --> S[Session and permission checks]
    A --> W[Ticket workflow]
    W --> D[(SQLite database)]
    S --> D
    D --> U[Users and sessions]
    D --> T[Tickets and audit events]
```

**Request flow:** Browser calls an API route. FastAPI validates the request, then resolves the session and checks the user's role. The service executes parameterized SQL and writes the audit event in the same transaction as the state change. FastAPI returns JSON; the frontend renders it without injecting HTML.

**State machine**

```mermaid
stateDiagram-v2
    [*] --> Open
    Open --> InProgress
    InProgress --> Open
    InProgress --> Resolved
    Resolved --> InProgress
    Resolved --> Closed
    Closed --> [*]
```

A ticket must be claimed by an agent before changing status. Closed tickets are terminal in this prototype.

## API overview

| Method | Endpoint | Purpose |
|---|---|---|
| POST | /api/login | Exchange credentials for a session token |
| POST | /api/logout | Revoke the session |
| GET | /api/me | Current authenticated user |
| GET | /api/stats | Role-scoped ticket counts |
| POST | /api/tickets | Create ticket (customer) |
| GET | /api/tickets | Search, filter and paginate authorized tickets |
| GET | /api/tickets/{id} | Ticket details and activity events |
| POST | /api/tickets/{id}/claim | Claim an available ticket (agent) |
| PATCH | /api/tickets/{id}/status | Valid state transition (assigned agent) |
| POST | /api/tickets/{id}/comments | Add a comment on an authorized open ticket |

All endpoints except login, health, dashboard and docs require an authorization token. In Swagger UI, click **Authorize**, paste only the token (not the word Bearer), and try an endpoint. For a manual API call, use `Authorization: Bearer <token>`.

## Test

```bash
python -m unittest discover -v
```

The test suite creates temporary isolated databases. It exercises authentication, invalid credentials, logout, password hashing, customer isolation, role checks, claims, state transitions, audit events, validation, filtering, pagination and the dashboard route. It does not contact an external service.

## What is intentionally out of scope

This is a learning project with a disposable public sandbox, not production-ready enterprise software. A real deployment should use HTTPS, rate limits, secure cookie/CSRF or appropriately designed token storage, account recovery, database migrations, backups, monitoring, and a production database such as PostgreSQL. Do not publicly deploy the demo database containing its generated credentials. SQLite is a deliberate local-prototype choice to keep development reproducible.

## Explore the code

```
app/
  db.py             Database schema and connection lifecycle
  security.py       Password hashing and session tokens
  main.py           API routes, permissions and business rules
  seed.py           Local-only synthetic demo data
  public_demo.py     Isolated temporary browser sandboxes
  static/           Dashboard (HTML, CSS and JavaScript)
tests/
  test_api.py       Automated API and workflow checks
  test_public_demo.py  Public demo isolation checks
.github/workflows/  CI test configuration
INTERVIEW.md        Walkthrough and hands-on exercises
```

## Portfolio learning

Start by running the app and completing the customer-to-agent workflow. Then read `INTERVIEW.md`, make the small change yourself, and document what you learned. In interviews, be clear about the AI assistance, what you personally verified, and which parts you can explain.
