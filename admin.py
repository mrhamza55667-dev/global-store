"""Admin dashboard: products, categories, orders, customers, coupons, shipping,
taxes, currencies, returns, settings, imports."""
import json
import re
import uuid
from decimal import Decimal, InvalidOperation

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                    request, url_for)

import db as dbmod
from checkout import normalize_expiry
from db import execute, get_db, query
from helpers import (admin_required, all_categories, all_settings, category_tree,
                     category_product_count, convert_cents, currency_decimals, display_currency,
                     get_setting, log_action, main_categories, set_setting,
                     validate_csrf)
from importers import (STORES, fetch_shopify, map_category, normalise_shopify,
                       parse_supplier_csv, slugify)
from taxonomy import MAIN_SLUGS, ensure_taxonomy


bp = Blueprint("admin", __name__, url_prefix="/admin")


def _csrf():
    from helpers import validate_csrf
    validate_csrf()


def _unique_slug(base, table="products", pid=None):
    s = slugify(base)
    candidate, n = s, 1
    while True:
        row = query(f"SELECT id FROM {table} WHERE slug=?", (candidate,), one=True)
        if not row or (pid and row["id"] == pid):
            return candidate
        n += 1
        candidate = f"{s}-{n}"


def _recent_test_payments(limit=6):
    return query(
        """SELECT o.id, o.order_no, o.email, o.status, o.test_payment_status,
                  o.total_cents, o.currency, o.created_at, o.test_verified_at,
                  (SELECT p.status FROM payments p
                    WHERE p.order_id=o.id AND p.provider='test'
                    ORDER BY p.id DESC LIMIT 1) AS payment_status
             FROM orders o
            WHERE o.payment_mode='test'
            ORDER BY o.id DESC LIMIT ?""", (limit,))


@bp.route("/")
@admin_required
def dashboard():
    paid_rows = query("SELECT total_cents,currency FROM orders "
                      "WHERE status IN ('paid','processing','shipped','delivered')")
    revenue = sum(convert_cents(r["total_cents"], r["currency"], display_currency())
                  for r in paid_rows)
    stats = {
        "revenue": revenue,
        "test_orders": query("SELECT COUNT(*) v FROM orders WHERE payment_mode='test'", one=True)["v"],
        "orders": query("SELECT COUNT(*) v FROM orders", one=True)["v"],
        "paid_orders": query("SELECT COUNT(*) v FROM orders WHERE status IN ('paid','processing','shipped','delivered')", one=True)["v"],
        "products": query("SELECT COUNT(*) v FROM products", one=True)["v"],
        "active_products": query("SELECT COUNT(*) v FROM products WHERE is_active=1", one=True)["v"],
        "customers": query("SELECT COUNT(*) v FROM users WHERE role='customer'", one=True)["v"],
        "low_stock": query("SELECT COUNT(*) v FROM products WHERE stock<=5 AND is_active=1", one=True)["v"],
        "reviews": query("SELECT COUNT(*) v FROM reviews", one=True)["v"],
    }
    category_targets = []
    for c in main_categories():
        actual = category_product_count(c["id"])
        target = int(c["product_target"] or 0)
        category_targets.append({
            "name": c["name"], "slug": c["slug"], "target": target,
            "actual": actual, "pct": min(100, round(actual * 100 / target)) if target else 0,
        })
    recent_orders = query("SELECT * FROM orders ORDER BY id DESC LIMIT 8")
    recent_test_payments = _recent_test_payments(6)
    low = query("SELECT id,name,stock,slug FROM products WHERE stock<=5 AND is_active=1 ORDER BY stock LIMIT 8")
    top = query("SELECT name,rating_avg,rating_count,slug FROM products ORDER BY rating_count DESC LIMIT 6")
    return render_template("admin/dashboard.html", stats=stats, category_targets=category_targets,
                           recent_orders=recent_orders,
                           recent_test_payments=recent_test_payments,
                           low=low, top=top, settings=all_settings())


# --------------------------------------------------------------------------- #
# Products
# --------------------------------------------------------------------------- #
@bp.route("/products")
@admin_required
def products():
    q = (request.args.get("q") or "").strip()
    where, args = "1=1", []
    if q:
        where = "(name LIKE ? OR brand LIKE ? OR sku LIKE ?)"
        args = [f"%{q}%"] * 3
    page = request.args.get("page", 1, type=int)
    per = 30
    total = query(f"SELECT COUNT(*) n FROM products WHERE {where}", tuple(args), one=True)["n"]
    rows = query(f"SELECT p.*, c.name cat, "
                 f"(SELECT url FROM product_images i WHERE i.product_id=p.id ORDER BY i.sort,i.id LIMIT 1) AS image "
                 f"FROM products p LEFT JOIN categories c ON c.id=p.category_id "
                 f"WHERE {where} ORDER BY p.id DESC LIMIT ? OFFSET ?",
                 (*args, per, (page - 1) * per))
    pages = max(1, (total + per - 1) // per)
    return render_template("admin/products.html", products=rows, q=q, page=page, pages=pages,
                           total=total, categories=all_categories(), settings=all_settings())


def _product_form_data(form, existing=None):
    name = (form.get("name") or "").strip()
    if not name:
        return None, "Product name is required."
    currency = (form.get("currency") or "USD").upper()
    cur = query("SELECT decimals FROM currencies WHERE code=?", (currency,), one=True)
    exp = int(cur["decimals"]) if cur else 2
    try:
        price = int(round(float(form.get("price") or 0) * (10 ** exp)))
    except ValueError:
        return None, "Invalid price."
    specs = {}
    raw_specs = (form.get("specs") or "").strip()
    if raw_specs:
        # accept JSON or "key: value" lines
        if raw_specs.startswith("{"):
            try:
                specs = json.loads(raw_specs)
            except ValueError:
                return None, "Specs JSON is invalid."
        else:
            for line in raw_specs.splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    specs[k.strip()] = v.strip()
    return {
        "name": name,
        "brand": (form.get("brand") or "").strip(),
        "model": (form.get("model") or "").strip(),
        "category_id": form.get("category_id", type=int),
        "description": (form.get("description") or "").strip(),
        "specs": json.dumps(specs),
        "base_price_cents": price,
        "currency": currency,
        "stock": form.get("stock", 0, type=int),
        "sku": (form.get("sku") or "").strip(),
        "featured": 1 if form.get("featured") else 0,
        "is_active": 1 if form.get("is_active") else 0,
        "shipping_note": (form.get("shipping_note") or "").strip(),
        "delivery_min_days": form.get("delivery_min_days", 3, type=int),
        "delivery_max_days": form.get("delivery_max_days", 7, type=int),
    }, None


def _save_images(product_id, urls_text):
    existing = {r["url"] for r in query(
        "SELECT url FROM product_images WHERE product_id=?", (product_id,))}
    for i, url in enumerate([u.strip() for u in (urls_text or "").replace(",", "\n").splitlines() if u.strip()]):
        if url in existing:
            continue
        execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,?)",
                (product_id, url, i))
        existing.add(url)


@bp.route("/products/new", methods=["GET", "POST"])
@admin_required
def product_new():
    if request.method == "POST":
        _csrf()
        data, err = _product_form_data(request.form)
        if err:
            flash(err, "error")
            return render_template("admin/product_form.html", product=None, categories=category_tree(),
                                   settings=all_settings(), images=[], variants=[])
        slug = _unique_slug(request.form.get("slug") or data["name"])
        pid = execute(
            """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
                 base_price_cents,currency,stock,sku,featured,is_active,shipping_note,
                 delivery_min_days,delivery_max_days,source)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'manual')""",
            (slug, data["name"], data["brand"], data["model"], data["category_id"],
             data["description"], data["specs"], data["base_price_cents"], data["currency"],
             data["stock"], data["sku"], data["featured"], data["is_active"],
             data["shipping_note"], data["delivery_min_days"], data["delivery_max_days"]))
        _save_images(pid, request.form.get("image_urls"))
        log_action("admin_product_create", data["name"])
        flash("Product created.", "success")
        return redirect(url_for("admin.products"))
    return render_template("admin/product_form.html", product=None, categories=category_tree(),
                           settings=all_settings(), images=[], variants=[])


@bp.route("/products/<int:pid>/edit", methods=["GET", "POST"])
@admin_required
def product_edit(pid):
    product = query("SELECT * FROM products WHERE id=?", (pid,), one=True)
    if not product:
        abort(404)
    if request.method == "POST":
        _csrf()
        data, err = _product_form_data(request.form, product)
        if err:
            flash(err, "error")
        else:
            execute("""UPDATE products SET name=?,brand=?,model=?,category_id=?,description=?,
                       specs=?,base_price_cents=?,currency=?,stock=?,sku=?,featured=?,is_active=?,
                       shipping_note=?,delivery_min_days=?,delivery_max_days=?,updated_at=datetime('now')
                       WHERE id=?""",
                    (data["name"], data["brand"], data["model"], data["category_id"],
                     data["description"], data["specs"], data["base_price_cents"], data["currency"],
                     data["stock"], data["sku"], data["featured"], data["is_active"],
                     data["shipping_note"], data["delivery_min_days"], data["delivery_max_days"], pid))
            _save_images(pid, request.form.get("image_urls"))
            log_action("admin_product_update", data["name"])
            flash("Product updated.", "success")
        return redirect(url_for("admin.product_edit", pid=pid))
    images = query("SELECT * FROM product_images WHERE product_id=? ORDER BY sort,id", (pid,))
    variants = query("SELECT * FROM product_variants WHERE product_id=? ORDER BY id", (pid,))
    specs = json.dumps(json.loads(product["specs"] or "{}"), indent=2)
    return render_template("admin/product_form.html", product=product, categories=category_tree(),
                            settings=all_settings(), images=images, variants=variants, specs_pretty=specs)


@bp.route("/products/<int:pid>/delete", methods=["POST"])
@admin_required
def product_delete(pid):
    _csrf()
    execute("DELETE FROM products WHERE id=?", (pid,))
    log_action("admin_product_delete", str(pid))
    flash("Product deleted.", "success")
    return redirect(url_for("admin.products"))


@bp.route("/products/<int:pid>/images", methods=["POST"])
@admin_required
def add_image(pid):
    _csrf()
    url = (request.form.get("url") or "").strip()
    if url:
        execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,?)", (pid, url, 99))
    flash("Image added.", "success")
    return redirect(url_for("admin.product_edit", pid=pid))


@bp.route("/images/<int:iid>/delete", methods=["POST"])
@admin_required
def delete_image(iid):
    _csrf()
    img = query("SELECT * FROM product_images WHERE id=?", (iid,), one=True)
    execute("DELETE FROM product_images WHERE id=?", (iid,))
    flash("Image removed.", "success")
    return redirect(url_for("admin.product_edit", pid=img["product_id"]) if img else url_for("admin.products"))


@bp.route("/products/<int:pid>/variants", methods=["POST"])
@admin_required
def add_variant(pid):
    _csrf()
    name = (request.form.get("name") or "Option").strip()
    value = (request.form.get("value") or "").strip()
    if value:
        price = request.form.get("price", type=float)
        prod = query("SELECT currency FROM products WHERE id=?", (pid,), one=True)
        cur = query("SELECT decimals FROM currencies WHERE code=?",
                    (prod["currency"] if prod else "USD",), one=True)
        exp = int(cur["decimals"]) if cur else 2
        execute("""INSERT INTO product_variants(product_id,name,value,sku,price_cents,stock)
                   VALUES(?,?,?,?,?,?)""",
                (pid, name, value, (request.form.get("sku") or ""),
                 int(round(price * (10 ** exp))) if price else None,
                 request.form.get("stock", 0, type=int)))
        flash("Variant added.", "success")
    return redirect(url_for("admin.product_edit", pid=pid))


@bp.route("/variants/<int:vid>/delete", methods=["POST"])
@admin_required
def delete_variant(vid):
    _csrf()
    v = query("SELECT * FROM product_variants WHERE id=?", (vid,), one=True)
    execute("DELETE FROM product_variants WHERE id=?", (vid,))
    return redirect(url_for("admin.product_edit", pid=v["product_id"]) if v else url_for("admin.products"))


# --------------------------------------------------------------------------- #
# Categories — exactly 12 protected main parents, all others are subcategories
# --------------------------------------------------------------------------- #
def _main_parent_id():
    pid = request.form.get("parent_id", type=int)
    if pid and query("SELECT id FROM categories WHERE id=? AND parent_category_id IS NULL",
                     (pid,), one=True):
        return pid
    fallback = query("SELECT id FROM categories WHERE slug='home-kitchen'", one=True)
    return fallback["id"] if fallback else None


def _name_taken(name, parent_id, exclude=None):
    row = query("""SELECT id FROM categories
                   WHERE lower(name)=lower(?) AND ifnull(parent_category_id,0)=ifnull(?,0)""",
                (name, parent_id), one=True)
    return bool(row and row["id"] != exclude)


@bp.route("/categories", methods=["GET", "POST"])
@admin_required
def categories():
    if request.method == "POST":
        _csrf()
        name = (request.form.get("name") or "").strip()
        if not name:
            flash("Category name is required.", "error")
            return redirect(url_for("admin.categories"))
        parent_id = _main_parent_id()
        if not parent_id:
            flash("Main categories are protected; choose a parent category.", "error")
            return redirect(url_for("admin.categories"))
        if _name_taken(name, parent_id):
            flash("A category with that name already exists under this parent.", "error")
            return redirect(url_for("admin.categories"))
        slug = _unique_slug(request.form.get("slug") or name, "categories")
        try:
            execute("""INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,
                        description,sort) VALUES(?,?,?,?,?,?,?)""",
                    (slug, name, parent_id, parent_id,
                     request.form.get("icon") or "package",
                     (request.form.get("description") or "").strip(),
                     request.form.get("sort", 0, type=int)))
        except dbmod.IntegrityError:
            flash("A category with that name or slug already exists.", "error")
            return redirect(url_for("admin.categories"))
        log_action("admin_category_create", f"name:{name} parent:{parent_id}")
        flash("Subcategory created.", "success")
        return redirect(url_for("admin.categories"))

    cats = category_tree(with_counts=True)
    for c in cats:
        c["total"] = category_product_count(c["id"])
    return render_template("admin/categories.html", categories=cats,
                           parents=main_categories(), settings=all_settings())


@bp.route("/categories/<int:cid>/delete", methods=["POST"])
@admin_required
def category_delete(cid):
    _csrf()
    cat = query("SELECT * FROM categories WHERE id=?", (cid,), one=True)
    if not cat:
        abort(404)
    if cat["slug"] in MAIN_SLUGS or cat["parent_category_id"] is None:
        flash("Main categories are protected and cannot be deleted.", "error")
        return redirect(url_for("admin.categories"))
    execute("UPDATE products SET category_id=NULL WHERE category_id=?", (cid,))
    execute("UPDATE categories SET parent_category_id=NULL, parent_id=NULL "
            "WHERE parent_category_id=?", (cid,))
    execute("DELETE FROM categories WHERE id=?", (cid,))
    ensure_taxonomy(get_db())
    log_action("admin_category_delete", f"id:{cid}")
    flash("Subcategory deleted (products moved to uncategorised).", "success")
    return redirect(url_for("admin.categories"))


@bp.route("/categories/<int:cid>/update", methods=["POST"])
@admin_required
def category_update(cid):
    _csrf()
    cat = query("SELECT * FROM categories WHERE id=?", (cid,), one=True)
    if not cat:
        abort(404)
    is_main = cat["slug"] in MAIN_SLUGS or cat["parent_category_id"] is None
    name = cat["name"] if is_main else (request.form.get("name") or "").strip()
    if not name:
        flash("Category name is required.", "error")
        return redirect(url_for("admin.categories"))
    parent_id = None if is_main else _main_parent_id()
    if parent_id and _name_taken(name, parent_id, exclude=cid):
        flash("A category with that name already exists under this parent.", "error")
        return redirect(url_for("admin.categories"))
    target = request.form.get("product_target", type=int) if is_main else cat["product_target"]
    try:
        execute("""UPDATE categories SET name=?, parent_category_id=?, parent_id=?,
                   description=?, sort=?, icon=?, product_target=? WHERE id=?""",
                (name, parent_id, parent_id,
                 (request.form.get("description") or "").strip(),
                 request.form.get("sort", 0, type=int),
                 request.form.get("icon") or "package", target or 0, cid))
    except dbmod.IntegrityError:
        flash("A category with that name already exists under this parent.", "error")
        return redirect(url_for("admin.categories"))
    log_action("admin_category_update", f"id:{cid}")
    flash("Category updated.", "success")
    return redirect(url_for("admin.categories"))


# --------------------------------------------------------------------------- #
# Orders
# --------------------------------------------------------------------------- #
@bp.route("/orders")
@admin_required
def orders():
    status = request.args.get("status")
    where, args = "1=1", []
    if status:
        where, args = "status=?", [status]
    rows = query(f"SELECT * FROM orders WHERE {where} ORDER BY id DESC LIMIT 200", tuple(args))
    counts = {r["status"]: r["n"] for r in query("SELECT status, COUNT(*) n FROM orders GROUP BY status")}
    return render_template("admin/orders.html", orders=rows, status=status, counts=counts,
                           settings=all_settings())


@bp.route("/orders/<int:oid>", methods=["GET", "POST"])
@admin_required
def order_detail(oid):
    order = query("SELECT * FROM orders WHERE id=?", (oid,), one=True)
    if not order:
        abort(404)
    if request.method == "POST":
        _csrf()
        action = request.form.get("action")
        if action == "status":
            new = request.form.get("status")
            allowed = ("pending_payment", "paid", "processing", "shipped", "delivered",
                       "cancelled")
            if new in allowed:
                execute("UPDATE orders SET status=? WHERE id=?", (new, oid))
                if new == "refunded" and order["payment_mode"] == "live":
                    _record_loyalty_refund(order, order["total_cents"])
                elif new == "cancelled" and order["status"] == "pending_payment":
                    from checkout import _release_redeemed_points
                    _release_redeemed_points(oid)
                log_action("admin_order_status", f"{order['order_no']}->{new}")
                flash("Order status updated.", "success")
        elif action == "tracking":
            execute("UPDATE orders SET tracking_no=?, carrier=? WHERE id=?",
                    ((request.form.get("tracking_no") or "").strip(),
                     (request.form.get("carrier") or "").strip(), oid))
            flash("Tracking saved.", "success")
        elif action == "shipment_event":
            event_status = (request.form.get("event_status") or "").strip().lower()
            description = (request.form.get("description") or "").strip()
            location = (request.form.get("location") or "").strip()
            allowed_events = ("processing", "shipped", "in_transit", "out_for_delivery",
                              "delivered", "exception", "returned")
            if event_status not in allowed_events or not description or len(description) > 500 or len(location) > 160:
                flash("Enter a valid shipment event, description and location.", "error")
            else:
                execute("""INSERT INTO shipment_events
                    (order_id,status,description,location,source,created_by)
                    VALUES(?,?,?,?, 'manual', ?)""",
                    (oid, event_status, description, location, g.user["id"]))
                if order["whatsapp_opt_in"]:
                    try:
                        shipping = json.loads(order["shipping_address"] or "{}")
                        phone = re.sub(r"[^0-9+]", "", shipping.get("phone") or "")
                        if re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
                            execute("""INSERT OR IGNORE INTO notification_outbox
                                (order_id,recipient,template_key,payload)
                                VALUES(?,?, 'shipment_update', ?)""",
                                (oid, phone, json.dumps({"order_no": order["order_no"],
                                 "status": event_status, "description": description,
                                 "location": location})))
                    except Exception:
                        log_action("whatsapp_queue_error", order["order_no"])
                log_action("shipment_event_added", f"order={order['order_no']};status={event_status}")
                flash("Shipment update added to the customer timeline.", "success")
        return redirect(url_for("admin.order_detail", oid=oid))
    items = query("SELECT * FROM order_items WHERE order_id=?", (oid,))
    pay = query("SELECT * FROM payments WHERE order_id=? ORDER BY id DESC", (oid,))
    events = query("SELECT * FROM shipment_events WHERE order_id=? ORDER BY id DESC", (oid,))
    addr = json.loads(order["shipping_address"] or "{}")
    return render_template("admin/order_detail.html", order=order, items=items,
                           payments=pay, events=events, address=addr, settings=all_settings())


# --------------------------------------------------------------------------- #
# Notification outbox
# --------------------------------------------------------------------------- #
@bp.route("/notifications")
@admin_required
def notifications():
    rows = query("""SELECT n.*,o.order_no,o.email FROM notification_outbox n
        JOIN orders o ON o.id=n.order_id ORDER BY n.id DESC LIMIT 200""")
    counts = {r["status"]: r["n"] for r in query(
        "SELECT status,COUNT(*) n FROM notification_outbox GROUP BY status")}
    return render_template("admin/notifications.html", notifications=rows,
                           counts=counts, settings=all_settings())


# --------------------------------------------------------------------------- #
# Customers
# --------------------------------------------------------------------------- #
@bp.route("/customers", methods=["GET", "POST"])
@admin_required
def customers():
    if request.method == "POST":
        _csrf()
        uid = request.form.get("user_id", type=int)
        action = request.form.get("action")
        if action == "toggle":
            u = query("SELECT is_active FROM users WHERE id=?", (uid,), one=True)
            if u:
                execute("UPDATE users SET is_active=? WHERE id=?", (0 if u["is_active"] else 1, uid))
        elif action == "role":
            execute("UPDATE users SET role=? WHERE id=?",
                    (request.form.get("role") if request.form.get("role") in ("admin", "customer") else "customer", uid))
        flash("Customer updated.", "success")
        return redirect(url_for("admin.customers"))
    rows = [dict(r) for r in query("""SELECT u.*,
                    (SELECT COUNT(*) FROM orders o WHERE o.user_id=u.id) orders
                    FROM users u ORDER BY u.id DESC LIMIT 300""")]
    spend = {}
    for o in query("SELECT user_id,total_cents,currency FROM orders "
                   "WHERE status IN ('paid','processing','shipped','delivered')"):
        spend[o["user_id"]] = spend.get(o["user_id"], 0) + convert_cents(
            o["total_cents"], o["currency"], display_currency())
    for r in rows:
        r["spent"] = spend.get(r["id"], 0)
    return render_template("admin/customers.html", customers=rows, settings=all_settings())


# --------------------------------------------------------------------------- #
# Customer loyalty ledger
# --------------------------------------------------------------------------- #
@bp.route("/loyalty", methods=["GET", "POST"])
@admin_required
def loyalty():
    if request.method == "POST":
        _csrf()
        email = (request.form.get("email") or "").strip().lower()
        note = (request.form.get("note") or "").strip()
        try:
            points = int(request.form.get("points") or 0)
        except (TypeError, ValueError):
            points = 0
        customer = query("SELECT id,email,role FROM users WHERE lower(email)=?", (email,), one=True)
        if not customer or customer["role"] != "customer":
            flash("Customer account not found.", "error")
        elif points == 0 or abs(points) > 1000000:
            flash("Enter a non-zero adjustment between -1,000,000 and 1,000,000 points.", "error")
        elif not note or len(note) > 240:
            flash("A reason is required (maximum 240 characters).", "error")
        else:
            balance_row = query("SELECT COALESCE(SUM(points),0) balance FROM loyalty_ledger WHERE user_id=?", (customer["id"],), one=True)
            balance = int(balance_row["balance"] or 0)
            if balance + points < 0:
                flash("Adjustment rejected: customer balance is too low.", "error")
            else:
                execute("""INSERT INTO loyalty_ledger
                    (user_id,points,entry_type,reference_key,note)
                    VALUES(?,?,'admin_adjustment',?,?)""",
                    (customer["id"], points, "admin-adjust:" + uuid.uuid4().hex, note))
                log_action("admin_loyalty_adjustment",
                           f"user:{customer['id']} email:{customer['email']} points:{points} reason:{note}")
                flash("Loyalty points adjustment saved to the audit ledger.", "success")
        return redirect(url_for("admin.loyalty"))
    search = (request.args.get("q") or "").strip()
    args = []
    where = "u.role='customer'"
    if search:
        where += " AND (u.email LIKE ? OR u.full_name LIKE ?)"
        args.extend([f"%{search}%", f"%{search}%"])
    customers = query(f"""SELECT u.id,u.full_name,u.email,
        COALESCE((SELECT SUM(l.points) FROM loyalty_ledger l WHERE l.user_id=u.id),0) balance
        FROM users u WHERE {where} ORDER BY u.id DESC LIMIT 100""", tuple(args))
    entries = query("""SELECT l.*,u.email,u.full_name FROM loyalty_ledger l
        JOIN users u ON u.id=l.user_id ORDER BY l.id DESC LIMIT 100""")
    return render_template("admin/loyalty.html", customers=customers, entries=entries,
                           search=search, settings=all_settings())

# --------------------------------------------------------------------------- #
# Coupons
# --------------------------------------------------------------------------- #
@bp.route("/coupons", methods=["GET", "POST"])
@admin_required
def coupons():
    if request.method == "POST":
        _csrf()
        code = (request.form.get("code") or "").strip().upper()
        if code:
            value = request.form.get("value", type=float) or 0
            is_pct = request.form.get("type") == "percent"
            execute("""INSERT INTO coupons(code,type,value,min_subtotal_cents,max_uses,expires_at,active)
                       VALUES(?,?,?,?,?,?,1)""",
                    (code, "percent" if is_pct else "fixed",
                     int(round(value)) if is_pct else int(round(value * 100)),
                     int(float(request.form.get("min_subtotal") or 0) * 100),
                     request.form.get("max_uses", 0, type=int),
                     (request.form.get("expires_at") or None)))
            flash("Coupon created.", "success")
        return redirect(url_for("admin.coupons"))
    rows = query("SELECT * FROM coupons ORDER BY id DESC")
    return render_template("admin/coupons.html", coupons=rows, settings=all_settings())


@bp.route("/coupons/<int:cid>/delete", methods=["POST"])
@admin_required
def coupon_delete(cid):
    _csrf()
    execute("DELETE FROM coupons WHERE id=?", (cid,))
    return redirect(url_for("admin.coupons"))


# --------------------------------------------------------------------------- #
# Shipping / tax / currency
# --------------------------------------------------------------------------- #
@bp.route("/shipping", methods=["GET", "POST"])
@admin_required
def shipping():
    if request.method == "POST":
        _csrf()
        execute("""INSERT INTO shipping_zones(name,countries,base_cents,per_item_cents,min_days,max_days,active)
                   VALUES(?,?,?,?,?,?,1)""",
                ((request.form.get("name") or "Zone").strip(),
                 (request.form.get("countries") or "").strip().upper(),
                 int(float(request.form.get("base") or 0) * 100),
                 int(float(request.form.get("per_item") or 0) * 100),
                 request.form.get("min_days", 3, type=int),
                 request.form.get("max_days", 7, type=int)))
        flash("Shipping zone added.", "success")
        return redirect(url_for("admin.shipping"))
    rows = query("SELECT * FROM shipping_zones ORDER BY id")
    return render_template("admin/shipping.html", zones=rows, settings=all_settings())


@bp.route("/shipping/<int:zid>/delete", methods=["POST"])
@admin_required
def shipping_delete(zid):
    _csrf()
    execute("DELETE FROM shipping_zones WHERE id=?", (zid,))
    return redirect(url_for("admin.shipping"))


@bp.route("/taxes", methods=["GET", "POST"])
@admin_required
def taxes():
    if request.method == "POST":
        _csrf()
        execute("INSERT INTO tax_rates(country,name,rate_pct) VALUES(?,?,?)",
                ((request.form.get("country") or "").strip().upper(),
                 (request.form.get("name") or "VAT").strip(),
                 request.form.get("rate", 0, type=float)))
        flash("Tax rate added.", "success")
        return redirect(url_for("admin.taxes"))
    rows = query("SELECT * FROM tax_rates ORDER BY country")
    return render_template("admin/taxes.html", taxes=rows, settings=all_settings())


@bp.route("/taxes/<int:tid>/delete", methods=["POST"])
@admin_required
def tax_delete(tid):
    _csrf()
    execute("DELETE FROM tax_rates WHERE id=?", (tid,))
    return redirect(url_for("admin.taxes"))


@bp.route("/currencies", methods=["GET", "POST"])
@admin_required
def currencies():
    if request.method == "POST":
        _csrf()
        code = (request.form.get("code") or "").strip().upper()
        if code:
            decimals = 0 if request.form.get("decimals") == "0" else 2
            execute("""INSERT INTO currencies(code,name,symbol,rate_to_usd,decimals,active)
                       VALUES(?,?,?,?,?,1)
                       ON CONFLICT(code) DO UPDATE SET name=excluded.name,symbol=excluded.symbol,
                       rate_to_usd=excluded.rate_to_usd,decimals=excluded.decimals""",
                    (code, (request.form.get("name") or code).strip(),
                     (request.form.get("symbol") or "$").strip(),
                     request.form.get("rate", 1.0, type=float), decimals))
            flash("Currency saved.", "success")
        return redirect(url_for("admin.currencies"))
    rows = query("SELECT * FROM currencies ORDER BY code")
    return render_template("admin/currencies.html", currencies=rows, settings=all_settings())


def _record_loyalty_refund(order, cumulative_refund):
    """Reverse earned points and restore redeemed points proportionally.

    cumulative_refund is the total confirmed refund amount in the order currency.
    This records accounting only; the actual gateway refund must already have
    been completed outside this app.
    """
    if not order or not order["user_id"] or order["payment_mode"] != "live":
        return
    total = max(0, int(order["total_cents"] or 0))
    cumulative = max(0, min(int(cumulative_refund or 0), total))
    if total <= 0:
        return
    earned_row = query("""SELECT COALESCE(SUM(points),0) points FROM loyalty_ledger
        WHERE order_id=? AND entry_type='earn'""", (order["id"],), one=True)
    earned = max(0, int(earned_row["points"] or 0))
    reversed_row = query("""SELECT COALESCE(SUM(-points),0) points FROM loyalty_ledger
        WHERE order_id=? AND entry_type='reversal'""", (order["id"],), one=True)
    already_reversed = max(0, int(reversed_row["points"] or 0))
    target_reversal = earned if cumulative >= total else (earned * cumulative // total)
    delta = max(0, target_reversal - already_reversed)
    if delta:
        execute("""INSERT OR IGNORE INTO loyalty_ledger
            (user_id,order_id,points,entry_type,reference_key,note)
            VALUES(?,?,?,'reversal',?,?)""",
            (order["user_id"], order["id"], -delta,
             f"order:{order['id']}:refund-earned:{cumulative}",
             "Earned points reversed proportionally to confirmed refund"))

    redeemed = max(0, int(order["loyalty_points_redeemed"] or 0))
    restored_row = query("""SELECT COALESCE(SUM(points),0) points FROM loyalty_ledger
        WHERE order_id=? AND entry_type='redeem_refund'""", (order["id"],), one=True)
    already_restored = max(0, int(restored_row["points"] or 0))
    target_restore = redeemed if cumulative >= total else (redeemed * cumulative // total)
    restore = max(0, target_restore - already_restored)
    if restore:
        execute("""INSERT OR IGNORE INTO loyalty_ledger
            (user_id,order_id,points,entry_type,reference_key,note)
            VALUES(?,?,?,'redeem_refund',?,?)""",
            (order["user_id"], order["id"], restore,
             f"order:{order['id']}:refund-redeem:{cumulative}",
             "Redeemed points restored proportionally to confirmed refund"))


# --------------------------------------------------------------------------- #
# Returns / reviews
# --------------------------------------------------------------------------- #
@bp.route("/returns", methods=["GET", "POST"])
@admin_required
def returns():
    if request.method == "POST":
        _csrf()
        rid = request.form.get("id", type=int)
        new = request.form.get("status")
        ret = query("SELECT * FROM returns WHERE id=?", (rid,), one=True)
        if not ret:
            abort(404)
        if new in ("requested", "approved", "rejected"):
            execute("UPDATE returns SET status=? WHERE id=?", (new, rid))
            flash("Return updated.", "success")
        elif new == "refunded":
            if ret["status"] == "refunded":
                flash("This return already has a confirmed refund record. Create a new return for another refund.", "error")
                return redirect(url_for("admin.returns"))
            order = query("SELECT * FROM orders WHERE id=?", (ret["order_id"],), one=True)
            if not order or order["payment_mode"] != "live" or order["status"] in ("pending_payment", "cancelled", "refunded"):
                flash("Only paid live orders can have a refund recorded.", "error")
                return redirect(url_for("admin.returns"))
            amount = Decimal("0")
            try:
                amount = Decimal((request.form.get("refund_amount") or "").strip())
                decimals = currency_decimals(order["currency"])
                multiplier = Decimal(10) ** decimals
                refund_minor = int((amount * multiplier).quantize(Decimal("1")))
            except (InvalidOperation, ValueError):
                refund_minor = 0
            if amount <= 0 or refund_minor <= 0:
                flash("Enter the refund amount already processed by the payment gateway.", "error")
                return redirect(url_for("admin.returns"))
            previous = query("""SELECT COALESCE(SUM(refund_amount_cents),0) amount
                FROM returns WHERE order_id=? AND status='refunded' AND id<>?""",
                (order["id"], rid), one=True)["amount"]
            if int(previous) + refund_minor > int(order["total_cents"]):
                flash("Refund total cannot exceed the amount paid for this order.", "error")
                return redirect(url_for("admin.returns"))
            execute("UPDATE returns SET status='refunded',refund_amount_cents=? WHERE id=?",
                    (refund_minor, rid))
            cumulative = int(previous) + refund_minor
            _record_loyalty_refund(order, cumulative)
            if cumulative >= int(order["total_cents"]):
                execute("UPDATE orders SET status='refunded' WHERE id=?", (order["id"],))
            flash("Refund record saved and loyalty points reconciled. Gateway payment is not issued by this action.", "success")
        return redirect(url_for("admin.returns"))
    rows = query("""SELECT r.*, o.order_no, o.total_cents, o.currency, u.email FROM returns r
                    JOIN orders o ON o.id=r.order_id JOIN users u ON u.id=r.user_id
                    ORDER BY r.id DESC""")
    return render_template("admin/returns.html", returns=rows, settings=all_settings())


@bp.route("/reviews")
@admin_required
def reviews():
    rows = query("""SELECT r.*, p.name product, p.slug, u.email FROM reviews r
                    JOIN products p ON p.id=r.product_id JOIN users u ON u.id=r.user_id
                    ORDER BY r.id DESC LIMIT 300""")
    return render_template("admin/reviews.html", reviews=rows, settings=all_settings())


@bp.route("/reviews/<int:rid>/delete", methods=["POST"])
@admin_required
def review_delete(rid):
    _csrf()
    r = query("SELECT * FROM reviews WHERE id=?", (rid,), one=True)
    execute("DELETE FROM reviews WHERE id=?", (rid,))
    if r:
        agg = query("SELECT AVG(rating) a, COUNT(*) n FROM reviews WHERE product_id=?",
                    (r["product_id"],), one=True)
        execute("UPDATE products SET rating_avg=?, rating_count=? WHERE id=?",
                (round(agg["a"] or 0, 2), agg["n"], r["product_id"]))
    return redirect(url_for("admin.reviews"))


# --------------------------------------------------------------------------- #
# Settings + card payment verification
# --------------------------------------------------------------------------- #
GENERAL_SETTING_KEYS = ["site_name", "tagline", "support_email",
                        "free_shipping_over", "default_tax_pct", "announcement",
                        "global_sale_enabled", "global_sale_pct", "global_sale_label"]
TEST_SETTING_KEYS = ["test_card_ref", "test_card_expiry", "test_card_cvv",
                     "test_mobile", "test_otp"]


def _validate_test_settings(form):
    """Validate and normalise the card verification values before saving."""
    out = {}
    card = re.sub(r"\s+", " ", (form.get("test_card_ref") or "").strip())
    card_digits = re.sub(r"\D", "", card)
    if len(card_digits) < 12 or len(card_digits) > 19:
        return None, "Card number must contain 12-19 digits."
    out["test_card_ref"] = card

    expiry = normalize_expiry(form.get("test_card_expiry"))
    if not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", expiry):
        return None, "Expiry must be a valid MM/YY date, for example 12/28."
    out["test_card_expiry"] = expiry

    cvv = re.sub(r"\D", "", form.get("test_card_cvv") or "")
    if not re.fullmatch(r"\d{3,4}", cvv):
        return None, "CVV must be 3 or 4 digits."
    out["test_card_cvv"] = cvv

    mobile = re.sub(r"[^\d+]", "", (form.get("test_mobile") or "").strip())
    if not re.fullmatch(r"\+?\d{6,20}", mobile):
        return None, "Mobile number must contain 6-20 digits, with an optional leading +."
    out["test_mobile"] = mobile

    otp = re.sub(r"\D", "", form.get("test_otp") or "")
    if not re.fullmatch(r"\d{4,8}", otp):
        return None, "OTP must be 4-8 digits."
    out["test_otp"] = otp
    return out, None


def _verify_card_credential(payload):
    """JSON check against the single card credential in settings.

    Delegates to ``checkout.verify_payment`` (never a hardcoded card list;
    nothing is stored).
    """
    from checkout import verify_payment
    ok, message = verify_payment(payload)
    if ok:
        return jsonify(status="success", message=message)
    return jsonify(status="error", message=message), 400


def _payment_settings_page():
    """Shared handler for the admin payment settings URL and its legacy alias."""
    if request.method == "POST":
        payload = request.get_json(silent=True) or request.form
        # A card-verification POST (has card_number) answers JSON using the
        # admin-configured credential; a settings POST saves settings.
        if payload.get("card_number") is not None:
            return _verify_card_credential(payload)
        _csrf()
        values, err = _validate_test_settings(request.form)
        if err:
            flash(err, "error")
            return redirect(url_for(request.endpoint))
        for key, value in values.items():
            set_setting(key, value)
        set_setting("test_payments_enabled",
                    "1" if request.form.get("test_payments_enabled") else "0")
        set_setting("test_force_success",
                    "1" if request.form.get("test_force_success") else "0")
        log_action("payment_settings", "card verification values updated")
        flash("Payment settings saved.", "success")
        return redirect(url_for(request.endpoint))

    import payments
    settings_data = all_settings()
    settings_data["test_card_expiry"] = normalize_expiry(
        settings_data.get("test_card_expiry", ""))
    return render_template(
        "admin/payment_settings.html", data=settings_data,
        recent_test_payments=_recent_test_payments(20),
        config_test=payments.test_enabled(),
        config_stripe=payments.stripe_enabled(),
        config_paypal=payments.paypal_enabled(),
        live_providers=payments.enabled_providers(),
        settings=settings_data)


@bp.route("/payment-settings", methods=["GET", "POST"], strict_slashes=False)
@admin_required
def payment_settings():
    """Canonical admin payment settings page."""
    return _payment_settings_page()


@bp.route("/payment-simulator", methods=["GET", "POST"], strict_slashes=False)
@admin_required
def payment_simulator():
    """Legacy URL kept working for saved links and existing smoke tests."""
    return _payment_settings_page()


@bp.route("/payment-settings/verify", methods=["POST"])
@admin_required
def payment_settings_verify():
    """JSON check of the admin-configured card credential."""
    _csrf()
    data = request.get_json(silent=True) or request.form
    return _verify_card_credential(data)


@bp.route("/settings", methods=["GET", "POST"])
@admin_required
def settings():
    if request.method == "POST":
        _csrf()
        for key in GENERAL_SETTING_KEYS:
            if key in request.form:
                set_setting(key, request.form.get(key))
        if "global_sale_pct" in request.form:
            try:
                pct = int(float(request.form.get("global_sale_pct") or 50))
            except (TypeError, ValueError):
                pct = 50
            set_setting("global_sale_pct", str(min(max(pct, 1), 99)))
        flash("Settings saved.", "success")
        return redirect(url_for("admin.settings"))
    import payments
    return render_template("admin/settings.html", data=all_settings(),
                           keys=GENERAL_SETTING_KEYS,
                           config_stripe=payments.stripe_enabled(),
                           config_paypal=payments.paypal_enabled(),
                           settings=all_settings())


def _import_one(norm, default_cat, force_category=None):
    slug_cat = force_category or map_category(
        norm.get("product_type"), norm.get("tags"), norm["title"], default_cat)
    cat = query("SELECT id FROM categories WHERE slug=?", (slug_cat,), one=True)
    cat_id = cat["id"] if cat else None
    exists = query("SELECT id FROM products WHERE source=? AND source_id=?",
                   (norm["source"], norm["source_id"]), one=True)
    if exists:
        return False
    slug = _unique_slug(norm.get("handle") or norm["title"])

    # Distinct supplier option values (Size / Colour / ...) for chips + facets.
    option_values = []
    seen_options = set()
    for v in norm.get("variants", []):
        for oname, oval in (v.get("options") or {}).items():
            key = (oname, oval)
            if key not in seen_options:
                seen_options.add(key)
                option_values.append(key)
    option_names = [o.get("name", "") for o in norm.get("options", []) if o.get("name")]
    if not option_names:
        ordered = []
        for oname, _oval in option_values:
            if oname not in ordered:
                ordered.append(oname)
        option_names = ordered

    specs = {"Type": norm.get("product_type") or "", "Vendor": norm["brand"],
             "Options": ", ".join(option_names)}
    by_option = {}
    for oname, oval in option_values:
        by_option.setdefault(oname, []).append(oval)
    for oname, vals in by_option.items():
        specs[oname] = ", ".join(vals)

    description = (norm.get("description") or "").strip()
    if not description:
        # Supplier body_html is sometimes empty. Build a factual summary from
        # fields the storefront actually publishes — never invent specs.
        parts = [f"{norm['brand']} — {norm['title']}."]
        if norm.get("product_type"):
            parts.append(f"Product type: {norm['product_type']}.")
        if option_names:
            parts.append("Available options: " + ", ".join(option_names) + ".")
        parts.append("Sourced from the brand's official storefront; see the specifications for published details.")
        description = " ".join(parts)
    if norm.get("stock") is not None:
        # CSV/admin feeds carry a real numeric quantity.
        stock = max(0, int(norm["stock"]))
        stock_mode = "exact"
    else:
        # Public storefront feeds expose availability (in stock / sold out),
        # not a quantity. Store an order cap, never a claimed count.
        stock = 10 if any(v["available"] for v in norm["variants"]) else 0
        stock_mode = "availability"
    pid = execute(
        """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
             base_price_cents,currency,stock,stock_mode,sku,featured,is_active,source,source_id,
             source_url,shipping_note,delivery_min_days,delivery_max_days,rating_avg,rating_count)
           VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,0,0)""",
        (slug, norm["title"][:200], norm["brand"][:120], "", cat_id, description,
         json.dumps(specs), norm["base_price_cents"], norm["currency"], stock, stock_mode,
         (norm["variants"][0]["sku"] if norm["variants"] else norm.get("sku", "")), 0, 1,
         norm["source"], norm["source_id"], norm.get("source_url", ""),
         "Ships from the brand's verified warehouse · tracked international delivery.", 3, 9))
    for i, url in enumerate(norm["images"]):
        execute("INSERT INTO product_images(product_id,url,sort) VALUES(?,?,?)", (pid, url, i))
    for v in norm["variants"]:
        opts = v.get("options") or {}
        label = " / ".join(opts.values()) if opts else (v.get("label") or "Default")
        execute("""INSERT INTO product_variants(product_id,name,value,sku,price_cents,stock)
                   VALUES(?,?,?,?,?,?)""",
                (pid, "Options", label[:80], v["sku"], v["price_cents"],
                 10 if v["available"] else 0))
    for i, (oname, oval) in enumerate(option_values):
        lowered = oname.lower()
        kind = ("size" if "size" in lowered
                else "color" if ("color" in lowered or "colour" in lowered)
                else "other")
        execute("INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind) "
                "VALUES(?,?,?,?,?)", (pid, oname[:40], oval[:60], i, kind))
    return True


@bp.route("/import", methods=["GET", "POST"])
@admin_required
def import_catalog():
    result = None
    if request.method == "POST":
        _csrf()
        mode = request.form.get("mode")
        if mode == "shopify":
            added = 0
            per_store = request.form.get("per_store", 40, type=int)
            for st in STORES:
                try:
                    prods = fetch_shopify(st["url"], max_products=per_store, max_pages=2)
                except Exception as e:
                    print("import fail", st["url"], e)
                    continue
                for n in prods:
                    n["source"] = n["source"]
                    if _import_one(n, st["default"]):
                        added += 1
            result = f"Imported {added} real products from {len(STORES)} storefronts."
            flash(result, "success")
        elif mode == "csv":
            text = ""
            f = request.files.get("csv_file")
            if f and f.filename:
                text = f.read().decode("utf-8", "replace")
            elif request.form.get("csv_text"):
                text = request.form.get("csv_text")
            rows = parse_supplier_csv(text) if text else []
            added = 0
            for r in rows:
                cat = query("SELECT id FROM categories WHERE slug=?",
                            (slugify(r.get("category") or "misc"),), one=True)
                norm = {**r, "product_type": r.get("category"), "tags": [],
                        "options": [], "handle": slugify(r["title"]),
                        "default_category": "misc"}
                if query("SELECT id FROM products WHERE source='supplier:csv' AND source_id=?",
                         (r["source_id"],), one=True):
                    continue
                if _import_one(norm, "misc"):
                    added += 1
            result = f"Imported {added} products from supplier feed."
            flash(result, "success")
        return redirect(url_for("admin.import_catalog"))
    counts = {r["source"]: r["n"] for r in query("SELECT source, COUNT(*) n FROM products GROUP BY source")}
    return render_template("admin/import.html", settings=all_settings(), stores=STORES,
                           counts=counts, result=result)
