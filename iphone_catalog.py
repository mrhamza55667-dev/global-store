"""Idempotent starter catalogue for Apple iPhone generations 13–18."""
import json
from db import query

# Indicative USD catalogue prices, not guaranteed live offers. Stock stays zero
# until the store owner confirms physical inventory.
IPHONES = [
    # generation, model, usd, chip, display, rear camera, image
    (13, "iPhone 13 mini", 299, "A15 Bionic", "5.4-inch Super Retina XDR OLED", "12MP dual camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (13, "iPhone 13", 369, "A15 Bionic", "6.1-inch Super Retina XDR OLED", "12MP dual camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (13, "iPhone 13 Pro", 469, "A15 Bionic", "6.1-inch Super Retina XDR OLED ProMotion", "12MP triple camera with telephoto", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (13, "iPhone 13 Pro Max", 529, "A15 Bionic", "6.7-inch Super Retina XDR OLED ProMotion", "12MP triple camera with telephoto", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (14, "iPhone 14", 309, "A15 Bionic", "6.1-inch Super Retina XDR OLED", "12MP dual camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (14, "iPhone 14 Plus", 359, "A15 Bionic", "6.7-inch Super Retina XDR OLED", "12MP dual camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (14, "iPhone 14 Pro", 449, "A16 Bionic", "6.1-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (14, "iPhone 14 Pro Max", 679, "A16 Bionic", "6.7-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cdn.neowin.com/news/images/uploaded/2023/09/1694594335_iphone_15_iphone_14_iphone_13.jpg"),
    (15, "iPhone 15", 419, "A16 Bionic", "6.1-inch Super Retina XDR OLED", "48MP main + 12MP ultra wide", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (15, "iPhone 15 Plus", 469, "A16 Bionic", "6.7-inch Super Retina XDR OLED", "48MP main + 12MP ultra wide", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (15, "iPhone 15 Pro", 445, "A17 Pro", "6.1-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (15, "iPhone 15 Pro Max", 599, "A17 Pro", "6.7-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera with 5x telephoto", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (16, "iPhone 16e", 469, "A18", "6.1-inch Super Retina XDR OLED", "48MP Fusion camera", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (16, "iPhone 16", 627, "A18", "6.1-inch Super Retina XDR OLED", "48MP Fusion dual camera", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (16, "iPhone 16 Plus", 729, "A18", "6.7-inch Super Retina XDR OLED", "48MP Fusion dual camera", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (16, "iPhone 16 Pro", 829, "A18 Pro", "6.3-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (16, "iPhone 16 Pro Max", 999, "A18 Pro", "6.9-inch Super Retina XDR OLED ProMotion", "48MP Pro triple camera with 5x telephoto", "https://cdn.shopify.com/s/files/1/0732/1691/7807/files/blog_10_1_1.png?v=1729503770"),
    (17, "iPhone 17", 899, "A19", "6.3-inch Super Retina XDR OLED ProMotion 120Hz", "48MP Fusion dual camera", "https://cdnv2.tgdd.vn/mwg-static/common/News/1584220/hinh-anh-iphone-17-11.jpg"),
    (17, "iPhone 17 Pro", 1099, "A19 Pro", "6.3-inch Super Retina XDR OLED ProMotion", "48MP Pro camera system", "https://cdnv2.tgdd.vn/mwg-static/common/News/1584220/hinh-anh-iphone-17-11.jpg"),
    (17, "iPhone 17 Pro Max", 1199, "A19 Pro", "6.9-inch Super Retina XDR OLED ProMotion", "48MP Pro camera system", "https://cdnv2.tgdd.vn/mwg-static/common/News/1584220/hinh-anh-iphone-17-11.jpg"),
    (17, "iPhone Air", 1099, "A19 Pro", "6.5-inch Super Retina XDR OLED ProMotion", "48MP Fusion camera", "https://cdnv2.tgdd.vn/mwg-static/common/News/1584220/hinh-anh-iphone-17-11.jpg"),
    (17, "iPhone 17e", 699, "A19", "6.1-inch Super Retina XDR OLED", "48MP Fusion camera", "https://cdnv2.tgdd.vn/mwg-static/common/News/1584220/hinh-anh-iphone-17-11.jpg"),
    (18, "iPhone Duo", 1999, "A20 Pro", "7.6-inch inner foldable display and 5.4-inch outer display", "48MP Dual Fusion camera system", ""),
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
        if image and not query("SELECT id FROM product_images WHERE product_id=? LIMIT 1", (pid,), one=True):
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
