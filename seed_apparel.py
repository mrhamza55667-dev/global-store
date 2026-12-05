"""Seed the Boys/Men + Girls/Women catalogue from real supplier storefronts.

Every real product comes from a brand's public Shopify `products.json`
endpoint: genuine title, description, vendor, price, variants, availability
and images. Products are classified into the 52 requested subcategories by
`apparel.classify_product`.

Any subcategory a real feed cannot fill gets ONE clearly-marked sample
listing (`source='sample'`, visible "Sample" badge, illustrative SVG). Samples
are never presented as supplier SKUs.

Usage:
    python seed_apparel.py                  # 24 real products per store
    PER_STORE=40 python seed_apparel.py     # deeper import
    DRY_RUN=1 python seed_apparel.py        # classify only, no DB writes
    SAMPLE_FILL=0 python seed_apparel.py    # skip sample gap-fill

Idempotent: real products are keyed by (source, source_id); samples by
source_id `sample-<subcategory>`.
"""
import os
import sys
import time

from app import app
from db import execute, query
from importers import fetch_shopify
from apparel import (
    APPAREL_SLUGS,
    APPAREL_STORES,
    SUBCATEGORIES,
    classify_product,
    sample_svg,
    write_sample_svg,
)

PER_STORE = int(os.environ.get("PER_STORE", "24"))
PAGES = int(os.environ.get("PAGES", "1"))
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
SAMPLE_FILL = os.environ.get("SAMPLE_FILL", "1") != "0"
GAP_ONLY = os.environ.get("GAP_ONLY", "0") == "1"
SAMPLE_BRAND = "Sample Listing"


def _sample_norm(cat_slug, name, base_cents, image_url):
    """Build a normalised product dict for a clearly-marked sample listing."""
    sizes = ["S", "M", "L", "XL"]
    colors = ["Black", "White", "Navy"]
    variants = []
    for size in sizes:
        for color in colors:
            variants.append({
                "label": f"{size} / {color}",
                "price_cents": base_cents,
                "sku": "",
                "available": True,
                "options": {"Size": size, "Colour": color},
            })
    return {
        "title": name,
        "brand": SAMPLE_BRAND,
        "product_type": "Sample",
        "tags": ["sample", "illustrative"],
        "description": (
            f"{name}. This is a sample listing used to illustrate the catalogue "
            "layout. It is not a live supplier SKU: the photo, sizes, colours and "
            "stock shown are examples. Replace it with a verified supplier product "
            "before going live."
        ),
        "images": [image_url],
        "variants": variants,
        "base_price_cents": base_cents,
        "currency": "USD",
        "source": "sample",
        "source_id": f"sample-{cat_slug}",
        "source_url": "",
        "options": [{"name": "Size"}, {"name": "Colour"}],
        "option_names": ["Size", "Colour"],
        "handle": f"sample-{cat_slug}",
    }


def _subcategory_counts():
    rows = query(
        """SELECT c.slug, c.name,
                  SUM(CASE WHEN p.is_active=1 THEN 1 ELSE 0 END) AS n,
                  SUM(CASE WHEN p.source='sample' AND p.is_active=1 THEN 1 ELSE 0 END) AS samples
             FROM categories c
             LEFT JOIN products p ON p.category_id=c.id
            WHERE c.slug IN ({})
            GROUP BY c.id""".format(",".join("?" * len(APPAREL_SLUGS))),
        tuple(APPAREL_SLUGS))
    return {r["slug"]: r for r in rows}


def seed():
    started_all = time.time()
    failures = []
    total_added = 0
    total_fetched = 0
    consecutive_fail = 0

    with app.app_context():
        from admin import _import_one

        if GAP_ONLY:
            print("GAP ONLY mode — skipping store imports", flush=True)
        else:
            for index, store in enumerate(APPAREL_STORES, 1):
                url = store["url"]
                started = time.time()
                products = []
                err = "no products / rate-limited"
                for attempt in (1, 2):
                    try:
                        products = fetch_shopify(
                            url, max_products=PER_STORE, max_pages=PAGES,
                            currency=store.get("currency"))
                    except Exception as exc:  # network / storefront change
                        products = []
                        err = str(exc)[:140]
                    if products or DRY_RUN:
                        break
                    if attempt == 1:
                        # Public Shopify endpoints rate-limit: back off, then retry.
                        time.sleep(45)
    
                if not products:
                    failures.append((url, err))
                    consecutive_fail += 1
                    print(f"[{index:02d}/{len(APPAREL_STORES)}] FAIL {url} — "
                          f"{err}", flush=True)
                    time.sleep(1)
                    if consecutive_fail >= 5:
                        print("ABORT: 5 stores failed in a row — Shopify is rate-"
                              "limiting this IP. Nothing else to do now; re-run "
                              "later (imports are idempotent).", flush=True)
                        break
                    continue
                consecutive_fail = 0
    
                added = 0
                for norm in products:
                    cat = classify_product(
                        store["gender"], norm.get("product_type"), norm.get("tags"),
                        norm["title"], store["default"])
                    if DRY_RUN:
                        print(f"  {cat:32s} {norm['title'][:60]}", flush=True)
                        continue
                    try:
                        if _import_one(norm, store["default"], force_category=cat):
                            added += 1
                    except Exception as exc:
                        print(f"  ! import error {url}: {exc}", flush=True)
    
                total_fetched += len(products)
                total_added += added
                print(f"[{index:02d}/{len(APPAREL_STORES)}] {url} → fetched "
                      f"{len(products)}, added {added} ({time.time() - started:.1f}s)",
                      flush=True)
                time.sleep(1.2)

        if DRY_RUN:
            print("\nDRY RUN — no products written.")
            return

        # ---- Retire samples whose subcategory now has real products. ----
        placeholders = ",".join("?" * len(APPAREL_SLUGS))
        execute(
            f"""UPDATE products SET is_active=0
                 WHERE source='sample' AND is_active=1
                   AND category_id IN (
                     SELECT DISTINCT category_id FROM products
                      WHERE source<>'sample' AND is_active=1
                        AND category_id IN (
                          SELECT id FROM categories WHERE slug IN ({placeholders})))""",
            tuple(APPAREL_SLUGS))

        # ---- Gap-fill: one clearly-marked sample per empty subcategory. ----
        samples_added = 0
        if SAMPLE_FILL:
            for parent_slug, cat_slug, name, _desc, _sort, (sample_name, price) in SUBCATEGORIES:
                row = query("SELECT id FROM categories WHERE slug=?", (cat_slug,), one=True)
                if not row:
                    continue
                n = query("SELECT COUNT(*) AS n FROM products "
                          "WHERE category_id=? AND is_active=1",
                          (row["id"],), one=True)["n"]
                if n:
                    continue
                existing = query("SELECT id FROM products WHERE source='sample' AND source_id=?",
                                 (f"sample-{cat_slug}",), one=True)
                if existing:
                    execute("UPDATE products SET is_active=1 WHERE id=?", (existing["id"],))
                    samples_added += 1
                    continue
                image_url = write_sample_svg(app.static_folder, cat_slug, sample_name)
                norm = _sample_norm(cat_slug, sample_name, price, image_url)
                try:
                    if _import_one(norm, cat_slug, force_category=cat_slug):
                        samples_added += 1
                except Exception as exc:
                    print(f"  ! sample error {cat_slug}: {exc}", flush=True)

        # ---- Report ----
        counts = _subcategory_counts()
        print("\n" + "=" * 68)
        print(f"{'SUBCATEGORY':38s} {'TOTAL':>6s} {'SAMPLE':>7s}")
        print("-" * 68)
        empty = []
        for parent_slug, cat_slug, name, _d, _s, _sm in SUBCATEGORIES:
            r = counts.get(cat_slug)
            total = (r["n"] if r else 0) or 0
            sample = (r["samples"] if r else 0) or 0
            flag = "  <-- EMPTY" if total == 0 else ""
            if total == 0:
                empty.append(cat_slug)
            print(f"{name[:38]:38s} {total:6d} {sample:7d}{flag}")
        print("-" * 68)
        def _val(slug, key):
            r = counts.get(slug)
            return (r[key] if r else 0) or 0

        grand = sum(_val(s, "n") for s in APPAREL_SLUGS)
        real = sum(_val(s, "n") - _val(s, "samples") for s in APPAREL_SLUGS)
        print(f"TOTAL apparel products: {grand}  (real supplier: {real}, "
              f"sample: {grand - real})")
        print(f"Stores: fetched {total_fetched}, added {total_added}; "
              f"samples added {samples_added}; failures {len(failures)}")
        if failures:
            print("\nFAILED STORES (rate-limited or changed):")
            for url, err in failures:
                print(f"  - {url}: {err}")
            print("Re-run later; successful products already saved.")
        if empty:
            print(f"\nEmpty subcategories: {', '.join(empty)}")
        print(f"Done in {time.time() - started_all:.0f}s.")


if __name__ == "__main__":
    seed()
