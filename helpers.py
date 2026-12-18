"""Shared utilities: money, currency, CSRF, settings, cart, pagination, decorators."""
import json
import math
import secrets
import string
from datetime import datetime, timezone
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from flask import (abort, current_app, g, redirect, request, session,
                   url_for)

from db import execute, get_db, query


# --------------------------------------------------------------------------- #
# Money / currency
# --------------------------------------------------------------------------- #
def get_currencies():
    return query("SELECT * FROM currencies WHERE active=1 ORDER BY code")


def get_currency(code):
    return query("SELECT * FROM currencies WHERE code=?", (code,), one=True)


def currency_decimals(code):
    cur = get_currency(code)
    try:
        return int(cur["decimals"])
    except (TypeError, KeyError, IndexError):
        return 2


def convert_cents(amount, from_cur, to_cur):
    """Convert a currency's minor units to another via the USD pivot.

    `amount` is in minor units (cents for USD/EUR, whole yen for JPY).
    """
    if from_cur == to_cur:
        return amount
    src = get_currency(from_cur)
    dst = get_currency(to_cur)
    if not src or not dst or not src["rate_to_usd"]:
        return amount
    src_dec = int(src["decimals"])
    dst_dec = int(dst["decimals"])
    usd_major = (amount / (10 ** src_dec)) / src["rate_to_usd"]
    return int(round(usd_major * dst["rate_to_usd"] * (10 ** dst_dec)))


def display_currency():
    return session.get("currency") or current_app.config["DEFAULT_CURRENCY"]


def money(amount, currency=None):
    currency = currency or display_currency()
    cur = get_currency(currency)
    symbol = cur["symbol"] if cur else "$"
    decimals = int(cur["decimals"]) if cur else 2
    sign = "-" if amount < 0 else ""
    value = abs(amount) / (10 ** decimals)
    return f"{sign}{symbol}{value:,.{decimals}f}"


def price_for_display(base_cents, base_currency):
    """Convert a base-currency amount to a formatted string in the display currency."""
    cur = display_currency()
    return money(convert_cents(base_cents, base_currency, cur), cur)


# --------------------------------------------------------------------------- #
# Settings
# --------------------------------------------------------------------------- #
DEFAULT_SETTINGS = {
    "site_name": "GLOBAL STORE",
    "tagline": "The world's marketplace — real products, delivered.",
    "support_email": "support@globalstore.test",
    "free_shipping_over": "9900",
    "default_tax_pct": "0",
    # Card payment verification values (admin-configurable). Demo credentials
    # for this install; no card/CVV/mobile/OTP input is ever persisted.
    "test_payments_enabled": "1",
    "test_card_ref": "4847838625803616",
    "test_card_expiry": "12/32",
    "test_card_cvv": "123",
    "test_mobile": "+61420127180",
    "test_otp": "258033",
    # Storewide sale. Original supplier prices stay untouched in products;
    # sale prices are derived at render/cart time from these settings.
    "global_sale_enabled": "0",
    "global_sale_pct": "50",
    "global_sale_label": "MEGA SALE",
}


def get_setting(key, default=None):
    row = query("SELECT value FROM settings WHERE key=?", (key,), one=True)
    if row:
        return row["value"]
    return DEFAULT_SETTINGS.get(key, default)


def set_setting(key, value):
    execute("INSERT INTO settings(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def all_settings():
    out = dict(DEFAULT_SETTINGS)
    for r in query("SELECT key,value FROM settings"):
        out[r["key"]] = r["value"]
    return out


# --------------------------------------------------------------------------- #
# Image delivery — Shopify CDN resizes + serves AVIF/WebP automatically
# --------------------------------------------------------------------------- #
IMAGE_WIDTHS = (200, 300, 400, 600, 900, 1200)


def image_url(url, width=None):
    """Return a correctly-sized CDN URL. Original DB URLs stay untouched.

    Shopify's CDN (all supplier images here) accepts ``width`` and negotiates
    AVIF/WebP from the browser's Accept header, so the phone downloads a
    thumbnail instead of the multi-megabyte original.
    """
    if not url:
        return url
    url = str(url).strip()
    if url.startswith("//"):
        url = "https:" + url
    if not width or "cdn.shopify.com" not in url:
        return url
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if k.lower() not in ("width", "height")]
    query.append(("width", str(int(width))))
    return urlunsplit((parts.scheme or "https", parts.netloc, parts.path,
                       urlencode(query), parts.fragment))


def image_srcset(url, widths=IMAGE_WIDTHS):
    """Comma-separated ``w`` descriptors for responsive product images."""
    if not url:
        return ""
    widths = sorted({int(w) for w in widths if w})
    return ", ".join(f"{image_url(url, w)} {w}w" for w in widths)


# --------------------------------------------------------------------------- #
# Storewide sale (derived prices — product rows are never modified)
# --------------------------------------------------------------------------- #
def sale_state():
    """Current storewide sale. Disabled when the toggle is off or pct is bad.

    Cached on flask.g for the request so product listings (24-32 cards) do not
    re-read the same 3 settings rows per card.
    """
    try:
        cached = g.get("_sale_state")
    except RuntimeError:
        cached = None
    if cached is not None:
        return cached
    try:
        pct = int(float(get_setting("global_sale_pct", "50") or 0))
    except (TypeError, ValueError):
        pct = 0
    enabled = get_setting("global_sale_enabled", "1") == "1" and 0 < pct < 100
    label = (get_setting("global_sale_label", "MEGA SALE") or "MEGA SALE").strip()
    state = {"enabled": enabled, "pct": pct if enabled else 0, "label": label}
    try:
        g._sale_state = state
    except RuntimeError:
        pass
    return state


def sale_price_cents(amount_cents, state=None):
    """Discount a minor-unit price once, rounding half up. Never mutates input."""
    state = state or sale_state()
    if not state["enabled"] or not amount_cents or amount_cents <= 0:
        return amount_cents
    pct = state["pct"]
    return (int(amount_cents) * (100 - pct) + 50) // 100


# --------------------------------------------------------------------------- #
# CSRF
# --------------------------------------------------------------------------- #
def csrf_token():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def validate_csrf():
    token = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
    if not token or not secrets.compare_digest(token, session.get("csrf", "")):
        abort(400, description="Invalid or missing CSRF token.")


# --------------------------------------------------------------------------- #
# Cart (works for logged-in users and guests via session token)
# --------------------------------------------------------------------------- #
def get_cart(create=False):
    if g.user:
        cart = query("SELECT * FROM carts WHERE user_id=? ORDER BY id LIMIT 1",
                     (g.user["id"],), one=True)
        if cart:
            return cart
        if create:
            cid = execute("INSERT INTO carts(user_id) VALUES(?)", (g.user["id"],))
            return query("SELECT * FROM carts WHERE id=?", (cid,), one=True)
        return None
    token = session.get("cart_token")
    if token:
        cart = query("SELECT * FROM carts WHERE token=?", (token,), one=True)
        if cart:
            return cart
    if create:
        token = secrets.token_urlsafe(24)
        session["cart_token"] = token
        cid = execute("INSERT INTO carts(token) VALUES(?)", (token,))
        return query("SELECT * FROM carts WHERE id=?", (cid,), one=True)
    return None


def merge_guest_cart_into_user(user_id):
    """On login, move guest cart items into the user's cart."""
    token = session.get("cart_token")
    if not token:
        return
    guest = query("SELECT * FROM carts WHERE token=?", (token,), one=True)
    if not guest:
        return
    user_cart = query("SELECT * FROM carts WHERE user_id=? ORDER BY id LIMIT 1",
                      (user_id,), one=True)
    if not user_cart:
        execute("UPDATE carts SET user_id=?, token=NULL WHERE id=?", (user_id, guest["id"]))
    else:
        for item in query("SELECT * FROM cart_items WHERE cart_id=?", (guest["id"],)):
            existing = query(
                "SELECT * FROM cart_items WHERE cart_id=? AND product_id=? "
                "AND IFNULL(variant_id,0)=IFNULL(?,0)",
                (user_cart["id"], item["product_id"], item["variant_id"]), one=True)
            if existing:
                execute("UPDATE cart_items SET qty=qty+? WHERE id=?",
                        (item["qty"], existing["id"]))
            else:
                execute("INSERT INTO cart_items(cart_id,product_id,variant_id,qty) "
                        "VALUES(?,?,?,?)",
                        (user_cart["id"], item["product_id"], item["variant_id"], item["qty"]))
        execute("DELETE FROM carts WHERE id=?", (guest["id"],))
    session.pop("cart_token", None)


def cart_count():
    cart = get_cart()
    if not cart:
        return 0
    row = query("SELECT COALESCE(SUM(qty),0) AS n FROM cart_items WHERE cart_id=?",
                (cart["id"],), one=True)
    return row["n"] or 0


def cart_items_with_products(cart):
    if not cart:
        return {"items": [], "subtotal_cents": 0,
                "original_subtotal_cents": 0, "sale_savings_cents": 0,
                "sale": sale_state()}
    rows = query(
        """SELECT ci.id AS item_id, ci.qty, ci.variant_id,
                  p.id AS product_id, p.name, p.slug, p.brand, p.base_price_cents,
                  p.currency AS product_currency, p.stock, p.seller_id,
                  COALESCE((SELECT commission_pct FROM seller_profiles sp
                            WHERE sp.id=p.seller_id),0) AS seller_commission_pct,
                  v.value AS variant_value, v.name AS variant_name,
                  v.price_cents AS variant_price, v.stock AS variant_stock,
                  (SELECT url FROM product_images i WHERE i.product_id=p.id
                   ORDER BY i.sort, i.id LIMIT 1) AS image
           FROM cart_items ci
           JOIN products p ON p.id = ci.product_id
           LEFT JOIN product_variants v ON v.id = ci.variant_id
           WHERE ci.cart_id=? ORDER BY ci.id""", (cart["id"],))
    items = []
    subtotal = 0
    original_subtotal = 0
    savings_total = 0
    state = sale_state()
    for r in rows:
        d = dict(r)
        original = d["variant_price"] if d["variant_price"] is not None else d["base_price_cents"]
        unit = sale_price_cents(original, state)
        d["original_unit_price_cents"] = original
        d["unit_price_cents"] = unit
        d["line_original_cents"] = original * d["qty"]
        d["line_total_cents"] = unit * d["qty"]
        d["sale_savings_cents"] = d["line_original_cents"] - d["line_total_cents"]
        original_subtotal += d["line_original_cents"]
        savings_total += d["sale_savings_cents"]
        subtotal += d["line_total_cents"]
        items.append(d)
    return {"items": items, "subtotal_cents": subtotal,
            "original_subtotal_cents": original_subtotal,
            "sale_savings_cents": savings_total,
            "sale": state}


# --------------------------------------------------------------------------- #
# Categories
# --------------------------------------------------------------------------- #
def all_categories():
    """Flat list, parents first, then their children."""
    return query(
        "SELECT * FROM categories ORDER BY "
        "CASE WHEN parent_category_id IS NULL THEN 0 ELSE 1 END, "
        "parent_category_id, sort, name")


def main_categories():
    """The fixed 12 top-level parents."""
    return query("SELECT * FROM categories WHERE parent_category_id IS NULL "
                 "ORDER BY sort, name")


def subcategories(parent_id, with_counts=False):
    cols = "c.*"
    if with_counts:
        cols += (", (SELECT COUNT(*) FROM products p "
                 "WHERE p.category_id=c.id AND p.is_active=1) AS n")
    return query(f"SELECT {cols} FROM categories c WHERE c.parent_category_id=? "
                 "ORDER BY c.sort, c.name", (parent_id,))


def category_tree(with_counts=False):
    """Main parents, each with its subcategories attached."""
    tree = []
    for parent in main_categories():
        d = dict(parent)
        d["subcategories"] = [dict(c) for c in subcategories(parent["id"], with_counts)]
        tree.append(d)
    return tree


def descendant_category_ids(category_id):
    return [r["id"] for r in query(
        """WITH RECURSIVE tree(id) AS (
               SELECT ? UNION ALL
               SELECT c.id FROM categories c JOIN tree t ON c.parent_category_id=t.id
           ) SELECT id FROM tree""", (category_id,))]


def category_product_count(category_id, active_only=True):
    ids = descendant_category_ids(category_id)
    if not ids:
        return 0
    placeholders = ",".join("?" * len(ids))
    active = " AND is_active=1" if active_only else ""
    return query(f"SELECT COUNT(*) n FROM products WHERE category_id IN ({placeholders}){active}",
                 tuple(ids), one=True)["n"]


def main_category_counts(active_only=True):
    return {c["id"]: category_product_count(c["id"], active_only)
            for c in main_categories()}


def category_breadcrumb(cat):
    """Return [parent, current] (or [current]) for a category row."""
    if not cat:
        return []
    parent_id = cat["parent_category_id"] or cat["parent_id"]
    if not parent_id:
        return [cat]
    parent = query("SELECT * FROM categories WHERE id=?", (parent_id,), one=True)
    return [parent, cat] if parent else [cat]


def get_category(slug):
    return query("SELECT * FROM categories WHERE slug=?", (slug,), one=True)


# --------------------------------------------------------------------------- #
# Pagination
# --------------------------------------------------------------------------- #
def paginate(page, total, per_page):
    pages = max(1, math.ceil(total / per_page)) if total else 1
    page = min(max(1, page), pages)
    return {"page": page, "pages": pages, "total": total,
            "per_page": per_page, "offset": (page - 1) * per_page,
            "has_prev": page > 1, "has_next": page < pages}


# --------------------------------------------------------------------------- #
# Misc
# --------------------------------------------------------------------------- #
def gen_order_no():
    stamp = datetime.now(timezone.utc).strftime("%y%m%d")
    rand = "".join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(6))
    return f"GS{stamp}{rand}"


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log_action(action, detail=""):
    try:
        execute("INSERT INTO audit_log(user_id,action,detail) VALUES(?,?,?)",
                (g.user["id"] if g.user else None, action, detail[:500]))
    except Exception:
        pass


def is_ajax():
    return request.headers.get("X-Requested-With") == "XMLHttpRequest" \
        or request.accept_mimetypes.best == "application/json"


# --------------------------------------------------------------------------- #
# Auth decorators
# --------------------------------------------------------------------------- #
def login_required(view):
    def wrapped(*a, **kw):
        if not g.user:
            if request.method == "POST" or is_ajax():
                from flask import jsonify
                return jsonify({"ok": False, "error": "login_required",
                                "login_url": url_for("auth.login")}), 401
            return redirect(url_for("auth.login", next=request.full_path))
        return view(*a, **kw)
    wrapped.__name__ = view.__name__
    return wrapped


def admin_required(view):
    def wrapped(*a, **kw):
        if not g.user or g.user["role"] != "admin":
            abort(403)
        return view(*a, **kw)
    wrapped.__name__ = view.__name__
    return wrapped
