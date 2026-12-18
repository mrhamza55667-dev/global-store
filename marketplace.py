"""Seller centre and seller-application moderation.

Seller-owned listings are isolated by seller_id and remain unpublished until
an administrator approves them. Existing admin/imported products are unchanged.
"""
import re
import json
import os
import time
import requests
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for

from db import execute, query
from helpers import admin_required, login_required, log_action, money

bp = Blueprint("marketplace", __name__)


def _seller():
    return query("SELECT * FROM seller_profiles WHERE user_id=?", (g.user["id"],), one=True)


def _slug(value):
    value = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    return value[:110] or "seller-product"


def _unique_slug(value):
    base = _slug(value)
    candidate, suffix = base, 2
    while query("SELECT id FROM products WHERE slug=?", (candidate,), one=True):
        candidate = f"{base}-{suffix}"
        suffix += 1
    return candidate


@bp.route("/seller/apply", methods=["GET", "POST"])
@login_required
def seller_apply():
    profile = _seller()
    if request.method == "POST":
        if profile:
            flash("Your seller application already exists.", "info")
            return redirect(url_for("marketplace.seller_home"))
        store_name = (request.form.get("store_name") or "").strip()
        description = (request.form.get("description") or "").strip()
        if len(store_name) < 3 or len(store_name) > 80:
            flash("Store name must be between 3 and 80 characters.", "error")
            return render_template("seller/apply.html"), 400
        execute("INSERT INTO seller_profiles(user_id,store_name,description,status) VALUES(?,?,?,'pending')",
                (g.user["id"], store_name, description[:1000]))
        log_action("seller_application", store_name)
        flash("Application submitted. Your store will stay inactive until reviewed.", "success")
        return redirect(url_for("marketplace.seller_home"))
    if profile:
        return redirect(url_for("marketplace.seller_home"))
    return render_template("seller/apply.html")


@bp.route("/seller")
@login_required
def seller_home():
    profile = _seller()
    if not profile:
        return redirect(url_for("marketplace.seller_apply"))
    products = query("""SELECT id,name,slug,base_price_cents,currency,stock,is_active,
                               moderation_status,created_at
                          FROM products WHERE seller_id=? ORDER BY id DESC LIMIT 100""",
                     (profile["id"],))
    counts = {
        "products": query("SELECT COUNT(*) n FROM products WHERE seller_id=?", (profile["id"],), one=True)["n"],
        "pending": query("SELECT COUNT(*) n FROM products WHERE seller_id=? AND moderation_status='pending'", (profile["id"],), one=True)["n"],
        "live": query("SELECT COUNT(*) n FROM products WHERE seller_id=? AND is_active=1 AND moderation_status='approved'", (profile["id"],), one=True)["n"],
    }
    ledger = query("""SELECT currency, COALESCE(SUM(amount_cents),0) AS balance,
        COUNT(*) AS sales FROM seller_ledger WHERE seller_id=? GROUP BY currency ORDER BY currency""",
        (profile["id"],))
    return render_template("seller/dashboard.html", seller=profile, products=products,
                           counts=counts, ledger=ledger)


@bp.route("/seller/orders")
@login_required
def seller_orders():
    profile = _seller()
    if not profile:
        return redirect(url_for("marketplace.seller_apply"))
    orders = query("""SELECT o.id,o.order_no,o.status,o.currency,o.created_at,
        COUNT(oi.id) AS line_count,SUM(oi.total_cents) AS seller_subtotal
        FROM orders o JOIN order_items oi ON oi.order_id=o.id
        WHERE oi.seller_id=? AND o.payment_mode='live'
        GROUP BY o.id ORDER BY o.id DESC LIMIT 100""", (profile["id"],))
    return render_template("seller/orders.html", seller=profile, orders=orders)


@bp.route("/seller/orders/<order_no>", methods=["GET", "POST"])
@login_required
def seller_order_detail(order_no):
    profile = _seller()
    if not profile:
        return redirect(url_for("marketplace.seller_apply"))
    order = query("""SELECT o.id,o.order_no,o.status,o.currency,o.created_at,
        o.carrier,o.tracking_no
        FROM orders o WHERE o.order_no=? AND o.payment_mode='live'
        AND EXISTS (SELECT 1 FROM order_items x WHERE x.order_id=o.id AND x.seller_id=?)""",
        (order_no, profile["id"]), one=True)
    if not order:
        abort(404)
    if request.method == "POST":
        from helpers import validate_csrf
        validate_csrf()
        status = (request.form.get("event_status") or "").strip().lower()
        description = (request.form.get("description") or "").strip()
        location = (request.form.get("location") or "").strip()
        carrier = (request.form.get("carrier") or "").strip()
        tracking = (request.form.get("tracking_no") or "").strip()
        allowed = ("processing", "packed", "handed_to_carrier", "in_transit",
                   "out_for_delivery", "delivered", "exception")
        if (status not in allowed or not description or len(description) > 500
                or len(location) > 160 or len(carrier) > 80 or len(tracking) > 120):
            flash("Shipment update details check karein.", "error")
            return redirect(url_for("marketplace.seller_order_detail", order_no=order_no))
        # Only the seller's own line items are visible. Customer address, email,
        # payment data and other sellers' lines are deliberately excluded.
        execute("""INSERT INTO shipment_events
            (order_id,status,description,location,source,created_by)
            VALUES(?,?,?,?, 'seller_manual', ?)""",
            (order["id"], status, description, location, g.user["id"]))
        if carrier or tracking:
            execute("UPDATE orders SET carrier=?,tracking_no=? WHERE id=?",
                    (carrier or order["carrier"], tracking or order["tracking_no"], order["id"]))
        log_action("seller_shipment_event", f"seller={profile['id']};order={order_no};status={status}")
        flash("Shipment timeline update customer ko show ho gayi.", "success")
        return redirect(url_for("marketplace.seller_order_detail", order_no=order_no))
    items = query("""SELECT oi.id,oi.name,oi.variant_label,oi.qty,
        oi.unit_price_cents,oi.total_cents,o.currency AS currency
        FROM order_items oi JOIN orders o ON o.id=oi.order_id
        WHERE oi.order_id=? AND oi.seller_id=? ORDER BY oi.id""",
        (order["id"], profile["id"]))
    events = query("SELECT * FROM shipment_events WHERE order_id=? ORDER BY id DESC",
                   (order["id"],))
    return render_template("seller/order_detail.html", seller=profile, order=order,
                           items=items, events=events)


@bp.route("/seller/products/new", methods=["GET", "POST"])
@login_required
def seller_product_new():
    profile = _seller()
    if not profile:
        return redirect(url_for("marketplace.seller_apply"))
    if profile["status"] != "approved":
        flash("Product listing is available after your seller account is approved.", "error")
        return redirect(url_for("marketplace.seller_home"))
    categories = query("SELECT id,name FROM categories ORDER BY name")
    currencies = query("SELECT code,decimals FROM currencies WHERE active=1 ORDER BY code")
    if request.method == "POST":
        name = (request.form.get("name") or "").strip()
        brand = (request.form.get("brand") or "").strip()
        description = (request.form.get("description") or "").strip()
        category_id = request.form.get("category_id", type=int)
        currency = (request.form.get("currency") or "USD").upper()
        image = (request.form.get("image_url") or "").strip()
        try:
            price = Decimal((request.form.get("price") or "").strip())
            stock = int(request.form.get("stock") or "0")
        except (InvalidOperation, ValueError):
            price, stock = Decimal("-1"), -1
        cur = next((c for c in currencies if c["code"] == currency), None)
        cat = query("SELECT id FROM categories WHERE id=?", (category_id,), one=True)
        if (len(name) < 3 or len(name) > 160 or not description or not cat or not cur
                or price <= 0 or price > Decimal("100000000") or stock < 0 or stock > 1000000):
            flash("Check product name, category, currency, price and stock.", "error")
            return render_template("seller/product_new.html", categories=categories, currencies=currencies), 400
        if image and not image.startswith(("https://", "http://")):
            flash("Product image must be an HTTP or HTTPS URL.", "error")
            return render_template("seller/product_new.html", categories=categories, currencies=currencies), 400
        minor = int((price * (Decimal(10) ** int(cur["decimals"]))).quantize(Decimal("1")))
        slug = _unique_slug(name)
        pid = execute("""INSERT INTO products
            (slug,name,brand,category_id,description,base_price_cents,currency,stock,
             stock_mode,is_active,source,source_id,seller_id,moderation_status)
            VALUES(?,?,?,?,?,?,?,?, 'exact',0,'seller',?,?,'pending')""",
            (slug,name,brand,category_id,description,minor,currency,stock,
             f"seller:{profile['id']}:{slug}",profile["id"]))
        if image:
            execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",
                    (pid,image,name))
        log_action("seller_product_submitted", str(pid))
        flash("Product submitted for review. It is not visible in the shop until approved.", "success")
        return redirect(url_for("marketplace.seller_home"))
    return render_template("seller/product_new.html", categories=categories, currencies=currencies)


@bp.route("/admin/sellers")
@admin_required
def admin_sellers():
    sellers = query("""SELECT s.*,u.email,u.full_name,
        (SELECT COUNT(*) FROM products p WHERE p.seller_id=s.id) product_count
        FROM seller_profiles s JOIN users u ON u.id=s.user_id ORDER BY s.id DESC""")
    return render_template("admin/sellers.html", sellers=sellers)


@bp.route("/admin/sellers/<int:sid>/review", methods=["POST"])
@admin_required
def admin_seller_review(sid):
    status = (request.form.get("status") or "").lower()
    if status not in ("approved", "rejected", "suspended"):
        abort(400)
    seller = query("SELECT * FROM seller_profiles WHERE id=?", (sid,), one=True)
    if not seller:
        abort(404)
    execute("UPDATE seller_profiles SET status=?,reviewed_at=datetime('now') WHERE id=?",
            (status,sid))
    # A rejected or suspended seller must not keep selling already-approved
    # listings. Preserve moderation state so an admin can reactivate listings
    # after the seller account is approved again.
    if status != "approved":
        execute("UPDATE products SET is_active=0,updated_at=datetime('now') WHERE seller_id=?",
                (sid,))
    log_action("admin_seller_review", f"seller={sid};status={status}")
    flash(f"Seller account {status}.", "success")
    return redirect(url_for("marketplace.admin_sellers"))


@bp.route("/admin/seller-products")
@admin_required
def admin_seller_products():
    products = query("""SELECT p.*,s.store_name,u.email seller_email
        FROM products p JOIN seller_profiles s ON s.id=p.seller_id
        JOIN users u ON u.id=s.user_id
        WHERE p.moderation_status IN ('pending','rejected') OR p.is_active=0
        ORDER BY p.id DESC LIMIT 300""")
    return render_template("admin/seller_products.html", products=products)


@bp.route("/admin/seller-products/<int:pid>/review", methods=["POST"])
@admin_required
def admin_seller_product_review(pid):
    status = (request.form.get("status") or "").lower()
    if status not in ("approved", "rejected"):
        abort(400)
    product = query("SELECT id,seller_id FROM products WHERE id=? AND source='seller'",
                    (pid,), one=True)
    if not product:
        abort(404)
    seller = query("SELECT status FROM seller_profiles WHERE id=?",
                   (product["seller_id"],), one=True)
    if not seller or seller["status"] != "approved":
        flash("Approve the seller account before approving its listings.", "error")
        return redirect(url_for("marketplace.admin_seller_products"))
    execute("UPDATE products SET moderation_status=?,is_active=?,updated_at=datetime('now') WHERE id=?",
            (status, 1 if status == "approved" else 0, pid))
    log_action("admin_seller_product_review", f"product={pid};status={status}")
    flash(f"Seller product {status}.", "success")
    return redirect(url_for("marketplace.admin_seller_products"))


@bp.route("/account/rewards")
@login_required
def customer_rewards():
    balance = query("SELECT COALESCE(SUM(points),0) points FROM loyalty_ledger WHERE user_id=?",
                    (g.user["id"],), one=True)["points"]
    entries = query("""SELECT l.*,o.order_no FROM loyalty_ledger l
        LEFT JOIN orders o ON o.id=l.order_id
        WHERE l.user_id=? ORDER BY l.id DESC LIMIT 100""", (g.user["id"],))
    return render_template("account/rewards.html", points=balance, entries=entries)


@bp.route("/assistant")
def shopping_assistant():
    return render_template("assistant.html")


@bp.route("/assistant/api", methods=["POST"])
def shopping_assistant_api():
    payload = request.get_json(silent=True) or {}
    question = (payload.get("message") or "").strip()
    if not question or len(question) > 500:
        return jsonify({"ok": False, "error": "Please enter a question up to 500 characters."}), 400

    now = int(time.time())
    window = session.get("assistant_window", 0)
    count = session.get("assistant_count", 0)
    if now - int(window or 0) >= 60:
        window, count = now, 0
    if int(count or 0) >= 12:
        return jsonify({"ok": False, "error": "Please wait a minute before asking more questions."}), 429
    session["assistant_window"] = window
    session["assistant_count"] = int(count or 0) + 1

    terms = [t for t in re.findall(r"[a-zA-Z0-9]{2,}", question.lower())[:8]]
    where = "p.is_active=1"
    args = []
    if terms:
        clauses = []
        for term in terms:
            clauses.append("(lower(p.name) LIKE ? OR lower(p.brand) LIKE ? OR lower(p.description) LIKE ?)")
            args.extend([f"%{term}%", f"%{term}%", f"%{term}%"])
        where += " AND (" + " OR ".join(clauses) + ")"
    products = query("""SELECT p.id,p.name,p.brand,p.slug,p.description,p.base_price_cents,
        p.currency,p.stock,p.stock_mode,
        (SELECT url FROM product_images i WHERE i.product_id=p.id ORDER BY i.sort,i.id LIMIT 1) image
        FROM products p WHERE """ + where + " ORDER BY p.featured DESC,p.rating_avg DESC,p.id DESC LIMIT 6",
        tuple(args))
    public_products = [{
        "name": p["name"], "brand": p["brand"], "price": p["base_price_cents"],
        "currency": p["currency"], "price_label": money(p["base_price_cents"], p["currency"]), "available": bool(p["stock"] > 0),
        "stock_mode": p["stock_mode"], "url": url_for("catalog.product_detail", slug=p["slug"], _external=True)
    } for p in products]

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    answer = ""
    if api_key and public_products:
        try:
            response = requests.post(
                os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions"),
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": os.environ.get("OPENAI_MODEL", "gpt-4o-mini"),
                      "temperature": 0.2,
                      "messages": [
                          {"role": "system", "content": "You are the Global Store shopping assistant. Use only the supplied product catalogue facts. Never invent prices, stock, specifications, delivery promises, discounts or order status. If the catalogue does not answer, say so. Currency prices are minor units; report currency code and ask if user needs conversion."},
                          {"role": "user", "content": json.dumps({"question": question, "catalogue": public_products})}
                      ]},
                timeout=12)
            response.raise_for_status()
            answer = response.json()["choices"][0]["message"]["content"].strip()
        except Exception:
            answer = ""
    if not answer:
        if public_products:
            answer = "Mujhe catalogue mein yeh relevant products mile hain. Neeche prices aur availability listed hain. Agar exact match nahi hai to product ka naam ya category aur clear batayein."
        else:
            answer = "Is sawal ke liye active catalogue mein matching product nahi mila. Product ka naam, brand ya category batayein."
    return jsonify({"ok": True, "answer": answer, "ai_enabled": bool(api_key),
                    "products": public_products})
