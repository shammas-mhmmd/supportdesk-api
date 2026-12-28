"""Test the disposable browser sandbox separately from the core API."""
import unittest
from fastapi.testclient import TestClient
from app.public_demo import PublicDemo, DEMO_PASSWORD

class PublicDemoTests(unittest.TestCase):
    def test_isolation_and_workflow(self):
        demo = PublicDemo()
        with TestClient(demo,base_url="https://testserver") as a:
            b = TestClient(demo,base_url="https://testserver")
            self.assertEqual(a.get("/health").json()["mode"],"public-demo")
            self.assertEqual(a.post("/api/login",json={"email":"customer@example.test","password":DEMO_PASSWORD}).status_code,401)
            self.assertIn("SupportDesk-Demo",a.get("/").text)
            self.assertEqual(b.get("/").status_code,200)
            self.assertNotEqual(a.cookies.get("supportdesk_demo"),b.cookies.get("supportdesk_demo"))
            def login(c,role):
                result=c.post("/api/login",json={"email":f"{role}@example.test","password":DEMO_PASSWORD})
                self.assertEqual(result.status_code,200)
                return {"Authorization":"Bearer "+result.json()["access_token"]}
            ah=login(a,"customer")
            bh=login(b,"customer")
            self.assertEqual(a.get("/api/tickets",headers=ah).json()["total"],3)
            self.assertEqual(b.get("/api/tickets",headers=ah).status_code,401)
            created=a.post("/api/tickets",headers=ah,json={"title":"Demo test issue","description":"Fictional report only","priority":"high"})
            self.assertEqual(created.status_code,201)
            self.assertEqual(b.get("/api/tickets",headers=bh).json()["total"],3)
            agent=login(a,"agent")
            i=created.json()["id"]
            self.assertEqual(a.post(f"/api/tickets/{i}/claim",headers=agent).status_code,200)
            self.assertEqual(a.patch(f"/api/tickets/{i}/status",headers=agent,json={"status":"in_progress"}).status_code,200)
            self.assertEqual(a.post("/api/tickets",headers=ah,content="x"*17000).status_code,413)
