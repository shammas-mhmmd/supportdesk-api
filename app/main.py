"""SupportDesk API: a small, tested multi-role ticket workflow."""
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Annotated
import os
import time
from fastapi import FastAPI, Depends, HTTPException, Query, Response
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, StringConstraints
from .db import connect, initialize
from .security import hash_password, verify_password, new_session, token_digest

DEFAULT_DB = os.getenv("SUPPORTDESK_DB", "data/supportdesk.sqlite3")
STATIC = Path(__file__).parent / "static"
bearer = HTTPBearer(auto_error=False)
# Used for timing parity when a login email does not exist.
dummy_hash = hash_password("not-a-real-account")

class Status(str, Enum):
    open = "open"
    in_progress = "in_progress"
    resolved = "resolved"
    closed = "closed"

class Priority(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"

class Login(BaseModel):
    email: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=254)]
    password: str = Field(min_length=1, max_length=200)

class TicketCreate(BaseModel):
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=120)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=2000)]
    priority: Priority = Priority.medium

class StatusChange(BaseModel):
    status: Status

class Comment(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]

TRANSITIONS = {"open": {"in_progress"}, "in_progress": {"open", "resolved"},
               "resolved": {"in_progress", "closed"}, "closed": set()}

def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def event(db, ticket_id, actor_id, action, detail):
    db.execute("INSERT INTO events(ticket_id,actor_id,action,detail,created_at) VALUES(?,?,?,?,?)",
               (ticket_id, actor_id, action, detail, utc_now()))

def ticket_row(db, ticket_id):
    return db.execute("""SELECT t.*, c.name AS customer_name, a.name AS assignee_name
                       FROM tickets t JOIN users c ON t.customer_id=c.id
                       LEFT JOIN users a ON t.assignee_id=a.id WHERE t.id=?""", (ticket_id,)).fetchone()

def permitted_ticket(db, ticket_id, user):
    row = ticket_row(db, ticket_id)
    if not row or (user["role"] == "customer" and row["customer_id"] != user["id"]):
        raise HTTPException(404, "Ticket not found")
    return row

def agent_only(user):
    if user["role"] != "agent":
        raise HTTPException(403, "Agent role required")

def create_app(path: str = DEFAULT_DB) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_app):
        initialize(path)
        yield

    app = FastAPI(title="SupportDesk API", version="1.0.0",
                  description="A portfolio demo for support-ticket workflows.", lifespan=lifespan)

    def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if not creds:
            raise HTTPException(401, "Authentication required")
        with connect(path) as db:
            row = db.execute("""SELECT u.id,u.name,u.email,u.role FROM users u JOIN sessions s ON u.id=s.user_id
                                WHERE s.token_hash=? AND s.expires_at>?""",
                             (token_digest(creds.credentials), int(time.time()))).fetchone()
        if not row:
            raise HTTPException(401, "Invalid or expired session")
        return dict(row)

    @app.get("/health")
    def health():
        with connect(path) as db:
            db.execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.post("/api/login")
    def login(body: Login):
        with connect(path) as db:
            row = db.execute("SELECT * FROM users WHERE email=?", (body.email,)).fetchone()
            valid = verify_password(body.password, row["password_hash"] if row else dummy_hash)
            if not row or not valid:
                raise HTTPException(401, "Invalid email or password")
            token = new_session(db, row["id"])
            return {"access_token": token, "token_type": "bearer",
                    "user": {k: row[k] for k in ("id", "name", "email", "role")}}

    @app.post("/api/logout", status_code=204)
    def logout(user=Depends(current_user), creds: HTTPAuthorizationCredentials = Depends(bearer)):
        with connect(path) as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (token_digest(creds.credentials),))
        return Response(status_code=204)

    @app.get("/api/me")
    def me(user=Depends(current_user)):
        return user

    @app.post("/api/tickets", status_code=201)
    def create_ticket(body: TicketCreate, user=Depends(current_user)):
        if user["role"] != "customer":
            raise HTTPException(403, "Customer role required")
        with connect(path) as db:
            ts = utc_now()
            cur = db.execute("""INSERT INTO tickets(title,description,priority,customer_id,created_at,updated_at)
                                VALUES(?,?,?,?,?,?)""",
                             (body.title, body.description, body.priority.value, user["id"], ts, ts))
            ticket_id = cur.lastrowid
            event(db, ticket_id, user["id"], "created", "Ticket opened")
            return dict(ticket_row(db, ticket_id))

    @app.get("/api/tickets")
    def list_tickets(status: Status | None = None, priority: Priority | None = None,
                     q: str = Query("", max_length=120), page: int = Query(1, ge=1),
                     size: int = Query(10, ge=1, le=50), user=Depends(current_user)):
        clauses, params = [], []
        if user["role"] == "customer":
            clauses.append("t.customer_id=?")
            params.append(user["id"])
        if status:
            clauses.append("t.status=?"); params.append(status.value)
        if priority:
            clauses.append("t.priority=?"); params.append(priority.value)
        if q.strip():
            clauses.append("(instr(lower(t.title),lower(?))>0 OR instr(lower(t.description),lower(?))>0)")
            params.extend([q.strip(), q.strip()])
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        with connect(path) as db:
            total = db.execute("SELECT count(*) FROM tickets t" + where, params).fetchone()[0]
            rows = db.execute("""SELECT t.*, c.name AS customer_name, a.name AS assignee_name
                              FROM tickets t JOIN users c ON t.customer_id=c.id
                              LEFT JOIN users a ON t.assignee_id=a.id""" + where +
                              " ORDER BY t.updated_at DESC,t.id DESC LIMIT ? OFFSET ?",
                              [*params, size, (page-1)*size]).fetchall()
        return {"items": [dict(row) for row in rows], "total": total, "page": page, "size": size}

    @app.get("/api/stats")
    def stats(user=Depends(current_user)):
        where = " WHERE customer_id=?" if user["role"] == "customer" else ""
        params = (user["id"],) if where else ()
        with connect(path) as db:
            rows = db.execute("SELECT status,count(*) AS count FROM tickets"+where+" GROUP BY status", params).fetchall()
        counts = {s.value: 0 for s in Status}
        counts.update({row["status"]: row["count"] for row in rows})
        return counts

    @app.get("/api/tickets/{ticket_id}")
    def get_ticket(ticket_id: int, user=Depends(current_user)):
        with connect(path) as db:
            row = permitted_ticket(db, ticket_id, user)
            events = db.execute("""SELECT e.id,e.action,e.detail,e.created_at,u.name AS actor_name
                                  FROM events e JOIN users u ON e.actor_id=u.id
                                  WHERE e.ticket_id=? ORDER BY e.id""", (ticket_id,)).fetchall()
            return {**dict(row), "events": [dict(e) for e in events]}

    @app.post("/api/tickets/{ticket_id}/claim")
    def claim(ticket_id: int, user=Depends(current_user)):
        agent_only(user)
        with connect(path) as db:
            row = permitted_ticket(db, ticket_id, user)
            if row["status"] == "closed":
                raise HTTPException(409, "Closed tickets cannot be claimed")
            updated = db.execute("""UPDATE tickets SET assignee_id=?, updated_at=?
                                    WHERE id=? AND assignee_id IS NULL AND status != 'closed'""",
                                 (user["id"], utc_now(), ticket_id))
            if updated.rowcount != 1:
                raise HTTPException(409, "Ticket already assigned or closed")
            event(db, ticket_id, user["id"], "claimed", "Agent assigned")
            return dict(ticket_row(db, ticket_id))

    @app.patch("/api/tickets/{ticket_id}/status")
    def update_status(ticket_id: int, body: StatusChange, user=Depends(current_user)):
        agent_only(user)
        with connect(path) as db:
            row = permitted_ticket(db, ticket_id, user)
            if row["assignee_id"] != user["id"]:
                raise HTTPException(403, "Claim the ticket before changing its status")
            if body.status.value not in TRANSITIONS[row["status"]]:
                raise HTTPException(409, "Invalid state transition")
            updated = db.execute("""UPDATE tickets SET status=?,updated_at=? WHERE id=? AND status=? AND assignee_id=?""",
                                 (body.status.value, utc_now(), ticket_id, row["status"], user["id"]))
            if updated.rowcount != 1:
                raise HTTPException(409, "Ticket changed; retry")
            event(db, ticket_id, user["id"], "status_changed", f'{row["status"]} → {body.status.value}')
            return dict(ticket_row(db, ticket_id))

    @app.post("/api/tickets/{ticket_id}/comments", status_code=201)
    def comment(ticket_id: int, body: Comment, user=Depends(current_user)):
        with connect(path) as db:
            row = permitted_ticket(db, ticket_id, user)
            if row["status"] == "closed":
                raise HTTPException(409, "Closed ticket")
            db.execute("UPDATE tickets SET updated_at=? WHERE id=?", (utc_now(), ticket_id))
            event(db, ticket_id, user["id"], "comment", body.message)
            return {"message": "Comment added"}

    @app.get("/", include_in_schema=False)
    def home():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app

app = create_app()
