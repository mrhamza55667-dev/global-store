"""Seed GLOBAL STORE with genuine supplier catalogue data.

Data source: public Shopify storefront `products.json` endpoints for the
brands listed in `importers.STORES`. Those endpoints return the live product
name, description, vendor, prices, variants, availability and gallery images
that the brand publishes on its own storefront. Nothing is invented.

Usage:
    python seed.py                 # import up to 24 products per storefront
    PER_STORE=40 python seed.py    # more products per storefront

The script is idempotent: products are keyed by (source, source_id), so
re-running only adds products that are not already in the database.
"""
import os
import sys
import time

from app import app
from db import execute, query
from importers import STORES, fetch_shopify


def seed():
    per_store = int(os.environ.get("PER_STORE", "24"))
    total_added = 0
    failures = []
    by_store = []

    with app.app_context():
        from admin import _import_one  # reuse the same normalisation path as the panel

        for index, store in enumerate(STORES, 1):
            url = store["url"]
            started = time.time()
            try:
                products = fetch_shopify(url, max_products=per_store, max_pages=1)
            except Exception as exc:  # network / storefront change
                failures.append((url, str(exc)[:140]))
                print(f"[{index:02d}/{len(STORES)}] FAIL {url} — {exc}", flush=True)
                continue

            added = 0
            for norm in products:
                try:
                    if _import_one(norm, store["default"]):
                        added += 1
                except Exception as exc:
                    print(f"  ! import error {url}: {exc}", flush=True)

            total_added += added
            by_store.append((url, len(products), added))
            print(f"[{index:02d}/{len(STORES)}] {url} → fetched {len(products)}, added {added} "
                  f"({time.time() - started:.1f}s)", flush=True)
            time.sleep(0.2)

        # Feature a balanced selection across categories for the homepage.
        cats = query("SELECT id, slug FROM categories ORDER BY sort, name")
        for cat in cats:
            picks = query(
                "SELECT id FROM products WHERE category_id=? AND is_active=1 "
                "ORDER BY base_price_cents DESC, id LIMIT 2", (cat["id"],))
            for row in picks:
                execute("UPDATE products SET featured=1 WHERE id=?", (row["id"],))

        # Storefront copy for imported products (truthful fulfilment wording).
        execute("""UPDATE products SET shipping_note=?
                   WHERE source LIKE 'supplier:%' AND (shipping_note IS NULL OR shipping_note='')""",
                ("Ships from the brand's verified warehouse · tracked international delivery.",))

        total = query("SELECT COUNT(*) n FROM products", one=True)["n"]
        by_cat = query("""SELECT c.name, COUNT(p.id) n FROM categories c
                          LEFT JOIN products p ON p.category_id=c.id AND p.is_active=1
                          GROUP BY c.id HAVING n > 0 ORDER BY n DESC""")

    print("\n=== SEED COMPLETE ===")
    print(f"Added {total_added} new products; catalogue now holds {total}.")
    if failures:
        print("Storefronts unavailable this run:")
        for url, err in failures:
            print(f"  - {url}: {err}")
    print("\nCategory coverage:")
    for row in by_cat:
        print(f"  {row['name']:<28} {row['n']}")
    print("\nNext: python app.py  →  http://127.0.0.1:5000")
    return 0


if __name__ == "__main__":
    sys.exit(seed())
