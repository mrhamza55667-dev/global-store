"""Checkout, order creation, payment confirmation, order history/tracking, returns."""
import json

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, url_for)

from db import execute, query
from helpers import (all_settings, cart_items_with_products,
                     convert_cents, currency_decimals, display_currency,
                     gen_order_no, get_cart, get_setting, log_action, login_required,
                     now_iso, price_for_display, validate_csrf)
import payments
from countries import COUNTRIES

bp = Blueprint("checkout", __name__)


# --------------------------------------------------------------------------- #
# Totals
# --------------------------------------------------------------------------- #
def shipping_for(country, qty, subtotal_usd):
    zones = query("SELECT * FROM shipping_zones WHERE active=1 ORDER BY id")
    zone = None
    for z in zones:
        codes = [c.strip().upper() for c in (z["countries"] or "").split(",") if c.strip()]
        if not codes or country.upper() in codes:
            zone = z
            break
    if not zone:
        return {"name": "International", "cents": 1500, "min": 7, "max": 21}
    cents = zone["base_cents"] + zone["per_item_cents"] * max(qty - 1, 0)
    free_over = int(get_setting("free_shipping_over", "9900") or 9900)
    if subtotal_usd >= free_over:
        cents = 0
    return {"name": zone["name"], "cents": cents,
            "min": zone["min_days"], "max": zone["max_days"], "id": zone["id"]}


def tax_for(country, subtotal_usd):
    row = query("SELECT rate_pct FROM tax_rates WHERE country=?", (country.upper(),), one=True)
    rate = row["rate_pct"] if row else float(get_setting("default_tax_pct", "0") or 0)
    return int(round(subtotal_usd * rate / 100.0)), rate


def coupon_value(code, subtotal_usd):
    if not code:
        return 0, None
    c = query("SELECT * FROM coupons WHERE code=? AND active=1", (code.strip().upper(),), one=True)
    if not c:
        return 0, "Invalid coupon code."
    if c["expires_at"] and c["expires_at"] < now_iso()[:10]:
        return 0, "This coupon has expired."
    if c["max_uses"] and c["times_used"] >= c["max_uses"]:
        return 0, "This coupon has reached its usage limit."
    if subtotal_usd < c["min_subtotal_cents"]:
        return 0, f"Minimum spend {price_for_display(c['min_subtotal_cents'], 'USD')} required."
    if c["type"] == "percent":
        return int(round(subtotal_usd * c["value"] / 100.0)), None
    return min(c["value"], subtotal_usd), None


def compute(cart_data, country="US", code="", currency=None):
    """Return totals computed in order currency from USD base.

    The storewide sale is derived from untouched supplier prices and applied
    exactly once, before coupons, shipping and tax.
    """
    usd_items = []
    subtotal_usd = 0
    original_subtotal_usd = 0
    sale_usd = 0
    state = cart_data.get("sale")
    for it in cart_data["items"]:
        original_unit = it.get("original_unit_price_cents", it["unit_price_cents"])
        unit_usd = convert_cents(it["unit_price_cents"], it["product_currency"], "USD")
        original_unit_usd = convert_cents(original_unit, it["product_currency"], "USD")
        line_usd = unit_usd * it["qty"]
        original_line_usd = original_unit_usd * it["qty"]
        subtotal_usd += line_usd
        original_subtotal_usd += original_line_usd
        sale_usd += original_line_usd - line_usd
        usd_items.append((it, unit_usd, line_usd))
    qty = sum(it["qty"] for it in cart_data["items"])
    ship = shipping_for(country, qty, subtotal_usd)
    tax_usd, tax_rate = tax_for(country, subtotal_usd)
    disc_usd, coupon_err = coupon_value(code, subtotal_usd)
    total_usd = max(subtotal_usd + ship["cents"] + tax_usd - disc_usd, 0)

    cur = currency or display_currency()
    conv = lambda c: convert_cents(c, "USD", cur)
    for it, unit_usd, line_usd in usd_items:
        original_unit = it.get("original_unit_price_cents", it["unit_price_cents"])
        it["unit_display"] = conv(unit_usd)
        it["line_display"] = conv(line_usd)
        it["original_unit_display"] = conv(convert_cents(
            original_unit, it["product_currency"], "USD"))
        it["original_line_display"] = conv(convert_cents(
            original_unit, it["product_currency"], "USD") * it["qty"])
        it["savings_display"] = max(
            it["original_line_display"] - it["line_display"], 0)
    return {
        "currency": cur,
        "items": usd_items,
        "qty": qty,
        "subtotal_usd": subtotal_usd, "shipping_usd": ship["cents"],
        "tax_usd": tax_usd, "discount_usd": disc_usd, "total_usd": total_usd,
        "original_subtotal_usd": original_subtotal_usd,
        "sale_discount_usd": sale_usd,
        "sale_pct": state["pct"] if state else 0,
        "sale_label": state["label"] if state else "MEGA SALE",
        "subtotal": conv(subtotal_usd), "shipping": conv(ship["cents"]),
        "tax": conv(tax_usd), "discount": conv(disc_usd), "total": conv(total_usd),
        "original_subtotal": conv(original_subtotal_usd),
        "sale_discount": conv(sale_usd),
        "shipping_zone": ship, "tax_rate": tax_rate,
        "coupon_err": coupon_err,
    }


# --------------------------------------------------------------------------- #
# Checkout page
# --------------------------------------------------------------------------- #
@bp.route("/checkout")
@login_required
def checkout():
    cart = get_cart()
    data = cart_items_with_products(cart)
    if not data["items"]:
        flash("Your cart is empty.", "error")
        return redirect(url_for("catalog.home"))
    country = request.args.get("country", "US").upper()
    code = request.args.get("coupon", "")
    totals = compute(data, country, code)
    addresses = query("SELECT * FROM addresses WHERE user_id=? ORDER BY is_default DESC, id DESC",
                      (g.user["id"],))
    settings = all_settings()
    providers = payments.enabled_providers()
    return render_template("checkout.html", items=data["items"], totals=totals,
                           addresses=addresses, country=country, coupon=code,
                           countries=COUNTRIES,
                           providers=providers, settings=settings,
                           stripe_pk=__import__("config").config.STRIPE_PUBLISHABLE_KEY)


# --------------------------------------------------------------------------- #
# Place order
# --------------------------------------------------------------------------- #
@bp.route("/checkout/place", methods=["POST"])
@login_required
def place_order():
    validate_csrf()
    cart = get_cart()
    data = cart_items_with_products(cart)
    if not data["items"]:
        flash("Your cart is empty.", "error")
        return redirect(url_for("catalog.home"))

    f = request.form
    country = (f.get("country") or "US").upper()
    address = {
        "full_name": (f.get("full_name") or "").strip(),
        "line1": (f.get("line1") or "").strip(),
        "line2": (f.get("line2") or "").strip(),
        "city": (f.get("city") or "").strip(),
        "state": (f.get("state") or "").strip(),
        "postal": (f.get("postal") or "").strip(),
        "country": country,
        "phone": (f.get("phone") or "").strip(),
    }
    if not address["full_name"] or not address["line1"] or not address["city"]:
        flash("Please complete the shipping address.", "error")
        return redirect(url_for("checkout.checkout"))
    code = (f.get("coupon") or "").strip().upper()
    totals = compute(data, country, code)
    if totals["coupon_err"]:
        flash(totals["coupon_err"], "error")
        return redirect(url_for("checkout.checkout"))

    provider = f.get("provider") or "stripe"
    if provider not in payments.enabled_providers():
        flash("That payment method is not configured on this store yet. "
              "Add gateway API keys in .env to enable it.", "error")
        return redirect(url_for("checkout.checkout"))

    order_no = gen_order_no()
    oid = execute(
        """INSERT INTO orders(order_no,user_id,email,status,payment_mode,test_payment_status,
             subtotal_cents,shipping_cents,tax_cents,discount_cents,
             sale_discount_cents,sale_pct,total_cents,currency,
             shipping_address,shipping_zone,coupon_code)
           VALUES(?,?,?,'pending_payment','live','',?,?,?,?,?,?,?,?,?,?,?)""",
        (order_no, g.user["id"], g.user["email"],
         totals["subtotal"], totals["shipping"],
         totals["tax"], totals["discount"], totals["sale_discount"],
         totals["sale_pct"], totals["total"], totals["currency"],
         json.dumps(address), totals["shipping_zone"]["name"],
         code if totals["discount_usd"] else ""))
    for it, unit_usd, line_usd in totals["items"]:
        unit = convert_cents(unit_usd, "USD", totals["currency"])
        original_unit = it.get("original_unit_display") or unit
        execute("""INSERT INTO order_items(order_id,product_id,variant_id,name,variant_label,qty,
                     unit_price_cents,original_unit_price_cents,total_cents)
                   VALUES(?,?,?,?,?,?,?,?,?)""",
                (oid, it["product_id"], it["variant_id"], it["name"],
                 it.get("variant_value") or "", it["qty"], unit, original_unit,
                 unit * it["qty"]))
    execute("INSERT INTO payments(order_id,provider,status,amount_cents,currency) "
            "VALUES(?,?,'created',?,?)",
            (oid, provider, totals["total"], totals["currency"]))
    # Reserve immediately so the same item cannot be oversold while the
    # customer is at the gateway.
    reserve_stock(oid)
    log_action("order_create", f"{order_no} {provider} {totals['total']} {totals['currency']}")

    order = query("SELECT * FROM orders WHERE id=?", (oid,), one=True)
    items = query("SELECT * FROM order_items WHERE order_id=?", (oid,))
    item_dicts = [dict(r) for r in items]

    if provider == "stripe":
        try:
            sess = payments.create_stripe_checkout(
                order, item_dicts,
                url_for("checkout.stripe_success", order_no=order_no, _external=True),
                url_for("checkout.stripe_cancel", order_no=order_no, _external=True))
        except Exception as e:
            release_stock(oid)
            execute("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
            flash(f"Payment could not start: {e}", "error")
            return redirect(url_for("checkout.checkout"))
        execute("UPDATE payments SET provider_ref=? WHERE order_id=? AND provider='stripe'",
                (sess["id"], oid))
        return redirect(sess["url"], code=303)

    if provider == "paypal":
        try:
            data_pp, approve = payments.create_paypal_order(
                order,
                url_for("checkout.paypal_return", order_no=order_no, _external=True),
                url_for("checkout.paypal_cancel", order_no=order_no, _external=True))
        except Exception as e:
            release_stock(oid)
            execute("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
            flash(f"PayPal could not start: {e}", "error")
            return redirect(url_for("checkout.checkout"))
        execute("UPDATE payments SET provider_ref=? WHERE order_id=? AND provider='paypal'",
                (data_pp["id"], oid))
        return redirect(approve, code=303)

    abort(400)


def reserve_stock(order_id):
    items = query("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    for it in items:
        mode = query("SELECT stock_mode FROM products WHERE id=?",
                     (it["product_id"],), one=True)
        if mode and mode["stock_mode"] == "availability":
            continue  # supplier exposes availability only; no local count to decrement
        if it["variant_id"]:
            execute("UPDATE product_variants SET stock=MAX(stock-?,0) WHERE id=?",
                    (it["qty"], it["variant_id"]))
        execute("UPDATE products SET stock=MAX(stock-?,0) WHERE id=?",
                (it["qty"], it["product_id"]))


def release_stock(order_id):
    items = query("SELECT * FROM order_items WHERE order_id=?", (order_id,))
    for it in items:
        mode = query("SELECT stock_mode FROM products WHERE id=?",
                     (it["product_id"],), one=True)
        if mode and mode["stock_mode"] == "availability":
            continue
        if it["variant_id"]:
            execute("UPDATE product_variants SET stock=stock+? WHERE id=?",
                    (it["qty"], it["variant_id"]))
        execute("UPDATE products SET stock=stock+? WHERE id=?", (it["qty"], it["product_id"]))


def mark_order_paid(order_no, provider, provider_ref, raw=None):
    order = query("SELECT * FROM orders WHERE order_no=?", (order_no,), one=True)
    if not order:
        return None
    if order["status"] not in ("pending_payment",):
        return order  # idempotent
    execute("UPDATE orders SET status='paid', paid_at=? WHERE id=?", (now_iso(), order["id"]))
    execute("""UPDATE payments SET status='succeeded', provider_ref=?, raw=?
               WHERE order_id=? AND provider=?""",
            (provider_ref, json.dumps(raw or {}), order["id"], provider))
    if order["coupon_code"]:
        execute("UPDATE coupons SET times_used=times_used+1 WHERE code=?", (order["coupon_code"],))
    cart = query("SELECT * FROM carts WHERE user_id=?", (order["user_id"],), one=True)
    if cart:
        execute("DELETE FROM cart_items WHERE cart_id=?", (cart["id"],))
    log_action("order_paid", order_no)
    return order


# --------------------------------------------------------------------------- #
# Payment returns / webhooks
# --------------------------------------------------------------------------- #
def _live_paid_order(order_no):
    """Only a verified, real gateway payment can reach a success page/receipt.

    Test orders and pending/unconfirmed orders are rejected — no success screen
    may ever be shown for a payment that has not been confirmed by Stripe/PayPal.
    Owner can view their own order; admin can view any verified live order.
    """
    if g.user and g.user["role"] == "admin":
        order = query("SELECT * FROM orders WHERE order_no=? AND payment_mode='live'",
                      (order_no,), one=True)
    else:
        order = query("SELECT * FROM orders WHERE order_no=? AND user_id=? "
                      "AND payment_mode='live'",
                      (order_no, g.user["id"] if g.user else -1), one=True)
    if not order or order["status"] not in ("paid", "processing", "shipped", "delivered"):
        abort(404)
    pay = query("SELECT * FROM payments WHERE order_id=? AND provider IN ('stripe','paypal') "
                "AND status='succeeded' ORDER BY id DESC LIMIT 1", (order["id"],), one=True)
    if not pay:
        abort(404)
    return order, pay


@bp.route("/checkout/success/<order_no>")
@login_required
def payment_success(order_no):
    """Professional confirmation shown only after a verified live payment."""
    order, pay = _live_paid_order(order_no)
    items = query("SELECT * FROM order_items WHERE order_id=?", (order["id"],))
    address = json.loads(order["shipping_address"] or "{}")
    return render_template("payment_success.html", order=order, items=items,
                           address=address, payment=pay,
                           new=request.args.get("new") == "1")


@bp.route("/checkout/receipt/<order_no>")
@login_required
def payment_receipt(order_no):
    """Real payment receipt — only for verified Stripe/PayPal orders."""
    order, pay = _live_paid_order(order_no)
    items = query("SELECT * FROM order_items WHERE order_id=?", (order["id"],))
    address = json.loads(order["shipping_address"] or "{}")
    return render_template("receipt.html", order=order, items=items,
                           address=address, payment=pay,
                           new=request.args.get("new") == "1")


@bp.route("/checkout/stripe/success/<order_no>")
@login_required
def stripe_success(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND user_id=?",
                  (order_no, g.user["id"]), one=True)
    if not order:
        abort(404)
    session_id = request.args.get("session_id")
    confirmed = False
    if order["status"] == "pending_payment" and session_id and payments.stripe_enabled():
        try:
            sess = payments.retrieve_stripe_session(session_id)
            if (sess.get("payment_status") == "paid"
                    and sess.get("client_reference_id") == order_no
                    and int(sess.get("amount_total") or -1) == int(order["total_cents"])
                    and (sess.get("currency") or "").upper() == order["currency"]):
                mark_order_paid(order_no, "stripe", session_id, {"session": session_id})
                confirmed = True
            else:
                flash("Payment details did not match this order.", "error")
                return redirect(url_for("checkout.order_detail", order_no=order_no))
        except Exception as e:
            flash(f"Could not verify payment yet: {e}", "error")
            return redirect(url_for("checkout.order_detail", order_no=order_no))
    if order["payment_mode"] != "test" and order["status"] in (
            "paid", "processing", "shipped", "delivered"):
        return redirect(url_for("checkout.payment_success", order_no=order_no,
                                new=1 if confirmed else 0))
    return redirect(url_for("checkout.order_detail", order_no=order_no))


@bp.route("/checkout/stripe/cancel/<order_no>")
@login_required
def stripe_cancel(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND user_id=?",
                  (order_no, g.user["id"]), one=True)
    if order and order["status"] == "pending_payment":
        release_stock(order["id"])
        execute("UPDATE orders SET status='cancelled' WHERE id=?", (order["id"],))
    flash("Payment cancelled — your order was not charged.", "error")
    return redirect(url_for("checkout.order_detail", order_no=order_no))


@bp.route("/checkout/paypal/return/<order_no>")
@login_required
def paypal_return(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND user_id=?",
                  (order_no, g.user["id"]), one=True)
    if not order:
        abort(404)
    pp_order_id = request.args.get("token")
    confirmed = False
    if order["status"] == "pending_payment" and pp_order_id and payments.paypal_enabled():
        try:
            data = payments.capture_paypal_order(pp_order_id)
            unit = (data.get("purchase_units") or [{}])[0]
            amount = (unit.get("amount") or {})
            dec = currency_decimals(order["currency"])
            expected = f"{order['total_cents'] / (10 ** dec):.{dec}f}"
            if (data.get("status") in ("COMPLETED", "APPROVED")
                    and (unit.get("reference_id") or "") == order_no
                    and (amount.get("currency_code") or "").upper() == order["currency"]
                    and str(amount.get("value") or "") == expected):
                mark_order_paid(order_no, "paypal", pp_order_id, data)
                confirmed = True
            else:
                flash("Payment details did not match this order.", "error")
                return redirect(url_for("checkout.order_detail", order_no=order_no))
        except Exception as e:
            flash(f"Could not capture PayPal payment: {e}", "error")
            return redirect(url_for("checkout.order_detail", order_no=order_no))
    if order["payment_mode"] != "test" and order["status"] in (
            "paid", "processing", "shipped", "delivered"):
        return redirect(url_for("checkout.payment_success", order_no=order_no,
                                new=1 if confirmed else 0))
    return redirect(url_for("checkout.order_detail", order_no=order_no))


@bp.route("/checkout/paypal/cancel/<order_no>")
@login_required
def paypal_cancel(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND user_id=?",
                  (order_no, g.user["id"]), one=True)
    if order and order["status"] == "pending_payment":
        release_stock(order["id"])
        execute("UPDATE orders SET status='cancelled' WHERE id=?", (order["id"],))
    flash("Payment cancelled — your order was not charged.", "error")
    return redirect(url_for("checkout.order_detail", order_no=order_no))


@bp.route("/webhooks/stripe", methods=["POST"])
def stripe_webhook():
    payload = request.get_data()
    sig = request.headers.get("Stripe-Signature", "")
    try:
        event = payments.verify_stripe_webhook(payload, sig)
    except Exception as e:
        return jsonify({"error": f"invalid signature: {e}"}), 400
    if event is None:
        return jsonify({"error": "webhook secret not configured"}), 400
    if event["type"] == "checkout.session.completed":
        obj = event["data"]["object"]
        order_no = obj.get("client_reference_id") or (obj.get("metadata") or {}).get("order_no")
        if order_no and obj.get("payment_status") == "paid":
            order = query("SELECT * FROM orders WHERE order_no=?", (order_no,), one=True)
            if (order and int(obj.get("amount_total") or -1) == int(order["total_cents"])
                    and (obj.get("currency") or "").upper() == order["currency"]):
                mark_order_paid(order_no, "stripe", obj.get("id"), {"event": event["id"]})
            else:
                return jsonify({"error": "amount/currency mismatch"}), 400
    return jsonify({"received": True})


# --------------------------------------------------------------------------- #
# Orders
# --------------------------------------------------------------------------- #
@bp.route("/orders")
@login_required
def orders():
    rows = query("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC", (g.user["id"],))
    return render_template("orders.html", orders=rows)


@bp.route("/orders/<order_no>")
@login_required
def order_detail(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND (user_id=? OR ?='admin')",
                  (order_no, g.user["id"], g.user["role"]), one=True)
    if not order or (order["payment_mode"] == "test" and g.user["role"] != "admin"):
        abort(404)
    items = query("SELECT * FROM order_items WHERE order_id=?", (order["id"],))
    pay = query("SELECT * FROM payments WHERE order_id=? ORDER BY id DESC", (order["id"],))
    ret = query("SELECT * FROM returns WHERE order_id=? ORDER BY id DESC", (order["id"],))
    addr = json.loads(order["shipping_address"] or "{}")
    return render_template("order_detail.html", order=order, items=items,
                           payments=pay, returns=ret, address=addr)


@bp.route("/orders/<order_no>/return", methods=["POST"])
@login_required
def request_return(order_no):
    validate_csrf()
    order = query("SELECT * FROM orders WHERE order_no=? AND user_id=?",
                  (order_no, g.user["id"]), one=True)
    if not order or order["status"] not in ("paid", "processing", "shipped", "delivered"):
        abort(404)
    reason = (request.form.get("reason") or "").strip()
    if not reason:
        flash("Please describe why you want to return this order.", "error")
        return redirect(url_for("checkout.order_detail", order_no=order_no))
    execute("INSERT INTO returns(order_id,user_id,reason) VALUES(?,?,?)",
            (order["id"], g.user["id"], reason[:1000]))
    log_action("return_request", order_no)
    flash("Return request submitted. Our team will review it.", "success")
    return redirect(url_for("checkout.order_detail", order_no=order_no))
