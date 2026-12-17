"""Shopping cart and wishlist."""
from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)

from db import execute, query
from helpers import (csrf_token, get_cart, cart_count, cart_items_with_products,
                     login_required, price_for_display, validate_csrf,
                     convert_cents, display_currency)

bp = Blueprint("cart", __name__)


@bp.route("/cart")
def view():
    cart = get_cart()
    data = cart_items_with_products(cart)
    cur = display_currency()
    for it in data["items"]:
        it["display_unit"] = price_for_display(it["unit_price_cents"], it["product_currency"])
        it["display_original_unit"] = price_for_display(
            it["original_unit_price_cents"], it["product_currency"])
        it["display_total"] = price_for_display(it["line_total_cents"], it["product_currency"])
        it["display_saving"] = price_for_display(
            it["sale_savings_cents"], it["product_currency"])
    subtotal_display = sum(
        convert_cents(it["line_total_cents"], it["product_currency"], cur)
        for it in data["items"])
    original_display = sum(
        convert_cents(it["line_original_cents"], it["product_currency"], cur)
        for it in data["items"])
    savings_display = sum(
        convert_cents(it["sale_savings_cents"], it["product_currency"], cur)
        for it in data["items"])
    return render_template("cart.html", items=data["items"],
                           subtotal_cents=subtotal_display,
                           original_subtotal_cents=original_display,
                           savings_cents=savings_display,
                           sale=data["sale"])


@bp.route("/cart/add", methods=["POST"])
def add():
    validate_csrf()
    product_id = request.form.get("product_id", type=int)
    variant_id = request.form.get("variant_id", type=int) or None
    qty = max(1, request.form.get("qty", 1, type=int))
    p = query("SELECT * FROM products WHERE id=? AND is_active=1", (product_id,), one=True)
    if not p:
        return _reply(False, "Product not found.", 404)
    variant = None
    if variant_id:
        variant = query("SELECT * FROM product_variants WHERE id=? AND product_id=?",
                        (variant_id, product_id), one=True)
        if not variant:
            return _reply(False, "Invalid variant.", 400)
    is_availability = p["stock_mode"] == "availability"
    stock = variant["stock"] if variant else p["stock"]
    if stock <= 0 and not is_availability:
        return _reply(False, "This item is out of stock.")
    if is_availability:
        stock = 10  # capped order-request quantity; supplier availability is confirmed later
    cart = get_cart(create=True)
    existing = query(
        "SELECT * FROM cart_items WHERE cart_id=? AND product_id=? "
        "AND IFNULL(variant_id,0)=IFNULL(?,0)",
        (cart["id"], product_id, variant_id), one=True)
    if existing:
        new_qty = min(stock, existing["qty"] + qty)
        execute("UPDATE cart_items SET qty=? WHERE id=?", (new_qty, existing["id"]))
    else:
        execute("INSERT INTO cart_items(cart_id,product_id,variant_id,qty) VALUES(?,?,?,?)",
                (cart["id"], product_id, variant_id, min(stock, qty)))
    return _reply(True, "Added to cart.", extra={"cart_count": cart_count()})


@bp.route("/cart/update", methods=["POST"])
def update():
    validate_csrf()
    item_id = request.form.get("item_id", type=int)
    qty = request.form.get("qty", type=int)
    cart = get_cart()
    if not cart:
        return _reply(False, "Cart is empty.", 400)
    item = query("SELECT * FROM cart_items WHERE id=? AND cart_id=?",
                 (item_id, cart["id"]), one=True)
    if not item:
        return _reply(False, "Item not found.", 404)
    if qty is None:
        return _reply(False, "Invalid quantity.", 400)
    if qty <= 0:
        execute("DELETE FROM cart_items WHERE id=?", (item_id,))
    else:
        product = query("SELECT stock,stock_mode FROM products WHERE id=?",
                        (item["product_id"],), one=True)
        stock = product["stock"]
        if item["variant_id"]:
            stock = query("SELECT stock FROM product_variants WHERE id=?",
                          (item["variant_id"],), one=True)["stock"]
        if product["stock_mode"] == "availability":
            stock = 10
        execute("UPDATE cart_items SET qty=? WHERE id=?", (min(qty, stock), item_id))
    if _wants_json():
        return jsonify({"ok": True, "cart_count": cart_count()})
    return redirect(url_for("cart.view"))


@bp.route("/cart/remove", methods=["POST"])
def remove():
    validate_csrf()
    item_id = request.form.get("item_id", type=int)
    cart = get_cart()
    if cart:
        execute("DELETE FROM cart_items WHERE id=? AND cart_id=?", (item_id, cart["id"]))
    if _wants_json():
        return jsonify({"ok": True, "cart_count": cart_count()})
    return redirect(url_for("cart.view"))


@bp.route("/wishlist")
@login_required
def wishlist():
    rows = query(
        """SELECT p.*, w.created_at AS added,
                  (SELECT url FROM product_images i WHERE i.product_id=p.id
                   ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM wishlist w JOIN products p ON p.id=w.product_id
           WHERE w.user_id=? ORDER BY w.id DESC""", (g.user["id"],))
    items = []
    for r in rows:
        d = dict(r)
        d["display_price"] = price_for_display(d["base_price_cents"], d["currency"])
        items.append(d)
    return render_template("wishlist.html", items=items)


@bp.route("/wishlist/toggle", methods=["POST"])
@login_required
def wishlist_toggle():
    validate_csrf()
    product_id = request.form.get("product_id", type=int)
    existing = query("SELECT * FROM wishlist WHERE user_id=? AND product_id=?",
                     (g.user["id"], product_id), one=True)
    if existing:
        execute("DELETE FROM wishlist WHERE id=?", (existing["id"],))
        added = False
    else:
        execute("INSERT INTO wishlist(user_id,product_id) VALUES(?,?)",
                (g.user["id"], product_id))
        added = True
    if _wants_json():
        return jsonify({"ok": True, "in_wishlist": added})
    flash("Wishlist updated.", "success")
    return redirect(request.referrer or url_for("catalog.home"))


def _reply(ok, msg, status=200, extra=None):
    if _wants_json():
        payload = {"ok": ok, "message": msg}
        if extra:
            payload.update(extra)
        return jsonify(payload), status
    flash(msg, "success" if ok else "error")
    return redirect(request.referrer or url_for("catalog.home")), status


def _wants_json():
    return (request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or request.accept_mimetypes.best == "application/json")
