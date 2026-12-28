import tempfile
import unittest
from pathlib import Path
from fastapi.testclient import TestClient
from app.db import connect, initialize
from app.main import create_app
from app.security import hash_password, verify_password

class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.secret = "unit-test-password"
        cls.hashed = hash_password(cls.secret)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name)/"test.sqlite3")
        initialize(self.path)
        with connect(self.path) as db:
            for name,email,role in [("Customer One","one@example.test","customer"),
                                    ("Customer Two","two@example.test","customer"),
                                    ("Agent One","agent@example.test","agent"),
                                    ("Agent Two","other-agent@example.test","agent")]:
                db.execute("INSERT INTO users(name,email,password_hash,role) VALUES (?,?,?,?)",
                           (name,email,self.hashed,role))
        self.client = TestClient(create_app(self.path))
        self.client.__enter__()
        self.one = self.login("one@example.test")
        self.two = self.login("two@example.test")
        self.agent = self.login("agent@example.test")
        self.other = self.login("other-agent@example.test")

    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.tmp.cleanup()

    def login(self,email):
        r=self.client.post("/api/login",json={"email":email,"password":self.secret})
        self.assertEqual(r.status_code,200)
        return {"Authorization":"Bearer "+r.json()["access_token"]}

    def ticket(self, title="Demo payment issue", priority="medium", headers=None):
        r=self.client.post("/api/tickets",headers=headers or self.one,
                           json={"title":title,"description":"A sample problem with the demo app.","priority":priority})
        self.assertEqual(r.status_code,201)
        return r.json()["id"]

    def test_health_and_dashboard(self):
        self.assertEqual(self.client.get("/health").json(),{"status":"ok"})
        self.assertIn("SupportDesk",self.client.get("/").text)
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/docs").status_code,200)

    def test_auth_required_and_bad_password(self):
        self.assertEqual(self.client.get("/api/tickets").status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"email":"one@example.test","password":"wrong"}).status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"email":"unknown@example.test","password":"wrong"}).status_code,401)

    def test_logout_revokes_session(self):
        self.assertEqual(self.client.post("/api/logout",headers=self.one).status_code,204)
        self.assertEqual(self.client.get("/api/me",headers=self.one).status_code,401)

    def test_password_hash(self):
        self.assertTrue(verify_password(self.secret,self.hashed))
        self.assertFalse(verify_password("bad",self.hashed))
        self.assertNotEqual(hash_password(self.secret),self.hashed)

    def test_customer_isolation(self):
        tid=self.ticket()
        self.assertEqual(self.client.get(f"/api/tickets/{tid}",headers=self.two).status_code,404)
        self.assertEqual(self.client.get("/api/tickets",headers=self.two).json()["total"],0)
        self.assertEqual(self.client.get("/api/tickets",headers=self.agent).json()["total"],1)
        self.assertEqual(self.client.get("/api/stats",headers=self.two).json()["open"],0)
        self.assertEqual(self.client.post(f"/api/tickets/{tid}/comments",headers=self.two,json={"message":"No access"}).status_code,404)

    def test_customer_cannot_claim_or_change_status(self):
        tid=self.ticket()
        self.assertEqual(self.client.post(f"/api/tickets/{tid}/claim",headers=self.one).status_code,403)
        self.assertEqual(self.client.patch(f"/api/tickets/{tid}/status",headers=self.one,json={"status":"in_progress"}).status_code,403)
        self.assertEqual(self.client.post("/api/tickets",headers=self.agent,json={"title":"Test","description":"Description","priority":"medium"}).status_code,403)

    def test_claim_and_state_machine(self):
        tid=self.ticket()
        url=f"/api/tickets/{tid}"
        self.assertEqual(self.client.patch(url+"/status",headers=self.agent,json={"status":"in_progress"}).status_code,403)
        self.assertEqual(self.client.post(url+"/claim",headers=self.agent).status_code,200)
        self.assertEqual(self.client.post(url+"/claim",headers=self.other).status_code,409)
        self.assertEqual(self.client.patch(url+"/status",headers=self.other,json={"status":"in_progress"}).status_code,403)
        self.assertEqual(self.client.patch(url+"/status",headers=self.agent,json={"status":"closed"}).status_code,409)
        for status in ["in_progress","resolved","closed"]:
            self.assertEqual(self.client.patch(url+"/status",headers=self.agent,json={"status":status}).json()["status"],status)
        self.assertEqual(self.client.patch(url+"/status",headers=self.agent,json={"status":"open"}).status_code,409)
        self.assertEqual(self.client.post(url+"/comments",headers=self.one,json={"message":"Late"}).status_code,409)
        self.assertEqual(self.client.get("/api/stats",headers=self.agent).json()["closed"],1)

    def test_comments_and_audit(self):
        tid=self.ticket()
        url=f"/api/tickets/{tid}"
        self.assertEqual(self.client.post(url+"/comments",headers=self.one,json={"message":"More details"}).status_code,201)
        self.assertEqual(self.client.post(url+"/claim",headers=self.agent).status_code,200)
        events=self.client.get(url,headers=self.one).json()["events"]
        self.assertEqual([e["action"] for e in events],["created","comment","claimed"])
        self.assertEqual(events[1]["detail"],"More details")

    def test_filter_and_pagination(self):
        self.ticket("Billing failed","high")
        self.ticket("Profile question","low")
        self.ticket("Billing receipt","medium",self.two)
        result=self.client.get("/api/tickets?q=billing&size=1",headers=self.agent).json()
        self.assertEqual(result["total"],2)
        self.assertEqual(len(result["items"]),1)
        p2=self.client.get("/api/tickets?q=billing&size=1&page=2",headers=self.agent).json()
        self.assertNotEqual(result["items"][0]["id"],p2["items"][0]["id"])
        self.assertEqual(self.client.get("/api/tickets?priority=high",headers=self.agent).json()["total"],1)
        self.assertEqual(self.client.get("/api/tickets?q=%27%20OR%201=1",headers=self.agent).json()["total"],0)

    def test_validation(self):
        self.assertEqual(self.client.post("/api/tickets",headers=self.one,json={"title":"a","description":"x","priority":"urgent"}).status_code,422)
        self.assertEqual(self.client.get("/api/tickets?size=99",headers=self.one).status_code,422)
        self.assertEqual(self.client.get("/api/tickets?page=0",headers=self.one).status_code,422)
        self.assertEqual(self.client.get("/api/tickets/9999",headers=self.one).status_code,404)

if __name__=="__main__":
    unittest.main()
