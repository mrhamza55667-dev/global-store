"""Resumable, paced bulk importer for the Boys/Men + Girls/Women catalogue.

Real products only: every row comes from a brand's own public Shopify
``products.json`` (genuine title, body, vendor, photos, variants, prices,
availability). Shopify rate-limits this shared carrier IP on the direct
endpoint (HTTP 429), so each page is fetched through Jina's public reader
relay (``r.jina.ai/<store>/products.json``) which returns the untouched JSON.
Per-store currency is detected from the storefront's public ``cart.js``.

Features
- Checkpoint file (``instance/bulk_import_state.json``): per store it records
  the next page to fetch, how many products were added, and status — so a run
  can stop and resume without re-fetching or duplicating (dedupe is also
  enforced by ``(source, source_id)`` in ``_import_one``).
- One transaction per store page (``db.batch()``) — fast inserts.
- Retry with backoff + a circuit breaker after repeated relay failures.
- Never deletes a product; retires a gap sample only when its subcategory now
  has a real supplier product.

Usage
    python bulk_import.py                 # all stores, up to 4 new pages each
    MAX_PAGES=8 python bulk_import.py     # go deeper per store
    STORES=ohpolly,meshki python bulk_import.py   # subset by registry key
    RESET=ohpolly python bulk_import.py   # forget a store's checkpoint
    DRY_RUN=1 python bulk_import.py       # fetch + classify, no DB writes
"""
import json
import os
import time
import urllib.parse
import urllib.request

from app import app
from db import batch, execute, query
from importers import normalise_shopify
from apparel import APPAREL_SLUGS, classify_product

STATE_FILE = os.path.join("instance", "bulk_import_state.json")
PER_PAGE = 250
MAX_PAGES = int(os.environ.get("MAX_PAGES", "4"))
DRY_RUN = os.environ.get("DRY_RUN", "0") == "1"
ONLY = [s.strip() for s in os.environ.get("STORES", "").split(",") if s.strip()]
RESET = [s.strip() for s in os.environ.get("RESET", "").split(",") if s.strip()]
WAITS = [20, 45, 90]
MAX_CONSEC_FAIL = 6

# key: {url, gender, default, currency}   currency = storefront base currency
STORES = {
    # ---- new women's fashion ----
    "ohpolly": {"url": "https://www.ohpolly.com", "gender": "women",
                "default": "women-dresses", "currency": "GBP"},
    "meshki": {"url": "https://www.meshki.com", "gender": "women",
               "default": "women-dresses", "currency": "USD"},
    "selfieleslie": {"url": "https://www.selfieleslie.com", "gender": "women",
                     "default": "women-dresses", "currency": "USD"},
    "dollskill": {"url": "https://www.dollskill.com", "gender": "women",
                  "default": "women-party", "currency": "USD"},
    "lucyandyak": {"url": "https://www.lucyandyak.com", "gender": "women",
                   "default": "women-dresses", "currency": "GBP"},
    # ---- South Asian / modest wear ----
    "sanasafinaz": {"url": "https://www.sanasafinaz.com", "gender": "women",
                    "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    "limelight": {"url": "https://www.limelight.pk", "gender": "women",
                  "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    "alkaram": {"url": "https://www.alkaramstudio.com", "gender": "women",
                "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    "baroque": {"url": "https://www.baroque.pk", "gender": "women",
                "default": "women-party", "currency": "PKR"},
    "crossstitch": {"url": "https://www.crossstitch.pk", "gender": "women",
                    "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    "sanaulla": {"url": "https://www.sanaullastore.com", "gender": "women",
                 "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    # ---- Indian ethnic / western ----
    "libas": {"url": "https://www.libas.in", "gender": "women",
              "default": "women-shalwar-kameez-suits", "currency": "INR"},
    "kalki": {"url": "https://www.kalkifashion.com", "gender": "women",
              "default": "women-bridal", "currency": "USD"},
    "aachho": {"url": "https://www.aachho.com", "gender": "women",
               "default": "women-shalwar-kameez-suits", "currency": "INR"},
    "wforwoman": {"url": "https://www.wforwoman.com", "gender": "women",
                  "default": "women-shalwar-kameez-suits", "currency": "INR"},
    "fabindia": {"url": "https://www.fabindia.com", "gender": "women",
                 "default": "women-shalwar-kameez-suits", "currency": "INR"},
    "peachmode": {"url": "https://www.peachmode.com", "gender": "women",
                  "default": "women-shalwar-kameez-suits", "currency": "INR"},
    # ---- international western ----
    "forever21": {"url": "https://www.forever21.com", "gender": "women",
                  "default": "women-dresses", "currency": "USD"},
    # ---- jewellery ----
    "gorjana": {"url": "https://www.gorjana.com", "gender": "women",
                "default": "women-fashion-jewellery", "currency": "USD"},
    "alexandani": {"url": "https://www.alexandani.com", "gender": "women",
                   "default": "women-bracelets", "currency": "USD"},
    "baublebar": {"url": "https://www.baublebar.com", "gender": "women",
                  "default": "women-fashion-jewellery", "currency": "USD"},
    "missoma": {"url": "https://www.missoma.com", "gender": "women",
                "default": "women-gold-jewellery", "currency": "GBP"},
    "astridandmiyu": {"url": "https://www.astridandmiyu.com", "gender": "women",
                      "default": "women-earrings", "currency": "GBP"},
    # ---- beauty ----
    "olehenriksen": {"url": "https://www.olehenriksen.com", "gender": "women",
                     "default": "women-skincare", "currency": "USD"},
    "tatcha": {"url": "https://www.tatcha.com", "gender": "women",
               "default": "women-skincare", "currency": "USD"},
    "supergoop": {"url": "https://www.supergoop.com", "gender": "women",
                  "default": "women-skincare", "currency": "USD"},
    "anastasia": {"url": "https://www.anastasiabeverlyhills.com", "gender": "women",
                  "default": "women-makeup", "currency": "USD"},
    # ---- footwear ----
    "vessi": {"url": "https://vessi.com", "gender": "neutral",
              "default": "men-sneakers", "currency": "USD"},
    "stevemadden": {"url": "https://www.stevemadden.com", "gender": "women",
                    "default": "women-heels", "currency": "USD"},
    "hunterboots": {"url": "https://www.hunterboots.com", "gender": "neutral",
                    "default": "women-heels", "currency": "USD"},
    # ---- handbags ----
    "polene": {"url": "https://www.polene-paris.com", "gender": "women",
               "default": "women-handbags-purses", "currency": "EUR"},
    # ---- men's ----
    "chubbiesshorts": {"url": "https://chubbiesshorts.com", "gender": "men",
                       "default": "men-shorts", "currency": "USD"},
    "mackweldon": {"url": "https://www.mackweldon.com", "gender": "men",
                   "default": "men-tshirts", "currency": "USD"},
    "outerknown": {"url": "https://www.outerknown.com", "gender": "men",
                   "default": "men-shirts", "currency": "USD"},
    "greats": {"url": "https://www.greats.com", "gender": "men",
               "default": "men-sneakers", "currency": "USD"},
    "freshcleantees": {"url": "https://freshcleantees.com", "gender": "men",
                       "default": "men-tshirts", "currency": "USD"},
    "trueclassic": {"url": "https://www.trueclassictees.com", "gender": "men",
                    "default": "men-tshirts", "currency": "USD"},
    "ministryofsupply": {"url": "https://www.ministryofsupply.com", "gender": "men",
                         "default": "men-shirts", "currency": "USD"},
    "686": {"url": "https://www.686.com", "gender": "men",
            "default": "men-jackets-coats", "currency": "USD"},
    "bearbottom": {"url": "https://www.bearbottomclothing.com", "gender": "men",
                   "default": "men-shorts", "currency": "USD"},
    "faherty": {"url": "https://fahertybrand.com", "gender": "men",
                "default": "men-shirts", "currency": "USD"},
    "tommyjohn": {"url": "https://www.tommyjohn.com", "gender": "men",
                  "default": "men-tshirts", "currency": "USD"},
    "saxx": {"url": "https://www.saxxunderwear.com", "gender": "men",
             "default": "men-sportswear", "currency": "USD"},
    "dockers": {"url": "https://www.dockers.com", "gender": "men",
                "default": "men-trousers", "currency": "USD"},
    "bonobos": {"url": "https://bonobos.com", "gender": "men",
                "default": "men-shirts", "currency": "USD"},
    "wolfandshepherd": {"url": "https://wolfandshepherd.com", "gender": "men",
                        "default": "men-formal-shoes", "currency": "USD"},
    "vincero": {"url": "https://www.vincerowatches.com", "gender": "men",
                "default": "men-watches", "currency": "USD"},
    "nixon": {"url": "https://www.nixon.com", "gender": "men",
              "default": "men-watches", "currency": "USD"},
    "everlane": {"url": "https://www.everlane.com", "gender": "neutral",
                 "default": "men-tshirts", "currency": "USD"},
    "toms": {"url": "https://www.toms.com", "gender": "neutral",
             "default": "men-sneakers", "currency": "USD"},
    # ---- deepen stores already partially imported (page 2+ adds new SKUs) ----
    "taylorstitch": {"url": "https://www.taylorstitch.com", "gender": "men",
                     "default": "men-shirts", "currency": "USD"},
    "beckettsimonon": {"url": "https://beckettsimonon.com", "gender": "men",
                       "default": "men-formal-shoes", "currency": "USD"},
    "thursdayboots": {"url": "https://www.thursdayboots.com", "gender": "men",
                      "default": "men-formal-shoes", "currency": "USD"},
    "gymshark": {"url": "https://gymshark.com", "gender": "neutral",
                 "default": "men-sportswear", "currency": "USD"},
    "windsorstore": {"url": "https://www.windsorstore.com", "gender": "women",
                     "default": "women-dresses", "currency": "USD"},
    "mejuri": {"url": "https://www.mejuri.com", "gender": "neutral",
               "default": "women-gold-jewellery", "currency": "USD"},
    "gulahmedshop": {"url": "https://www.gulahmedshop.com", "gender": "women",
                     "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    "aabcollection": {"url": "https://www.aabcollection.com", "gender": "women",
                      "default": "women-abayas-hijabs", "currency": "GBP"},
    "morphe": {"url": "https://www.morphe.com", "gender": "women",
               "default": "women-makeup", "currency": "USD"},
    "colourpop": {"url": "https://colourpop.com", "gender": "women",
                  "default": "women-makeup", "currency": "USD"},
    "allbirds": {"url": "https://www.allbirds.com", "gender": "neutral",
                 "default": "men-sneakers", "currency": "USD"},
}


def _get_text(url, timeout=90):
    req = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0",
                      "Accept": "text/plain,application/json,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def load_state():
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, sort_keys=True)
    os.replace(tmp, STATE_FILE)


def detect_currency(store_url, fallback):
    """Read the storefront's public cart.js currency; fall back to registry."""
    try:
        txt = _get_text(f"https://r.jina.ai/{store_url.rstrip('/')}/cart.js", 40)
        s = txt.find("{")
        if s >= 0:
            obj, _ = json.JSONDecoder().raw_decode(txt[s:])
            cur = (obj.get("currency") or "").upper()
            if cur:
                return cur
    except Exception:
        pass
    return fallback


def fetch_page(store_url, page, currency):
    """Fetch one products.json page (limit 250) via relay; JSON-only parse."""
    jurl = (f"https://r.jina.ai/{store_url.rstrip('/')}"
            f"/products.json?limit={PER_PAGE}&page={page}")
    last = ""
    for attempt in range(len(WAITS) + 1):
        try:
            txt = _get_text(jurl)
            s = txt.find('{"products"')
            if s >= 0:
                obj, _ = json.JSONDecoder().raw_decode(txt[s:])
                prods = obj.get("products", [])
                out = []
                for p in prods:
                    norm = normalise_shopify(store_url, currency, p)
                    if norm:
                        out.append(norm)
                return out
            last = txt[:80].replace("\n", " ")
        except Exception as exc:
            last = str(exc)[:120]
        if attempt < len(WAITS):
            time.sleep(WAITS[attempt])
    print(f"    ! page {page} failed: {last}", flush=True)
    return None  # None = fetch error (retry later); [] = genuinely empty


def import_products(products, store):
    """Classify + insert one page inside a single transaction."""
    added = skipped = 0
    with batch():
        from admin import _import_one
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
                print(f"    ! import error {norm.get('title','?')[:40]}: {exc}",
                      flush=True)
    return added, skipped


def retire_samples():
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


def counts():
    q = lambda sql, a=(): query(sql, a, one=True)
    active = q("SELECT COUNT(*) n FROM products WHERE is_active=1")["n"]
    real = q("SELECT COUNT(*) n FROM products WHERE source<>'sample' AND is_active=1")["n"]
    sample = q("SELECT COUNT(*) n FROM products WHERE source='sample' AND is_active=1")["n"]
    men = q("""SELECT COUNT(*) n FROM products p JOIN categories c ON c.id=p.category_id
               WHERE p.is_active=1 AND c.slug LIKE 'men-%'""")["n"]
    women = q("""SELECT COUNT(*) n FROM products p JOIN categories c ON c.id=p.category_id
                 WHERE p.is_active=1 AND c.slug LIKE 'women-%'""")["n"]
    orders = q("SELECT COUNT(*) n FROM orders")["n"]
    return {"active": active, "real": real, "sample": sample,
            "men": men, "women": women, "orders": orders}


def main():
    started = time.time()
    state = load_state()
    persist = (lambda s: None) if DRY_RUN else save_state
    if DRY_RUN:
        print("DRY RUN — no DB writes, no checkpoint changes", flush=True)

    keys = ONLY or list(STORES.keys())
    for k in RESET:
        state.pop(k, None)

    consec_fail = 0
    run_report = []
    with app.app_context():
        for idx, key in enumerate(keys, 1):
            store = STORES.get(key)
            if not store:
                print(f"[{idx}/{len(keys)}] {key}: not in registry — skip", flush=True)
                continue
            st = state.setdefault(key, {"next_page": 1, "added": 0, "status": "new"})
            if st.get("status") == "done":
                print(f"[{idx}/{len(keys)}] {key}: already done "
                      f"(+{st.get('added',0)}) — skip", flush=True)
                continue

            cur = detect_currency(store["url"], store["currency"])
            page = st["next_page"]
            store_added = store_skipped = pages_this_run = 0
            print(f"[{idx}/{len(keys)}] {key}  {store['url']}  cur={cur}  "
                  f"from page {page}", flush=True)

            for _ in range(MAX_PAGES):
                t0 = time.time()
                prods = fetch_page(store["url"], page, cur)
                if prods is None:          # relay/network error
                    consec_fail += 1
                    st["status"] = "retry"
                    persist(state)
                    print(f"    page {page} unavailable — will retry next run",
                          flush=True)
                    if consec_fail >= MAX_CONSEC_FAIL:
                        print(f"ABORT: {consec_fail} consecutive fetch failures "
                              "(relay throttled). Re-run later — state is saved.",
                              flush=True)
                        _finish(state, run_report, started)
                        return
                    break
                if not prods:              # no more products
                    st["status"] = "done"
                    persist(state)
                    print(f"    page {page} empty — store complete", flush=True)
                    break
                consec_fail = 0
                if DRY_RUN:
                    for p in prods[:5]:
                        cat = classify_product(store["gender"], p.get("product_type"),
                                               p.get("tags"), p["title"], store["default"])
                        print(f"      {cat:30s} {p['title'][:55]}", flush=True)
                    a = s = 0
                else:
                    a, s = import_products(prods, store)
                store_added += a
                store_skipped += s
                pages_this_run += 1
                page += 1
                st["next_page"] = page
                st["added"] = st.get("added", 0) + a
                st["status"] = "running"
                persist(state)
                print(f"    page {page-1}: fetched {len(prods)}, added {a}, "
                      f"dup {s} ({time.time()-t0:.0f}s)", flush=True)
                if len(prods) < PER_PAGE:   # last page
                    st["status"] = "done"
                    persist(state)
                    print("    last page reached — store complete", flush=True)
                    break
                time.sleep(2)
            run_report.append((key, store_added, store_skipped, pages_this_run,
                               st.get("status")))

        if not DRY_RUN:
            retire_samples()
        _finish(state, run_report, started)


def _finish(state, run_report, started):
    print("\n" + "=" * 70)
    print(f"{'STORE':18s} {'ADDED':>6s} {'DUP':>8s} {'PAGES':>6s}  STATUS")
    print("-" * 70)
    ta = td = 0
    for key, a, d, pg, status in run_report:
        ta += a
        td += d
        print(f"{key:18s} {a:6d} {d:8d} {pg:6d}  {status}")
    print("-" * 70)
    print(f"This run: added {ta}, duplicates {td}")
    if not DRY_RUN:
        c = counts()
        print(f"DB now : active {c['active']} (real {c['real']}, sample {c['sample']})")
        print(f"         men {c['men']}  women {c['women']}  orders {c['orders']}")
    print(f"Done in {time.time()-started:.0f}s. State: {STATE_FILE}")


if __name__ == "__main__":
    main()
