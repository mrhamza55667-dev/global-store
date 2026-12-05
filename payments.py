"""Payment gateway integration — Stripe Checkout + PayPal Orders v2 (REST).

Card data is NEVER received or stored by this app: Stripe/PayPal host the
payment form. If keys are absent the gateway is reported as unconfigured and
checkout refuses to pretend success.
"""
import base64
import json

import requests
from flask import current_app

from helpers import currency_decimals, get_setting

try:
    import stripe  # type: ignore
except Exception:  # pragma: no cover
    stripe = None


# --------------------------------------------------------------------------- #
# Availability
# --------------------------------------------------------------------------- #
def stripe_enabled():
    return bool(current_app.config.get("STRIPE_SECRET_KEY")) and stripe is not None


def paypal_enabled():
    return bool(current_app.config.get("PAYPAL_CLIENT_ID")
                and current_app.config.get("PAYPAL_CLIENT_SECRET"))


def test_enabled():
    """Card verification provider availability (admin settings switch)."""
    return str(get_setting("test_payments_enabled", "1")) == "1"


def enabled_providers(include_test=False):
    """Configured payment providers.

    Live gateways appear when their API keys are present. The card
    verification provider is added when its admin setting is enabled.
    """
    out = []
    if stripe_enabled():
        out.append("stripe")
    if paypal_enabled():
        out.append("paypal")
    if include_test and test_enabled():
        out.append("test")
    return out


def provider_label(provider):
    return {"stripe": "Stripe", "paypal": "PayPal",
            "test": "ATM / Debit-Credit Card"}.get(provider, provider.title())


# --------------------------------------------------------------------------- #
# Stripe
# --------------------------------------------------------------------------- #
def create_stripe_checkout(order, items, success_url, cancel_url):
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
    line_items = []
    for it in items:
        line_items.append({
            "price_data": {
                "currency": order["currency"].lower(),
                "product_data": {
                    "name": it["name"] + (f" — {it['variant_label']}" if it.get("variant_label") else ""),
                },
                "unit_amount": it["unit_price_cents"],
            },
            "quantity": it["qty"],
        })
    # shipping + tax folded into one adjustment line; discounts use a real
    # one-off Stripe coupon so the charged total always matches the order.
    extras = order["shipping_cents"] + order["tax_cents"]
    if extras > 0:
        line_items.append({
            "price_data": {
                "currency": order["currency"].lower(),
                "product_data": {"name": "Shipping & tax"},
                "unit_amount": extras,
            },
            "quantity": 1,
        })
    discounts = None
    if order["discount_cents"] and order["discount_cents"] > 0:
        coupon = stripe.Coupon.create(
            amount_off=min(order["discount_cents"], order["total_cents"]),
            currency=order["currency"].lower(),
            duration="once",
            name=f"Discount · {order['order_no']}",
        )
        discounts = [{"coupon": coupon.id}]
    session_obj = stripe.checkout.Session.create(
        mode="payment",
        line_items=line_items,
        customer_email=order["email"],
        success_url=success_url + "?session_id={CHECKOUT_SESSION_ID}",
        cancel_url=cancel_url,
        client_reference_id=order["order_no"],
        metadata={"order_no": order["order_no"]},
        discounts=discounts,
    )
    return session_obj


def retrieve_stripe_session(session_id):
    stripe.api_key = current_app.config["STRIPE_SECRET_KEY"]
    return stripe.checkout.Session.retrieve(session_id)


def verify_stripe_webhook(payload, sig_header):
    secret = current_app.config.get("STRIPE_WEBHOOK_SECRET")
    if not secret:
        return None
    return stripe.Webhook.construct_event(payload, sig_header, secret)


# --------------------------------------------------------------------------- #
# PayPal
# --------------------------------------------------------------------------- #
def _paypal_base():
    return ("https://api-m.sandbox.paypal.com"
            if current_app.config.get("PAYPAL_MODE", "sandbox") != "live"
            else "https://api-m.paypal.com")


def _paypal_token():
    cid = current_app.config["PAYPAL_CLIENT_ID"]
    secret = current_app.config["PAYPAL_CLIENT_SECRET"]
    auth = base64.b64encode(f"{cid}:{secret}".encode()).decode()
    resp = requests.post(
        f"{_paypal_base()}/v1/oauth2/token",
        headers={"Authorization": f"Basic {auth}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "client_credentials"}, timeout=30)
    resp.raise_for_status()
    return resp.json()["access_token"]


def create_paypal_order(order, return_url, cancel_url):
    token = _paypal_token()
    dec = currency_decimals(order["currency"])
    amount_major = order["total_cents"] / (10 ** dec)
    body = {
        "intent": "CAPTURE",
        "purchase_units": [{
            "reference_id": order["order_no"],
            "description": f"GLOBAL STORE order {order['order_no']}",
            "amount": {
                "currency_code": order["currency"],
                "value": f"{amount_major:.{dec}f}",
            },
        }],
        "application_context": {
            "brand_name": "GLOBAL STORE",
            "user_action": "PAY_NOW",
            "return_url": return_url,
            "cancel_url": cancel_url,
        },
    }
    resp = requests.post(f"{_paypal_base()}/v2/checkout/orders",
                         headers={"Authorization": f"Bearer {token}",
                                  "Content-Type": "application/json"},
                         data=json.dumps(body), timeout=30)
    resp.raise_for_status()
    data = resp.json()
    approve = next((l["href"] for l in data.get("links", []) if l["rel"] == "approve"), None)
    return data, approve


def capture_paypal_order(paypal_order_id):
    token = _paypal_token()
    resp = requests.post(
        f"{_paypal_base()}/v2/checkout/orders/{paypal_order_id}/capture",
        headers={"Authorization": f"Bearer {token}",
                 "Content-Type": "application/json"}, timeout=30)
    resp.raise_for_status()
    return resp.json()
