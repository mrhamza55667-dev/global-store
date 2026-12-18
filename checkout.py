"""Checkout, order creation, payment confirmation, order history/tracking, returns."""
import hmac
import json
import re
import time

from flask import (Blueprint, abort, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)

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


def compute(cart_data, country="US", code="", currency=None, loyalty_points=0):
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
    # One point is one US cent. Redemption is capped at 50% of item subtotal.
    redeem_points = max(0, min(int(loyalty_points or 0), subtotal_usd // 2))
    loyalty_usd = redeem_points
    total_usd = max(subtotal_usd + ship["cents"] + tax_usd - disc_usd - loyalty_usd, 0)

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
        "tax_usd": tax_usd, "discount_usd": disc_usd, "loyalty_discount_usd": loyalty_usd,
        "loyalty_points": redeem_points, "total_usd": total_usd,
        "original_subtotal_usd": original_subtotal_usd,
        "sale_discount_usd": sale_usd,
        "sale_pct": state["pct"] if state else 0,
        "sale_label": state["label"] if state else "MEGA SALE",
        "subtotal": conv(subtotal_usd), "shipping": conv(ship["cents"]),
        "tax": conv(tax_usd), "discount": conv(disc_usd),
        "loyalty_discount": conv(loyalty_usd), "total": conv(total_usd),
        "original_subtotal": conv(original_subtotal_usd),
        "sale_discount": conv(sale_usd),
        "shipping_zone": ship, "tax_rate": tax_rate,
        "coupon_err": coupon_err,
    }


def _loyalty_balance(user_id):
    row = query("SELECT COALESCE(SUM(points),0) points FROM loyalty_ledger WHERE user_id=?",
                (user_id,), one=True)
    return max(0, int(row["points"] or 0))


def _release_redeemed_points(order_id, note="Unpaid order cancelled"):
    order = query("SELECT user_id,loyalty_points_redeemed FROM orders WHERE id=?",
                  (order_id,), one=True)
    if not order or not order["user_id"] or int(order["loyalty_points_redeemed"] or 0) <= 0:
        return
    execute("""INSERT OR IGNORE INTO loyalty_ledger
        (user_id,order_id,points,entry_type,reference_key,note)
        VALUES(?,?,?,'release',?,?)""",
        (order["user_id"], order_id, int(order["loyalty_points_redeemed"]),
         f"order:{order_id}:redeem-release", note))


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
    balance = _loyalty_balance(g.user["id"])
    redeem = request.args.get("redeem") == "1"
    totals = compute(data, country, code, loyalty_points=balance if redeem else 0)
    addresses = query("SELECT * FROM addresses WHERE user_id=? ORDER BY is_default DESC, id DESC",
                      (g.user["id"],))
    settings = all_settings()
    providers = payments.enabled_providers(include_test=True)
    return render_template("checkout.html", items=data["items"], totals=totals,
                           addresses=addresses, country=country, coupon=code,
                           countries=COUNTRIES,
                           providers=providers, settings=settings,
                           stripe_pk=__import__("config").config.STRIPE_PUBLISHABLE_KEY,
                           loyalty_points=balance, redeem=redeem)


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
    redeem = f.get("redeem_points") == "1"
    available_points = _loyalty_balance(g.user["id"])
    totals = compute(data, country, code,
                     loyalty_points=available_points if redeem else 0)
    if totals["coupon_err"]:
        flash(totals["coupon_err"], "error")
        return redirect(url_for("checkout.checkout"))

    provider = f.get("provider") or "stripe"
    if provider not in payments.enabled_providers(include_test=True):
        flash("That payment method is not configured on this store yet. "
              "Add gateway API keys in .env to enable it.", "error")
        return redirect(url_for("checkout.checkout"))

    is_test = provider == "test"
    if is_test and totals["loyalty_points"]:
        flash("Loyalty redemption is available on live payments only.", "error")
        return redirect(url_for("checkout.checkout"))
    order_no = gen_order_no()
    oid = execute(
        """INSERT INTO orders(order_no,user_id,email,status,payment_mode,test_payment_status,
             subtotal_cents,shipping_cents,tax_cents,discount_cents,
             sale_discount_cents,sale_pct,total_cents,currency,
             shipping_address,shipping_zone,coupon_code,whatsapp_opt_in,
             loyalty_points_redeemed,loyalty_discount_cents)
           VALUES(?,?,?,'pending_payment',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (order_no, g.user["id"], g.user["email"], "test" if is_test else "live",
         "created" if is_test else "", totals["subtotal"], totals["shipping"],
         totals["tax"], totals["discount"], totals["sale_discount"],
         totals["sale_pct"], totals["total"], totals["currency"],
         json.dumps(address), totals["shipping_zone"]["name"],
         code if totals["discount_usd"] else "",
         1 if f.get("whatsapp_opt_in") == "1" else 0,
         totals["loyalty_points"], totals["loyalty_discount"]))
    if totals["loyalty_points"]:
        # Atomic conditional insert: simultaneous checkout requests cannot
        # spend the same points balance twice.
        reference = f"order:{oid}:redeem"
        execute("""INSERT OR IGNORE INTO loyalty_ledger
            (user_id,order_id,points,entry_type,reference_key,note)
            SELECT ?,?,?,'redeem',?,'Points redeemed at checkout'
            WHERE COALESCE((SELECT SUM(points) FROM loyalty_ledger WHERE user_id=?),0) >= ?""",
            (g.user["id"], oid, -totals["loyalty_points"], reference,
             g.user["id"], totals["loyalty_points"]))
        debit = query("SELECT id FROM loyalty_ledger WHERE reference_key=?",
                      (reference,), one=True)
        if not debit:
            execute("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
            flash("Your points balance changed. Please try checkout again.", "error")
            return redirect(url_for("checkout.checkout"))

    for it, unit_usd, line_usd in totals["items"]:
        unit = convert_cents(unit_usd, "USD", totals["currency"])
        original_unit = it.get("original_unit_display") or unit
        seller_id = it.get("seller_id")
        commission_pct = float(it.get("seller_commission_pct") or 0) if seller_id else 0.0
        line_total = unit * it["qty"]
        commission_cents = int(round(line_total * commission_pct / 100)) if seller_id else 0
        seller_net = max(0, line_total - commission_cents) if seller_id else 0
        execute("""INSERT INTO order_items(order_id,product_id,variant_id,name,variant_label,qty,
                     unit_price_cents,original_unit_price_cents,total_cents,seller_id,
                     commission_pct,seller_net_cents)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (oid, it["product_id"], it["variant_id"], it["name"],
                 it.get("variant_value") or "", it["qty"], unit, original_unit,
                 line_total, seller_id, commission_pct, seller_net))
    execute("INSERT INTO payments(order_id,provider,status,amount_cents,currency) "
            "VALUES(?,?,'created',?,?)",
            (oid, provider, totals["total"], totals["currency"]))
    # Card verification orders never touch real inventory. Live orders reserve
    # immediately so the same item cannot be oversold while the customer is at
    # the gateway.
    if not is_test:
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
            _release_redeemed_points(oid, "Payment session could not be started") 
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
            _release_redeemed_points(oid, "PayPal payment session could not be started")
            execute("UPDATE orders SET status='cancelled' WHERE id=?", (oid,))
            flash(f"PayPal could not start: {e}", "error")
            return redirect(url_for("checkout.checkout"))
        execute("UPDATE payments SET provider_ref=? WHERE order_id=? AND provider='paypal'",
                (data_pp["id"], oid))
        return redirect(approve, code=303)

    if is_test:
        return redirect(url_for("checkout.test_payment", order_no=order_no), code=303)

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


# --------------------------------------------------------------------------- #
# Card payment verification (admin-configurable credentials)
# --------------------------------------------------------------------------- #
TEST_MAX_OTP_ATTEMPTS = 5


def _digits(value):
    return re.sub(r"\D", "", value or "")


def normalize_expiry(value):
    """Canonical MM/YY from 12/28, 12 28, 1228 or 12-28 input."""
    raw = (value or "").strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 4:
        return f"{digits[:2]}/{digits[2:]}"
    return raw.upper()


def _card_key(value):
    return re.sub(r"[\s-]+", "", (value or "")).lower()


def _test_config():
    return {
        "card_ref": _digits(get_setting("test_card_ref", "4847838625803616")),
        "expiry": normalize_expiry(get_setting("test_card_expiry", "12/32")),
        "cvv": _digits(get_setting("test_card_cvv", "123")),
        "mobile": _digits(get_setting("test_mobile", "+61420127180")),
        "otp": _digits(get_setting("test_otp", "258033")),
    }


def _test_field_errors(data):
    """Validate card fields against the admin-configured values.

    Returns a dict of field -> clear message. OTP is a separate step. Accepts
    both checkout-form keys (card_expiry/card_cvv/mobile) and JSON keys
    (expiry/cvv/phone). Values are compared in memory only.
    """
    def pick(*keys):
        for key in keys:
            value = data.get(key) if hasattr(data, "get") else None
            if value not in (None, ""):
                return value
        return ""

    cfg = _test_config()
    errors = {}
    card = _digits(pick("card_number", "card"))
    expiry = normalize_expiry(pick("expiry", "card_expiry"))
    cvv = _digits(pick("cvv", "card_cvv"))
    mobile = _digits(pick("phone", "mobile"))

    if card != cfg["card_ref"]:
        errors["card_number"] = "Card number does not match."
    if not re.fullmatch(r"(0[1-9]|1[0-2])/\d{2}", expiry):
        errors["card_expiry"] = "Expiry must be a valid MM/YY date, for example 12/28."
    elif expiry != cfg["expiry"]:
        errors["card_expiry"] = "Expiry does not match."
    if cvv != cfg["cvv"]:
        errors["card_cvv"] = "CVV does not match."
    if mobile != cfg["mobile"]:
        errors["mobile"] = "Mobile number does not match."
    return errors


def _otp_matches(value):
    return hmac.compare_digest(_digits(value), _test_config()["otp"])


def verify_payment(data):
    """Check the single card credential saved by the admin.

    Returns ``(ok, message)``. Uses the same field validation as the checkout
    card flow, so the JSON route and the card -> OTP flow always agree.
    Expected values come from the admin settings, never a hardcoded tuple.
    """
    card = _digits(data.get("card_number", ""))
    otp = _digits(data.get("otp", ""))

    # Optional force-success switch, OFF by default (admin settings page).
    if get_setting("test_force_success", "0") == "1" and card and otp:
        return True, "Payment Successful"

    if _test_field_errors(data) or not otp or not _otp_matches(otp):
        return False, "Payment Failed"
    return True, "Payment Successful"


def _test_order(order_no):
    order = query("SELECT * FROM orders WHERE order_no=? AND payment_mode='test'",
                  (order_no,), one=True)
    if not order:
        abort(404)
    return order


TEST_MESSAGES = {
    "success": "Payment Successful",
    "failed": "Payment Failed",
}


def _test_render(order, stage="card", state="card", errors=None, attempts_left=None):
    items = query("SELECT * FROM order_items WHERE order_id=?", (order["id"],))
    address = json.loads(order["shipping_address"] or "{}")
    payments_rows = query("SELECT * FROM payments WHERE order_id=? ORDER BY id DESC",
                          (order["id"],))
    cfg = _test_config()
    return render_template(
        "test_payment.html", order=order, items=items, address=address,
        payments=payments_rows, stage=stage, state=state, errors=errors or {},
        attempts_left=attempts_left, test_msgs=TEST_MESSAGES,
        mobile_last4=cfg["mobile"][-4:],
        max_attempts=TEST_MAX_OTP_ATTEMPTS)


@bp.route("/checkout/test/<order_no>", methods=["GET", "POST"])
@login_required
def test_payment(order_no):
    order = _test_order(order_no)
    if order["status"] == "test_paid":
        return redirect(url_for("checkout.test_receipt", order_no=order_no))
    if order["status"] == "cancelled":
        flash("This payment was cancelled. No charge was made.", "error")
        return redirect(url_for("checkout.order_detail", order_no=order_no))

    # A verified card can only continue to OTP from the same session.
    tp = session.get("testpay") or {}
    in_otp = tp.get("order_no") == order_no and tp.get("stage") == "otp"

    if request.args.get("restart") or request.args.get("change"):
        session.pop("testpay", None)
        execute("UPDATE orders SET test_payment_status='created' WHERE id=?", (order["id"],))
        return redirect(url_for("checkout.test_payment", order_no=order_no))

    if in_otp and request.method == "GET" and not request.args.get("failed"):
        return redirect(url_for("checkout.test_otp", order_no=order_no))

    errors = {}
    stage = "card"
    state = "failed" if request.args.get("failed") else "card"

    if request.method == "POST":
        validate_csrf()
        errors = _test_field_errors(request.form)

        # The submitted values are compared in memory and then discarded. No
        # card number, CVV, PIN, mobile OTP or full mobile number is persisted.
        if errors:
            execute("UPDATE orders SET test_payment_status='failed' WHERE id=?",
                    (order["id"],))
            execute("UPDATE payments SET status='test_failed' WHERE order_id=? AND provider='test'",
                    (order["id"],))
            return _test_render(order, stage="card", state="failed", errors=errors)

        session["testpay"] = {
            "order_no": order_no,
            "stage": "otp",
            "attempts": 0,
            "expires": int(time.time()) + 900,
        }
        execute("UPDATE orders SET test_payment_status='otp_pending' WHERE id=?",
                (order["id"],))
        execute("UPDATE payments SET status='test_otp_pending' WHERE order_id=? AND provider='test'",
                (order["id"],))
        return redirect(url_for("checkout.test_otp", order_no=order_no))

    return _test_render(order, stage=stage, state=state)


@bp.route("/checkout/test/<order_no>/otp", methods=["GET", "POST"])
@login_required
def test_otp(order_no):
    order = _test_order(order_no)
    if order["status"] == "test_paid":
        return redirect(url_for("checkout.test_receipt", order_no=order_no))
    if order["status"] == "cancelled":
        flash("This payment was cancelled. No charge was made.", "error")
        return redirect(url_for("checkout.order_detail", order_no=order_no))

    tp = session.get("testpay") or {}
    if (tp.get("order_no") != order_no or tp.get("stage") != "otp"
            or int(tp.get("expires", 0)) < int(time.time())):
        session.pop("testpay", None)
        flash("Verify the card first to receive the OTP screen.", "error")
        return redirect(url_for("checkout.test_payment", order_no=order_no))

    errors = {}
    attempts = int(tp.get("attempts", 0))

    if request.method == "POST":
        validate_csrf()
        otp = _digits(request.form.get("otp", ""))
        if not _otp_matches(otp):
            attempts += 1
            execute("UPDATE orders SET test_payment_status='failed' WHERE id=?",
                    (order["id"],))
            execute("UPDATE payments SET status='test_failed' WHERE order_id=? AND provider='test'",
                    (order["id"],))
            if attempts >= TEST_MAX_OTP_ATTEMPTS:
                session.pop("testpay", None)
                flash("Too many incorrect OTP attempts. Start the card payment again.",
                      "error")
                return redirect(url_for("checkout.test_payment", order_no=order_no,
                                        failed=1))
            tp["attempts"] = attempts
            session["testpay"] = tp
            errors["otp"] = (f"Incorrect OTP. "
                             f"{TEST_MAX_OTP_ATTEMPTS - attempts} attempt(s) left.")
            return _test_render(order, stage="otp", state="failed", errors=errors,
                                attempts_left=TEST_MAX_OTP_ATTEMPTS - attempts)

        mark_order_test_paid(order_no)
        session.pop("testpay", None)
        return redirect(url_for("checkout.test_receipt", order_no=order_no, new=1))

    return _test_render(order, stage="otp", state="otp",
                        attempts_left=TEST_MAX_OTP_ATTEMPTS - attempts)


def mark_order_test_paid(order_no):
    """Confirm a card-verification order. Never marks a live order paid."""
    order = query("SELECT * FROM orders WHERE order_no=?", (order_no,), one=True)
    if not order or order["payment_mode"] != "test":
        return None
    if order["status"] == "test_paid":
        return order
    if order["status"] != "pending_payment":
        return None
    verified_at = now_iso()
    execute("""UPDATE orders SET status='test_paid', test_payment_status='succeeded',
               test_verified_at=? WHERE id=?""", (verified_at, order["id"]))
    execute("""UPDATE payments SET status='test_succeeded', provider_ref=?, raw=?
               WHERE order_id=? AND provider='test'""",
            (f"SIM-{order_no}", json.dumps({"mode": "test", "verified": True}),
             order["id"]))
    # A card-verification order must not consume a coupon or decrement stock.
    cart = query("SELECT * FROM carts WHERE user_id=?", (order["user_id"],), one=True)
    if cart:
        execute("DELETE FROM cart_items WHERE cart_id=?", (cart["id"],))
    log_action("order_test_paid", order_no)
    return order


@bp.route("/checkout/test/<order_no>/cancel", methods=["POST"])
@login_required
def test_cancel(order_no):
    validate_csrf()
    order = _test_order(order_no)
    if order["status"] == "test_paid":
        flash("This payment is already verified and cannot be cancelled.", "error")
        return redirect(url_for("checkout.order_detail", order_no=order_no))
    if order["status"] == "pending_payment":
        execute("UPDATE orders SET status='cancelled', test_payment_status='cancelled' "
                "WHERE id=?", (order["id"],))
        execute("UPDATE payments SET status='test_cancelled' "
                "WHERE order_id=? AND provider='test'", (order["id"],))
    session.pop("testpay", None)
    flash("Card payment cancelled. No charge was made.", "success")
    return redirect(url_for("checkout.order_detail", order_no=order_no))


@bp.route("/checkout/test/<order_no>/receipt")
@login_required
def test_receipt(order_no):
    order = _test_order(order_no)
    if order["status"] != "test_paid":
        flash("This payment has not been verified yet.", "error")
        return redirect(url_for("checkout.test_payment", order_no=order_no))
    items = query("SELECT * FROM order_items WHERE order_id=?", (order["id"],))
    address = json.loads(order["shipping_address"] or "{}")
    return render_template("test_receipt.html", order=order, items=items,
                           address=address, new=request.args.get("new") == "1",
                           messages=TEST_MESSAGES)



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
    # Reward points are issued only after a verified live gateway payment.
    # 1 point per whole USD spent; the unique reference prevents duplicates.
    if order["payment_mode"] == "live" and order["whatsapp_opt_in"]:
        # Queue only with explicit checkout consent and an E.164 phone number.
        # Sending is a separate worker and remains disabled until Cloud API secrets
        # and approved templates are configured.
        try:
            shipping = json.loads(order["shipping_address"] or "{}")
            phone = re.sub(r"[^0-9+]", "", shipping.get("phone") or "")
            if re.fullmatch(r"\+[1-9][0-9]{7,14}", phone):
                execute("""INSERT OR IGNORE INTO notification_outbox
                    (order_id,recipient,template_key,payload)
                    VALUES(?,?, 'order_confirmation', ?)""",
                    (order["id"], phone, json.dumps({
                        "order_no": order["order_no"], "total_cents": order["total_cents"],
                        "currency": order["currency"]})))
        except Exception:
            log_action("whatsapp_queue_error", order_no)
    if order["payment_mode"] == "live":
        # Credit seller balances only after the gateway has verified payment.
        # Per-order/seller references make webhook retries idempotent.
        seller_rows = query("""SELECT seller_id, SUM(seller_net_cents) AS net_cents
            FROM order_items WHERE order_id=? AND seller_id IS NOT NULL
            GROUP BY seller_id""", (order["id"],))
        for seller_row in seller_rows:
            if seller_row["net_cents"] > 0:
                execute("""INSERT OR IGNORE INTO seller_ledger
                    (seller_id,order_id,entry_type,amount_cents,currency,note,reference_key)
                    VALUES(?,?,'sale',?,?,? ,?)""",
                    (seller_row["seller_id"], order["id"], seller_row["net_cents"],
                     order["currency"], "Seller net sale after platform commission",
                     f"order:{order['id']}:seller:{seller_row['seller_id']}:sale"))
    if order["user_id"] and order["payment_mode"] == "live":
        from helpers import convert_cents
        usd_total = convert_cents(order["total_cents"], order["currency"], "USD")
        points = max(0, int(usd_total) // 100)
        if points:
            execute("""INSERT OR IGNORE INTO loyalty_ledger
                (user_id,order_id,points,entry_type,reference_key,note)
                VALUES(?,?,?,'earn',?,'Verified live order reward')""",
                (order["user_id"], order["id"], points, f"order:{order['id']}:earn"))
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
        _release_redeemed_points(order["id"])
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
        _release_redeemed_points(order["id"])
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
    events = query("SELECT * FROM shipment_events WHERE order_id=? ORDER BY id DESC", (order["id"],))
    addr = json.loads(order["shipping_address"] or "{}")
    return render_template("order_detail.html", order=order, items=items,
                           payments=pay, returns=ret, events=events, address=addr)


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
