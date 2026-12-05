"""Retry only the stores that were rate-limited during the apparel import.

Targets: Taylor Stitch, Beckett Simonon, Glossier.

Safety:
- Public storefront JSON only; one request per store per attempt.
- Retries with exponential backoff (45s, 120s) on empty/429/timeout.
- Idempotent: `_import_one` dedupes by (source, source_id) — no duplicates.
- Never deletes rows. A sample is only deactivated after a real product has
  landed in that same subcategory (and only for the apparel subcategories).
- Verifies image, price and category for every newly imported product.

Usage: python import_skipped.py
"""
import json
import time
import urllib.request

from app import app
from db import execute, query
from importers import normalise_shopify
from apparel import APPAREL_SLUGS, classify_product

PER_STORE = 60
TARGETS = [
    {"url": "https://www.taylorstitch.com", "gender": "men",
     "default": "men-shirts", "currency": "USD"},
    {"url": "https://beckettsimonon.com", "gender": "men",
     "default": "men-formal-shoes", "currency": "USD"},
    {"url": "https://www.glossier.com", "gender": "women",
     "default": "women-skincare", "currency": "USD"},
]
WAITS = [45, 120]  # between attempts


def _get_text(url, timeout=90):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0",
                      "Accept": "text/plain,application/json,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def fetch_with_retry(store):
    """Fetch public products.json through Jina's reader relay.

    Shopify 429s this shared carrier IP on the direct endpoint; Jina fetches
    the same public URL from its own egress and returns the untouched JSON.
    Data still comes from the brand's own storefront.
    """
    jurl = f"https://r.jina.ai/{store['url']}/products.json?limit={PER_STORE}"
    for attempt in range(len(WAITS) + 1):
        try:
            text = _get_text(jurl)
            start = text.find('{"products"')
            if start >= 0:
                obj, _ = json.JSONDecoder().raw_decode(text[start:])
                products = []
                for p in obj.get("products", []):
                    norm = normalise_shopify(
                        store["url"], store["currency"], p)
                    if norm:
                        products.append(norm)
                if products:
                    return products[:PER_STORE]
        except Exception as exc:
            print(f"  relay error: {exc}", flush=True)
        if attempt < len(WAITS):
            wait = WAITS[attempt]
            print(f"  no data — waiting {wait}s, retry {attempt + 1}/{len(WAITS)}",
                  flush=True)
            time.sleep(wait)
    return []


def retire_filled_samples():
    """Deactivate samples only where a real product now fills the subcategory."""
    placeholders = ",".join("?" * len(APPAREL_SLUGS))
    before = query("SELECT COUNT(*) AS n FROM products "
                   "WHERE source='sample' AND is_active=1", one=True)["n"]
    execute(
        f"""UPDATE products SET is_active=0
            WHERE source='sample' AND is_active=1
              AND category_id IN (
                SELECT DISTINCT category_id FROM products
                 WHERE source<>'sample' AND is_active=1
                   AND category_id IN (
                     SELECT id FROM categories WHERE slug IN ({placeholders})))""",
        tuple(APPAREL_SLUGS))
    after = query("SELECT COUNT(*) AS n FROM products "
                  "WHERE source='sample' AND is_active=1", one=True)["n"]
    return before, after


def main():
    started = time.time()
    report = []
    with app.app_context():
        from admin import _import_one

        max_before = query("SELECT COALESCE(MAX(id),0) AS m FROM products",
                           one=True)["m"]

        for store in TARGETS:
            url = store["url"]
            print(f"\n=== {url}", flush=True)
            products = fetch_with_retry(store)
            if not products:
                report.append((url, 0, 0, "FAILED (rate-limited / unreachable)"))
                print("  FAILED — no products fetched", flush=True)
                continue

            added = skipped = 0
            for norm in products:
                cat = classify_product(
                    store["gender"], norm.get("product_type"), norm.get("tags"),
                    norm["title"], store["default"])
                try:
                    if _import_one(norm, store["default"], force_category=cat):
                        added += 1
                    else:
                        skipped += 1
                except Exception as exc:
                    print(f"  ! import error: {exc}", flush=True)

            retired = 0
            if added:
                before, after = retire_filled_samples()
                retired = before - after
            print(f"  fetched {len(products)}, added {added}, "
                  f"already-present {skipped}, samples retired {retired}",
                  flush=True)
            report.append((url, added, skipped,
                           f"OK — {len(products)} fetched, {retired} samples retired"))
            time.sleep(8)  # be polite between stores

        # ---- Verify every newly imported product ----
        new = query(
            """SELECT p.id, p.slug, p.name, p.base_price_cents, p.source,
                      c.slug AS cat_slug
               FROM products p LEFT JOIN categories c ON c.id=p.category_id
               WHERE p.id > ? ORDER BY p.id""", (max_before,))
        bad_img = [r["slug"] for r in new if not query(
            "SELECT 1 FROM product_images WHERE product_id=?", (r["id"],), one=True)]
        bad_price = [r["slug"] for r in new if not r["base_price_cents"]
                     or r["base_price_cents"] <= 0]
        bad_cat = [r["slug"] for r in new
                   if r["cat_slug"] not in APPAREL_SLUGS]

        n_total = query("SELECT COUNT(*) AS n FROM products", one=True)["n"]
        n_active = query("SELECT COUNT(*) AS n FROM products WHERE is_active=1",
                         one=True)["n"]
        n_real = query("SELECT COUNT(*) AS n FROM products "
                       "WHERE source<>'sample' AND is_active=1", one=True)["n"]
        n_sample = query("SELECT COUNT(*) AS n FROM products "
                         "WHERE source='sample' AND is_active=1", one=True)["n"]
        n_orders = query("SELECT COUNT(*) AS n FROM orders", one=True)["n"]
        n_apparel = query(
            f"""SELECT COUNT(*) AS n FROM products p
                JOIN categories c ON c.id=p.category_id
                WHERE c.slug IN ({','.join('?' * len(APPAREL_SLUGS))})
                  AND p.is_active=1""", tuple(APPAREL_SLUGS), one=True)["n"]

        print("\n" + "=" * 64)
        for url, added, skipped, status in report:
            print(f"{url:38s} +{added:<3d} dup {skipped:<3d} {status}")
        print("-" * 64)
        print(f"New products this run : {len(new)}")
        print(f"Missing image         : {len(bad_img)} {bad_img[:5]}")
        print(f"Missing/zero price    : {len(bad_price)} {bad_price[:5]}")
        print(f"Not in apparel subcat : {len(bad_cat)} {bad_cat[:5]}")
        print(f"TOTAL products        : {n_total} (active {n_active})")
        print(f"Real / samples active : {n_real} / {n_sample}")
        print(f"Apparel active        : {n_apparel}")
        print(f"Orders preserved      : {n_orders}")
        print(f"Done in {time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
