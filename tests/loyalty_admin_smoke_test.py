"""Admin loyalty adjustment audit and balance integration test."""
import os, re, sys, tempfile, uuid
TMP = tempfile.mkdtemp(prefix="gs-loyalty-admin-")
os.environ["DATABASE_PATH"] = os.path.join(TMP, "loyalty.db")
os.environ["SECRET_KEY"] = "loyalty-admin-test-secret"
os.environ["ADMIN_EMAIL"] = "admin@loyalty-test.local"
os.environ["ADMIN_PASSWORD"] = "AdminStrongPass123"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import app
from db import execute, query
TOKEN = re.compile(rb'name="csrf_token" value="([^"]+)"')
def csrf(client, path):
    response = client.get(path)
    match = TOKEN.search(response.data)
    assert match, "CSRF token missing"
    return match.group(1).decode()
def run():
    customer = app.test_client()
    admin = app.test_client()
    email = "loyalty-" + uuid.uuid4().hex[:8] + "@example.test"
    token = csrf(customer, "/register")
    assert customer.post("/register", data={"csrf_token": token, "full_name": "Loyalty Customer", "email": email, "password": "StrongPass123"}).status_code == 302
    with app.app_context():
        user = query("SELECT id FROM users WHERE email=?", (email,), one=True)
        execute("INSERT INTO loyalty_ledger(user_id,points,entry_type,reference_key,note) VALUES(?,100,'earn',?,'test seed')", (user["id"], "test-seed:" + uuid.uuid4().hex))
    token = csrf(admin, "/login")
    assert admin.post("/login", data={"csrf_token": token, "email": "admin@loyalty-test.local", "password": "AdminStrongPass123"}).status_code == 302
    page = admin.get("/admin/loyalty")
    assert page.status_code == 200 and email.encode() in page.data
    token = csrf(admin, "/admin/loyalty")
    assert admin.post("/admin/loyalty", data={"csrf_token": token, "email": email, "points": "50", "note": "Support credit"}).status_code == 302
    token = csrf(admin, "/admin/loyalty")
    assert admin.post("/admin/loyalty", data={"csrf_token": token, "email": email, "points": "-25", "note": "Correction"}).status_code == 302
    with app.app_context():
        balance = query("SELECT SUM(points) n FROM loyalty_ledger WHERE user_id=?", (user["id"],), one=True)["n"]
        count = query("SELECT COUNT(*) n FROM loyalty_ledger WHERE user_id=? AND entry_type='admin_adjustment'", (user["id"],), one=True)["n"]
    assert balance == 125 and count == 2
    token = csrf(admin, "/admin/loyalty")
    admin.post("/admin/loyalty", data={"csrf_token": token, "email": email, "points": "-999", "note": "Must be rejected"})
    with app.app_context():
        balance_after = query("SELECT SUM(points) n FROM loyalty_ledger WHERE user_id=?", (user["id"],), one=True)["n"]
        count_after = query("SELECT COUNT(*) n FROM loyalty_ledger WHERE user_id=? AND entry_type='admin_adjustment'", (user["id"],), one=True)["n"]
    assert balance_after == 125 and count_after == 2
    print("Admin loyalty adjustments: PASS")
if __name__ == "__main__": run()
