"""Expanded mobile and iPad catalogue. Indicative USD prices; supplier stock is never implied."""
import json
from db import query

# Brand, model, indicative USD price. Models are catalogue suggestions, not a live-stock feed.
CATALOG = {
    "Xiaomi": [
        ("Xiaomi 17 Ultra", 1099), ("Xiaomi 17 Pro Max", 999), ("Xiaomi 17 Pro", 899),
        ("Xiaomi 17", 799), ("Xiaomi 15 Ultra", 999), ("Xiaomi 15", 699),
        ("Xiaomi 15T Pro", 649), ("Xiaomi 15T", 499), ("Xiaomi 14 Ultra", 899),
        ("Xiaomi 14", 649), ("Xiaomi 14T Pro", 599), ("Xiaomi 14T", 449),
        ("Xiaomi 13T Pro", 499), ("Xiaomi 13T", 399), ("Xiaomi MIX Flip", 899),
    ],
    "Redmi": [
        ("Redmi Note 15 Pro+ 5G", 399), ("Redmi Note 15 Pro 5G", 329), ("Redmi Note 15 5G", 249),
        ("Redmi Note 14 Pro+ 5G", 369), ("Redmi Note 14 Pro 5G", 299), ("Redmi Note 14 5G", 229),
        ("Redmi Note 13 Pro+ 5G", 329), ("Redmi Note 13 Pro 5G", 269), ("Redmi Note 13 5G", 199),
        ("Redmi 15 5G", 199), ("Redmi 15", 169), ("Redmi 15C", 129),
        ("Redmi 14C", 119), ("Redmi 13", 139), ("Redmi A3", 89),
    ],
    "POCO": [
        ("POCO F8 Ultra", 699), ("POCO F8 Pro", 549), ("POCO F7 Ultra", 599),
        ("POCO F7 Pro", 449), ("POCO F7", 349), ("POCO X8 Pro", 329),
        ("POCO X7 Pro", 299), ("POCO X7", 229), ("POCO X6 Pro", 249),
        ("POCO X6", 199), ("POCO M8 Pro", 249), ("POCO M8", 199),
        ("POCO M7 Pro 5G", 179), ("POCO M7", 149), ("POCO C75", 99),
    ],
    "Vivo": [
        ("vivo X300 Pro", 999), ("vivo X300", 799), ("vivo X200 Pro", 899),
        ("vivo X200", 699), ("vivo V70", 499), ("vivo V60", 449),
        ("vivo V50", 399), ("vivo V40", 349), ("vivo V40 Lite", 249),
        ("vivo Y500", 249), ("vivo Y300 Pro", 229), ("vivo Y200", 199),
        ("vivo Y100", 169), ("vivo Y29", 149), ("vivo Y19s", 119),
    ],
    "OPPO": [
        ("OPPO Find X9 Pro", 999), ("OPPO Find X9", 799), ("OPPO Find X8 Pro", 899),
        ("OPPO Find X8", 699), ("OPPO Reno 15 Pro", 649), ("OPPO Reno 15", 499),
        ("OPPO Reno 14 Pro", 599), ("OPPO Reno 14", 449), ("OPPO Reno 13 Pro", 499),
        ("OPPO Reno 13", 399), ("OPPO A6 Pro", 299), ("OPPO A5 Pro", 249),
        ("OPPO A5", 179), ("OPPO A3x", 129), ("OPPO A3", 149),
    ],
    "Infinix": [
        ("Infinix ZERO 40 5G", 349), ("Infinix ZERO 40", 299), ("Infinix NOTE 60 Pro", 399),
        ("Infinix NOTE 60", 329), ("Infinix NOTE 50 Pro+ 5G", 349), ("Infinix NOTE 50 Pro", 249),
        ("Infinix NOTE 50", 199), ("Infinix GT 30 Pro", 299), ("Infinix GT 30", 229),
        ("Infinix HOT 60 Pro+", 199), ("Infinix HOT 60 Pro", 179), ("Infinix HOT 60", 149),
        ("Infinix HOT 50 Pro+", 179), ("Infinix SMART 10", 99), ("Infinix SMART 9", 89),
    ],
    "Tecno": [
        ("TECNO PHANTOM V Fold2", 899), ("TECNO PHANTOM V Flip2", 599), ("TECNO CAMON 40 Premier 5G", 399),
        ("TECNO CAMON 40 Pro 5G", 299), ("TECNO CAMON 40 Pro", 249), ("TECNO CAMON 40", 199),
        ("TECNO POVA 7 Ultra 5G", 299), ("TECNO POVA 7 Pro 5G", 249), ("TECNO POVA 7", 179),
        ("TECNO SPARK 40 Pro+", 199), ("TECNO SPARK 40 Pro", 169), ("TECNO SPARK 40", 129),
        ("TECNO SPARK 30 Pro", 149), ("TECNO POP 9", 99), ("TECNO POP 8", 89),
    ],
    "OnePlus": [
        ("OnePlus 15", 899), ("OnePlus 15R", 599), ("OnePlus 13", 799),
        ("OnePlus 13R", 549), ("OnePlus 13T", 499), ("OnePlus 12", 699),
        ("OnePlus 12R", 449), ("OnePlus 11", 499), ("OnePlus Nord 5", 399),
        ("OnePlus Nord 4", 349), ("OnePlus Nord CE5", 299), ("OnePlus Nord CE4", 249),
        ("OnePlus Nord 3", 299), ("OnePlus Open", 1199), ("OnePlus Open 2", 1299),
    ],
    "Google Pixel": [
        ("Google Pixel 10 Pro XL", 1099), ("Google Pixel 10 Pro", 999), ("Google Pixel 10", 799),
        ("Google Pixel 10a", 499), ("Google Pixel 9 Pro Fold", 1499), ("Google Pixel 9 Pro XL", 999),
        ("Google Pixel 9 Pro", 899), ("Google Pixel 9", 699), ("Google Pixel 9a", 499),
        ("Google Pixel 8 Pro", 699), ("Google Pixel 8", 549), ("Google Pixel 8a", 399),
        ("Google Pixel 7 Pro", 499), ("Google Pixel 7a", 299), ("Google Pixel Fold", 899),
    ],
}

IPADS = [
    ("iPad Pro 13-inch M5", 1299), ("iPad Pro 11-inch M5", 999),
    ("iPad Pro 13-inch M4", 1199), ("iPad Pro 11-inch M4", 899),
    ("iPad Air 13-inch M3", 799), ("iPad Air 11-inch M3", 599),
    ("iPad Air 13-inch M2", 699), ("iPad Air 11-inch M2", 499),
    ("iPad mini A17 Pro", 499), ("iPad 11-inch A16", 349),
    ("iPad 10th Generation", 299), ("iPad Pro 12.9-inch M2", 899),
    ("iPad Pro 11-inch M2", 699), ("iPad Air 5th Generation M1", 399),
    ("iPad mini 6th Generation", 349),
]

# Verified model-specific product photography (direct image files).
MODEL_IMAGES = {
    "Xiaomi 17 Ultra": "https://res.plaisio.gr/c_limit%2Cf_auto%2Cw_2048%2Cq_75/d_Shared%3ANotFound%3Aproduct-notfound.jpg/Shared/Product/Images/5076048.jpg",
    "Redmi Note 15 Pro+ 5G": "https://fotosuraj.com/117645-thickbox_default/xiaomi-redmi-note-15-pro-5g-12gb-512gb-cafe-moca.jpg",
    "POCO F8 Ultra": "https://swiftronicsinc.com/cdn/shop/files/465e54833786d2e187a5a003e70abd45.webp?v=1764702632&width=1946",
    "vivo X300 Pro": "https://eu-exstatic-vivofs.vivo.com/8Xa6evfY85lu15Pb/1761645272254/51e78d0f8a9936a8dbb57cb160923285.png",
    "OPPO Find X9 Pro": "https://www.pingafps.com.br/cdn/shop/files/download_9_51201687-fac3-4afb-8499-c5d66384e888.png?v=1765672393&width=2000",
    "TECNO PHANTOM V Fold2": "https://cellmart.pk/wp-content/uploads/2024/12/tecno-phantom-vfold2-blue-cellmart.webp",
    "OnePlus 15": "https://api.technopolis.bg/medias/Product-zoom-509337.jpg?context=bWFzdGVyfHJvb3R8MzA4NTQwfGltYWdlL2pwZWd8YURreUwyZzBZUzgxTURZNU5qWXlNVGMxTWpNMU1DOVFjbTlrZFdOMExYcHZiMjFmTlRBNU16TTNMbXB3Wnd8NTYxMjdlZDMzNDJmNzMyMWViN2ExMGU3OGNkZmY0MWI5MTk1MWQ4NGRjNGY4ZWM2ZjFiOTg4YjQ0ZGUzNWQ4MA",
    "Google Pixel 10 Pro XL": "https://static01.galaxus.com/productimages/4/0/7/5/3/0/7/2/7/9/5/9/6/6/6/1/9/0/01985fc3-d8ec-7f09-8609-f347dc5b6ae6_sea.jpeg",
}

BRAND_URLS = {
    "Xiaomi": "https://www.mi.com/global/",
    "Redmi": "https://www.mi.com/global/",
    "POCO": "https://www.po.co/global/",
    "Vivo": "https://www.vivo.com/",
    "OPPO": "https://www.oppo.com/",
    "Infinix": "https://www.infinixmobility.com/",
    "Tecno": "https://www.tecno-mobile.com/",
    "OnePlus": "https://www.oneplus.com/",
    "Google Pixel": "https://store.google.com/category/phones",
    "Apple": "https://www.apple.com/ipad/",
}

def _seed_collection(db, brand, models, slug, title, parent_id, url, tablet=False):
    row = query("SELECT id FROM categories WHERE slug=?", (slug,), one=True)
    if not row:
        db.execute("""INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,description,sort)
                      VALUES(?,?,?,?,?,?,?)""",
                   (slug, title, parent_id, parent_id, "tablet" if tablet else "smartphone",
                    f"{title} catalogue. Prices are indicative USD; supplier availability is confirmed before payment.",
                    30 if tablet else 10))
        row = query("SELECT id FROM categories WHERE slug=?", (slug,), one=True)
    cid = row["id"]
    for name, price in models:
        product_slug = name.lower().replace(" ", "-").replace("+", "plus").replace("/", "-")
        specs = {
            "Brand": brand, "Model": name,
            "Storage options": "128GB, 256GB, 512GB" if not tablet else "128GB, 256GB, 512GB, 1TB",
            "Colour options": "Black, Silver, Blue, Green",
            "Currency": "USD",
            "Price note": "Indicative catalogue estimate only. Confirm exact storage, region, warranty, supplier quote and availability before payment."
        }
        description = (f"{name}. {brand} device catalogue listing. Select an available configuration; "
                       "final supplier price, warranty and stock are confirmed before payment.")
        existing = query("SELECT id FROM products WHERE slug=?", (product_slug,), one=True)
        if existing:
            pid = existing["id"]
            db.execute("""UPDATE products SET brand=?,model=?,category_id=?,description=?,specs=?,
                          base_price_cents=?,currency='USD',stock_mode='availability',stock=0,
                          is_active=1,source='catalogue',source_url=? WHERE id=?""",
                       (brand, name, cid, description, json.dumps(specs), price*100, url, pid))
        else:
            cur = db.execute("""INSERT INTO products
                (slug,name,brand,model,category_id,description,specs,base_price_cents,currency,
                 stock,stock_mode,sku,featured,is_active,shipping_note,delivery_min_days,
                 delivery_max_days,source,source_url)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (product_slug,name,brand,name,cid,description,json.dumps(specs),price*100,"USD",
                 0,"availability",("TAB-" if tablet else "MOB-")+product_slug.upper(),
                 0,1,"Supplier stock, warranty and delivery are confirmed before payment.",
                 5,14,"catalogue",url))
            pid = cur.lastrowid
        # Preserve existing photos, and set only verified model-specific image files.
        image_url = MODEL_IMAGES.get(name)
        image_row = query("SELECT id,url FROM product_images WHERE product_id=? ORDER BY sort,id LIMIT 1", (pid,), one=True)
        if image_url:
            if image_row:
                db.execute("UPDATE product_images SET url=?, alt=? WHERE id=?",
                           (image_url, f"{name} product photo", image_row["id"]))
            else:
                db.execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",
                           (pid, image_url, f"{name} product photo"))
        elif image_row and image_row["url"] == "/static/img/smartphone-product.svg":
            # Remove the earlier generic artwork; never pass it off as a real model photo.
            db.execute("DELETE FROM product_images WHERE id=?", (image_row["id"],))
        for sort, value in enumerate(["128GB","256GB","512GB"] if not tablet else ["128GB","256GB","512GB","1TB"]):
            db.execute("""INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind)
                          VALUES(?,?,?,?,?)""", (pid,"Storage",value,sort,"other"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name='Storage' AND value=?",
                         (pid,value),one=True):
                db.execute("INSERT INTO product_variants(product_id,name,value,stock) VALUES(?,?,?,0)",
                           (pid,"Storage",value))
        for sort,value in enumerate(["Black","Silver","Blue","Green"]):
            db.execute("""INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind)
                          VALUES(?,?,?,?,?)""", (pid,"Colour",value,sort,"color"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name='Colour' AND value=?",
                         (pid,value),one=True):
                db.execute("INSERT INTO product_variants(product_id,name,value,stock) VALUES(?,?,?,0)",
                           (pid,"Colour",value))

def seed_expanded_mobile_catalog(db):
    parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    if not parent:
        db.execute("""INSERT INTO categories(slug,name,icon,description,sort)
                      VALUES('smartphones','Smartphones','smartphone','Mobile phones and smartphones.',2)""")
        parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    for brand, models in CATALOG.items():
        slug = brand.lower().replace(" ", "-") + "-phones"
        _seed_collection(db, brand, models, slug, f"{brand} Phones", parent["id"],
                         BRAND_URLS[brand], tablet=False)
    tablet_parent = query("SELECT id FROM categories WHERE slug='computers'", one=True)
    if not tablet_parent:
        db.execute("""INSERT INTO categories(slug,name,icon,description,sort)
                      VALUES('computers','Computers & Tablets','laptop','Computers and tablets.',3)""")
        tablet_parent = query("SELECT id FROM categories WHERE slug='computers'", one=True)
    _seed_collection(db, "Apple", IPADS, "apple-ipads", "Apple iPads",
                     tablet_parent["id"], BRAND_URLS["Apple"], tablet=True)
    db.commit()
