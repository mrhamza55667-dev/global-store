"""End-to-end smoke test on an isolated temporary database.

Run: python tests/smoke_test.py
"""
import os
import re
import sys
import tempfile
import uuid

TMP = tempfile.mkdtemp(prefix="gs-test-")
os.environ["DATABASE_PATH"] = os.path.join(TMP, "test.db")
os.environ.setdefault("SECRET_KEY", "test-secret")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import app  # noqa: E402
from db import execute, query  # noqa: E402

CSRF = re.compile(rb'name="csrf_token" value="([^"]+)"')
PASSES = []
FAILS = []


def check(name, cond, detail=""):
    (PASSES if cond else FAILS).append(name)
    print(("PASS " if cond else "FAIL ") + name + (f" — {detail}" if detail and not cond else ""))


def token(client, path):
    res = client.get(path)
    m = CSRF.search(res.data)
    return m.group(1).decode() if m else ""


with app.app_context():
    from helpers import category_product_count, main_categories
    from taxonomy import MAIN_SLUGS, SUBCATEGORY_PARENTS

    parents = main_categories()
    check("taxonomy has exactly 12 main parents",
          [p["slug"] for p in parents] == list(MAIN_SLUGS),
          str([p["slug"] for p in parents]))
    wrong_parents = []
    for child_slug, parent_slug in SUBCATEGORY_PARENTS.items():
        row = query("""SELECT c.slug, p.slug parent_slug FROM categories c
                       LEFT JOIN categories p ON p.id=c.parent_category_id
                       WHERE c.slug=?""", (child_slug,), one=True)
        if not row or row["parent_slug"] != parent_slug:
            wrong_parents.append(child_slug)
    check("all legacy categories are reparented", not wrong_parents, str(wrong_parents))
    check("main parents keep product targets",
          all(p["product_target"] >= 3000 for p in parents))

    cat = query("SELECT id FROM categories WHERE slug='electronics'", one=True)["id"]
    pid = execute(
        """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
             base_price_cents,currency,stock,sku,featured,is_active,source,source_id,source_url,
             shipping_note,delivery_min_days,delivery_max_days)
           VALUES('test-product','Test Headphones','TestBrand','TX-1',?,?,?,12999,'USD',50,
             'TX-1',1,1,'manual','test-1','https://example.com','Tracked delivery',3,7)""",
        (cat, "Test product description", '{"Type":"Headphones"}'))
    execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,0)",
            (pid, "https://placehold.co/600x600/f1ece3/8a8175?text=Test"))
    execute("""INSERT INTO product_variants(product_id,name,value,sku,price_cents,stock)
               VALUES(?,'Color','Black','TX-BLK',12999,20)""", (pid,))
    hub = query("SELECT id FROM categories WHERE slug='electronics-hub'", one=True)["id"]
    check("parent category counts descendants",
          category_product_count(hub) >= 1,
          str(category_product_count(hub)))

with app.test_client() as c:
    check("home renders", c.get("/").status_code == 200)
    check("empty cart renders", c.get("/cart").status_code == 200)
    check("shop renders", c.get("/shop").status_code == 200)
    parent_page = c.get("/category/electronics-hub").data
    check("parent category page includes child products", b"Test Headphones" in parent_page)
    check("parent category page lists subcategories", b"Smartphones" in parent_page
          and b"Computers &amp; Tablets" in parent_page)
    check("subcategory breadcrumb shows parent",
          b'href="/category/electronics-hub">Electronics</a>' in c.get("/category/electronics").data)
    check("product renders", c.get("/product/test-product").status_code == 200)

    assistant_token = token(c, "/assistant")
    old_ai_key = os.environ.pop("OPENAI_API_KEY", None)
    try:
        assistant_response = c.post("/assistant/api", json={"message": "headphones"},
            headers={"X-CSRF-Token": assistant_token})
    finally:
        if old_ai_key is not None:
            os.environ["OPENAI_API_KEY"] = old_ai_key
    assistant_data = assistant_response.get_json() or {}
    check("shopping assistant catalogue fallback",
          assistant_response.status_code == 200 and assistant_data.get("ok")
          and any(p["name"] == "Test Headphones" for p in assistant_data.get("products", [])))
    check("shopping assistant page renders", c.get("/assistant").status_code == 200)

    # --- Boys/Men + Girls/Women catalogue expansion ----------------------
    from apparel import APPAREL_SLUGS, SUBCATEGORIES
    check("58 apparel subcategories defined", len(APPAREL_SLUGS) == 58,
          str(len(APPAREL_SLUGS)))
    with app.app_context():
        missing = [s for s in APPAREL_SLUGS
                   if not query("SELECT id FROM categories WHERE slug=?", (s,), one=True)]
    check("all apparel subcategories exist", not missing, str(missing[:6]))

    parent_of = {row[1]: row[0] for row in SUBCATEGORIES}
    bad_parent = []
    with app.app_context():
        for slug in APPAREL_SLUGS:
            row = query("""SELECT p.slug AS pslug FROM categories c
                           LEFT JOIN categories p ON p.id=c.parent_category_id
                           WHERE c.slug=?""", (slug,), one=True)
            if not row or row["pslug"] != parent_of[slug]:
                bad_parent.append(slug)
    check("apparel subcategories under the right parents", not bad_parent,
          str(bad_parent[:6]))

    # An apparel product with size/colour options exercises facets + PDP chips.
    with app.app_context():
        sub = query("SELECT id FROM categories WHERE slug='men-tshirts'", one=True)["id"]
        apid = execute(
            """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
                 base_price_cents,currency,stock,stock_mode,sku,featured,is_active,source,
                 source_id,source_url,shipping_note,delivery_min_days,delivery_max_days)
               VALUES('test-apparel-tee','Test Apparel Tee','TestWear','',?,?,?,3999,'USD',
                 10,'availability','TA-1',0,1,'supplier:shopify:test','ap-1',
                 'https://example.com','Tracked',3,9)""",
            (sub, "Test apparel description", '{"Type":"T-Shirt"}'))
        execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,0)",
                (apid, "https://placehold.co/600x600?text=Tee"))
        execute("""INSERT INTO product_variants(product_id,name,value,sku,price_cents,stock)
                   VALUES(?,'Options','M / Navy','TA-MN',3999,10)""", (apid,))
        execute("INSERT INTO product_options(product_id,name,value,sort,kind) VALUES(?,'Size','M',0,'size')",
                (apid,))
        execute("INSERT INTO product_options(product_id,name,value,sort,kind) VALUES(?,'Colour','Navy',1,'color')",
                (apid,))

    r = c.get("/shop?size=M")
    check("size filter returns matching product",
          r.status_code == 200 and b"Test Apparel Tee" in r.data)
    r = c.get("/shop?color=Navy")
    check("colour filter returns matching product",
          r.status_code == 200 and b"Test Apparel Tee" in r.data)
    r = c.get("/shop?size=XXL")
    check("size filter excludes mismatches", b"Test Apparel Tee" not in r.data)
    check("price sort renders", c.get("/shop?sort=price_asc").status_code == 200)
    r = c.get("/product/test-apparel-tee")
    check("apparel product page shows option chips",
          r.status_code == 200 and b"Navy" in r.data and b"Size" in r.data)

    # Sample listing: visible badge on the card + honest notice on the page.
    with app.app_context():
        execute(
            """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
                 base_price_cents,currency,stock,stock_mode,sku,featured,is_active,source,
                 source_id,source_url,shipping_note,delivery_min_days,delivery_max_days)
               VALUES('test-sample-listing','Test Sample Listing','Sample Listing','',?,?,?,
                 2499,'USD',10,'availability','',0,1,'sample','test-sample','','',3,9)""",
            (sub, "This is a sample listing used to illustrate the catalogue.",
             '{"Type":"Sample"}'))
        sid = query("SELECT id FROM products WHERE slug='test-sample-listing'", one=True)["id"]
        execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,0)",
                (sid, "/static/img/samples/test.svg"))
    r = c.get("/shop?q=Sample+Listing")
    check("sample badge shown on product card",
          r.status_code == 200 and b'badge-sample">Sample</span>' in r.data)
    r = c.get("/product/test-sample-listing")
    check("sample page shows honest notice",
          r.status_code == 200 and b"Illustrative catalogue item" in r.data)

    bad = []
    for slug in APPAREL_SLUGS:
        rr = c.get(f"/category/{slug}")
        if rr.status_code != 200:
            bad.append((slug, rr.status_code))
    check("all apparel category pages render", not bad, str(bad[:6]))

    email = f"buyer_{uuid.uuid4().hex[:6]}@example.com"
    t = token(c, "/register")
    r = c.post("/register", data={"csrf_token": t, "full_name": "Smoke Buyer",
                                  "email": email, "password": "StrongPass123"})
    check("register redirects", r.status_code == 302)
    with app.app_context():
        user = query("SELECT * FROM users WHERE email=?", (email,), one=True)
    check("customer account created", bool(user and user["role"] == "customer"))

    # --- storewide sale behaviour (explicitly enable for this test) -------
    # Production default is intentionally OFF; enable it here to test discounts.
    with app.app_context():
        from helpers import sale_price_cents, sale_state, set_setting as _set_sale
        _set_sale("global_sale_enabled", "1")
        _set_sale("global_sale_pct", "50")
        st = sale_state()
        check("sale can be enabled at 50%", st["enabled"] and st["pct"] == 50)
        check("sale price halves with half-up rounding",
              sale_price_cents(12999) == 6500 and sale_price_cents(101) == 51)
        check("sale price leaves input untouched",
              sale_price_cents(10000) == 5000)
        base = query("SELECT base_price_cents FROM products WHERE id=?", (pid,), one=True)
        check("sale never mutates the original product price",
              base["base_price_cents"] == 12999)
    home = c.get("/").data
    check("home shows mega sale banner",
          b"MEGA SALE" in home and b"50% OFF EVERYTHING" in home and b"sale-banner" in home)
    shop = c.get("/shop").data
    check("product card shows 50% badge and struck original",
          b"50% OFF" in shop and b"price-was" in shop and b"$65.00" in shop)
    pdp = c.get("/product/test-product").data
    check("PDP shows sale price, original and savings",
          b"$65.00" in pdp and b"$129.99" in pdp and b"you save" in pdp)

    t = token(c, "/product/test-product")
    r = c.post("/cart/add", data={"csrf_token": t, "product_id": pid, "qty": 2},
               headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    check("add to cart JSON", r.status_code == 200 and r.get_json().get("cart_count") == 2)
    cart_page = c.get("/cart").data
    check("cart page shows item", b"Test Headphones" in cart_page)
    check("cart shows sale savings", b"50% OFF" in cart_page and b"You save" in cart_page
          and b"$129.98" in cart_page)
    co_page = c.get("/checkout").data
    check("checkout page renders", c.get("/checkout").status_code == 200)
    check("checkout shows sale subtotal and savings",
          b"50% OFF" in co_page and b"$130.00" in co_page and b"$259.98" in co_page)
    with app.app_context():
        from helpers import set_setting as _set
        _set("test_payments_enabled", "0")
    check("checkout blocks without any provider",
          b"Payment gateways are not configured" in c.get("/checkout").data)
    with app.app_context():
        from helpers import set_setting as _set
        _set("test_payments_enabled", "1")

    r = c.post("/wishlist/toggle", data={"csrf_token": t, "product_id": pid},
               headers={"X-Requested-With": "XMLHttpRequest", "Accept": "application/json"})
    check("wishlist toggle", r.status_code == 200 and r.get_json().get("in_wishlist") is True)

    # Build a paid order to exercise order history, tracking, returns and review.
    with app.app_context():
        uid = user["id"]
        oid = execute(
            """INSERT INTO orders(order_no,user_id,email,status,subtotal_cents,shipping_cents,
                 tax_cents,discount_cents,total_cents,currency,shipping_address,shipping_zone,
                 tracking_no,carrier,paid_at,whatsapp_opt_in)
               VALUES('GSTEST0001',?,?,'shipped',25998,599,0,0,26597,'USD',?,'United States',
                 '1Z999','UPS',datetime('now'),1)""",
            (uid, email, '{"full_name":"Smoke Buyer","line1":"1 Main St","city":"NY","country":"US","phone":"+923001234567"}'))
        execute("""INSERT INTO order_items(order_id,product_id,name,variant_label,qty,
                     unit_price_cents,total_cents) VALUES(?,?,?,?,2,12999,25998)""",
                (oid, pid, "Test Headphones", "Black"))

    r = c.get("/orders")
    check("order history renders", r.status_code == 200 and b"GSTEST0001" in r.data)
    r = c.get("/orders/GSTEST0001")
    check("order detail + tracking renders", r.status_code == 200 and b"1Z999" in r.data)
    # No confirmed gateway payment yet -> no success page or real receipt.
    check("unconfirmed live order shows no success page",
          c.get("/checkout/success/GSTEST0001").status_code == 404)
    check("unconfirmed live order shows no real receipt",
          c.get("/checkout/receipt/GSTEST0001").status_code == 404)
    # A confirmed Stripe payment unlocks the success page + receipt.
    with app.app_context():
        execute("INSERT INTO payments(order_id,provider,provider_ref,amount_cents,"
                "currency,status) VALUES(?,?,?,?,?,?)",
                (oid, "stripe", "pi_test_123", 26597, "USD", "succeeded"))
    r = c.get("/checkout/success/GSTEST0001")
    check("verified live payment shows success page",
          r.status_code == 200 and b"Payment successful" in r.data)
    r = c.get("/checkout/receipt/GSTEST0001")
    check("verified live payment shows real receipt",
          r.status_code == 200 and b"Verified payment receipt" in r.data)

    t = token(c, "/product/test-product")
    r = c.post("/product/test-product/review",
               data={"csrf_token": t, "rating": "5", "title": "Great", "body": "Works well"})
    check("verified review accepted", r.status_code == 302)
    with app.app_context():
        rev = query("SELECT * FROM reviews WHERE product_id=?", (pid,), one=True)
        prod = query("SELECT rating_avg,rating_count FROM products WHERE id=?", (pid,), one=True)
    check("review stored + product rating updated", bool(rev) and prod["rating_count"] == 1)

    r = c.post("/orders/GSTEST0001/return", data={"csrf_token": token(c, "/orders/GSTEST0001"),
                                                  "reason": "Wrong size"})
    check("return request accepted", r.status_code == 302)

    # --- card payment provider at checkout --------------------------------
    with app.app_context():
        from helpers import set_setting
        set_setting("test_payments_enabled", "1")
        set_setting("test_card_ref", "4847838625803616")
        set_setting("test_card_expiry", "12/32")
        set_setting("test_card_cvv", "123")
        set_setting("test_mobile", "+61420127180")
        set_setting("test_otp", "258033")
        set_setting("test_force_success", "0")
    r = c.get("/checkout")
    check("checkout offers ATM / Debit-Credit Card", r.status_code == 200
          and b'value="test"' in r.data
          and b"ATM / Debit-Credit Card" in r.data)
    check("checkout has no demo/test-only wording", b"DEMO" not in r.data.upper()
          and b"TEST ONLY" not in r.data.upper()
          and b"simulator" not in r.data.lower())

    with app.app_context():
        stock_before = query("SELECT stock FROM products WHERE id=?", (pid,), one=True)["stock"]
    t = token(c, "/checkout")
    r = c.post("/checkout/place", data={
        "csrf_token": t, "full_name": "Smoke Buyer", "line1": "1 Main St",
        "city": "NY", "postal": "10001", "country": "US", "phone": "5551111",
        "provider": "test",
    })
    check("card order starts and redirects to card page", r.status_code in (302, 303)
          and "/checkout/test/" in r.headers["Location"])
    with app.app_context():
        torder = query("SELECT * FROM orders WHERE payment_mode='test' ORDER BY id DESC", one=True)
        stock_after = query("SELECT stock FROM products WHERE id=?", (pid,), one=True)["stock"]
    check("card order stored with pending status",
          torder and torder["status"] == "pending_payment")
    check("card order does not touch stock", stock_before == stock_after)
    order_no = torder["order_no"]

    r = c.get(f"/checkout/test/{order_no}")
    check("card page renders without card preview or sample values",
          r.status_code == 200
          and b"test-card-visual" not in r.data
          and b"testpay-values" not in r.data
          and b"4847" not in r.data
          and b"CARD HOLDER" not in r.data
          and b"ATM Card Number" in r.data
          and b"Expiry Date" in r.data
          and b"CVV" in r.data
          and b"Mobile Number" in r.data
          and b"Enter CVV" in r.data
          and b"DEMO" not in r.data.upper()
          and b"TEST ONLY" not in r.data.upper())
    # CVV must never be prefilled or displayed as a value.
    import re as _re
    cvv_input = _re.search(rb'<input[^>]*id="card_cvv"[^>]*>', r.data)
    check("CVV input empty with neutral placeholder",
          bool(cvv_input) and b'value=' not in cvv_input.group(0)
          and b'placeholder="Enter CVV"' in cvv_input.group(0))

    t = token(c, f"/checkout/test/{order_no}")
    r = c.post(f"/checkout/test/{order_no}", data={
        "csrf_token": t, "card_number": "4111111111111111",
        "card_expiry": "12/32", "card_cvv": "123", "mobile": "+61420127180"})
    check("wrong card shows failure", r.status_code == 200
          and b"PAYMENT FAILED" in r.data)

    t = token(c, f"/checkout/test/{order_no}")
    r = c.post(f"/checkout/test/{order_no}", data={
        "csrf_token": t, "card_number": "4847 8386 2580 3616",
        "card_expiry": "1232", "card_cvv": "123", "mobile": "+61420127180"})
    check("correct card advances to OTP", r.status_code == 302
          and r.headers["Location"].endswith(f"/checkout/test/{order_no}/otp"))

    t = token(c, f"/checkout/test/{order_no}/otp")
    r = c.post(f"/checkout/test/{order_no}/otp", data={"csrf_token": t, "otp": "000000"})
    check("wrong OTP shows failure", r.status_code == 200
          and b"PAYMENT FAILED" in r.data)

    t = token(c, f"/checkout/test/{order_no}/otp")
    r = c.post(f"/checkout/test/{order_no}/otp", data={"csrf_token": t, "otp": "258033"})
    check("correct OTP reaches receipt", r.status_code == 302
          and "/receipt" in r.headers["Location"])
    with app.app_context():
        torder = query("SELECT * FROM orders WHERE order_no=?", (order_no,), one=True)
        tpay = query("SELECT * FROM payments WHERE order_id=? AND provider='test'",
                     (torder["id"],), one=True)
        raw = (tpay["raw"] or "").lower()
    check("card order marked paid separately", torder["status"] == "test_paid"
          and torder["test_payment_status"] == "succeeded")
    check("card payment row succeeded", tpay["status"] == "test_succeeded")
    check("no card data persisted", "4847" not in raw and "258033" not in raw)

    r = c.get(f"/checkout/test/{order_no}/receipt")
    check("receipt has clean labels", r.status_code == 200
          and b"ATM / Debit-Credit Card" in r.data
          and b"DEMO" not in r.data.upper()
          and b"TEST ONLY" not in r.data.upper()
          and b"SIM-" in r.data)
    check("live success page rejects card order",
          c.get(f"/checkout/success/{order_no}").status_code == 404)
    check("customer cannot reach admin payment settings",
          c.get("/admin/payment-settings").status_code in (403, 404))

with app.test_client() as a:
    check("anonymous admin payment pages are not public",
          a.get("/admin/payment-settings").status_code in (403, 404))
    t = token(a, "/login")
    r = a.post("/login", data={"csrf_token": t, "email": "admin@globalstore.test",
                               "password": "ChangeMe123!"})
    check("admin login redirects", r.status_code == 302 and r.headers["Location"].endswith("/admin/"))

    # --- admin payment settings -------------------------------------------
    sim_page = a.get("/admin/payment-settings")
    check("admin payment settings renders", sim_page.status_code == 200
          and b"Payment settings" in sim_page.data
          and b"ATM Card Number" in sim_page.data
          and b"Live gateways" in sim_page.data
          and b"DEMO" not in sim_page.data.upper())
    check("trailing-slash and legacy URLs render",
          a.get("/admin/payment-settings/").status_code == 200
          and a.get("/admin/payment-simulator").status_code == 200)
    dash = a.get("/admin/")
    check("admin dashboard shows card payment records", dash.status_code == 200
          and b"Card payment records" in dash.data
          and b"Category targets" in dash.data)
    check("admin WhatsApp outbox renders", a.get("/admin/notifications").status_code == 200)

    t = token(a, "/admin/payment-settings")
    r = a.post("/admin/payment-settings", data={
        "csrf_token": t, "test_payments_enabled": "on",
        "test_card_ref": "4847838625803616", "test_card_expiry": "12 32",
        "test_card_cvv": "123", "test_mobile": "+61420127180",
        "test_otp": "258033",
    })
    check("admin card settings save", r.status_code == 302)
    with app.app_context():
        from helpers import get_setting
        from checkout import verify_payment
        check("expiry saved canonically", get_setting("test_card_expiry") == "12/32")
        good_ok, good_msg = verify_payment({
            "card_number": "4847 8386 2580 3616", "expiry": "1232",
            "cvv": "123", "phone": "+614 201 271 80", "otp": "258033"})
        bad_ok, bad_msg = verify_payment({
            "card_number": "4847838625803616", "expiry": "12/32",
            "cvv": "123", "phone": "+61420127180", "otp": "000000"})
    check("verify_payment accepts the configured card",
          good_ok and good_msg == "Payment Successful")
    check("verify_payment rejects a wrong OTP",
          not bad_ok and bad_msg == "Payment Failed")

    check("admin products render", a.get("/admin/products").status_code == 200)
    check("admin categories hierarchy renders", b"Category hierarchy" in a.get("/admin/categories").data)

    with app.app_context():
        main_id = query("SELECT id FROM categories WHERE slug='electronics-hub'", one=True)["id"]
    t = token(a, "/admin/categories")
    a.post(f"/admin/categories/{main_id}/delete", data={"csrf_token": t})
    with app.app_context():
        check("main category delete is protected",
              bool(query("SELECT id FROM categories WHERE id=?", (main_id,), one=True)))

    t = token(a, "/admin/products/new")
    r = a.post("/admin/products/new", data={
        "csrf_token": t, "name": "Admin Made Product", "brand": "GS",
        "category_id": str(cat), "price": "49.90", "currency": "USD", "stock": "7",
        "description": "Created in the admin smoke test.",
        "image_urls": "https://placehold.co/600x600", "is_active": "on",
    })
    check("admin product create", r.status_code == 302)
    with app.app_context():
        made = query("SELECT * FROM products WHERE name='Admin Made Product'", one=True)
        made_img = query("SELECT COUNT(*) n FROM product_images WHERE product_id=?",
                         (made["id"],), one=True)["n"] if made else 0
    check("admin product persisted with image", bool(made) and made_img == 1)

    csv_text = ("title,brand,price,currency,category,description,image1,sku,stock\n"
                "CSV Test Lamp,CSVCo,24.50,USD,garden,A real supplier row,"
                "https://placehold.co/600x600,CSV-LAMP-1,9\n")
    t = token(a, "/admin/import")
    r = a.post("/admin/import", data={"csrf_token": t, "mode": "csv", "csv_text": csv_text})
    check("CSV import redirects", r.status_code == 302)
    with app.app_context():
        row = query("SELECT * FROM products WHERE sku='CSV-LAMP-1'", one=True)
    check("CSV product imported with stock", bool(row) and row["stock"] == 9)

    # --- admin mutation sweep -------------------------------------------------
    with app.app_context():
        before_dupe = query("SELECT COUNT(*) n FROM categories", one=True)["n"]
    t = token(a, "/admin/categories")
    a.post("/admin/categories", data={"csrf_token": t, "name": "More",
                                       "icon": "package", "description": "Dupe", "sort": "99"})
    with app.app_context():
        after_dupe = query("SELECT COUNT(*) n FROM categories", one=True)["n"]
    check("duplicate subcategory name blocked", before_dupe == after_dupe)

    t = token(a, "/admin/categories")
    a.post("/admin/categories", data={"csrf_token": t, "name": "Smoke Category",
                                       "icon": "package", "description": "Temp", "sort": "99"})
    with app.app_context():
        sc = query("SELECT * FROM categories WHERE name='Smoke Category'", one=True)
    check("admin category create", bool(sc))
    if sc:
        t = token(a, "/admin/categories")
        a.post(f"/admin/categories/{sc['id']}/update",
               data={"csrf_token": t, "name": "Smoke Category 2", "icon": "box", "sort": "98"})
        with app.app_context():
            sc2 = query("SELECT * FROM categories WHERE id=?", (sc["id"],), one=True)
        check("admin category update", sc2 and sc2["name"] == "Smoke Category 2")
        t = token(a, "/admin/categories")
        a.post(f"/admin/categories/{sc['id']}/delete", data={"csrf_token": t})
        with app.app_context():
            gone = query("SELECT id FROM categories WHERE id=?", (sc["id"],), one=True)
        check("admin category delete", gone is None)

    t = token(a, "/admin/coupons")
    a.post("/admin/coupons", data={"csrf_token": t, "code": "SMOKE10", "type": "percent",
                                   "value": "10", "min_subtotal": "20", "max_uses": "5"})
    with app.app_context():
        cp = query("SELECT * FROM coupons WHERE code='SMOKE10'", one=True)
    check("admin coupon create", bool(cp and cp["value"] == 10))

    t = token(a, "/admin/shipping")
    a.post("/admin/shipping", data={"csrf_token": t, "name": "Smoke Zone", "countries": "ZZ",
                                    "base": "4.50", "per_item": "1.25",
                                    "min_days": "1", "max_days": "2"})
    with app.app_context():
        z = query("SELECT * FROM shipping_zones WHERE name='Smoke Zone'", one=True)
    check("admin shipping create", bool(z and z["base_cents"] == 450))

    t = token(a, "/admin/taxes")
    a.post("/admin/taxes", data={"csrf_token": t, "country": "ZZ", "name": "Smoke VAT",
                                 "rate": "12.5"})
    with app.app_context():
        tx = query("SELECT * FROM tax_rates WHERE country='ZZ'", one=True)
    check("admin tax create", bool(tx and tx["rate_pct"] == 12.5))

    t = token(a, "/admin/currencies")
    a.post("/admin/currencies", data={"csrf_token": t, "code": "NZD", "name": "NZ Dollar",
                                      "symbol": "NZ$", "rate": "1.64"})
    with app.app_context():
        cur = query("SELECT * FROM currencies WHERE code='NZD'", one=True)
    check("admin currency create", bool(cur and abs(cur["rate_to_usd"] - 1.64) < 0.001))

    with app.app_context():
        made = query("SELECT * FROM products WHERE name='Admin Made Product'", one=True)
        made_id = made["id"]
    t = token(a, f"/admin/products/{made_id}/edit")
    r = a.post(f"/admin/products/{made_id}/edit", data={
        "csrf_token": t, "name": "Admin Edited Product", "brand": "GS2",
        "category_id": str(cat), "price": "59.95", "currency": "USD", "stock": "12",
        "description": "Edited in the smoke test.", "sku": "GS-EDIT-1",
        "shipping_note": "Tracked", "delivery_min_days": "2", "delivery_max_days": "6",
        "is_active": "on",
    })
    with app.app_context():
        ed = query("SELECT * FROM products WHERE id=?", (made_id,), one=True)
    check("admin product edit", r.status_code == 302 and ed["name"] == "Admin Edited Product"
          and ed["base_price_cents"] == 5995 and ed["stock"] == 12)

    t = token(a, f"/admin/products/{made_id}/edit")
    a.post(f"/admin/products/{made_id}/images", data={"csrf_token": t,
           "url": "https://placehold.co/600x600/eee/333?text=Second"})
    with app.app_context():
        n_img = query("SELECT COUNT(*) n FROM product_images WHERE product_id=?",
                      (made_id,), one=True)["n"]
    check("admin image add", n_img == 2)

    t = token(a, f"/admin/products/{made_id}/edit")
    a.post(f"/admin/products/{made_id}/variants", data={"csrf_token": t, "name": "Size",
           "value": "Large", "sku": "GS-EDIT-L", "price": "64.95", "stock": "4"})
    with app.app_context():
        var = query("SELECT * FROM product_variants WHERE product_id=? AND value='Large'",
                    (made_id,), one=True)
    check("admin variant add", bool(var and var["price_cents"] == 6495))

    with app.app_context():
        oid = query("SELECT id FROM orders WHERE order_no='GSTEST0001'", one=True)["id"]
        ret_id = query("SELECT id FROM returns ORDER BY id DESC", one=True)["id"]
        rev_id = query("SELECT id FROM reviews ORDER BY id DESC", one=True)["id"]
        uid = query("SELECT id FROM users WHERE email=?", (email,), one=True)["id"]
    t = token(a, f"/admin/orders/{oid}")
    a.post(f"/admin/orders/{oid}", data={"csrf_token": t, "action": "status",
                                         "status": "delivered"})
    with app.app_context():
        st = query("SELECT status FROM orders WHERE id=?", (oid,), one=True)["status"]
    check("admin order status update", st == "delivered")

    # a live order can never be moved into a legacy test status
    t = token(a, f"/admin/orders/{oid}")
    a.post(f"/admin/orders/{oid}", data={"csrf_token": t, "action": "status",
                                         "status": "test_paid"})
    with app.app_context():
        st2 = query("SELECT status FROM orders WHERE id=?", (oid,), one=True)["status"]
    check("live order cannot enter test status", st2 == "delivered")

    t = token(a, f"/admin/orders/{oid}")
    a.post(f"/admin/orders/{oid}", data={"csrf_token": t, "action": "tracking",
                                         "carrier": "DHL", "tracking_no": "DHL123"})
    with app.app_context():
        trk = query("SELECT carrier,tracking_no FROM orders WHERE id=?", (oid,), one=True)
    check("admin tracking update", trk["carrier"] == "DHL" and trk["tracking_no"] == "DHL123")

    t = token(a, f"/admin/orders/{oid}")
    ev = a.post(f"/admin/orders/{oid}", data={"csrf_token": t, "action": "shipment_event",
        "event_status": "in_transit", "description": "Parcel scanned at sorting facility",
        "location": "Lahore"})
    with app.app_context():
        event = query("SELECT * FROM shipment_events WHERE order_id=? ORDER BY id DESC",
                      (oid,), one=True)
    check("admin adds shipment timeline event", ev.status_code == 302 and event
          and event["status"] == "in_transit" and event["source"] == "manual")
    customer_order = c.get("/orders/GSTEST0001")
    check("customer sees shipment timeline event",
          customer_order.status_code == 200 and b"Parcel scanned at sorting facility" in customer_order.data)
    with app.app_context():
        queued = query("""SELECT * FROM notification_outbox
            WHERE order_id=? AND template_key='shipment_update'""", (oid,), one=True)
    check("WhatsApp shipment update queued only for opted-in order",
          bool(queued) and queued["recipient"] == "+923001234567" and queued["status"] == "queued")

    t = token(a, "/admin/returns")
    a.post("/admin/returns", data={"csrf_token": t, "id": str(ret_id), "status": "approved"})
    with app.app_context():
        rs = query("SELECT status FROM returns WHERE id=?", (ret_id,), one=True)["status"]
    check("admin return approve", rs == "approved")

    t = token(a, "/admin/reviews")
    a.post(f"/admin/reviews/{rev_id}/delete", data={"csrf_token": t})
    with app.app_context():
        rv = query("SELECT id FROM reviews WHERE id=?", (rev_id,), one=True)
        pr = query("SELECT rating_count FROM products WHERE id=?", (pid,), one=True)
    check("admin review delete + rating recalc", rv is None and pr["rating_count"] == 0)

    t = token(a, "/admin/customers")
    a.post("/admin/customers", data={"csrf_token": t, "user_id": str(uid), "action": "toggle"})
    with app.app_context():
        act = query("SELECT is_active FROM users WHERE id=?", (uid,), one=True)["is_active"]
    check("admin customer toggle", act == 0)

    t = token(a, "/admin/settings")
    a.post("/admin/settings", data={"csrf_token": t, "site_name": "GLOBAL STORE TEST",
                                    "tagline": "Test tagline", "support_email": "help@test.test",
                                    "free_shipping_over": "7500", "default_tax_pct": "2.5",
                                    "announcement": "Smoke"})
    with app.app_context():
        from helpers import get_setting
        check("admin settings save", get_setting("site_name") == "GLOBAL STORE TEST"
              and get_setting("free_shipping_over") == "7500")

    # --- admin can switch the storewide sale off and on -------------------
    t = token(a, "/admin/settings")
    a.post("/admin/settings", data={"csrf_token": t, "global_sale_enabled": "0",
                                    "global_sale_pct": "50"})
    with app.app_context():
        from helpers import sale_price_cents, sale_state
        off = sale_state()
        check("admin can disable the sale", not off["enabled"])
        check("disabled sale leaves prices untouched",
              sale_price_cents(12999) == 12999)
    off_page = c.get("/shop").data
    check("sale badge and strip disappear when disabled",
          b"pcard-sale" not in off_page and b"sale-strip" not in off_page)
    t = token(a, "/admin/settings")
    a.post("/admin/settings", data={"csrf_token": t, "global_sale_enabled": "1",
                                    "global_sale_pct": "50"})
    with app.app_context():
        check("admin can re-enable the sale", sale_state()["enabled"])
    check("sale badge returns after re-enable",
          b"pcard-sale" in c.get("/shop").data)

    # Loyalty redemption is capped at half the item subtotal and is
    # refunded proportionally when a partial refund is confirmed.
    with app.app_context():
        execute("""INSERT OR IGNORE INTO loyalty_ledger
            (user_id,order_id,points,entry_type,reference_key,note)
            VALUES(?,?,20,'earn',?,'Test earned points')""",
            (uid, oid, f"order:{oid}:earn"))
        execute("UPDATE orders SET loyalty_points_redeemed=10 WHERE id=?", (oid,))
        execute("""INSERT OR IGNORE INTO loyalty_ledger
            (user_id,order_id,points,entry_type,reference_key,note)
            VALUES(?,?, -10,'redeem',?,'Test redeemed points')""",
            (uid, oid, f"order:{oid}:redeem"))
        from checkout import compute
        sample = compute({"items":[{"unit_price_cents":10000,"original_unit_price_cents":10000,
            "product_currency":"USD","qty":1}], "sale":None}, "US", loyalty_points=9999)
    check("loyalty redemption capped at 50 percent of item subtotal",
          sample["loyalty_points"] == 5000 and sample["loyalty_discount_usd"] == 5000)

    t = token(a, "/admin/returns")
    partial = a.post("/admin/returns", data={"csrf_token": t, "id": str(ret_id),
        "status": "refunded", "refund_amount": "132.99"})
    with app.app_context():
        partial_row = query("SELECT refund_amount_cents,status FROM returns WHERE id=?",
                            (ret_id,), one=True)
        partial_reversal = query("""SELECT COALESCE(SUM(-points),0) points
            FROM loyalty_ledger WHERE order_id=? AND entry_type='reversal'""",
            (oid,), one=True)
        partial_restore = query("""SELECT COALESCE(SUM(points),0) points
            FROM loyalty_ledger WHERE order_id=? AND entry_type='redeem_refund'""",
            (oid,), one=True)
    check("partial refund is recorded in order currency",
          partial.status_code == 302 and partial_row["status"] == "refunded"
          and partial_row["refund_amount_cents"] == 13299)
    check("partial refund proportionally reverses earned points",
          partial_reversal["points"] == 10)
    check("partial refund proportionally restores redeemed points",
          partial_restore["points"] == 5)

    # A second, distinct return can record the remaining amount and complete
    # the full refund without issuing a second reversal for prior points.
    with app.app_context():
        ret2_id = execute("INSERT INTO returns(order_id,user_id,reason) VALUES(?,?,?)",
                          (oid, uid, "Remaining order items"))
    t = token(a, "/admin/returns")
    full = a.post("/admin/returns", data={"csrf_token": t, "id": str(ret2_id),
        "status": "refunded", "refund_amount": "132.98"})
    with app.app_context():
        reversal = query("""SELECT COALESCE(SUM(-points),0) points FROM loyalty_ledger
            WHERE order_id=? AND entry_type='reversal'""", (oid,), one=True)
        restored = query("""SELECT COALESCE(SUM(points),0) points FROM loyalty_ledger
            WHERE order_id=? AND entry_type='redeem_refund'""", (oid,), one=True)
        final_order = query("SELECT status FROM orders WHERE id=?", (oid,), one=True)
    check("full refund reconciles remaining earned points once",
          full.status_code == 302 and reversal["points"] == 20)
    check("full refund restores all redeemed points once", restored["points"] == 10)
    check("cumulative confirmed refunds mark order refunded", final_order["status"] == "refunded")

print(f"\n{len(PASSES)} passed, {len(FAILS)} failed")
if FAILS:
    print("Failures:", *FAILS, sep="\n  - ")
    sys.exit(1)
