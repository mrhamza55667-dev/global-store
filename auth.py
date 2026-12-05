"""Authentication: register, login, logout, account, addresses."""
import re
import time
from collections import defaultdict

from flask import (Blueprint, flash, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from db import execute, query
from helpers import (csrf_token, log_action, login_required,
                     merge_guest_cart_into_user)

bp = Blueprint("auth", __name__)

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# naive sliding-window rate limiter (per IP+email)
_attempts = defaultdict(list)
WINDOW = 300
MAX_FAILS = 8


def _rate_ok(key):
    now = time.time()
    _attempts[key] = [t for t in _attempts[key] if now - t < WINDOW]
    return len(_attempts[key]) < MAX_FAILS


def _rate_fail(key):
    _attempts[key].append(time.time())


@bp.route("/register", methods=["GET", "POST"])
def register():
    if g.user:
        return redirect(url_for("catalog.home"))
    if request.method == "POST":
        from helpers import validate_csrf
        validate_csrf()
        email = (request.form.get("email") or "").strip().lower()
        name = (request.form.get("full_name") or "").strip()
        password = request.form.get("password") or ""
        errors = []
        if not name or len(name) < 2:
            errors.append("Please enter your full name.")
        if not EMAIL_RE.match(email):
            errors.append("Enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must be at least 8 characters.")
        if query("SELECT id FROM users WHERE email=?", (email,), one=True):
            errors.append("An account with this email already exists.")
        if errors:
            for e in errors:
                flash(e, "error")
            return render_template("auth/register.html", form=request.form), 400
        uid = execute(
            "INSERT INTO users(email,password_hash,full_name,role) VALUES(?,?,?,'customer')",
            (email, generate_password_hash(password), name))
        merge_guest_cart_into_user(uid)
        session.clear()
        session["user_id"] = uid
        log_action("register", email)
        flash("Welcome to GLOBAL STORE!", "success")
        return redirect(url_for("catalog.home"))
    return render_template("auth/register.html", form={})


@bp.route("/login", methods=["GET", "POST"])
def login():
    if g.user:
        return redirect(url_for("catalog.home"))
    if request.method == "POST":
        from helpers import validate_csrf
        validate_csrf()
        email = (request.form.get("email") or "").strip().lower()
        password = request.form.get("password") or ""
        key = f"{request.remote_addr}:{email}"
        if not _rate_ok(key):
            flash("Too many attempts. Please try again in a few minutes.", "error")
            return render_template("auth/login.html", form=request.form), 429
        user = query("SELECT * FROM users WHERE email=?", (email,), one=True)
        if not user or not check_password_hash(user["password_hash"], password):
            _rate_fail(key)
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html", form=request.form), 401
        if not user["is_active"]:
            flash("This account is disabled.", "error")
            return render_template("auth/login.html", form=request.form), 403
        merge_guest_cart_into_user(user["id"])
        session.clear()
        session["user_id"] = user["id"]
        log_action("login", email)
        nxt = request.args.get("next") or request.form.get("next")
        if nxt and nxt.startswith("/"):
            return redirect(nxt)
        return redirect(url_for("admin.dashboard") if user["role"] == "admin"
                        else url_for("catalog.home"))
    return render_template("auth/login.html", form={})


@bp.route("/logout", methods=["POST", "GET"])
def logout():
    log_action("logout")
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("catalog.home"))


@bp.route("/account")
@login_required
def account():
    from helpers import all_settings
    orders = query("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC LIMIT 20",
                   (g.user["id"],))
    addresses = query("SELECT * FROM addresses WHERE user_id=? ORDER BY is_default DESC, id DESC",
                      (g.user["id"],))
    return render_template("account/index.html", orders=orders, addresses=addresses,
                           settings=all_settings())


@bp.route("/account/profile", methods=["POST"])
@login_required
def update_profile():
    from helpers import validate_csrf
    validate_csrf()
    name = (request.form.get("full_name") or "").strip()
    currency = request.form.get("currency")
    locale = request.form.get("locale")
    if name:
        execute("UPDATE users SET full_name=? WHERE id=?", (name, g.user["id"]))
    if currency and query("SELECT code FROM currencies WHERE code=?", (currency,), one=True):
        execute("UPDATE users SET currency=? WHERE id=?", (currency, g.user["id"]))
        session["currency"] = currency
    if locale:
        execute("UPDATE users SET locale=? WHERE id=?", (locale, g.user["id"]))
    flash("Profile updated.", "success")
    return redirect(url_for("auth.account"))


@bp.route("/account/password", methods=["POST"])
@login_required
def change_password():
    from helpers import validate_csrf
    validate_csrf()
    current = request.form.get("current_password") or ""
    new = request.form.get("new_password") or ""
    if not check_password_hash(g.user["password_hash"], current):
        flash("Current password is incorrect.", "error")
    elif len(new) < 8:
        flash("New password must be at least 8 characters.", "error")
    else:
        execute("UPDATE users SET password_hash=? WHERE id=?",
                (generate_password_hash(new), g.user["id"]))
        log_action("password_change")
        flash("Password changed.", "success")
    return redirect(url_for("auth.account"))


@bp.route("/account/address", methods=["POST"])
@login_required
def add_address():
    from helpers import validate_csrf
    validate_csrf()
    f = request.form
    required = ["full_name", "line1", "city", "country"]
    if any(not (f.get(k) or "").strip() for k in required):
        flash("Please fill in name, address, city and country.", "error")
        return redirect(url_for("auth.account"))
    execute("""INSERT INTO addresses(user_id,full_name,line1,line2,city,state,postal,country,phone,is_default)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (g.user["id"], f.get("full_name"), f.get("line1"), f.get("line2", ""),
             f.get("city"), f.get("state", ""), f.get("postal", ""),
             f.get("country"), f.get("phone", ""), 0))
    flash("Address saved.", "success")
    return redirect(url_for("auth.account"))
