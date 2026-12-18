"""Database layer: SQLite locally, Turso/libSQL over HTTP on Vercel.

Local default stays plain sqlite3 (zero behavior change). When TURSO_DATABASE_URL
is set, we connect with turso_serverless (pure-Python DB-API 2.0 over HTTP) so
Vercel functions get persistent storage. Keep both paths compatible.
"""
import json
import os
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

from taxonomy import ensure_taxonomy

try:
    import turso_serverless as _turso_serverless
    from turso_serverless.dbapi import IntegrityError as TursoIntegrityError
except Exception:  # optional dependency; local sqlite path never needs it
    _turso_serverless = None
    TursoIntegrityError = None

# Code catches db.IntegrityError regardless of backend.
IntegrityError = sqlite3.IntegrityError

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    full_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'customer',      -- customer | admin
    is_active INTEGER NOT NULL DEFAULT 1,
    locale TEXT NOT NULL DEFAULT 'en',
    currency TEXT NOT NULL DEFAULT 'USD',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    parent_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
        -- legacy alias; new code uses parent_category_id
    parent_category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    product_target INTEGER NOT NULL DEFAULT 0,
    icon TEXT DEFAULT 'package',
    description TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT UNIQUE NOT NULL,
    name TEXT NOT NULL,
    brand TEXT DEFAULT '',
    model TEXT DEFAULT '',
    category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
    description TEXT DEFAULT '',
    specs TEXT DEFAULT '{}',                    -- JSON object
    base_price_cents INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    stock INTEGER NOT NULL DEFAULT 0,
    stock_mode TEXT NOT NULL DEFAULT 'exact',  -- exact count | availability (supplier boolean)
    sku TEXT DEFAULT '',
    rating_avg REAL NOT NULL DEFAULT 0,
    rating_count INTEGER NOT NULL DEFAULT 0,
    featured INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 1,
    source TEXT DEFAULT 'manual',              -- manual | openfoodfacts | openbeautyfacts | openproductsfacts | supplier:<name>
    source_id TEXT DEFAULT '',
    source_url TEXT DEFAULT '',
    shipping_note TEXT DEFAULT '',
    delivery_min_days INTEGER DEFAULT 3,
    delivery_max_days INTEGER DEFAULT 7,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_products_cat ON products(category_id);
CREATE INDEX IF NOT EXISTS idx_products_active ON products(is_active);
CREATE INDEX IF NOT EXISTS idx_products_price ON products(base_price_cents);
CREATE INDEX IF NOT EXISTS idx_products_cat_active ON products(category_id, is_active);
-- Listing sort indexes: keep ORDER BY ... LIMIT fast at 29k+ products.
CREATE INDEX IF NOT EXISTS idx_products_popular ON products(is_active, rating_count DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_products_newest ON products(is_active, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_products_rating ON products(is_active, rating_avg DESC, rating_count DESC);
CREATE INDEX IF NOT EXISTS idx_products_name ON products(is_active, name);
CREATE INDEX IF NOT EXISTS idx_products_featured ON products(is_active, featured, rating_avg DESC);

CREATE TABLE IF NOT EXISTS product_images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    url TEXT NOT NULL,
    alt TEXT DEFAULT '',
    sort INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_images_product ON product_images(product_id);

CREATE TABLE IF NOT EXISTS product_variants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    name TEXT NOT NULL,                        -- e.g. "Color"
    value TEXT NOT NULL,                       -- e.g. "Black"
    sku TEXT DEFAULT '',
    price_cents INTEGER,                       -- null => inherit base price
    stock INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_variants_product ON product_variants(product_id);

-- Distinct option values per product (Size / Color / ...) derived from a
-- supplier's published options. Used for storefront chips and facets; the
-- purchasable combination itself stays in product_variants.
CREATE TABLE IF NOT EXISTS product_options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    value TEXT NOT NULL,
    sort INTEGER NOT NULL DEFAULT 0,
    kind TEXT NOT NULL DEFAULT '',                -- size | color | other
    UNIQUE(product_id, name, value)
);
CREATE INDEX IF NOT EXISTS idx_options_product ON product_options(product_id);
CREATE INDEX IF NOT EXISTS idx_options_name_value ON product_options(name, value);
CREATE INDEX IF NOT EXISTS idx_options_kind ON product_options(kind, product_id);
CREATE INDEX IF NOT EXISTS idx_options_product_kind ON product_options(product_id, kind, value);
CREATE INDEX IF NOT EXISTS idx_options_kind_value ON product_options(kind, value);

CREATE TABLE IF NOT EXISTS carts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    token TEXT UNIQUE,                         -- guest cart token
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS cart_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cart_id INTEGER NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    variant_id INTEGER REFERENCES product_variants(id) ON DELETE SET NULL,
    qty INTEGER NOT NULL DEFAULT 1,
    added_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(cart_id, product_id, variant_id)
);

CREATE TABLE IF NOT EXISTS wishlist (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(user_id, product_id)
);

CREATE TABLE IF NOT EXISTS addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    full_name TEXT NOT NULL,
    line1 TEXT NOT NULL,
    line2 TEXT DEFAULT '',
    city TEXT NOT NULL,
    state TEXT DEFAULT '',
    postal TEXT DEFAULT '',
    country TEXT NOT NULL DEFAULT 'US',
    phone TEXT DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_no TEXT UNIQUE NOT NULL,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    email TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_payment',
        -- pending_payment | paid | processing | shipped | delivered | cancelled | refunded
        -- test_paid is reserved for the test-only payment simulator
    payment_mode TEXT NOT NULL DEFAULT 'live',        -- live | test
    test_payment_status TEXT NOT NULL DEFAULT '',     -- created | otp_pending | succeeded | failed | cancelled
    test_verified_at TEXT,
    subtotal_cents INTEGER NOT NULL DEFAULT 0,
    shipping_cents INTEGER NOT NULL DEFAULT 0,
    tax_cents INTEGER NOT NULL DEFAULT 0,
    discount_cents INTEGER NOT NULL DEFAULT 0,
    sale_discount_cents INTEGER NOT NULL DEFAULT 0,    -- storewide sale snapshot
    sale_pct INTEGER NOT NULL DEFAULT 0,               -- 0 = no sale on this order
    total_cents INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    shipping_address TEXT DEFAULT '{}',        -- JSON
    shipping_zone TEXT DEFAULT '',
    tracking_no TEXT DEFAULT '',
    carrier TEXT DEFAULT '',
    coupon_code TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    paid_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);

CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
    variant_id INTEGER,
    name TEXT NOT NULL,
    variant_label TEXT DEFAULT '',
    qty INTEGER NOT NULL DEFAULT 1,
    unit_price_cents INTEGER NOT NULL DEFAULT 0,
    original_unit_price_cents INTEGER NOT NULL DEFAULT 0,  -- before storewide sale
    total_cents INTEGER NOT NULL DEFAULT 0,
    seller_id INTEGER REFERENCES seller_profiles(id) ON DELETE SET NULL,
    commission_pct REAL NOT NULL DEFAULT 0,
    seller_net_cents INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    provider TEXT NOT NULL,                    -- stripe | paypal | test
    provider_ref TEXT DEFAULT '',
    amount_cents INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    status TEXT NOT NULL DEFAULT 'created',
    raw TEXT DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    title TEXT DEFAULT '',
    body TEXT DEFAULT '',
    verified INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE(product_id, user_id)
);

CREATE TABLE IF NOT EXISTS coupons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT UNIQUE NOT NULL,
    type TEXT NOT NULL DEFAULT 'percent',      -- percent | fixed
    value INTEGER NOT NULL DEFAULT 0,          -- percent points OR cents
    min_subtotal_cents INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    times_used INTEGER NOT NULL DEFAULT 0,
    max_uses INTEGER NOT NULL DEFAULT 0,       -- 0 = unlimited
    expires_at TEXT
);

CREATE TABLE IF NOT EXISTS shipping_zones (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    countries TEXT NOT NULL DEFAULT '',        -- comma separated ISO2
    base_cents INTEGER NOT NULL DEFAULT 0,
    per_item_cents INTEGER NOT NULL DEFAULT 0,
    min_days INTEGER NOT NULL DEFAULT 3,
    max_days INTEGER NOT NULL DEFAULT 7,
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS tax_rates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    country TEXT NOT NULL,
    name TEXT NOT NULL DEFAULT 'VAT',
    rate_pct REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS currencies (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    rate_to_usd REAL NOT NULL DEFAULT 1.0,     -- 1 USD = rate units
    decimals INTEGER NOT NULL DEFAULT 2,       -- 2 = cents, 0 = whole unit (JPY)
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS returns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    reason TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'requested',  -- requested | approved | rejected | refunded
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    action TEXT NOT NULL,
    detail TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Additive marketplace tables. Existing customer/admin records remain untouched.
CREATE TABLE IF NOT EXISTS seller_profiles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    store_name TEXT NOT NULL,
    description TEXT DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    commission_pct REAL NOT NULL DEFAULT 10.0,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    reviewed_at TEXT
);
CREATE TABLE IF NOT EXISTS seller_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    seller_id INTEGER NOT NULL REFERENCES seller_profiles(id) ON DELETE CASCADE,
    order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    entry_type TEXT NOT NULL,
    amount_cents INTEGER NOT NULL DEFAULT 0,
    currency TEXT NOT NULL DEFAULT 'USD',
    note TEXT DEFAULT '',
    reference_key TEXT UNIQUE,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_seller_ledger_seller ON seller_ledger(seller_id, id DESC);
CREATE TABLE IF NOT EXISTS loyalty_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    order_id INTEGER REFERENCES orders(id) ON DELETE SET NULL,
    points INTEGER NOT NULL,
    entry_type TEXT NOT NULL,
    reference_key TEXT UNIQUE NOT NULL,
    note TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_loyalty_user ON loyalty_ledger(user_id, id DESC);
CREATE TABLE IF NOT EXISTS shipment_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    status TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    location TEXT DEFAULT '',
    source TEXT NOT NULL DEFAULT 'manual',
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_shipment_events_order ON shipment_events(order_id, id DESC);
CREATE TABLE IF NOT EXISTS notification_outbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    channel TEXT NOT NULL DEFAULT 'whatsapp',
    recipient TEXT NOT NULL,
    template_key TEXT NOT NULL,
    payload TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    attempts INTEGER NOT NULL DEFAULT 0,
    last_error TEXT DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    sent_at TEXT,
    UNIQUE(channel, order_id, template_key, recipient)
);
CREATE INDEX IF NOT EXISTS idx_notification_outbox_status ON notification_outbox(status, id);


"""


def _using_turso():
    return bool(os.environ.get("TURSO_DATABASE_URL"))


def get_db():
    if "db" not in g:
        if _using_turso():
            if _turso_serverless is None:
                raise RuntimeError("TURSO_DATABASE_URL is set but turso_serverless is not installed")
            url = os.environ["TURSO_DATABASE_URL"].strip()
            token = (os.environ.get("TURSO_AUTH_TOKEN") or "").strip() or None
            conn = _turso_serverless.connect(url, auth_token=token)
            conn.row_factory = _turso_serverless.dbapi.Row
            # PRAGMA foreign_keys is per-connection in SQLite; Turso/libsql enforces FKs.
            try:
                conn.execute("PRAGMA foreign_keys=ON")
            except Exception:
                pass
            g.db = conn
            g.db_backend = "turso"
        else:
            db_path = current_app.config["DATABASE"]
            os.makedirs(os.path.dirname(db_path), exist_ok=True)
            conn = sqlite3.connect(db_path, timeout=30)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA foreign_keys=ON")
            conn.execute("PRAGMA busy_timeout=30000")
            g.db = conn
            g.db_backend = "sqlite"
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    db = get_db()
    db.executescript(SCHEMA)
    # Lightweight migrations for databases created by earlier builds.
    cols = {r["name"] for r in db.execute("PRAGMA table_info(currencies)")}
    if "decimals" not in cols:
        db.execute("ALTER TABLE currencies ADD COLUMN decimals INTEGER NOT NULL DEFAULT 2")
    pcols = {r["name"] for r in db.execute("PRAGMA table_info(products)")}
    if "stock_mode" not in pcols:
        db.execute("ALTER TABLE products ADD COLUMN stock_mode TEXT NOT NULL DEFAULT 'exact'")
    if "seller_id" not in pcols:
        db.execute("ALTER TABLE products ADD COLUMN seller_id INTEGER REFERENCES seller_profiles(id) ON DELETE SET NULL")
    if "moderation_status" not in pcols:
        db.execute("ALTER TABLE products ADD COLUMN moderation_status TEXT NOT NULL DEFAULT 'approved'")
    ocols = {r["name"] for r in db.execute("PRAGMA table_info(orders)")}
    if "whatsapp_opt_in" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN whatsapp_opt_in INTEGER NOT NULL DEFAULT 0")
    if "payment_mode" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN payment_mode TEXT NOT NULL DEFAULT 'live'")
    if "test_payment_status" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN test_payment_status TEXT NOT NULL DEFAULT ''")
    if "test_verified_at" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN test_verified_at TEXT")
    if "sale_discount_cents" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN sale_discount_cents "
                   "INTEGER NOT NULL DEFAULT 0")
    if "sale_pct" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN sale_pct INTEGER NOT NULL DEFAULT 0")
    if "loyalty_points_redeemed" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN loyalty_points_redeemed INTEGER NOT NULL DEFAULT 0")
    if "loyalty_discount_cents" not in ocols:
        db.execute("ALTER TABLE orders ADD COLUMN loyalty_discount_cents INTEGER NOT NULL DEFAULT 0")
    rcols = {r["name"] for r in db.execute("PRAGMA table_info(returns)")}
    if "refund_amount_cents" not in rcols:
        db.execute("ALTER TABLE returns ADD COLUMN refund_amount_cents INTEGER NOT NULL DEFAULT 0")
    oicols = {r["name"] for r in db.execute("PRAGMA table_info(order_items)")}
    if "seller_id" not in oicols:
        db.execute("ALTER TABLE order_items ADD COLUMN seller_id INTEGER REFERENCES seller_profiles(id) ON DELETE SET NULL")
    if "commission_pct" not in oicols:
        db.execute("ALTER TABLE order_items ADD COLUMN commission_pct REAL NOT NULL DEFAULT 0")
    if "seller_net_cents" not in oicols:
        db.execute("ALTER TABLE order_items ADD COLUMN seller_net_cents INTEGER NOT NULL DEFAULT 0")
    slcols = {r["name"] for r in db.execute("PRAGMA table_info(seller_ledger)")}
    if "reference_key" not in slcols:
        db.execute("ALTER TABLE seller_ledger ADD COLUMN reference_key TEXT")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_seller_ledger_reference ON seller_ledger(reference_key)")
    if "original_unit_price_cents" not in oicols:
        db.execute("ALTER TABLE order_items ADD COLUMN original_unit_price_cents "
                   "INTEGER NOT NULL DEFAULT 0")
        db.execute("UPDATE order_items SET original_unit_price_cents=unit_price_cents "
                   "WHERE original_unit_price_cents=0")
    ccols = {r["name"] for r in db.execute("PRAGMA table_info(categories)")}
    if "parent_category_id" not in ccols:
        db.execute("ALTER TABLE categories ADD COLUMN parent_category_id "
                   "INTEGER REFERENCES categories(id) ON DELETE SET NULL")
    if "product_target" not in ccols:
        db.execute("ALTER TABLE categories ADD COLUMN product_target "
                   "INTEGER NOT NULL DEFAULT 0")
    optcols = {r["name"] for r in db.execute("PRAGMA table_info(product_options)")}
    if "kind" not in optcols:
        db.execute("ALTER TABLE product_options ADD COLUMN kind TEXT NOT NULL DEFAULT ''")
    db.execute("""UPDATE product_options SET kind = CASE
        WHEN lower(name) LIKE '%size%' THEN 'size'
        WHEN lower(name) LIKE '%color%' OR lower(name) LIKE '%colour%' THEN 'color'
        ELSE 'other' END WHERE kind=''""")
    db.execute("UPDATE categories SET parent_category_id=parent_id "
               "WHERE parent_category_id IS NULL AND parent_id IS NOT NULL")
    db.execute("UPDATE currencies SET decimals=0 WHERE code IN "
               "('JPY','KRW','VND','CLP','ISK','XOF','XAF','XPF','BIF','DJF','GNF','KMF','PYG','RWF','UGX','VUV')")
    ensure_taxonomy(db)
    from apparel import ensure_apparel
    ensure_apparel(db)
    db.commit()


def query(sql, args=(), one=False):
    cur = get_db().execute(sql, args)
    rows = cur.fetchall()
    cur.close()
    if one:
        return rows[0] if rows else None
    return rows


# When a batch is active, execute() no longer commits per row — the whole
# import transaction is committed once at the end. Nested batches are safe
# (the flag is restored to its previous value on exit).
_BATCHING = False


def execute(sql, args=()):
    global _BATCHING
    db = get_db()
    cur = db.execute(sql, args)
    if not _BATCHING:
        db.commit()
    last = cur.lastrowid
    cur.close()
    return last


@contextmanager
def batch():
    """Run many execute() calls in one transaction (committed on success).

    Bulk imports are 5-10x faster this way because SQLite fsyncs once per
    transaction instead of once per row. Reads inside the block see the
    not-yet-committed rows on the same connection, so dedupe lookups work.
    """
    global _BATCHING
    db = get_db()
    prev = _BATCHING
    _BATCHING = True
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        _BATCHING = prev


def rowdict(row):
    return dict(row) if row is not None else None


def load_json(val, default=None):
    if not val:
        return default if default is not None else {}
    try:
        return json.loads(val)
    except (ValueError, TypeError):
        return default if default is not None else {}
