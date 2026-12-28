"""Create *local demo* accounts with random passwords and synthetic tickets."""
import argparse
import secrets
from .db import initialize, connect
from .security import hash_password
from .main import DEFAULT_DB, event, utc_now

def seed(path: str):
    initialize(path)
    with connect(path) as db:
        if db.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            raise RuntimeError("This database already has users. Choose an empty database for demo seeding.")
        for name, email, role in [("Avery Demo", "customer@example.test", "customer"),
                                  ("Jordan Demo", "agent@example.test", "agent")]:
            password = secrets.token_urlsafe(12)
            cur = db.execute("INSERT INTO users(name,email,password_hash,role) VALUES(?,?,?,?)",
                             (name, email, hash_password(password), role))
            print(f"{role}: {email} / {password}")
            if role == "customer":
                customer_id = cur.lastrowid
        for title, desc, priority in [
            ("Menu image missing", "A product image is not loading on the demo ordering page.", "medium"),
            ("Order history unavailable", "The order history page does not show a recent test order.", "high"),
            ("Question about profile settings", "How can I update notification preferences?", "low")]:
            ts = utc_now()
            cur = db.execute("""INSERT INTO tickets(title,description,priority,customer_id,created_at,updated_at)
                                VALUES(?,?,?,?,?,?)""", (title, desc, priority, customer_id, ts, ts))
            event(db, cur.lastrowid, customer_id, "created", "Demo ticket opened")

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--db", default=DEFAULT_DB)
    args = p.parse_args()
    seed(args.db)
