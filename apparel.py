"""Boys/Men and Girls/Women catalogue expansion.

Adds the requested apparel, footwear, accessory, jewellery and beauty
subcategories beneath the existing `boys-men` / `girls-women` parents, maps
real supplier products into them, and provides clearly-marked sample listings
for any subcategory a real supplier feed cannot fill.

Honesty rules (see AGENTS.md):
- Real supplier products come from public Shopify `products.json` endpoints:
  genuine titles, descriptions, vendor, prices, variants and availability.
- Sample listings are only used to fill genuine gaps. They carry
  `source='sample'`, a visible "Sample" badge and a plain-language note that
  they are illustrative, not live supplier SKUs.
- No fabricated brands, reviews or stock quantities.
"""
import html
import os
import re

# --------------------------------------------------------------------------- #
# Requested subcategories (parent_slug, slug, name, description, sort, sample)
# `sample` = (singular listing name, demo price in cents)
# --------------------------------------------------------------------------- #
SUBCATEGORIES = [
    # ---------------- Boys / Men ----------------
    ("boys-men", "men-tshirts", "T-Shirts",
     "Everyday and premium tees for men and boys.", 101,
     ("Cotton Crew T-Shirt", 1999)),
    ("boys-men", "men-shirts", "Shirts",
     "Casual, formal and button-down shirts.", 102,
     ("Oxford Button-Down Shirt", 3499)),
    ("boys-men", "men-jeans", "Jeans",
     "Straight, slim and relaxed denim.", 103,
     ("Slim Straight Jeans", 4999)),
    ("boys-men", "men-trousers", "Trousers",
     "Chinos, tailored trousers and joggers.", 104,
     ("Tailored Chino Trousers", 3999)),
    ("boys-men", "men-shorts", "Shorts",
     "Casual and active shorts.", 105,
     ("Everyday Cotton Shorts", 2499)),
    ("boys-men", "men-shalwar-kameez", "Shalwar Kameez",
     "Traditional shalwar kameez sets.", 106,
     ("Classic Shalwar Kameez", 3999)),
    ("boys-men", "men-kurta", "Kurta",
     "Embroidered and plain kurtas.", 107,
     ("Embroidered Cotton Kurta", 3499)),
    ("boys-men", "men-jackets-coats", "Jackets & Coats",
     "Jackets, coats, blazers and overshirts.", 108,
     ("Lightweight Field Jacket", 6999)),
    ("boys-men", "men-formal-shoes", "Formal Shoes",
     "Derbies, oxfords, loafers and boots.", 109,
     ("Leather Derby Shoes", 8999)),
    ("boys-men", "men-sneakers", "Sneakers",
     "Everyday, running and court sneakers.", 110,
     ("Everyday Low-Top Sneakers", 5999)),
    ("boys-men", "men-sandals-slippers", "Sandals & Slippers",
     "Slides, sandals and house slippers.", 111,
     ("Comfort Slide Sandals", 2499)),
    ("boys-men", "men-watches", "Watches",
     "Minimal, sports and classic watches.", 112,
     ("Minimal Steel Watch", 8999)),
    ("boys-men", "men-wallets-belts", "Wallets & Belts",
     "Leather wallets, cardholders and belts.", 113,
     ("Leather Card Wallet", 2999)),
    ("boys-men", "men-sunglasses", "Sunglasses",
     "Polarised and acetate sunglasses.", 114,
     ("Polarised Sunglasses", 3999)),
    ("boys-men", "men-bags-backpacks", "Bags & Backpacks",
     "Backpacks, messengers and day bags.", 115,
     ("Canvas Day Backpack", 4999)),
    ("boys-men", "men-travel-accessories", "Travel Accessories",
     "Luggage, organisers and travel gear.", 116,
     ("Cabin Travel Organiser", 3499)),
    ("boys-men", "men-perfumes", "Perfumes",
     "Cologne, eau de parfum and fragrance.", 117,
     ("Signature Eau de Parfum", 5499)),
    ("boys-men", "men-grooming", "Grooming & Personal Care",
     "Beard, shave, skin and body care for men.", 118,
     ("Beard Grooming Kit", 2999)),
    ("boys-men", "men-sportswear", "Sportswear & Gym",
     "Training tees, shorts, joggers and activewear.", 119,
     ("Performance Training Tee", 2999)),
    ("boys-men", "men-sport-accessories", "Sport Accessories",
     "Gym, training and outdoor accessories.", 120,
     ("Gym Training Accessory Set", 2499)),
    ("boys-men", "men-jewellery", "Jewellery & Chains",
     "Rings, bracelets and chains for men.", 121,
     ("Stainless Steel Chain Bracelet", 3499)),
    # ---------------- Girls / Women ----------------
    ("girls-women", "women-sarees", "Sarees",
     "Indian sarees including silk, Banarasi, chiffon, georgette, cotton and festive styles.", 100,
     ("Traditional Indian Saree", 8999)),
    ("girls-women", "women-kurtis", "Kurtis & Kurta Sets",
     "Everyday kurtis, kurta sets, straight kurtas and festive styles.", 100,
     ("Printed Cotton Kurti", 2999)),
    ("girls-women", "women-ethnic-footwear", "Indian Ethnic Footwear",
     "Punjabi juttis, mojari, Kolhapuri chappals and traditional sandals.", 109,
     ("Embroidered Punjabi Jutti", 3499)),
    ("girls-women", "women-ethnic-jewellery", "Indian Traditional Jewellery",
     "Kundan, Polki, Meenakari, temple jewellery, jhumkas and bridal sets.", 113,
     ("Kundan Jhumka Earrings", 2499)),
    ("girls-women", "women-dupattas", "Dupattas & Stoles",
     "Chiffon, Banarasi, embroidered, phulkari and festive dupattas.", 105,
     ("Embroidered Festive Dupatta", 2499)),
    ("girls-women", "women-dresses", "Dresses",
     "Midi, maxi, wrap and everyday dresses.", 101,
     ("Midi Wrap Dress", 5499)),
    ("girls-women", "women-shirts-tops", "Shirts & Tops",
     "Blouses, shirts, tees and tops.", 102,
     ("Relaxed Cotton Blouse", 3499)),
    ("girls-women", "women-jeans", "Jeans",
     "High-rise, straight and relaxed denim.", 103,
     ("High-Rise Straight Jeans", 4999)),
    ("girls-women", "women-trousers", "Trousers",
     "Wide-leg, tailored and casual trousers.", 104,
     ("Wide-Leg Trousers", 3999)),
    ("girls-women", "women-shalwar-kameez-suits", "Shalwar Kameez & Suits",
     "Stitched and unstitched South Asian suits.", 105,
     ("Embroidered Three-Piece Suit", 6999)),
    ("girls-women", "women-swimwear", "Swimwear",
     "Bikinis, swimsuits and beachwear.", 106,
     ("Classic One-Piece Swimsuit", 4999)),
    ("girls-women", "women-abayas-hijabs", "Abayas & Hijabs",
     "Modest abayas, hijabs and coverings.", 106,
     ("Open-Front Abaya", 5499)),
    ("girls-women", "women-bridal", "Bridal Wear",
     "Bridal gowns, lehengas and wedding wear.", 107,
     ("Embellished Bridal Gown", 24999)),
    ("girls-women", "women-party", "Party Wear",
     "Evening, cocktail and occasion wear.", 108,
     ("Sequin Party Dress", 7999)),
    ("girls-women", "women-casual", "Casual Wear",
     "Everyday casual outfits and sets.", 109,
     ("Everyday Casual Set", 4499)),
    ("girls-women", "women-heels", "Heels",
     "Heels, pumps, wedges and block heels.", 110,
     ("Block-Heel Sandals", 5999)),
    ("girls-women", "women-sneakers", "Sneakers",
     "Everyday, court and running sneakers.", 111,
     ("Everyday Court Sneakers", 5499)),
    ("girls-women", "women-flats", "Flats",
     "Ballet flats, loafers and mules.", 112,
     ("Ballet Flats", 3999)),
    ("girls-women", "women-sandals", "Sandals",
     "Flat, strappy and comfort sandals.", 113,
     ("Flat Strap Sandals", 3499)),
    ("girls-women", "women-gold-jewellery", "Gold Jewellery",
     "Gold and gold-plated fine jewellery.", 114,
     ("Gold-Plated Pendant", 6999)),
    ("girls-women", "women-silver-jewellery", "Silver Jewellery",
     "Sterling silver fine jewellery.", 115,
     ("Sterling Silver Studs", 4999)),
    ("girls-women", "women-fashion-jewellery", "Fashion Jewellery",
     "Costume and fashion jewellery sets.", 116,
     ("Layered Fashion Necklace", 2999)),
    ("girls-women", "women-rings", "Rings",
     "Stacking, statement and fine rings.", 117,
     ("Minimal Stacking Ring", 2999)),
    ("girls-women", "women-necklaces", "Necklaces",
     "Chains, pendants and layered necklaces.", 118,
     ("Fine Chain Necklace", 3999)),
    ("girls-women", "women-earrings", "Earrings",
     "Studs, hoops and drop earrings.", 119,
     ("Classic Hoop Earrings", 2499)),
    ("girls-women", "women-bracelets", "Bracelets",
     "Chain, charm and bangle bracelets.", 120,
     ("Charm Bracelet", 2999)),
    ("girls-women", "women-handbags-purses", "Handbags & Purses",
     "Totes, clutches, shoulder bags and purses.", 121,
     ("Structured Tote Bag", 6999)),
    ("girls-women", "women-wallets", "Wallets",
     "Zip wallets, cardholders and coin purses.", 122,
     ("Zip-Around Wallet", 3499)),
    ("girls-women", "women-backpacks", "Backpacks",
     "Mini, city and travel backpacks.", 123,
     ("Mini City Backpack", 4999)),
    ("girls-women", "women-watches", "Watches & Timepieces",
     "Slim, mesh and fashion watches.", 124,
     ("Slim Mesh Watch", 7999)),
    ("girls-women", "women-sunglasses", "Sunglasses",
     "Oversized, cat-eye and classic sunglasses.", 125,
     ("Oversized Sunglasses", 3499)),
    ("girls-women", "women-makeup", "Makeup",
     "Lips, eyes, face and complexion makeup.", 126,
     ("Everyday Lip & Eye Set", 3999)),
    ("girls-women", "women-skincare", "Skincare",
     "Cleansers, serums, moisturisers and SPF.", 127,
     ("Hydrating Skincare Set", 4499)),
    ("girls-women", "women-haircare", "Haircare",
     "Shampoo, conditioner, masks and styling.", 128,
     ("Repair Shampoo & Mask", 3499)),
    ("girls-women", "women-perfumes", "Perfumes",
     "Eau de parfum, body mists and fragrance.", 129,
     ("Floral Eau de Parfum", 5499)),
    ("girls-women", "women-beauty-tools", "Beauty Tools",
     "Brushes, sponges and beauty accessories.", 130,
     ("Makeup Brush Set", 2999)),
    ("girls-women", "women-personal-care", "Personal Care",
     "Body, bath, nail and everyday personal care.", 131,
     ("Body Care Essentials", 2499)),
]

APPAREL_SLUGS = [row[1] for row in SUBCATEGORIES]


def ensure_apparel(db):
    """Create the requested subcategories beneath the two apparel parents.

    Idempotent: existing rows are never deleted and their products are never
    touched. Re-running only creates missing subcategories (or repairs the
    parent link if the parent moved).
    """
    parents = {r["slug"]: r["id"] for r in
               db.execute("SELECT id, slug FROM categories WHERE slug IN ('boys-men','girls-women')")}
    for parent_slug, slug, name, description, sort, _sample in SUBCATEGORIES:
        parent_id = parents.get(parent_slug)
        if parent_id is None:
            continue
        db.execute(
            """INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,
                                      description,sort)
               VALUES(?,?,?,?,'tag',?,?)
               ON CONFLICT(slug) DO UPDATE SET
                 name=excluded.name,
                 parent_category_id=excluded.parent_category_id,
                 parent_id=excluded.parent_id""",
            (slug, name, parent_id, parent_id, description, sort))
    db.execute("CREATE INDEX IF NOT EXISTS idx_categories_parent "
               "ON categories(parent_category_id)")

    # Repair legacy misclassified swimwear already sitting in the salwar/suit
    # category. Only unmistakable swimwear terms are moved; all other products
    # and their prices, stock, images, orders and identifiers remain untouched.
    swim = db.execute("SELECT id FROM categories WHERE slug='women-swimwear'").fetchone()
    salwar = db.execute("SELECT id FROM categories WHERE slug='women-shalwar-kameez-suits'").fetchone()
    if swim and salwar:
        db.execute(
            """UPDATE products SET category_id=?
               WHERE category_id=? AND (
                 lower(coalesce(name,'')) LIKE '%bikini%' OR
                 lower(coalesce(name,'')) LIKE '%swimwear%' OR
                 lower(coalesce(name,'')) LIKE '%swimsuit%' OR
                 lower(coalesce(name,'')) LIKE '%bathing suit%' OR
                 lower(coalesce(description,'')) LIKE '%bikini%' OR
                 lower(coalesce(description,'')) LIKE '%swimwear%' OR
                 lower(coalesce(description,'')) LIKE '%swimsuit%' OR
                 lower(coalesce(description,'')) LIKE '%bathing suit%'
               )""",
            (swim["id"], salwar["id"]))
    return True


# --------------------------------------------------------------------------- #
# Real supplier storefronts (public Shopify products.json)
# gender: men | women | neutral (infer from title/tags, then fall back)
# default: subcategory slug used when no keyword rule matches
# --------------------------------------------------------------------------- #
APPAREL_STORES = [
    # Men's / unisex apparel
    {"url": "https://www.taylorstitch.com", "gender": "men", "default": "men-shirts", "currency": "USD"},
    {"url": "https://beckettsimonon.com", "gender": "men", "default": "men-formal-shoes", "currency": "USD"},
    {"url": "https://www.thursdayboots.com", "gender": "men", "default": "men-formal-shoes", "currency": "USD"},
    {"url": "https://www.mephisto.com", "gender": "neutral", "default": "men-formal-shoes", "currency": "EUR"},
    {"url": "https://www.beardbrand.com", "gender": "men", "default": "men-grooming", "currency": "USD"},
    {"url": "https://www.hylete.com", "gender": "neutral", "default": "men-sportswear", "currency": "USD"},
    {"url": "https://gymshark.com", "gender": "neutral", "default": "men-sportswear", "currency": "USD"},
    {"url": "https://www.tentree.com", "gender": "neutral", "default": "men-tshirts", "currency": "USD"},
    # Footwear
    {"url": "https://www.allbirds.com", "gender": "neutral", "default": "men-sneakers", "currency": "USD"},
    {"url": "https://www.aldoshoes.com", "gender": "neutral", "default": "women-heels", "currency": "USD"},
    {"url": "https://www.rothys.com", "gender": "women", "default": "women-flats", "currency": "USD"},
    # Watches / sunglasses
    {"url": "https://www.mvmt.com", "gender": "neutral", "default": "men-watches", "currency": "USD"},
    {"url": "https://www.danielwellington.com", "gender": "neutral", "default": "men-watches", "currency": "EUR"},
    {"url": "https://www.knockaround.com", "gender": "neutral", "default": "men-sunglasses", "currency": "USD"},
    {"url": "https://shadyrays.com", "gender": "neutral", "default": "men-sunglasses", "currency": "USD"},
    # Bags / travel
    {"url": "https://www.herschel.com", "gender": "neutral", "default": "men-bags-backpacks", "currency": "USD"},
    {"url": "https://www.nomatic.com", "gender": "neutral", "default": "men-travel-accessories", "currency": "USD"},
    {"url": "https://www.cuyana.com", "gender": "women", "default": "women-handbags-purses", "currency": "USD"},
    # Indian fashion and ethnic wear (public supplier storefront feeds)
    {"url": "https://www.libas.in", "gender": "women", "default": "women-kurtis", "currency": "INR"},
    {"url": "https://www.kalkifashion.com", "gender": "women", "default": "women-bridal", "currency": "INR"},
    {"url": "https://aachho.com", "gender": "women", "default": "women-sarees", "currency": "INR"},
    {"url": "https://www.wforwoman.com", "gender": "women", "default": "women-kurtis", "currency": "INR"},
    {"url": "https://www.fabindia.com", "gender": "women", "default": "women-shalwar-kameez-suits", "currency": "INR"},
    {"url": "https://www.peachmode.com", "gender": "women", "default": "women-sarees", "currency": "INR"},
    # South Asian / modest wear
    {"url": "https://www.gulahmedshop.com", "gender": "women", "default": "women-shalwar-kameez-suits", "currency": "PKR"},
    {"url": "https://www.aabcollection.com", "gender": "women", "default": "women-abayas-hijabs", "currency": "GBP"},
    {"url": "https://www.windsorstore.com", "gender": "women", "default": "women-dresses", "currency": "USD"},
    # Jewellery
    {"url": "https://www.mejuri.com", "gender": "neutral", "default": "women-gold-jewellery", "currency": "USD"},
    {"url": "https://www.puravidabracelets.com", "gender": "neutral", "default": "women-bracelets", "currency": "USD"},
    # Beauty
    {"url": "https://www.fentybeauty.com", "gender": "women", "default": "women-makeup", "currency": "USD"},
    {"url": "https://www.glossier.com", "gender": "women", "default": "women-skincare", "currency": "USD"},
    {"url": "https://www.morphe.com", "gender": "women", "default": "women-makeup", "currency": "USD"},
    {"url": "https://colourpop.com", "gender": "women", "default": "women-makeup", "currency": "USD"},
    {"url": "https://www.realtechniques.com", "gender": "women", "default": "women-beauty-tools", "currency": "USD"},
    {"url": "https://www.oliveandjune.com", "gender": "women", "default": "women-personal-care", "currency": "USD"},
    {"url": "https://www.verbproducts.com", "gender": "women", "default": "women-haircare", "currency": "USD"},
    {"url": "https://www.oakcha.com", "gender": "neutral", "default": "women-perfumes", "currency": "USD"},
]

_WOMEN = re.compile(r"\b(women|womens|women's|woman|ladies|lady|female|girls?|her)\b")
_MEN = re.compile(r"\b(men|mens|men's|man|male|boys?|his)\b")


def detect_gender(store_gender, hay, default_sub):
    if _WOMEN.search(hay):
        return "women"
    if _MEN.search(hay):
        return "men"
    if store_gender in ("men", "women"):
        return store_gender
    return "women" if str(default_sub).startswith("women-") else "men"


def _norm(text):
    return re.sub(r"\s+", " ", str(text or "").lower().replace("’", "'")).strip()


# Ordered rules: (compiled pattern, men slug, women slug). First match wins.
_RULES = [
    # Swimwear must be classified before generic "suit" / clothing rules.
    (re.compile(r"\b(swimwear|swimsuit|swim suit|bikini|bikinis|bathing suit|rash guard|boardshorts?)\b"),
     "women-swimwear", "women-swimwear"),
    (re.compile(r"\b(saree|sari|banarasi saree|silk saree|georgette saree|chiffon saree)\b"),
     "women-sarees", "women-sarees"),
    (re.compile(r"\b(jutti|juttis|mojari|mojaris|kolhapuri|kolhapuri chappal|ethnic footwear)\b"),
     "women-ethnic-footwear", "women-ethnic-footwear"),
    (re.compile(r"\b(kundan|polki|meenakari|temple jewellery|temple jewelry|jhumka|jhumki)\b"),
     "women-ethnic-jewellery", "women-ethnic-jewellery"),
    (re.compile(r"\b(dupatta|phulkari|chunni|stole)\b"),
     "women-dupattas", "women-dupattas"),
    (re.compile(r"\b(kurti|kurtis|kurta set|kurta sets|anarkali kurta)\b"),
     "women-kurtis", "women-kurtis"),
    (re.compile(r"\b(shalwar|salwar|kameez|stitched suit|unstitched suit)\b"),
     "men-shalwar-kameez", "women-shalwar-kameez-suits"),
    (re.compile(r"\bkurta\b"), "men-kurta", "women-shalwar-kameez-suits"),
    (re.compile(r"\b(abaya|abayas|hijab|hijabs|khimar|niqab|jilbab|modest wear)\b"),
     "women-abayas-hijabs", "women-abayas-hijabs"),
    (re.compile(r"\b(bridal|wedding gown|lehenga|lehengas)\b"),
     "women-bridal", "women-bridal"),
    (re.compile(r"\b(dress|dresses|midi dress|maxi dress)\b"),
     "women-dresses", "women-dresses"),
    (re.compile(r"\b(party|evening|cocktail|prom)\b"), "women-party", "women-party"),
    (re.compile(r"\b(heel|heels|pump|pumps|stiletto|stilettos|wedge|wedges)\b"),
     "women-heels", "women-heels"),
    (re.compile(r"\b(flat|flats|ballet|loafer|loafers|mule|mules)\b"),
     "men-formal-shoes", "women-flats"),
    (re.compile(r"\b(sneaker|sneakers|trainer|trainers|running shoe|running shoes|runner|runners)\b"),
     "men-sneakers", "women-sneakers"),
    (re.compile(r"\b(sandal|sandals|slide|slides|flip flop|flip flops|slipper|slippers)\b"),
     "men-sandals-slippers", "women-sandals"),
    (re.compile(r"\b(dress shoe|dress shoes|oxford|derby|brogue|brogues|boot|boots|chelsea boot)\b"),
     "men-formal-shoes", "women-sneakers"),
    (re.compile(r"\b(jean|jeans|denim)\b"), "men-jeans", "women-jeans"),
    (re.compile(r"\b(trouser|trousers|chino|chinos|pant|pants|jogger|joggers|legging|leggings|sweatpant)\b"),
     "men-trousers", "women-trousers"),
    (re.compile(r"\b(short|shorts|boardshort|boardshorts)\b"), "men-shorts", "women-casual"),
    (re.compile(r"\b(t-shirt|tshirt|t shirts?|tee|tees|polo)\b"), "men-tshirts", "women-shirts-tops"),
    (re.compile(r"\b(shirt|button up|button down|oxford shirt|flannel|blouse|top|tank|cami|bodysuit|tunic)\b"),
     "men-shirts", "women-shirts-tops"),
    (re.compile(r"\b(jacket|jackets|coat|coats|parka|blazer|overshirt|fleece|puffer|windbreaker|vest)\b"),
     "men-jackets-coats", "women-casual"),
    (re.compile(r"\bsuit\b"), "men-jackets-coats", "women-shalwar-kameez-suits"),
    (re.compile(r"\b(sport|sports|gym|training|activewear|active wear|performance|workout|yoga|athletic|compression)\b"),
     "men-sportswear", "women-casual"),
    (re.compile(r"\b(watch|watches|timepiece)\b"), "men-watches", "women-watches"),
    (re.compile(r"\b(sunglass|sunglasses|shades|eyewear)\b"),
     "men-sunglasses", "women-sunglasses"),
    (re.compile(r"\b(wallet|wallets|cardholder|card holder)\b"),
     "men-wallets-belts", "women-wallets"),
    (re.compile(r"\bbelt\b"), "men-wallets-belts", "women-wallets"),
    (re.compile(r"\b(handbag|handbags|purse|purses|tote|totes|clutch|clutches|shoulder bag|crossbody)\b"),
     "women-handbags-purses", "women-handbags-purses"),
    (re.compile(r"\b(backpack|backpacks|rucksack)\b"), "men-bags-backpacks", "women-backpacks"),
    (re.compile(r"\b(luggage|suitcase|carry on|duffel|duffle|travel bag|packing cube|packing cubes|weekender)\b"),
     "men-travel-accessories", "women-backpacks"),
    (re.compile(r"\b(bag|bags|messenger|satchel)\b"),
     "men-bags-backpacks", "women-handbags-purses"),
    (re.compile(r"\b(ring|rings)\b"), "men-jewellery", "women-rings"),
    (re.compile(r"\b(necklace|necklaces|pendant|pendants|chain|chains)\b"),
     "men-jewellery", "women-necklaces"),
    (re.compile(r"\b(earring|earrings|stud|studs|hoop|hoops)\b"),
     "men-jewellery", "women-earrings"),
    (re.compile(r"\b(bracelet|bracelets|bangle|bangles|cuff|cuffs)\b"),
     "men-jewellery", "women-bracelets"),
    (re.compile(r"\bgold\b"), "men-jewellery", "women-gold-jewellery"),
    (re.compile(r"\b(silver|sterling)\b"), "men-jewellery", "women-silver-jewellery"),
    (re.compile(r"\b(jewel|jewels|jewellery|jewelry)\b"),
     "men-jewellery", "women-fashion-jewellery"),
    (re.compile(r"\b(perfume|perfumes|parfum|cologne|colognes|fragrance|fragrances|eau de)\b"),
     "men-perfumes", "women-perfumes"),
    (re.compile(r"\b(makeup|make up|lipstick|lip gloss|mascara|foundation|eyeshadow|eye shadow|blush|liner|concealer|bronzer|highlighter|palette)\b"),
     "women-makeup", "women-makeup"),
    (re.compile(r"\b(brush|brushes|sponge|beauty tool|beauty tools|beautyblender|tweezers|lash curler|applicator)\b"),
     "women-beauty-tools", "women-beauty-tools"),
    (re.compile(r"\b(skincare|skin care|serum|moisturizer|moisturiser|cleanser|toner|sunscreen|spf|exfoliant|retinol|face mask|eye cream|face cream|essence)\b"),
     "women-skincare", "women-skincare"),
    (re.compile(r"\b(haircare|hair care|shampoo|conditioner|hair oil|hair mask|hair serum|styling cream|dry shampoo)\b"),
     "women-haircare", "women-haircare"),
    (re.compile(r"\b(grooming|beard|shave|shaving|razor|trimmer|aftershave|moustache|mustache)\b"),
     "men-grooming", "women-personal-care"),
    (re.compile(r"\b(personal care|body wash|body lotion|deodorant|nail polish|nail care|hand cream|bath|soap)\b"),
     "men-grooming", "women-personal-care"),
]


def classify_product(store_gender, product_type, tags, title, default_sub):
    """Return the requested subcategory slug for a supplier product.

    Deterministic keyword rules over the fields the supplier publishes; the
    store's declared gender resolves shared categories (sneakers, watches,
    jewellery). Falls back to the store's default subcategory.
    """
    hay = _norm(" ".join([str(product_type or ""), " ".join(tags or []), str(title or "")]))
    gender = detect_gender(store_gender, hay, default_sub)
    for pattern, men_slug, women_slug in _RULES:
        if pattern.search(hay):
            return men_slug if gender == "men" else women_slug
    return default_sub


# --------------------------------------------------------------------------- #
# Sample listings — used ONLY where a real feed leaves a subcategory empty.
# --------------------------------------------------------------------------- #
STANDARD_SIZES = ["S", "M", "L", "XL"]
STANDARD_COLORS = ["Black", "White", "Navy"]


def _sample_description(name):
    return (
        f"{name}. This is a sample listing used to illustrate the catalogue "
        "layout. It is not a live supplier SKU: the photo, sizes, colours and "
        "stock shown are examples. Replace it with a verified supplier product "
        "before going live."
    )


def sample_svg(name, label="SAMPLE LISTING"):
    """Return a clean placeholder SVG for a sample listing."""
    safe_name = html.escape(name)
    safe_label = html.escape(label)
    words = safe_name.split()
    lines, line = [], ""
    for w in words:
        if len(line) + len(w) + 1 > 22:
            lines.append(line)
            line = w
        else:
            line = f"{line} {w}".strip()
    if line:
        lines.append(line)
    lines = lines[:3]
    text = "".join(
        f'<text x="450" y="{360 + i * 54}" font-family="Arial, Helvetica, sans-serif" '
        f'font-size="46" font-weight="700" fill="#14110C" text-anchor="middle">{ln}</text>'
        for i, ln in enumerate(lines))
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="900" height="900" viewBox="0 0 900 900" role="img" aria-label="{safe_label}: {safe_name}">
  <rect width="900" height="900" fill="#F3EEE6"/>
  <rect x="60" y="60" width="780" height="780" rx="28" fill="#FAF8F5" stroke="#DED5C6" stroke-width="3"/>
  <text x="450" y="250" font-family="Arial, Helvetica, sans-serif" font-size="34" font-weight="700" letter-spacing="6" fill="#FF7A00" text-anchor="middle">{safe_label}</text>
  {text}
  <text x="450" y="690" font-family="Arial, Helvetica, sans-serif" font-size="24" fill="#8A8175" text-anchor="middle">Illustrative item · not a live supplier SKU</text>
</svg>'''


def sample_file_path(static_root, slug):
    return os.path.join(static_root, "img", "samples", f"{slug}.svg")


def write_sample_svg(static_root, slug, name):
    path = sample_file_path(static_root, slug)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(sample_svg(name))
    return f"/static/img/samples/{slug}.svg"
