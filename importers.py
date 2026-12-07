"""Real supplier data importers.

PRIMARY (no key needed): public Shopify storefront `products.json` — returns
genuine product titles, descriptions, vendor, real prices, real variant option
prices, real images and real availability. Currency is read from the store's
`/cart.js`.

Also: Open Food Facts / Open Beauty Facts / Open Products Facts for grocery,
beauty and household reference catalogues (real products + photos; those have
no price field, so they are imported only with an explicit supplier price step).

Supplier adapters with keys (Amazon PA-API, AliExpress, CJ) are stubbed behind
explicit config; they enable after keys are provided. Never fabricate data.
"""
import html
import json
import re
import time
import urllib.parse
import urllib.request

HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; GlobalStore/1.0; +https://globalstore.example)"}

# Real public storefronts used to seed a genuine multi-category catalogue.
STORES = [
    {"url": "https://www.allbirds.com", "default": "shoes"},
    {"url": "https://gymshark.com", "default": "fashion"},
    {"url": "https://www.taylorstitch.com", "default": "mens-clothing"},
    {"url": "https://www.rothys.com", "default": "shoes"},
    {"url": "https://www.tentree.com", "default": "fashion"},
    {"url": "https://www.mvmt.com", "default": "watches"},
    {"url": "https://www.danielwellington.com", "default": "watches"},
    {"url": "https://www.fentybeauty.com", "default": "beauty"},
    {"url": "https://www.glossier.com", "default": "skincare"},
    {"url": "https://www.beardbrand.com", "default": "health"},
    {"url": "https://www.keychron.com", "default": "computers"},
    {"url": "https://www.blendjet.com", "default": "home-appliances"},
    {"url": "https://www.burrow.com", "default": "furniture"},
    {"url": "https://www.floydhome.com", "default": "furniture"},
    {"url": "https://www.parachutehome.com", "default": "home"},
    {"url": "https://www.wildone.com", "default": "pet-supplies"},
    {"url": "https://www.bark.co", "default": "pet-supplies"},
    {"url": "https://www.bokksu.com", "default": "groceries"},
    {"url": "https://www.nanit.com", "default": "baby-products"},
    {"url": "https://www.nomatic.com", "default": "luggage"},
    # Wider real-category coverage (all public Shopify storefronts).
    {"url": "https://www.spigen.com", "default": "smartphones"},
    {"url": "https://www.otterbox.com", "default": "smartphones"},
    {"url": "https://www.satechi.net", "default": "electronics"},
    {"url": "https://www.leatherman.com", "default": "tools"},
    {"url": "https://www.mejuri.com", "default": "jewelry"},
    {"url": "https://www.baronfig.com", "default": "office"},
    {"url": "https://www.chemicalguys.com", "default": "automotive"},
    {"url": "https://www.melissaanddoug.com", "default": "toys"},
    {"url": "https://www.clickandgrow.com", "default": "garden"},
    {"url": "https://www.livelyroot.com", "default": "garden"},
    {"url": "https://www.chroniclebooks.com", "default": "books"},
    {"url": "https://www.hylete.com", "default": "sports"},
    {"url": "https://www.fellowproducts.com", "default": "home-appliances"},
]

# keyword -> category slug (checked against product_type, tags, title)
# High-confidence rules run from most specific to broadest. These target
# existing legacy subcategory slugs, which taxonomy.py nests under the 12 parents.
CATEGORY_KEYWORDS = [
    ("baby-products", ["newborn", "infant", "baby", "toddler", "nursery", "onesie", "stroller"]),
    ("toys", ["toy", "plush", "puzzle", "lego", "board game", "doll", "action figure"]),
    ("smartphones", ["smartphone", "iphone", "android phone", "mobile phone", "phone case", "screen protector"]),
    ("computers", ["keyboard", "laptop", "computer", "monitor", "mouse", "tablet", "keycap"]),
    ("electronics", ["electronic", "speaker", "headphone", "earbud", "camera", "drone", "charger", "cable", "power bank", "gaming"]),
    ("automotive", ["automotive", "car accessory", "car phone", "vehicle", "motorcycle", "tire", "tyre", "engine"]),
    ("groceries", ["grocery", "snack", "food", "tea", "coffee", "chocolate", "sauce", "candy", "beverage", "rice", "spice", "lentil"]),
    ("books", ["book", "novel", "textbook", "storybook"]),
    ("office", ["office", "stationery", "notebook", "pen", "planner", "sketchbook"]),
    ("tools", ["tool", "drill", "wrench", "hammer", "screwdriver"]),
    ("garden", ["garden", "plant", "patio", "seeds", "planter"]),
    ("pet-supplies", ["pet", "dog", "cat", "leash", "harness", "collar", "chew"]),
    ("furniture", ["furniture", "chair", "sofa", "table", "bed frame", "stool", "dresser", "bench"]),
    ("home-appliances", ["appliance", "blender", "vacuum", "kettle", "toaster", "coffee maker", "juicer"]),
    ("home", ["bedding", "bedsheet", "sheet set", "towel", "throw", "pillow", "duvet", "cushion", "home decor", "blanket"]),
    ("luggage", ["luggage", "backpack", "suitcase", "packing cube", "travel bag", "duffel", "carry-on"]),
    ("jewelry", ["jewelry", "jewellery", "earring", "necklace", "ring", "bracelet", "pendant", "jhumka", "bangle"]),
    ("watches", ["watch", "timepiece"]),
    ("beauty", ["makeup", "cosmetic", "lipstick", "lip gloss", "foundation", "mascara", "eyeshadow", "fragrance", "perfume", "blush"]),
    ("skincare", ["skincare", "skin care", "moisturizer", "moisturiser", "serum", "cleanser", "sunscreen", "toner"]),
    ("health", ["health", "supplement", "vitamin", "beard oil", "grooming", "protein"]),
    ("shoes", ["shoe", "sneaker", "boot", "sandal", "footwear", "loafer", "heel", "trainer"]),
    ("women-swimwear", ["bikini", "swimwear", "swimsuit", "bathing suit", "rash guard"]),
    ("women-shalwar-kameez-suits", ["salwar kameez", "shalwar kameez", "kameez suit", "three piece suit", "3 piece suit", "kurti", "lehenga", "saree", "sari", "abaya", "hijab"]),
    ("men-shalwar-kameez", ["men's kurta", "mens kurta", "kurta shalwar", "kurta pajama", "sherwani", "waistcoat"]),
    ("womens-clothing", ["women's", "womens", "woman", "dress", "skirt", "blouse"]),
    ("mens-clothing", ["men's", "mens", "man"]),
    ("fashion", ["apparel", "clothing", "fashion", "tee", "t-shirt", "activewear", "legging", "shirt", "hoodie", "sweater", "jacket", "trouser"]),
    ("sports", ["sport", "fitness", "yoga", "gym", "bicycle", "training", "workout"]),
    ("accessories", ["accessory", "hat", "wallet", "belt", "sunglasses", "scarf", "sock"]),
]


def slugify(text):
    text = re.sub(r"[^a-zA-Z0-9]+", "-", (text or "").lower()).strip("-")
    return re.sub(r"-{2,}", "-", text)[:120] or "item"


def map_category(product_type, tags, title, default):
    # Product type and title carry more reliable signals than broad supplier tags.
    fields = [str(product_type or ""), str(title or ""), " ".join(tags or [])]
    hay = re.sub(r"\\s+", " ", " ".join(fields)).lower()
    padded = " " + re.sub(r"[^a-z0-9]+", " ", hay).strip() + " "
    for slug, words in CATEGORY_KEYWORDS:
        for word in words:
            needle = " " + re.sub(r"[^a-z0-9]+", " ", word).strip() + " "
            if needle in padded:
                return slug
    return default


def _get_json(url, timeout=30):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def store_currency(store_url):
    try:
        d = _get_json(store_url.rstrip("/") + "/cart.js", timeout=15)
        return (d.get("currency") or "USD").upper()
    except Exception:
        return "USD"


def strip_html(s):
    if not s:
        return ""
    s = re.sub(r"<(br|/p|/div|/li)[^>]*>", "\n", str(s))
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


ZERO_DECIMAL = {
    "BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG",
    "RWF", "UGX", "VND", "VUV", "XAF", "XOF", "XPF",
}


def price_to_minor(value, currency):
    """Convert a published major-unit price to the currency's minor units."""
    major = float(value)
    return int(round(major * (1 if (currency or "USD").upper() in ZERO_DECIMAL else 100)))


def fetch_shopify(store_url, max_products=60, max_pages=4, currency=None):
    """Return a list of normalised product dicts from a public storefront."""
    out = []
    currency = (currency or store_currency(store_url) or "USD").upper()
    for page in range(1, max_pages + 1):
        try:
            data = _get_json(f"{store_url.rstrip('/')}/products.json?limit=250&page={page}")
        except Exception as e:
            print(f"  ! fetch fail {store_url} page {page}: {e}")
            break
        products = data.get("products", [])
        if not products:
            break
        for p in products:
            norm = normalise_shopify(store_url, currency, p)
            if norm:
                out.append(norm)
            if len(out) >= max_products:
                return out
        time.sleep(0.3)
    return out


def normalise_shopify(store_url, currency, p):
    title = (p.get("title") or "").strip()
    if not title:
        return None
    images = [img.get("src") for img in (p.get("images") or []) if img.get("src")]
    if not images:
        return None
    variants = p.get("variants") or []
    if not variants:
        return None
    option_names = [o.get("name") for o in (p.get("options") or []) if o.get("name")]
    prices = []
    norm_variants = []
    for v in variants:
        try:
            price_cents = price_to_minor(v.get("price"), currency)
        except (TypeError, ValueError):
            continue
        if price_cents <= 0:
            continue
        prices.append(price_cents)
        opts = {}
        for idx, oname in enumerate(option_names[:3], start=1):
            val = v.get(f"option{idx}")
            if val is not None and str(val).strip():
                opts[oname] = str(val).strip()
        norm_variants.append({
            "label": (v.get("title") or "Default"),
            "price_cents": price_cents,
            "sku": v.get("sku") or "",
            "available": bool(v.get("available")),
            "options": opts,
        })
    if not prices:
        return None
    product_id = str(p.get("id"))
    domain = urllib.parse.urlparse(store_url).netloc.replace("www.", "")
    return {
        "title": title,
        "brand": (p.get("vendor") or domain).strip(),
        "product_type": p.get("product_type") or "",
        "tags": p.get("tags") or [],
        "description": strip_html(p.get("body_html")),
        "images": images[:8],
        "variants": norm_variants,
        "base_price_cents": min(prices),
        "currency": currency,
        "source": f"supplier:shopify:{domain}",
        "source_id": product_id,
        "source_url": f"{store_url.rstrip('/')}/products/{p.get('handle')}" if p.get("handle") else store_url,
        "options": p.get("options") or [],
        "option_names": option_names,
        "handle": p.get("handle") or product_id,
        "default_category": None,
    }


def fetch_open_catalog(host, category_tag, max_products=40):
    """Open Food/Beauty/Products Facts (real names/brands/photos; NO price)."""
    out = []
    url = (f"https://{host}/api/v2/search?categories_tags={urllib.parse.quote(category_tag)}"
           f"&page_size=50&fields=code,product_name,brands,image_url,image_front_url,"
           f"image_ingredients_url,image_nutrition_url,ingredients_text,quantity,categories")
    try:
        data = _get_json(url)
    except Exception as e:
        print("  ! open catalog fail", e)
        return out
    for p in data.get("products", []):
        name = (p.get("product_name") or "").strip()
        img = p.get("image_front_url") or p.get("image_url")
        if not name or not img:
            continue
        imgs = [x for x in (p.get("image_front_url"), p.get("image_url"),
                            p.get("image_ingredients_url"), p.get("image_nutrition_url")) if x]
        out.append({
            "title": name[:200],
            "brand": (p.get("brands") or "").split(",")[0].strip() or "Unknown",
            "description": strip_html(p.get("ingredients_text") or ""),
            "images": list(dict.fromkeys(imgs)),
            "source": host.split(".")[0],
            "source_id": p.get("code") or "",
            "source_url": f"https://{host}/product/{p.get('code')}",
            "base_price_cents": None,  # open catalog has no price — never invent
            "variants": [],
        })
        if len(out) >= max_products:
            break
    return out


# --------------------------------------------------------------------------- #
# Supplier feeds (real supplier data only)
# --------------------------------------------------------------------------- #
def parse_supplier_csv(text):
    """Parse a generic supplier CSV (Amazon SP-API / AliExpress / CJ / Shopify exports).

    Expected headers (case-insensitive, any order):
    title, brand, price, currency, category, description, image1..image9, sku, stock
    """
    import csv
    import io
    rows = []
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        return rows
    fields = {f.lower().strip(): f for f in reader.fieldnames}
    def g(row, *names):
        for n in names:
            if n in fields:
                return (row.get(fields[n]) or "").strip()
        return ""
    for row in reader:
        title = g(row, "title", "product_name", "name")
        price = g(row, "price", "price_usd")
        if not title or not price:
            continue
        currency = (g(row, "currency") or "USD").upper()
        try:
            cents = price_to_minor(re.sub(r"[^0-9.]", "", price), currency)
        except ValueError:
            continue
        imgs = [g(row, f"image{i}") for i in range(1, 10)]
        imgs = [i for i in imgs if i]
        if not imgs and g(row, "image_url"):
            imgs = [g(row, "image_url")]
        if not imgs:
            continue
        rows.append({
            "title": title,
            "brand": g(row, "brand", "vendor") or "Unknown",
            "description": strip_html(g(row, "description", "body_html")),
            "images": imgs,
            "base_price_cents": cents,
            "currency": currency,
            "category": g(row, "category", "product_type"),
            "sku": g(row, "sku"),
            "stock": int(float(g(row, "stock", "inventory") or "10")),
            "source": "supplier:csv",
            "source_id": g(row, "sku", "id") or slugify(title),
            "source_url": g(row, "url", "link"),
            "variants": [],
        })
    return rows
