"""Idempotent starter catalogue for Apple iPhone generations 13–18."""
import json
from db import query

# Indicative USD catalogue prices, not guaranteed live offers. Stock stays zero
# until the store owner confirms physical inventory.
IPHONES = [
    # generation, model, usd, chip, display, rear camera, image
    (13, "iPhone 13 mini", 299, "A15 Bionic", "5.4-inch Super Retina XDR OLED", "12MP dual camera", "https://www.arnotts.ie/electrical/technology/tablets-phones/apple/iphone-13-mini-128gb/2000256332.html"),
    (13, "iPhone 13", 369, "A15 Bionic", "6.1-inch Super Retina XDR OLED", "12MP dual camera", "https://www.zigzag.am/media/catalog/product/cache/811d9bdbaebf1cf745388b9849057259/3/4/3477340.jpg"),
    (13, "iPhone 13 Pro", 469, "A15 Bionic", "6.1-inch Super Retina XDR OLED ProMotion", "12MP triple camera with telephoto", "https://d1eh9yux7w8iql.cloudfront.net/product_images/512403_bb0c9ea1-f956-4a4c-b7d7-d597be0a2226.jpg"),
    (13, "iPhone 13 Pro Max", 529, "A15 Bionic", "6.7-inch Super Retina XDR OLED ProMotion", "12MP triple camera with telephoto", "https://www.yugatech.com/wp-content/uploads/2021/09/Apple-13-series_2.png"),
    (14, "iPhone 14", 309, "A15 Bionic", "6.1-inch Super Retina XDR OLED", "12MP dual camera", "https://multimedia.bbycastatic.ca/multimedia/products/1500x1500/164/16482/16482429.jpg"),
    (14, "iPhone 14 Plus", 359, "A15 Bionic", "6.7-inch Super Retina XDR OLED", "12MP dual camera", "https://i.blogs.es/55c8b1/ifon/840_560.jpeg"),
    (14, "iPhone 14 Pro", 449, "A16 Bionic", "6.1-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://istore.co.na/cdn/shop/products/iPhone14Pro_SpaceBlack_e1992f7b-0359-4fdb-bb0a-a85dfeff8763_2048x.png?v=1664344280"),
    (14, "iPhone 14 Pro Max", 679, "A16 Bionic", "6.7-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://media.ldlc.com/r1600/ld/products/00/05/97/77/LD0005977700_0005977729_0005977763.jpg"),
    (15, "iPhone 15", 419, "A16 Bionic", "6.1-inch Super Retina XDR OLED", "48MP main + 12MP ultra wide", "https://www.dateks.lv/images/pic/2400/2400/039/2251.jpg"),
    (15, "iPhone 15 Plus", 469, "A16 Bionic", "6.7-inch Super Retina XDR OLED", "48MP main + 12MP ultra wide", "https://www.notebookcheck-cn.com/typo3temp/_processed_/9/9/csm_Colors_Apple_iPhone_15_Pro_Max_1d761328fc.jpg"),
    (15, "iPhone 15 Pro", 445, "A17 Pro", "6.1-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cellaphone.com.au/cdn/shop/files/639208-Product-0-I-638301466208518307_457bb3f7-42ab-4656-94b6-d03b948aeea6.jpg?v=1697579793&width=1920"),
    (15, "iPhone 15 Pro Max", 599, "A17 Pro", "6.7-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera with 5x telephoto", "https://ankurelectricals.com/cdn/shop/files/2_6123c21b-c922-4ed9-bdad-89196f94086f.png?v=1739343731"),
    (16, "iPhone 16e", 469, "A18", "6.1-inch Super Retina XDR OLED", "48MP Fusion camera", "https://cdn.jiostore.online/v2/jmd-asp/jdprod/wrkr/products/pictures/item/free/original/apple/494494207/0/dgz2wBedJz-kUM_sq3nTH-Apple-iPhone-16e-494494207-i-1-1200Wx1200H.jpeg"),
    (16, "iPhone 16", 627, "A18", "6.1-inch Super Retina XDR OLED", "48MP Fusion dual camera", "https://www.anmolmobiles.com/cdn/shop/files/Apple-iphone-16-white-128gb-Front-Back-View.png?v=1757338598&width=1946"),
    (16, "iPhone 16 Plus", 729, "A18", "6.7-inch Super Retina XDR OLED", "48MP Fusion dual camera", "https://www.gigantti.fi/resource/blob/6168264/fced04967aaff6e92c2c982ee6f7dc34/apple-iphone-iphone-16-16e-16-plus-16-pro-data.jpg"),
    (16, "iPhone 16 Pro", 829, "A18 Pro", "6.3-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cdn.mobilecity.vn/mobilecity-vn/images/2024/09/iphone-16-pro-titan-tu-nhien.jpg"),
    (16, "iPhone 16 Pro Max", 999, "A18 Pro", "6.9-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera with 5x telephoto", "https://vavgetme.com/cdn/shop/files/16prod4.jpg?v=1761379795"),
    (17, "iPhone 17", 899, "A19", "6.3-inch Super Retina XDR OLED ProMotion 120Hz", "48MP Fusion dual camera", "https://cdn.mafrservices.com/pim-content/UAE/media/product/2258787/1757614204/2258787_main.jpg"),
    (17, "iPhone 17 Pro", 1099, "A19 Pro", "6.3-inch Super Retina XDR OLED ProMotion", "48MP Pro camera system", "https://www.pbtech.co.nz/imgprod/M/P/MPHAPP817212.jpg?h=3366490703"),
    (17, "iPhone 17 Pro Max", 1199, "A19 Pro", "6.9-inch Super Retina XDR OLED ProMotion", "48MP Pro camera system", "https://rauvang.com/data/Product/iphone-17-pro-max-blue-thumb.htm_1757461898.png"),
    (17, "iPhone Air", 1099, "A19 Pro", "6.5-inch Super Retina XDR OLED ProMotion", "48MP Fusion camera", "https://casehappy.co.uk/cdn/shop/collections/iphone_17_range.jpg?v=1759676169"),
    (17, "iPhone 17e", 699, "A19", "6.1-inch Super Retina XDR OLED", "48MP Fusion camera", "https://cdn.jiostore.online/v2/jmd-asp/jdprod/wrkr/products/pictures/item/free/original/apple/494494207/0/dgz2wBedJz-kUM_sq3nTH-Apple-iPhone-16e-494494207-i-1-1200Wx1200H.jpeg"),
    (18, "iPhone Duo", 1999, "A20 Pro", "7.6-inch inner foldable display and 5.4-inch outer display", "48MP Dual Fusion camera system", "https://blob.elporvenir.mx/images/2026/09/09/crop-w1043-h871-hry6pmaayaaqibs-focus-min0.02-0.15-960-690.jpg"),
    (18, "iPhone 18 Pro", 1199, "A20 Pro", "6.3-inch Super Retina XDR OLED ProMotion 120Hz", "48MP Pro Fusion triple camera with variable aperture", "https://assets.odido.nl/648x648/21f041d5de/hc-fg-c_apple_iphone-18-pro_front-back_black_648x648.webp"),
    (18, "iPhone 18 Pro Max", 1299, "A20 Pro", "6.9-inch Super Retina XDR OLED ProMotion 120Hz", "48MP Pro Fusion triple camera with variable aperture", "https://assets.odido.nl/648x648/75a99b89e3/hc-fg-c_apple_iphone-18-pro_front-back_glacier_648x648.webp"),
]

# Storage and finish choices are model-specific. These are catalogue options,
# not a claim that every colour/storage combination is currently in stock.
STORAGE = {
    "iPhone 13 mini": ["128GB", "256GB", "512GB"],
    "iPhone 13": ["128GB", "256GB", "512GB"],
    "iPhone 13 Pro": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 13 Pro Max": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 14": ["128GB", "256GB", "512GB"],
    "iPhone 14 Plus": ["128GB", "256GB", "512GB"],
    "iPhone 14 Pro": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 14 Pro Max": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 15": ["128GB", "256GB", "512GB"],
    "iPhone 15 Plus": ["128GB", "256GB", "512GB"],
    "iPhone 15 Pro": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 15 Pro Max": ["256GB", "512GB", "1TB"],
    "iPhone 16e": ["128GB", "256GB", "512GB"],
    "iPhone 16": ["128GB", "256GB", "512GB"],
    "iPhone 16 Plus": ["128GB", "256GB", "512GB"],
    "iPhone 16 Pro": ["128GB", "256GB", "512GB", "1TB"],
    "iPhone 16 Pro Max": ["256GB", "512GB", "1TB"],
    "iPhone 17": ["256GB", "512GB"],
    "iPhone 17e": ["256GB", "512GB"],
    "iPhone Air": ["256GB", "512GB", "1TB"],
    "iPhone 17 Pro": ["256GB", "512GB", "1TB"],
    "iPhone 17 Pro Max": ["256GB", "512GB", "1TB", "2TB"],
    "iPhone 18 Pro": ["256GB", "512GB", "1TB", "2TB"],
    "iPhone 18 Pro Max": ["256GB", "512GB", "1TB", "2TB"],
    "iPhone Duo": ["256GB", "512GB", "1TB", "2TB"],
}
COLORS = {
    "iPhone 13 mini": ["PRODUCT(RED)", "Starlight", "Midnight", "Blue", "Pink", "Green"],
    "iPhone 13": ["PRODUCT(RED)", "Starlight", "Midnight", "Blue", "Pink", "Green"],
    "iPhone 13 Pro": ["Graphite", "Gold", "Silver", "Sierra Blue", "Alpine Green"],
    "iPhone 13 Pro Max": ["Graphite", "Gold", "Silver", "Sierra Blue", "Alpine Green"],
    "iPhone 14": ["Midnight", "Starlight", "PRODUCT(RED)", "Blue", "Purple", "Yellow"],
    "iPhone 14 Plus": ["Midnight", "Starlight", "PRODUCT(RED)", "Blue", "Purple", "Yellow"],
    "iPhone 14 Pro": ["Deep Purple", "Gold", "Silver", "Space Black"],
    "iPhone 14 Pro Max": ["Deep Purple", "Gold", "Silver", "Space Black"],
    "iPhone 15": ["Black", "Blue", "Green", "Yellow", "Pink"],
    "iPhone 15 Plus": ["Black", "Blue", "Green", "Yellow", "Pink"],
    "iPhone 15 Pro": ["Black Titanium", "White Titanium", "Blue Titanium", "Natural Titanium"],
    "iPhone 15 Pro Max": ["Black Titanium", "White Titanium", "Blue Titanium", "Natural Titanium"],
    "iPhone 16e": ["Black", "White"],
    "iPhone 16": ["Black", "White", "Pink", "Teal", "Ultramarine"],
    "iPhone 16 Plus": ["Black", "White", "Pink", "Teal", "Ultramarine"],
    "iPhone 16 Pro": ["Black Titanium", "White Titanium", "Natural Titanium", "Desert Titanium"],
    "iPhone 16 Pro Max": ["Black Titanium", "White Titanium", "Natural Titanium", "Desert Titanium"],
    "iPhone 17": ["Black", "White", "Mist Blue", "Sage", "Lavender"],
    "iPhone 17e": ["Black", "White"],
    "iPhone Air": ["Sky Blue", "Light Gold", "Cloud White", "Space Black"],
    "iPhone 17 Pro": ["Cosmic Orange", "Deep Blue", "Silver"],
    "iPhone 17 Pro Max": ["Cosmic Orange", "Deep Blue", "Silver"],
    "iPhone 18 Pro": ["Burgundy", "Glacier", "Silver", "Black"],
    "iPhone 18 Pro Max": ["Burgundy", "Glacier", "Silver", "Black"],
    "iPhone Duo": ["Star White", "Night Sky"],
}

def seed_iphone_catalog(db):
    """Create Smartphones > Apple iPhones and idempotently seed all model options."""
    parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    if not parent:
        db.execute("""INSERT INTO categories(slug,name,icon,description,sort)
                      VALUES('smartphones','Smartphones','smartphone','Mobile phones and smartphones.',2)""")
        parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    cat = query("SELECT id FROM categories WHERE slug='apple-iphones'", one=True)
    if not cat:
        db.execute("""INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,description,sort)
                      VALUES('apple-iphones','Apple iPhones',?,?, 'smartphone',
                      'Apple iPhone models from generations 13 through 18.',1)""",
                   (parent["id"], parent["id"]))
        cat = query("SELECT id FROM categories WHERE slug='apple-iphones'", one=True)

    for generation, name, price, chip, display, camera, image in IPHONES:
        slug = name.lower().replace(" ", "-")
        specs = {
            "Generation": f"iPhone {generation} series",
            "Chip": chip, "Display": display, "Rear camera": camera,
            "Connectivity": "5G (model/region dependent)",
            "Connector": "USB-C" if generation >= 15 else "Lightning",
            "Available storage": ", ".join(STORAGE.get(name, [])),
            "Available colours": ", ".join(COLORS.get(name, [])),
            "Currency": "USD",
            "Price note": "Indicative USD catalogue price; exact price depends on storage, condition, region and supplier availability."
        }
        row = query("SELECT id FROM products WHERE slug=?", (slug,), one=True)
        if row:
            pid = row["id"]
            db.execute("UPDATE products SET specs=?, description=? WHERE id=?",
                       (json.dumps(specs),
                        f"{name} smartphone. {display}; {chip}; {camera}. "
                        "Select a listed storage and finish option. Prices are indicative USD estimates, "
                        "not live supplier quotes. Confirm condition, warranty and stock before ordering.", pid))
        else:
            cur = db.execute("""INSERT INTO products
                (slug,name,brand,model,category_id,description,specs,base_price_cents,currency,
                 stock,stock_mode,sku,featured,is_active,shipping_note,delivery_min_days,
                 delivery_max_days,source,source_url)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (slug, name, "Apple", name, cat["id"],
                 f"{name} smartphone. {display}; {chip}; {camera}. "
                 "Select a listed storage and finish option. Prices are indicative USD estimates, "
                 "not live supplier quotes. Confirm condition, warranty and stock before ordering.",
                 json.dumps(specs), price * 100, "USD", 0, "availability",
                 f"APL-{generation}-{slug.upper().replace('-', '')}", 0, 1,
                 "Availability and delivery time confirmed after order enquiry.", 3, 10,
                 "catalogue", "https://www.apple.com/iphone/compare/"))
            pid = cur.lastrowid
        if image:
            existing_image = query("SELECT id FROM product_images WHERE product_id=? ORDER BY sort,id LIMIT 1", (pid,), one=True)
            if existing_image:
                db.execute("UPDATE product_images SET url=?, alt=? WHERE id=?",
                           (image, f"{name} product photo", existing_image["id"]))
            else:
                db.execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",
                           (pid, image, f"{name} product photo"))
        for sort, value in enumerate(STORAGE.get(name, [])):
            db.execute("""INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind)
                          VALUES(?,?,?,?,?)""", (pid, "Storage", value, sort, "other"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name=? AND value=?",
                         (pid, "Storage", value), one=True):
                db.execute("""INSERT INTO product_variants(product_id,name,value,stock)
                              VALUES(?,?,?,0)""", (pid, "Storage", value))
        for sort, value in enumerate(COLORS.get(name, [])):
            db.execute("""INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind)
                          VALUES(?,?,?,?,?)""", (pid, "Colour", value, sort, "color"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name=? AND value=?",
                         (pid, "Colour", value), one=True):
                db.execute("""INSERT INTO product_variants(product_id,name,value,stock)
                              VALUES(?,?,?,0)""", (pid, "Colour", value))
    db.commit()
