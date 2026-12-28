"""Disposable per-browser sandbox for a public portfolio demonstration.

Run with one worker: uvicorn app.public_demo:app --host 0.0.0.0 --port 8000
This is not a multi-tenant production service; never enter real customer data.
"""
import os
import secrets
import shutil
import tempfile
import time
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse

from .db import connect, initialize
from .main import STATIC, create_app, event, utc_now
from .security import hash_password

DEMO_PASSWORD = "SupportDesk-Demo"
TTL = 30 * 60
MAX_WORKSPACES = 32
MAX_BODY = 16 * 1024
COOKIE = "supportdesk_demo"

@dataclass
class Workspace:
    path: Path
    api: object
    expires: float
    calls: deque = field(default_factory=deque)
    logins: deque = field(default_factory=deque)
    writes: int = 0
    in_flight: int = 0

def seed_template(path):
    initialize(str(path))
    with connect(str(path)) as db:
        for name, email, role in (
            ("Avery Demo", "customer@example.test", "customer"),
            ("Jordan Demo", "agent@example.test", "agent"),
        ):
            db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                       (name,email,hash_password(DEMO_PASSWORD),role))
        customer = db.execute("SELECT id FROM users WHERE role='customer'").fetchone()[0]
        for title, description, priority in (
            ("Menu image missing", "A fictional product image is not loading.", "medium"),
            ("Order history unavailable", "A fictional test order is missing from history.", "high"),
            ("Profile settings question", "How can a demo user update notification preferences?", "low"),
        ):
            now = utc_now()
            cur = db.execute("INSERT INTO tickets(title,description,priority,customer_id,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                             (title,description,priority,customer,now,now))
            event(db,cur.lastrowid,customer,"created","Synthetic demo ticket opened")

def allow(queue, now, count, seconds=60):
    while queue and queue[0] <= now-seconds:
        queue.popleft()
    if len(queue) >= count:
        return False
    queue.append(now)
    return True

class PublicDemo:
    def __init__(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="supportdesk-demo-")
        self.root = Path(self.tmp.name)
        self.template = self.root / "template.sqlite3"
        seed_template(self.template)
        self.docs = create_app(str(self.template))
        self.workspaces = {}
        self.creations = deque()
        self.global_requests = deque()
        self.secure = os.getenv("DEMO_SECURE_COOKIE","1") != "0"
        self.html = (STATIC / "index.html").read_text().replace(
            "Sign in with a local demo account to manage support requests. Run the seed command in the README to create credentials.",
            "Try the real Python API using either fictional account. Each browser has its own temporary database; it resets after 30 minutes. Do not enter your own email, password or customer information.</p>"
            "<p><strong>Customer:</strong> customer@example.test<br><strong>Support agent:</strong> agent@example.test<br><strong>Demo password:</strong> SupportDesk-Demo"
        )

    async def response(self, scope, receive, send, message, status):
        await JSONResponse({"detail":message},status_code=status,
                           headers={"Cache-Control":"no-store"})(scope,receive,send)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            while True:
                msg = await receive()
                if msg["type"] == "lifespan.startup":
                    await send({"type":"lifespan.startup.complete"})
                elif msg["type"] == "lifespan.shutdown":
                    self.tmp.cleanup()
                    await send({"type":"lifespan.shutdown.complete"})
                    return
        if scope["type"] != "http":
            await send({"type":"websocket.close","code":1008})
            return
        request = Request(scope,receive)
        path, method = request.url.path, request.method
        now = time.monotonic()
        for key, ws in list(self.workspaces.items()):
            if now >= ws.expires and not ws.in_flight:
                ws.path.unlink(missing_ok=True)
                del self.workspaces[key]
        if path == "/health":
            await JSONResponse({"status":"ok","mode":"public-demo"})(scope,receive,send)
            return
        if not allow(self.global_requests,now,900):
            await self.response(scope,receive,send,"Demo is busy. Try again in a minute.",429)
            return
        key = request.cookies.get(COOKIE,"")
        ws = self.workspaces.get(key)
        if path == "/" and method == "GET":
            if not ws or now >= ws.expires:
                if len(self.workspaces) >= MAX_WORKSPACES or not allow(self.creations,now,16):
                    await self.response(scope,receive,send,"Demo capacity reached. Try again shortly.",503)
                    return
                key = secrets.token_urlsafe(32)
                dbpath = self.root / (key+".sqlite3")
                shutil.copyfile(self.template, dbpath)
                ws = Workspace(dbpath,create_app(str(dbpath)),now+TTL)
                self.workspaces[key] = ws
            response = HTMLResponse(self.html,headers={"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","X-Robots-Tag":"noindex"})
            response.set_cookie(COOKIE,key,max_age=max(1,int(ws.expires-now)),httponly=True,secure=self.secure,samesite="strict")
            await response(scope,receive,send)
            return
        if path in {"/docs","/redoc","/openapi.json","/docs/oauth2-redirect"} or path.startswith("/static/"):
            await self.docs(scope,receive,send)
            return
        if not path.startswith("/api/"):
            await self.response(scope,receive,send,"Not found",404)
            return
        if ws is None or now >= ws.expires:
            await self.response(scope,receive,send,"Demo session expired. Refresh the homepage to start a new session.",401)
            return
        if not allow(ws.calls,now,120) or (path == "/api/login" and not allow(ws.logins,now,10)):
            await self.response(scope,receive,send,"Demo request limit reached. Try again in one minute.",429)
            return
        if method in {"POST","PATCH","PUT","DELETE"}:
            if ws.writes >= 100:
                await self.response(scope,receive,send,"Demo write limit reached. Start a new session later.",429)
                return
            ws.writes += 1
        # Bound body size for both chunked and content-length requests.
        buf = bytearray()
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            buf.extend(msg.get("body",b""))
            if len(buf) > MAX_BODY:
                await self.response(scope,receive,send,"Request too large",413)
                return
            if not msg.get("more_body",False):
                break
        returned = False
        async def bounded_receive():
            nonlocal returned
            if returned:
                return await receive()
            returned = True
            return {"type":"http.request","body":bytes(buf),"more_body":False}
        async def safe_send(msg):
            if msg["type"] == "http.response.start":
                msg["headers"] = [*msg.get("headers",[]),(b"cache-control",b"no-store"),(b"x-content-type-options",b"nosniff")]
            await send(msg)
        ws.in_flight += 1
        try:
            await ws.api(scope,bounded_receive,safe_send)
        finally:
            ws.in_flight -= 1

app = PublicDemo()
