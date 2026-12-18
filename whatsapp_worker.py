"""Send explicitly opted-in WhatsApp transactional messages from the outbox.

Run manually or from a secured scheduled worker:
    python whatsapp_worker.py

Required environment: WHATSAPP_ACCESS_TOKEN, WHATSAPP_PHONE_NUMBER_ID,
WHATSAPP_ORDER_TEMPLATE, WHATSAPP_SHIPMENT_TEMPLATE. Templates must be approved
in WhatsApp Manager. No messages are sent until all settings are present.
"""
import json
import os
import sys
import uuid

import requests
from flask import Flask

import config as app_config
from db import close_db, execute, init_db, query
from helpers import money

# Minimal worker app: do not import the storefront's global app, because its
# startup bootstrap intentionally resets some presentation settings.
app = Flask(__name__)
app.config.from_object(app_config)
app.teardown_appcontext(close_db)


def _config():
    cfg = {
        "token": os.environ.get("WHATSAPP_ACCESS_TOKEN", "").strip(),
        "phone_id": os.environ.get("WHATSAPP_PHONE_NUMBER_ID", "").strip(),
        "order_template": os.environ.get("WHATSAPP_ORDER_TEMPLATE", "").strip(),
        "shipment_template": os.environ.get("WHATSAPP_SHIPMENT_TEMPLATE", "").strip(),
        "language": os.environ.get("WHATSAPP_TEMPLATE_LANGUAGE", "en_US").strip(),
        "version": os.environ.get("WHATSAPP_API_VERSION", "v22.0").strip(),
    }
    missing = [key for key, value in cfg.items() if not value]
    if missing:
        raise RuntimeError("WhatsApp worker disabled; configure all required WhatsApp environment settings.")
    return cfg


def send_pending(limit=25):
    cfg = _config()
    sent = 0
    with app.app_context():
        init_db()
        rows = query("""SELECT * FROM notification_outbox
            WHERE channel='whatsapp' AND status='queued'
            ORDER BY id LIMIT ?""", (max(1, min(int(limit), 100)),))
        for row in rows:
            order = query("SELECT whatsapp_opt_in FROM orders WHERE id=?", (row["order_id"],), one=True)
            if not order or not order["whatsapp_opt_in"]:
                execute("UPDATE notification_outbox SET status='cancelled',last_error='Customer opt-in not present' WHERE id=?",
                        (row["id"],))
                continue
            template = (cfg["order_template"] if row["template_key"] == "order_confirmation"
                        else cfg["shipment_template"] if row["template_key"] == "shipment_update" else "")
            if not template:
                execute("UPDATE notification_outbox SET status='failed',last_error='Unknown template key' WHERE id=?",
                        (row["id"],))
                continue
            data = json.loads(row["payload"] or "{}")
            if row["template_key"] == "order_confirmation":
                params = [str(data.get("order_no", "")),
                          money(int(data.get("total_cents", 0)), data.get("currency", "USD"))]
            else:
                params = [str(data.get("order_no", "")), str(data.get("status", "")),
                          str(data.get("description", "")), str(data.get("location", ""))]
            # Claim before network I/O. Ambiguous failures are marked failed for
            # manual review rather than blindly retried and possibly duplicated.
            claim = "sending:" + uuid.uuid4().hex
            execute("""UPDATE notification_outbox
                SET status=?,attempts=attempts+1
                WHERE id=? AND status='queued'""", (claim, row["id"]))
            state = query("SELECT status FROM notification_outbox WHERE id=?",
                          (row["id"],), one=True)
            if not state or state["status"] != claim:
                continue
            body = {
                "messaging_product": "whatsapp",
                "to": row["recipient"],
                "type": "template",
                "template": {
                    "name": template,
                    "language": {"code": cfg["language"]},
                    "components": [{
                        "type": "body",
                        "parameters": [{"type": "text", "text": value} for value in params]
                    }]
                }
            }
            try:
                response = requests.post(
                    f"https://graph.facebook.com/{cfg['version']}/{cfg['phone_id']}/messages",
                    headers={"Authorization": f"Bearer {cfg['token']}",
                             "Content-Type": "application/json"},
                    json=body, timeout=20)
                response.raise_for_status()
                result = response.json()
                message_id = ((result.get("messages") or [{}])[0]).get("id", "")
                execute("""UPDATE notification_outbox SET status='sent',sent_at=datetime('now'),
                    last_error=? WHERE id=?""", (message_id[:180], row["id"]))
                sent += 1
            except Exception as exc:
                # Do not auto-retry network ambiguity; admin can inspect and
                # deliberately requeue after confirming provider delivery state.
                execute("UPDATE notification_outbox SET status='failed',last_error=? WHERE id=?",
                        (str(exc)[:500], row["id"]))
    return sent


if __name__ == "__main__":
    try:
        print(f"Sent {send_pending()} WhatsApp message(s).")
    except Exception as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
