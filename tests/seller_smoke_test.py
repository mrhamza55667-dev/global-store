"""Isolated seller-centre integration test."""
import os
import re
import sys
import tempfile
import uuid

TMP = tempfile.mkdtemp(prefix="gs-seller-test-")
os.environ["DATABASE_PATH"] = os.path.join(TMP, "seller.db")
os.environ["SECRET_KEY"] = "seller-test-secret"
os.environ["ADMIN_EMAIL"] = "admin@seller-test.local"
os.environ["ADMIN_PASSWORD"] = "AdminStrongPass123"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app
from db import execute, query

TOKEN = re.compile(rb'name="csrf_token" value="([^"]+)"')


def token(client, path):
    response = client.get(path)
    match = TOKEN.search(response.data)
    assert match, f"CSRF token missing on {path}"
    return match.group(1).decode()


def run():
    seller = app.test_client()
    admin = app.test_client()
    email = f"seller-{uuid.uuid4().hex[:8]}@example.test"

    t = token(seller, "/register")
    assert seller.post("/register", data={"csrf_token": t, "full_name": "Test Seller",
        "email": email, "password": "StrongPass123"}).status_code == 302

    t = token(seller, "/seller/apply")
    assert seller.post("/seller/apply", data={"csrf_token": t,
        "store_name": "Test Seller Store", "description": "Integration test"}).status_code == 302

    with app.app_context():
        profile = query("SELECT * FROM seller_profiles WHERE user_id=(SELECT id FROM users WHERE email=?)",
                        (email,), one=True)
        category = query("SELECT id FROM categories WHERE slug='electronics'", one=True)
    assert profile and profile["status"] == "pending"
    assert seller.get("/seller/products/new").status_code == 302

    t = token(admin, "/login")
    assert admin.post("/login", data={"csrf_token": t, "email": "admin@seller-test.local",
        "password": "AdminStrongPass123"}).status_code == 302
    t = token(admin, "/admin/sellers")
    assert admin.post(f"/admin/sellers/{profile['id']}/review",
        data={"csrf_token": t, "status": "approved"}).status_code == 302

    t = token(seller, "/seller/products/new")
    assert seller.post("/seller/products/new", data={"csrf_token": t,
        "name": "Seller Test Headphones", "brand": "Test Audio",
        "category_id": str(category["id"]), "price": "25.00", "currency": "USD",
        "stock": "4", "description": "Supplier-verified test product."}).status_code == 302

    with app.app_context():
        product = query("SELECT * FROM products WHERE name='Seller Test Headphones'", one=True)
    assert product and product["seller_id"] == profile["id"]
    assert product["moderation_status"] == "pending" and product["is_active"] == 0

    t = token(admin, "/admin/seller-products")
    assert admin.post(f"/admin/seller-products/{product['id']}/review",
        data={"csrf_token": t, "status": "approved"}).status_code == 302
    with app.app_context():
        product = query("SELECT id,is_active,moderation_status FROM products WHERE id=?",
                        (product["id"],), one=True)
    assert product["is_active"] == 1 and product["moderation_status"] == "approved"

    # Suspending a seller must immediately unpublish all their products.
    t = token(admin, "/admin/sellers")
    assert admin.post(f"/admin/sellers/{profile['id']}/review",
        data={"csrf_token": t, "status": "suspended"}).status_code == 302
    with app.app_context():
        product = query("SELECT id,is_active,moderation_status FROM products WHERE id=?",
                        (product["id"],), one=True)
    assert product["is_active"] == 0 and product["moderation_status"] == "approved"

    # Re-approval does not silently republish; admin must explicitly review it.
    t = token(admin, "/admin/sellers")
    assert admin.post(f"/admin/sellers/{profile['id']}/review",
        data={"csrf_token": t, "status": "approved"}).status_code == 302
    t = token(admin, "/admin/seller-products")
    assert admin.post(f"/admin/seller-products/{product['id']}/review",
        data={"csrf_token": t, "status": "approved"}).status_code == 302
    with app.app_context():
        product = query("SELECT id,is_active FROM products WHERE id=?",
                        (product["id"],), one=True)
    assert product["is_active"] == 1

    # Seller proceeds are recorded once, and only after verified live payment.
    with app.app_context():
        order_id = execute("""INSERT INTO orders
            (order_no,user_id,email,status,payment_mode,total_cents,currency)
            VALUES('SELLERTEST0001',?,?,'pending_payment','live',2500,'USD')""",
            (profile["user_id"], email))
        execute("""INSERT INTO order_items
            (order_id,product_id,name,qty,unit_price_cents,total_cents,seller_id,
             commission_pct,seller_net_cents)
            VALUES(?,?,?,1,2500,2500,?,10,2250)""",
            (order_id, product["id"], "Seller Test Headphones", profile["id"]))
        execute("""INSERT INTO payments(order_id,provider,status,amount_cents,currency)
            VALUES(?,'stripe','created',2500,'USD')""", (order_id,))
        from checkout import mark_order_paid
        mark_order_paid("SELLERTEST0001", "stripe", "pi_seller_test")
        mark_order_paid("SELLERTEST0001", "stripe", "pi_seller_test")
        ledger = query("""SELECT COUNT(*) n, SUM(amount_cents) total FROM seller_ledger
            WHERE order_id=? AND seller_id=?""", (order_id, profile["id"]), one=True)
    assert ledger["n"] == 1 and ledger["total"] == 2250

    # Seller order centre lists only this seller's paid live orders and allows
    # audited fulfilment updates without exposing customer/payment details.
    order_list = seller.get("/seller/orders")
    assert order_list.status_code == 200 and b"SELLERTEST0001" in order_list.data
    assert b"customer" not in order_list.data.lower()
    t = token(seller, "/seller/orders/SELLERTEST0001")
    detail = seller.get("/seller/orders/SELLERTEST0001")
    assert detail.status_code == 200 and b"Seller Test Headphones" in detail.data
    assert b"shipping_address" not in detail.data and b"payment" not in detail.data.lower()
    updated = seller.post("/seller/orders/SELLERTEST0001", data={
        "csrf_token": t, "event_status": "in_transit",
        "description": "Parcel handed to delivery partner",
        "location": "Lahore", "carrier": "Test Courier",
        "tracking_no": "TRACK-SELLER-001"
    })
    assert updated.status_code == 302
    with app.app_context():
        event = query("""SELECT * FROM shipment_events WHERE order_id=?
            ORDER BY id DESC LIMIT 1""", (order_id,), one=True)
        saved = query("SELECT carrier,tracking_no FROM orders WHERE id=?",
                      (order_id,), one=True)
    assert event and event["status"] == "in_transit"
    assert event["source"] == "seller_manual"
    assert saved["carrier"] == "Test Courier" and saved["tracking_no"] == "TRACK-SELLER-001"
    print("Seller centre integration: PASS")


if __name__ == "__main__":
    run()
