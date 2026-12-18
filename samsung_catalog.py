"""Samsung Galaxy catalogue seed. Prices are indicative USD; supplier stock must be confirmed."""
import json
from db import query

SAMSUNG_MODELS = [
    ("Galaxy S26", 899, "Custom Galaxy processor", "6.3-inch Dynamic AMOLED 2X, 120Hz", "50MP triple rear camera", "https://cms-images.mmst.eu/wgppmdcw3act/Udut99p4NQEAQd0x1AVjs/67a8e4cadb35bff83eb7dea7b72af8f4/samsung-galaxy-s26-mi-s26-plus-mi-s26-ultra-mi.webp?q=80"),
    ("Galaxy S26+", 1099, "Custom Galaxy processor", "6.7-inch Dynamic AMOLED 2X, 120Hz", "50MP triple rear camera", "https://media.assettype.com/freepressjournal/2026-02-25/pbqw42wi/samsunggalaxys26ultrapluscomparison.jpg?width=1200"),
    ("Galaxy S26 Ultra", 1299, "Snapdragon 8 Elite Gen 5 for Galaxy", "6.9-inch Dynamic AMOLED 2X, 120Hz", "200MP quad rear camera", "https://www.powerplanetonline.com/cdnassets/products/102888/samsung-galaxy-s26-ultra-cobalt-violet-rendimiento-snapdragon-8-elite-gen5_l.webp"),
    ("Galaxy S26 FE", 699, "Exynos series processor", "6.7-inch Dynamic AMOLED display", "50MP triple rear camera", "https://www.samsung.com/pk/smartphones/"),
    ("Galaxy Z Fold8 Ultra", 2199, "Snapdragon for Galaxy", "Large foldable Dynamic AMOLED display", "200MP multi-camera system", "https://i.gzn.jp/img/2026/07/23/samsung-galaxy-z-fold8-ultra-fold8-flip8/00.jpg"),
    ("Galaxy Z Fold8", 1899, "Snapdragon for Galaxy", "Foldable Dynamic AMOLED display", "Multi-camera system", "https://shop.samsung.com/latin/cac/pub/media/main-tabs/q8b8h8-624x624_2.jpg"),
    ("Galaxy Z Flip8", 1099, "Snapdragon for Galaxy", "Foldable main display with FlexWindow", "Dual rear camera", "https://images.everyeye.it/img-notizie/galaxy-z-fold8-ultra-z-fold8-z-flip8-scopri-prezzi-colori-offerte-italia-v5-891679.jpg"),
    ("Galaxy A57 5G", 499, "Exynos series processor", "Super AMOLED 120Hz display", "50MP triple rear camera", "https://www.donanimhaber.com/images/images/haber/204213/src/samsung-galaxy-a57-5g-ve-a37-5g-turkiye-fiyati-aciklandi204213_4.jpg"),
    ("Galaxy A37 5G", 399, "Exynos series processor", "6.7-inch Super AMOLED, 120Hz", "50MP triple rear camera", "https://innwa.com.mm/public/storage/product/feature_image/202604050501samsung-galaxy-a37.webp"),
    ("Galaxy M56 5G", 349, "Exynos series processor", "Super AMOLED display", "50MP triple rear camera", "https://www.samsung.com/pk/smartphones/"),
    ("Galaxy S25 Ultra", 999, "Snapdragon 8 Elite for Galaxy", "6.9-inch Dynamic AMOLED 2X", "200MP quad rear camera", "https://images.samsung.com/is/image/samsung/p6pim/pk/sm-s938bzbbpkd/gallery/pk-galaxy-s25-ultra-s938-sm-s938bzbbpkd-thumb-544800789"),
    ("Galaxy S25", 699, "Snapdragon 8 Elite for Galaxy", "6.2-inch Dynamic AMOLED 2X", "50MP triple rear camera", "https://images.samsung.com/is/image/samsung/p6pim/pk/sm-s931bzdbpkd/gallery/pk-galaxy-s25-s931-sm-s931bzdbpkd-thumb-544800123"),
]

SAMSUNG_STORAGE = ["128GB", "256GB", "512GB"]
SAMSUNG_COLORS = ["Black", "Silver", "Blue", "White"]

def seed_samsung_catalog(db):
    parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    if not parent:
        db.execute("""INSERT INTO categories(slug,name,icon,description,sort)
                      VALUES('smartphones','Smartphones','smartphone','Mobile phones and smartphones.',2)""")
        parent = query("SELECT id FROM categories WHERE slug='smartphones'", one=True)
    cat = query("SELECT id FROM categories WHERE slug='samsung-phones'", one=True)
    if not cat:
        db.execute("""INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,description,sort)
                      VALUES('samsung-phones','Samsung Galaxy Phones',?,?, 'smartphone',
                      'Samsung Galaxy S, Z, A and M series smartphones.',2)""",
                   (parent["id"], parent["id"]))
        cat = query("SELECT id FROM categories WHERE slug='samsung-phones'", one=True)
    for name, price, chip, display, camera, image in SAMSUNG_MODELS:
        slug = name.lower().replace(" ", "-").replace("+", "plus")
        specs = {"Brand":"Samsung","Processor":chip,"Display":display,"Rear camera":camera,
                 "Storage options":", ".join(SAMSUNG_STORAGE),"Colour options":", ".join(SAMSUNG_COLORS),
                 "Currency":"USD","Price note":"Indicative catalogue price only; confirm exact storage, region, warranty and supplier quote before payment."}
        row = query("SELECT id FROM products WHERE slug=?", (slug,), one=True)
        description = f"{name}. {display}; {chip}; {camera}. Indicative USD price; stock and final supplier price are confirmed before payment."
        if row:
            pid = row["id"]
            db.execute("UPDATE products SET specs=?,description=?,stock_mode='availability',stock=0 WHERE id=?",
                       (json.dumps(specs), description, pid))
        else:
            cur = db.execute("""INSERT INTO products
                (slug,name,brand,model,category_id,description,specs,base_price_cents,currency,
                 stock,stock_mode,sku,featured,is_active,shipping_note,delivery_min_days,
                 delivery_max_days,source,source_url)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (slug,name,"Samsung",name,cat["id"],description,json.dumps(specs),price*100,"USD",
                 0,"availability","SAM-"+slug.upper(),0,1,
                 "Supplier availability, warranty and delivery are confirmed before payment.",5,14,
                 "catalogue","https://www.samsung.com/pk/smartphones/"))
            pid = cur.lastrowid
        if image and image.startswith("http") and not image.rstrip("/").endswith("/smartphones"):
            existing = query("SELECT id FROM product_images WHERE product_id=? ORDER BY sort,id LIMIT 1",(pid,),one=True)
            if existing:
                db.execute("UPDATE product_images SET url=?,alt=? WHERE id=?",(image,name+" product photo",existing["id"]))
            else:
                db.execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",(pid,image,name+" product photo"))
        for sort,value in enumerate(SAMSUNG_STORAGE):
            db.execute("INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind) VALUES(?,?,?,?,?)",(pid,"Storage",value,sort,"other"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name=? AND value=?",(pid,"Storage",value),one=True):
                db.execute("INSERT INTO product_variants(product_id,name,value,stock) VALUES(?,?,?,0)",(pid,"Storage",value))
        for sort,value in enumerate(SAMSUNG_COLORS):
            db.execute("INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind) VALUES(?,?,?,?,?)",(pid,"Colour",value,sort,"color"))
            if not query("SELECT id FROM product_variants WHERE product_id=? AND name=? AND value=?",(pid,"Colour",value),one=True):
                db.execute("INSERT INTO product_variants(product_id,name,value,stock) VALUES(?,?,?,0)",(pid,"Colour",value))
    db.commit()
