"""Application configuration loaded from environment / .env file."""
import os
import shutil
import tempfile

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _load_dotenv(path):
    if not os.path.exists(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, val = line.partition("=")
            key, val = key.strip(), val.strip().strip('"').strip("'")
            os.environ.setdefault(key, val)


_load_dotenv(os.path.join(BASE_DIR, ".env"))


def env(key, default=""):
    return os.environ.get(key, default)


def _default_database_path():
    """SQLite path used when DATABASE_PATH is not set.

    Vercel serverless deployments get a read-only bundle and a writable /tmp.
    When TURSO_DATABASE_URL is configured the Turso backend is used instead of
    this file (db.py) — no local DB copy. Otherwise the bundled catalogue is
    copied to /tmp once per instance so the store is browsable; writes there
    are EPHEMERAL.
    """
    if os.environ.get("TURSO_DATABASE_URL"):
        return os.path.join(tempfile.gettempdir(), "global-store", "store.db")
    if not os.environ.get("VERCEL"):
        return os.path.join(BASE_DIR, "instance", "store.db")
    tmp_dir = os.path.join(tempfile.gettempdir(), "global-store")
    os.makedirs(tmp_dir, exist_ok=True)
    target = os.path.join(tmp_dir, "store.db")
    seed = os.path.join(BASE_DIR, "instance", "store.db")
    if not os.path.exists(target) and os.path.exists(seed):
        shutil.copy2(seed, target)
    return target


class Config:
    BASE_DIR = BASE_DIR
    SECRET_KEY = env("SECRET_KEY", "dev-insecure-change-me")
    DATABASE = env("DATABASE_PATH") or _default_database_path()
    # Persistent cloud DB (preferred on Vercel). When set, db.py uses Turso
    # over HTTP and DATABASE above is ignored for connections.
    TURSO_DATABASE_URL = env("TURSO_DATABASE_URL")
    TURSO_AUTH_TOKEN = env("TURSO_AUTH_TOKEN")
    BASE_URL = env("BASE_URL", "http://127.0.0.1:5000")
    DEFAULT_CURRENCY = env("DEFAULT_CURRENCY", "USD")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024
    JSON_SORT_KEYS = False

    # Bootstrap admin
    ADMIN_EMAIL = env("ADMIN_EMAIL", "admin@globalstore.test")
    ADMIN_PASSWORD = env("ADMIN_PASSWORD", "ChangeMe123!")

    # Stripe
    STRIPE_SECRET_KEY = env("STRIPE_SECRET_KEY")
    STRIPE_PUBLISHABLE_KEY = env("STRIPE_PUBLISHABLE_KEY")
    STRIPE_WEBHOOK_SECRET = env("STRIPE_WEBHOOK_SECRET")

    # PayPal
    PAYPAL_CLIENT_ID = env("PAYPAL_CLIENT_ID")
    PAYPAL_CLIENT_SECRET = env("PAYPAL_CLIENT_SECRET")
    PAYPAL_MODE = env("PAYPAL_MODE", "sandbox")

    # Supplier adapters
    AMAZON_ACCESS_KEY = env("AMAZON_ACCESS_KEY")
    AMAZON_SECRET_KEY = env("AMAZON_SECRET_KEY")
    AMAZON_PARTNER_TAG = env("AMAZON_PARTNER_TAG")
    ALIEXPRESS_APP_KEY = env("ALIEXPRESS_APP_KEY")
    ALIEXPRESS_APP_SECRET = env("ALIEXPRESS_APP_SECRET")
    CJ_API_KEY = env("CJ_API_KEY")
    SHOPIFY_STORE_URL = env("SHOPIFY_STORE_URL")


config = Config()
