"""Curated, sourced smartphone product cards for the store catalogue.
Prices are indicative USD conversions of Pakistan market references; stock is
zero until the store owner confirms supplier inventory. Re-running is safe.
"""
import json

PHONE_PRODUCTS = [
    {
        "slug":"apple-iphone-17-pro-256gb", "name":"Apple iPhone 17 Pro (256GB)",
        "brand":"Apple", "model":"iPhone 17 Pro", "price":1876.00,
        "description":"Premium iPhone with A19 Pro performance, 6.3-inch 120Hz display and 48MP camera system. Indicative USD conversion of Pakistan market reference; confirm exact variant, PTA status and warranty.",
        "specs":{"Storage":"256GB","Chip":"Apple A19 Pro","Display":"6.3-inch OLED, 120Hz","Rear camera":"48MP camera system","Network":"5G","Price basis":"PKR 519,499 converted at indicative PKR 276.70/USD"},
        "image":"https://www.pbtech.co.nz/imgprod/M/P/MPHAPP817211__1.jpg",
        "source_url":"https://www.justmobile.com.pk/apple-official-mobile-prices-pakistan-december-2026/"
    },
    {
        "slug":"samsung-galaxy-s26-ultra-256gb", "name":"Samsung Galaxy S26 Ultra (256GB)",
        "brand":"Samsung", "model":"Galaxy S26 Ultra", "price":1658.00,
        "description":"Samsung flagship with 6.9-inch display, 200MP wide camera, S Pen and 5G. Indicative USD conversion of Samsung Pakistan's published 256GB price; stock and warranty must be confirmed.",
        "specs":{"Storage":"256GB","RAM":"12GB","Display":"6.9-inch Dynamic AMOLED 2X","Main camera":"200MP","Battery":"5,000mAh","Network":"5G","Price basis":"PKR 458,999 converted at indicative PKR 276.70/USD"},
        "image":"https://smartkoshk.com/cdn/shop/files/uk-galaxy-s26-ultra-s948-577114-sm-s948bzkgeub-550747263.png?v=1772052040&width=1946",
        "source_url":"https://www.samsung.com/pk/smartphones/galaxy-s26-ultra/buy/"
    },
    {
        "slug":"xiaomi-17-ultra-512gb", "name":"Xiaomi 17 Ultra (512GB)",
        "brand":"Xiaomi", "model":"Xiaomi 17 Ultra", "price":1735.00,
        "description":"Xiaomi flagship with Leica imaging, 200MP telephoto camera and Snapdragon 8 Elite Gen 5. Indicative USD conversion of Pakistan market price reference; confirm exact configuration and seller.",
        "specs":{"Storage":"512GB","RAM":"16GB","Chip":"Snapdragon 8 Elite Gen 5","Display":"6.9-inch AMOLED","Rear camera":"Leica 1-inch main + 200MP telephoto","Battery":"6,000mAh","Price basis":"PKR 479,999 converted at indicative PKR 276.70/USD"},
        "image":"https://i05.appmifile.com/722_item_se/11/02/2026/14dc461f7e0f1a5bb587824b0524ae42.png?q=85&thumb=1&w=500",
        "source_url":"https://www.mi.com/pk/product/xiaomi-17-ultra/"
    },
    {
        "slug":"vivo-x300-pro-512gb", "name":"vivo X300 Pro (512GB)",
        "brand":"vivo", "model":"X300 Pro", "price":1265.00,
        "description":"ZEISS co-engineered camera flagship with Dimensity 9500, 6.78-inch 120Hz AMOLED display and 200MP telephoto camera. Indicative USD conversion of Pakistan market reference.",
        "specs":{"Storage":"512GB","RAM":"16GB","Chip":"MediaTek Dimensity 9500","Display":"6.78-inch AMOLED, 120Hz","Rear camera":"200MP ZEISS APO telephoto + 50MP main + 50MP ultrawide","Battery":"6,510mAh","Price basis":"PKR 349,999 converted at indicative PKR 276.70/USD"},
        "image":"https://image.makewebeasy.net/makeweb/m_1920x0/2EAE3AAqY/Vivo/VIVO_X300_PRO.jpg?v=202405291424",
        "source_url":"https://www.vivo.com/pk/products/x300-pro"
    }
,
    {
        "slug":"samsung-galaxy-a07-4-64", "name":"Samsung Galaxy A07 (4GB/64GB)",
        "brand":"Samsung", "model":"Galaxy A07", "price":159.00,
        "description":"Budget Samsung smartphone. Pakistan PTA-approved reference price converted to USD; seller stock and final price must be confirmed.",
        "specs":{"RAM":"4GB","Storage":"64GB","Display":"6.7-inch PLS LCD, 90Hz","Chip":"MediaTek Helio G99","Rear camera":"50MP + 2MP","Front camera":"8MP","Battery":"5000mAh, 25W","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/06/samsung-galaxy-a07-mobilespot-price-in-pakistan-1-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/samsung/samsung-galaxy-a07/"
    },
    {
        "slug":"infinix-hot-60i-6-128", "name":"Infinix Hot 60i (6GB/128GB)",
        "brand":"Infinix", "model":"Hot 60i", "price":204.00,
        "description":"Infinix Hot-series smartphone. Price converted from Pakistan market listing; verify the exact memory variant before purchase.",
        "specs":{"RAM":"6GB","Main camera":"50MP","Battery":"5160mAh","Storage":"128GB","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/06/infinix-hot-60i-mobilespot-price-in-pakistan-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/infinix/infinix-hot-60i/"
    },
    {
        "slug":"infinix-hot-60-pro-8-256", "name":"Infinix Hot 60 Pro (8GB/256GB)",
        "brand":"Infinix", "model":"Hot 60 Pro", "price":255.00,
        "description":"Infinix Hot-series smartphone with 8GB RAM and 50MP camera. Pakistan market reference converted to USD.",
        "specs":{"RAM":"8GB","Storage":"256GB","Main camera":"50MP","Battery":"5160mAh","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/06/infinix-hot-60-pro-mobilespot-price-in-pakistan-1-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/infinix/infinix-hot-60-pro/"
    },
    {
        "slug":"vivo-y200-8-128", "name":"vivo Y200 (8GB/128GB)",
        "brand":"vivo", "model":"Y200", "price":201.00,
        "description":"vivo Y-series smartphone with 8GB RAM and 50MP main camera. Price converted from Pakistan market listing.",
        "specs":{"RAM":"8GB","Storage":"128GB","Main camera":"50MP","Battery":"5000mAh","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/02/vivo-y200-mobilespot-price-in-pakistan-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/vivo/vivo-y200/"
    },
    {
        "slug":"samsung-galaxy-a17-6-128", "name":"Samsung Galaxy A17 (6GB/128GB)",
        "brand":"Samsung", "model":"Galaxy A17", "price":262.00,
        "description":"Samsung Galaxy A-series phone with 6GB RAM and 50MP main camera. Price converted from Pakistan market reference.",
        "specs":{"RAM":"6GB","Storage":"128GB","Main camera":"50MP","Battery":"5000mAh","Network":"4G/5G variant dependent"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/06/samsung-galaxy-a17-price-in-pakistan-mobilespot-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/samsung/samsung-galaxy-a17/"
    },
    {
        "slug":"samsung-galaxy-a06-4-64", "name":"Samsung Galaxy A06 (4GB/64GB)",
        "brand":"Samsung", "model":"Galaxy A06", "price":87.00,
        "description":"Entry-level Samsung Galaxy A-series phone. Pakistan PTA-approved reference price converted to USD.",
        "specs":{"RAM":"4GB","Storage":"64GB","Main camera":"50MP","Battery":"5000mAh","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/02/samsung-galaxy-a06-price-in-pakistan-mobilespot-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/samsung/samsung-galaxy-a06/"
    },
    {
        "slug":"tecno-spark-40-pro-8-256", "name":"Tecno Spark 40 Pro (8GB/256GB)",
        "brand":"Tecno", "model":"Spark 40 Pro", "price":262.00,
        "description":"Tecno Spark smartphone with 8GB RAM and 50MP main camera. Pakistan market reference converted to USD.",
        "specs":{"RAM":"8GB","Storage":"256GB","Main camera":"50MP","Battery":"5200mAh","Network":"4G"},
        "image":"https://mobilespot.pk/wp-content/uploads/2025/06/tecno-spark-40-pro-price-in-pakistan-mobilespot-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/tecno/tecno-spark-40-pro/"
    },
    {
        "slug":"apple-iphone-17-pro-max-pta", "name":"Apple iPhone 17 Pro Max",
        "brand":"Apple", "model":"iPhone 17 Pro Max", "price":1955.00,
        "description":"Apple flagship iPhone with 12GB RAM and advanced 48MP camera system. Pakistan PTA-approved market reference converted to USD; storage variant may change the price.",
        "specs":{"RAM":"12GB","Main camera":"48MP","Battery":"5088mAh","Network":"5G","Price basis":"PKR 540,999 converted at PKR 276.70/USD"},
        "image":"https://mobilespot.pk/wp-content/uploads/2026/10/iphone-17-pro-max-mobilespot-price-in-pakistan-600x600.webp",
        "source_url":"https://mobilespot.pk/mobiles/apple/iphone-17-pro-max/"
    }
]


def ensure_phone_products(db):
    category = db.execute("SELECT id FROM categories WHERE slug='smartphones'").fetchone()
    if not category:
        return
    for item in PHONE_PRODUCTS:
        existing = db.execute("SELECT id FROM products WHERE slug=?", (item["slug"],)).fetchone()
        if existing:
            continue
        cur = db.execute(
            """INSERT INTO products(slug,name,brand,model,category_id,description,specs,
                 base_price_cents,currency,stock,stock_mode,sku,featured,is_active,
                 source,source_id,source_url,shipping_note)
               VALUES(?,?,?,?,?,?,?,?, 'USD',0,'exact',?,1,1,'manual',?,?,?)""",
            (item["slug"],item["name"],item["brand"],item["model"],category["id"],
             item["description"],json.dumps(item["specs"]),int(round(item["price"]*100)),
             item["slug"].upper(),item["slug"],item["source_url"],
             "Catalogue listing only · supplier stock and final price must be confirmed.")
        )
        db.execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",
                   (cur.lastrowid,item["image"],item["name"]))
