"""GLOBAL STORE — application factory and wiring."""
import gzip
import os
import secrets
from datetime import datetime, timezone

from flask import (Flask, g, jsonify, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import generate_password_hash

import helpers
from config import config
from db import close_db, execute, get_db, init_db, query
from helpers import (all_settings, cart_count, csrf_token, display_currency,
                     get_currencies, get_setting, get_currency)

# --------------------------------------------------------------------------- #
# i18n — lightweight string table (extendable; locale stored per session/user)
# --------------------------------------------------------------------------- #
LOCALES = {
    "en": {"name": "English", "dir": "ltr",
           "home": "Home", "shop": "Shop", "categories": "Categories", "search": "Search products…",
           "cart": "Cart", "wishlist": "Wishlist", "account": "Account", "login": "Sign in",
           "register": "Create account", "signout": "Sign out", "add_to_cart": "Add to cart",
           "buy_now": "Buy now", "checkout": "Checkout", "orders": "Orders", "admin": "Admin",
           "featured": "Featured", "trending": "Trending now", "new": "New arrivals",
           "in_stock": "In stock", "out_of_stock": "Out of stock", "reviews": "Reviews"},
    "bn": {"name": "বাংলা", "dir": "ltr",
           "home": "হোম", "shop": "শপ", "categories": "ক্যাটাগরি", "search": "পণ্য খুঁজুন…",
           "cart": "কার্ট", "wishlist": "উইশলিস্ট", "account": "অ্যাকাউন্ট", "login": "সাইন ইন",
           "register": "অ্যাকাউন্ট খুলুন", "signout": "সাইন আউট", "add_to_cart": "কার্টে যোগ",
           "buy_now": "এখনই কিনুন", "checkout": "চেকআউট", "orders": "অর্ডার", "admin": "অ্যাডমিন",
           "featured": "ফিচার্ড", "trending": "ট্রেন্ডিং", "new": "নতুন",
           "in_stock": "স্টকে আছে", "out_of_stock": "স্টক নেই", "reviews": "রিভিউ"},
    "es": {"name": "Español", "dir": "ltr",
           "home": "Inicio", "shop": "Tienda", "categories": "Categorías", "search": "Buscar…",
           "cart": "Carrito", "wishlist": "Favoritos", "account": "Cuenta", "login": "Entrar",
           "register": "Crear cuenta", "signout": "Salir", "add_to_cart": "Añadir",
           "buy_now": "Comprar", "checkout": "Pagar", "orders": "Pedidos", "admin": "Admin",
           "featured": "Destacados", "trending": "Tendencias", "new": "Novedades",
           "in_stock": "En stock", "out_of_stock": "Agotado", "reviews": "Reseñas"},
    "fr": {"name": "Français", "dir": "ltr",
           "home": "Accueil", "shop": "Boutique", "categories": "Catégories", "search": "Rechercher…",
           "cart": "Panier", "wishlist": "Favoris", "account": "Compte", "login": "Connexion",
           "register": "Créer un compte", "signout": "Déconnexion", "add_to_cart": "Ajouter",
           "buy_now": "Acheter", "checkout": "Paiement", "orders": "Commandes", "admin": "Admin",
           "featured": "À la une", "trending": "Tendances", "new": "Nouveautés",
           "in_stock": "En stock", "out_of_stock": "Épuisé", "reviews": "Avis"},
    "ar": {"name": "العربية", "dir": "rtl",
           "home": "الرئيسية", "shop": "المتجر", "categories": "الفئات", "search": "ابحث…",
           "cart": "السلة", "wishlist": "المفضلة", "account": "الحساب", "login": "دخول",
           "register": "إنشاء حساب", "signout": "خروج", "add_to_cart": "أضف إلى السلة",
           "buy_now": "اشترِ الآن", "checkout": "الدفع", "orders": "الطلبات", "admin": "الإدارة",
           "featured": "مميز", "trending": "الأكثر رواجاً", "new": "جديد",
           "in_stock": "متوفر", "out_of_stock": "غير متوفر", "reviews": "التقييمات"},
    "hi": {"name": "हिन्दी", "dir": "ltr",
           "home": "होम", "shop": "दुकान", "categories": "श्रेणियाँ", "search": "खोजें…",
           "cart": "कार्ट", "wishlist": "विशलिस्ट", "account": "खाता", "login": "साइन इन",
           "register": "खाता बनाएॅं", "signout": "साइन आउट", "add_to_cart": "कार्ट में डालें",
           "buy_now": "अभी खरीदें", "checkout": "चेकआउट", "orders": "ऑर्डर", "admin": "एडमिन",
           "featured": "विशेष", "trending": "ट्रेंडिंग", "new": "नया",
           "in_stock": "स्टॉक में", "out_of_stock": "स्टॉक ख़त्म", "reviews": "समीक्षाएँ"},
    "zh": {"name": "中文", "dir": "ltr",
           "home": "首页", "shop": "商店", "categories": "分类", "search": "搜索商品…",
           "cart": "购物车", "wishlist": "愿望清单", "account": "账户", "login": "登录",
           "register": "注册", "signout": "退出", "add_to_cart": "加入购物车",
           "buy_now": "立即购买", "checkout": "结算", "orders": "订单", "admin": "管理",
           "featured": "精选", "trending": "热门", "new": "新品",
           "in_stock": "有货", "out_of_stock": "缺货", "reviews": "评价"},
}


def t(key):
    loc = session.get("locale", "en")
    return LOCALES.get(loc, LOCALES["en"]).get(key, LOCALES["en"].get(key, key))


# --------------------------------------------------------------------------- #
# Default data bootstrap (idempotent)
# --------------------------------------------------------------------------- #
CATEGORY_SEED = [
    ("electronics", "Electronics", "headphones"), ("smartphones", "Smartphones", "smartphone"),
    ("computers", "Computers & Tablets", "laptop"), ("fashion", "Fashion", "shirt"),
    ("mens-clothing", "Men's Clothing", "shirt"), ("womens-clothing", "Women's Clothing", "shirt"),
    ("shoes", "Shoes", "footprints"), ("watches", "Watches", "watch"),
    ("jewelry", "Jewelry", "gem"), ("beauty", "Beauty & Makeup", "sparkles"),
    ("skincare", "Skincare", "droplet"), ("groceries", "Groceries & Food", "shopping-basket"),
    ("furniture", "Furniture", "sofa"), ("home-appliances", "Home Appliances", "washing-machine"),
    ("home", "Home & Living", "home"), ("toys", "Toys & Games", "gamepad-2"),
    ("baby-products", "Baby Products", "baby"), ("automotive", "Automotive", "car"),
    ("sports", "Sports & Fitness", "dumbbell"), ("books", "Books", "book-open"),
    ("tools", "Tools & Hardware", "wrench"), ("garden", "Garden & Outdoor", "sprout"),
    ("pet-supplies", "Pet Supplies", "paw-print"), ("luggage", "Luggage & Travel", "luggage"),
    ("health", "Health & Wellness", "heart-pulse"), ("office", "Office & Stationery", "briefcase"),
    ("accessories", "Accessories", "glasses"), ("misc", "More", "package"),
]

CURRENCY_SEED = [
    ("USD", "US Dollar", "$", 1.0, 2), ("EUR", "Euro", "€", 0.92, 2),
    ("GBP", "British Pound", "£", 0.79, 2), ("BDT", "Bangladeshi Taka", "৳", 120.0, 2),
    ("INR", "Indian Rupee", "₹", 83.5, 2), ("JPY", "Japanese Yen", "¥", 157.0, 0),
    ("AED", "UAE Dirham", "د.إ", 3.67, 2), ("CAD", "Canadian Dollar", "C$", 1.37, 2),
    ("AUD", "Australian Dollar", "A$", 1.5, 2), ("CNY", "Chinese Yuan", "¥", 7.25, 2),
    ("PKR", "Pakistani Rupee", "₨", 278.0, 2),
]


def ensure_defaults(app):
    with app.app_context():
        init_db()
        db = get_db()
        # categories — new installs insert legacy slugs directly as children so
        # the unique parent+name index never sees duplicate parentless names.
        from taxonomy import SUBCATEGORY_PARENTS, ensure_taxonomy, parent_id_for
        for sort, (slug, name, icon) in enumerate(CATEGORY_SEED):
            if not query("SELECT id FROM categories WHERE slug=?", (slug,), one=True):
                parent_slug = SUBCATEGORY_PARENTS.get(slug)
                pid = parent_id_for(db, parent_slug) if parent_slug else None
                db.execute("""INSERT INTO categories(slug,name,icon,sort,
                               parent_category_id,parent_id) VALUES(?,?,?,?,?,?)""",
                           (slug, name, icon, sort, pid, pid))
        ensure_taxonomy(db)
        from iphone_catalog import seed_iphone_catalog
        seed_iphone_catalog(db)
        from samsung_catalog import seed_samsung_catalog
        seed_samsung_catalog(db)
        from expanded_mobile_catalog import seed_expanded_mobile_catalog
        seed_expanded_mobile_catalog(db)
        # Add cultural catalogue records only; never modify storefront templates or styling.
        try:
            seed_south_asian_cultural_catalog(db)
        except Exception:
            app.logger.exception('South Asian catalogue seed skipped; storefront startup continues')
        from women_catalog import seed_women_catalog
        seed_women_catalog(db)
        # currencies
        for code, name, sym, rate, decimals in CURRENCY_SEED:
            if not query("SELECT code FROM currencies WHERE code=?", (code,), one=True):
                db.execute("INSERT INTO currencies(code,name,symbol,rate_to_usd,decimals) "
                           "VALUES(?,?,?,?,?)", (code, name, sym, rate, decimals))
        # settings
        for k, v in helpers.DEFAULT_SETTINGS.items():
            if not query("SELECT value FROM settings WHERE key=?", (k,), one=True):
                db.execute("INSERT INTO settings(key,value) VALUES(?,?)", (k, v))
        # Disable the storewide promotional offer on every app startup.
        db.execute("INSERT INTO settings(key,value) VALUES('global_sale_enabled','0') "
                   "ON CONFLICT(key) DO UPDATE SET value='0'")
        db.execute("INSERT INTO settings(key,value) VALUES('global_sale_pct','0') "
                   "ON CONFLICT(key) DO UPDATE SET value='0'")
        # shipping zones
        if not query("SELECT id FROM shipping_zones LIMIT 1", one=True):
            zones = [
                ("United States", "US", 599, 200, 2, 5),
                ("Canada", "CA", 799, 250, 3, 7),
                ("United Kingdom", "GB", 899, 300, 3, 8),
                ("Europe", "DE,FR,ES,IT,NL,BE,AT,IE,PT,SE,DK,FI,PL", 899, 300, 4, 10),
                ("South Asia", "BD,IN,PK,LK,NP", 699, 150, 3, 9),
                ("Middle East", "AE,SA,QA,KW,BH,OM", 1099, 350, 4, 10),
                ("Asia Pacific", "JP,CN,KR,SG,MY,TH,ID,PH,VN,AU,NZ", 1299, 400, 5, 14),
            ]
            for name, countries, base, per, mn, mx in zones:
                db.execute("""INSERT INTO shipping_zones(name,countries,base_cents,per_item_cents,
                              min_days,max_days,active) VALUES(?,?,?,?,?,?,1)""",
                           (name, countries, base, per, mn, mx))
            db.execute("""INSERT INTO shipping_zones(name,countries,base_cents,per_item_cents,
                          min_days,max_days,active) VALUES('Rest of World','',1499,400,7,21,1)""")
        # tax rates
        if not query("SELECT id FROM tax_rates LIMIT 1", one=True):
            for c, n, r in [("GB", "VAT", 20), ("DE", "VAT", 19), ("FR", "VAT", 20),
                            ("ES", "IVA", 21), ("IT", "IVA", 22), ("BD", "VAT", 15),
                            ("IN", "GST", 18), ("AE", "VAT", 5), ("JP", "Consumption Tax", 10)]:
                db.execute("INSERT INTO tax_rates(country,name,rate_pct) VALUES(?,?,?)", (c, n, r))
        # bootstrap admin
        admin_email = app.config["ADMIN_EMAIL"]
        if not query("SELECT id FROM users WHERE email=?", (admin_email,), one=True):
            db.execute("INSERT INTO users(email,password_hash,full_name,role) VALUES(?,?,?,'admin')",
                       (admin_email, generate_password_hash(app.config["ADMIN_PASSWORD"]),
                        "Store Admin"))
        # welcome coupon
        if not query("SELECT id FROM coupons WHERE code='WELCOME10'", one=True):
            db.execute("INSERT INTO coupons(code,type,value,min_subtotal_cents,max_uses) "
                       "VALUES('WELCOME10','percent',10,0,0)")
        db.commit()


# --------------------------------------------------------------------------- #
# Factory
# --------------------------------------------------------------------------- #

def seed_south_asian_cultural_catalog(db):
    """Add an idempotent starter collection of illustrative South Asian products."""
    import json
    parents = {
        "women": query("SELECT id FROM categories WHERE slug='girls-women'", one=True),
        "men": query("SELECT id FROM categories WHERE slug='boys-men'", one=True),
        "kids": query("SELECT id FROM categories WHERE slug='kids-babies'", one=True),
        "jewellery": query("SELECT id FROM categories WHERE slug='jewellery'", one=True),
    }
    if not all(parents.values()):
        return
    subcats = [
        ("womens-ethnic-wear","Women's Ethnic Wear","women"),
        ("sarees","Sarees","women"),("lehengas","Lehengas & Bridal","women"),
        ("salwar-suits","Salwar Kameez & Suits","women"),
        ("mens-ethnic-wear","Men's Ethnic Wear","men"),
        ("kurta-pajama","Kurta Pajama","men"),("sherwanis","Sherwanis","men"),
        ("mens-waistcoats","Waistcoats","men"),
        ("kids-ethnic-wear","Kids' Ethnic Wear","kids"),
        ("kids-festive-outfits","Kids' Festive Outfits","kids"),
        ("baby-traditional-clothes","Baby Traditional Clothing","kids"),
        ("south-asian-jewellery","South Asian Jewellery","jewellery"),
        ("bridal-jewellery","Bridal Jewellery","jewellery"),
    ]
    cat_ids={}
    for sort,(slug,name,parent_key) in enumerate(subcats,500):
        parent_id=parents[parent_key]["id"]
        row=query("SELECT id FROM categories WHERE slug=?",(slug,),one=True)
        if row:
            cid=row["id"]
        else:
            db.execute("""INSERT OR IGNORE INTO categories(slug,name,parent_category_id,parent_id,icon,description,sort)
                          VALUES(?,?,?,?,?,?,?)""",
                       (slug,name,parent_id,parent_id,"gem" if parent_key=="jewellery" else "shirt",
                        "South Asian traditional and contemporary collection.",sort))
            row=query("SELECT id FROM categories WHERE slug=?",(slug,),one=True)
            if not row:
                # A category with the same display name may already exist under this parent.
                row=query("SELECT id FROM categories WHERE lower(name)=lower(?) AND parent_category_id=?",
                          (name,parent_id),one=True)
            if not row:
                continue
            cid=row["id"]
        cat_ids[slug]=cid

    products = [
      ("womens-ethnic-wear","Banarasi Silk Saree","Heritage Loom","A richly patterned Banarasi-inspired saree with a woven-look border for weddings, celebrations and formal occasions. Pair with a blouse and traditional jewellery.","INR",7499,18,"Women","Silk-blend look; festive drape; blouse piece included","photo-1610030469983-98e550d6193c"),
      ("sarees","Printed Cotton Saree","Desi Roots","Lightweight everyday cotton-style saree with a graceful printed pattern, designed for comfortable daytime wear and family gatherings.","INR",2499,25,"Women","Cotton-style fabric; breathable feel; 5.5 m saree","photo-1617627143750-d86bc21e42bb"),
      ("lehengas","Embroidered Festive Lehenga","Riwaayat","A celebration-ready lehenga set with detailed embroidery-inspired embellishment, matching blouse and dupatta styling.","INR",8999,12,"Women","Three-piece set; embellished finish; festive occasion","photo-1610030469983-98e550d6193c"),
      ("salwar-suits","Pakistani Lawn 3-Piece Suit","Satrangi Studio","A coordinated three-piece lawn-inspired suit with printed shirt, matching trousers and a light dupatta for warm-weather wear.","PKR",6850,30,"Women","3-piece set; lawn-style fabric; unstitched","photo-1617627143750-d86bc21e42bb"),
      ("salwar-suits","Embroidered Chiffon Formal Suit","Noor Collection","Elegant chiffon-style formal suit with delicate embroidery-inspired detailing, suitable for dinners, Eid and special occasions.","PKR",12500,14,"Women","3-piece set; chiffon-style dupatta; formal wear","photo-1610030469983-98e550d6193c"),
      ("womens-ethnic-wear","Kashmiri Embroidered Shawl","Kashmir Craft","A soft traditional-inspired shawl featuring intricate Kashmiri-style floral embroidery motifs for layering in cooler weather.","PKR",5200,20,"Women","Embroidered look; soft woven texture; generous wrap","photo-1617627143750-d86bc21e42bb"),
      ("mens-ethnic-wear","Men's Classic Kurta Shalwar","Riwaayat Men","A versatile traditional kurta shalwar set with a clean silhouette for Friday gatherings, Eid and everyday smart ethnic wear.","PKR",4950,35,"Men","2-piece set; regular fit; breathable fabric","photo-1617137968427-85924c800a22"),
      ("kurta-pajama","Cotton Kurta Pajama Set","Desi Roots","Comfortable cotton-style kurta pajama set with a neat collar and understated detailing for relaxed traditional dressing.","INR",2199,40,"Men","2-piece set; straight fit; easy-care fabric","photo-1617137968427-85924c800a22"),
      ("sherwanis","Men's Wedding Sherwani","Nawab Atelier","A formal sherwani-inspired outerwear piece with ornate detailing for wedding celebrations and traditional events.","INR",12999,8,"Men","Formal occasion; structured silhouette; decorative buttons","photo-1617137968427-85924c800a22"),
      ("mens-waistcoats","Embroidered Men's Waistcoat","Riwaayat Men","A tailored traditional waistcoat with subtle embroidery-inspired accents, designed to layer over a kurta for festive occasions.","PKR",3900,18,"Men","Sleeveless; front button closure; festive styling","photo-1617137968427-85924c800a22"),
      ("kids-ethnic-wear","Kids' Kurta Pajama Set","Little Nawab","A child-sized kurta pajama set for Eid, family celebrations and cultural events, with a comfortable easy-moving fit.","PKR",2850,22,"Kids","2-piece set; soft-feel fabric; festive wear","photo-1519238263530-99bdd11df2ea"),
      ("kids-festive-outfits","Girls' Festive Lehenga Set","Little Riwaayat","A colorful festive lehenga-style outfit for children, with a matching top and dupatta for family celebrations.","INR",2999,16,"Kids","3-piece set; lightweight; celebration wear","photo-1519238263530-99bdd11df2ea"),
      ("kids-festive-outfits","Boys' Waistcoat Kurta Set","Little Nawab","A smart traditional outfit combining a kurta with a coordinating waistcoat for weddings, Eid and special family occasions.","PKR",3250,15,"Kids","2-piece look; comfortable fit; festive wear","photo-1519238263530-99bdd11df2ea"),
      ("baby-traditional-clothes","Baby Festive Cotton Romper","Tiny Traditions","A soft cotton-style romper with traditional-inspired print details for baby's first celebrations and family photographs.","INR",1299,24,"Baby","Soft-touch feel; snap fastening; gentle wash","photo-1519238263530-99bdd11df2ea"),
      ("south-asian-jewellery","Kundan Statement Necklace Set","Aabroo Jewellery","A statement kundan-inspired necklace and earring set for weddings, festive outfits and traditional formal looks.","INR",3499,20,"Jewellery","Necklace and earrings; gold-tone finish; imitation jewellery","photo-1611652022419-a9419f74343d"),
      ("south-asian-jewellery","Traditional Jhumka Earrings","Aabroo Jewellery","Classic jhumka-style drop earrings with decorative detailing, designed to complement sarees, suits and lehengas.","PKR",1850,35,"Jewellery","Pair of earrings; gold-tone finish; fashion jewellery","photo-1611652022419-a9419f74343d"),
      ("bridal-jewellery","Bridal Choker & Tikka Set","Noor Jewels","A bridal-inspired choker set with matching forehead tikka for wedding and formal traditional styling.","INR",5299,10,"Jewellery","Choker and tikka; imitation stones; statement design","photo-1611652022419-a9419f74343d"),
      ("south-asian-jewellery","Colorful Glass Bangle Set","Desi Roots","A colorful set of traditional-inspired glass-look bangles to style with festive suits, sarees and everyday ethnic outfits.","PKR",950,50,"Jewellery","Multi-piece set; assorted colors; fashion accessory","photo-1611652022419-a9419f74343d"),
    ]
    for index,(cat_slug,name,brand,description,currency,price,stock,group,specs,image_id) in enumerate(products,1):
        slug="-".join(name.lower().replace("&","and").split())
        sku="SAS-"+str(index).zfill(4)
        if query("SELECT id FROM products WHERE sku=?",(sku,),one=True):
            continue
        cid=cat_ids[cat_slug]
        pid=execute("""INSERT INTO products(slug,name,brand,category_id,description,specs,
                    base_price_cents,currency,stock,sku,featured,is_active,source,source_id,
                    delivery_min_days,delivery_max_days)
                    VALUES(?,?,?,?,?,?,?,?,?,?,?,1,'sample',?,7,18)""",
             (slug,name,brand,cid,description,json.dumps({"Collection":"South Asian Cultural Edit",
              "Audience":group,"Product details":specs,"Listing status":"Illustrative sample listing; confirm supplier, fabric and exact measurements before sale."}),
              price*100,currency,stock,sku,1 if index<=6 else 0,sku))
        image_url="https://images.unsplash.com/"+image_id+"?auto=format&fit=crop&w=1000&q=82"
        # Keep one verified image per illustrative sample item. Repeating the
        # same URL as both primary and detail photos makes the gallery look duplicated.
        db.execute("INSERT INTO product_images(product_id,url,alt,sort) VALUES(?,?,?,0)",
                   (pid,image_url,name+" product photo"))
        for opt_name,values,kind in [
            ("Size",["S","M","L","XL"] if group in ("Women","Men") else ["2-3Y","4-5Y","6-7Y"],"size"),
            ("Color",["Maroon","Emerald","Navy","Ivory"],"color")]:
            for opt_sort,value in enumerate(values):
                db.execute("INSERT OR IGNORE INTO product_options(product_id,name,value,sort,kind) VALUES(?,?,?,?,?)",
                           (pid,opt_name,value,opt_sort,kind))

    # These illustrative SAS starter records reused a small set of stock
    # photos across unrelated products. Hide them until each item has its own
    # supplier-authorized photo, verified price and real stock.
    db.execute("""UPDATE products SET is_active=0
                  WHERE sku LIKE 'SAS-%' AND source='sample'""")

    # 5,000 draft catalogue entries; hidden until supplier data is verified.
    if not query("SELECT id FROM products WHERE sku='GS-DRAFT-00001'", one=True):
        draft_sets = [
            ("Girls / Women",1000,["Pakistani Lawn 3-Piece Suit","Embroidered Chiffon Suit","Indian Banarasi Saree","Printed Cotton Saree","Lehenga Choli Set","Anarkali Suit","Bangladeshi Jamdani-Style Saree","Kashmiri Embroidered Shawl","Abaya with Hijab","Women's Kurta Trouser Set","Bridal Formal Dress","Casual Co-ord Set"],"girls-women"),
            ("Boys / Men",750,["Pakistani Kurta Shalwar","Cotton Kurta Pajama","Indian Sherwani","Embroidered Waistcoat","Bangladeshi Panjabi","Nehru Jacket","Men's Casual Shirt","Men's Jeans","Men's Sneakers","Traditional Sandals"],"boys-men"),
            ("Kids / Babies",650,["Kids' Kurta Pajama Set","Girls' Festive Lehenga","Boys' Waistcoat Kurta Set","Baby Cotton Romper","Baby Festive Outfit","Kids' Shalwar Kameez","Kids' T-Shirt","Kids' Party Dress","Kids' Sneakers","Kids' Pajama Set"],"kids-babies"),
            ("Jewellery",650,["Kundan Necklace Set","Gold-Tone Jhumka Earrings","Bridal Choker Set","Traditional Bangles Set","Polki-Style Earrings","Pearl Pendant Necklace","Silver-Tone Anklets","Maang Tikka","Men's Bracelet","Kids' Hair Accessory Set"],"jewellery"),
            ("Electronics",350,["Wireless Earbuds","USB-C Charger","Power Bank","Smart Watch","Bluetooth Speaker","Phone Case","Screen Protector","USB-C Cable"],"electronics"),
            ("Home & Kitchen",350,["Cotton Bedsheet Set","Decorative Cushion Covers","Cookware Set","Steel Water Bottle","Storage Organizer","Table Runner","Kitchen Utensil Set"],"home"),
            ("Sports & Fitness",250,["Yoga Mat","Resistance Bands Set","Sports Water Bottle","Running T-Shirt","Gym Gloves","Skipping Rope"],"sports"),
            ("Beauty & Health",250,["Makeup Brush Set","Cosmetic Organizer","Hair Styling Brush","Nail Care Kit","Makeup Pouch","Skincare Headband Set"],"beauty"),
            ("Groceries & Food",200,["Basmati Rice Pack","Mixed Spices Gift Box","Dried Dates Pack","Tea Gift Box","Lentils Variety Pack"],"groceries"),
            ("Bags & Travel",250,["Embroidered Clutch","Everyday Tote Bag","Travel Duffel Bag","Laptop Backpack","Crossbody Bag","Kids' School Backpack"],"luggage"),
            ("Automotive",150,["Car Phone Holder","Car Organizer","Microfiber Cleaning Cloth Set","Seat Back Organizer","Tyre Pressure Gauge"],"automotive"),
            ("Books & Stationery",150,["Premium Notebook Set","School Stationery Kit","Calligraphy Pen Set","Art Sketchbook","Planner Journal"],"books"),
        ]
        colors = ["Black","White","Navy","Maroon","Emerald","Ivory","Beige","Rose Pink","Mustard","Teal","Burgundy","Sky Blue"]
        origins = ["Pakistan-inspired","India-inspired","Bangladesh-inspired","South Asian contemporary","Global everyday"]
        materials = ["Cotton","Lawn-style cotton","Chiffon-style fabric","Silk-blend look","Georgette-style fabric","Polyester blend","Denim","Imitation alloy","Stainless steel","Supplier to confirm"]
        draft_no = 0
        for department, count, names, cat_slug in draft_sets:
            cat = query("SELECT id FROM categories WHERE slug=?", (cat_slug,), one=True)
            if not cat:
                continue
            for n in range(count):
                draft_no += 1
                base_name = names[n % len(names)]
                product_name = base_name if n < len(names) else f"{base_name} - Style {n+1:03d}"
                sku = f"GS-DRAFT-{draft_no:05d}"
                slug = f"draft-{draft_no:05d}-" + "-".join(base_name.lower().replace("&","and").split())
                details = {
                    "Department": department,
                    "Cultural style direction": origins[(draft_no-1) % len(origins)],
                    "Suggested color": colors[(draft_no*3) % len(colors)],
                    "Material (verify)": materials[(draft_no-1) % len(materials)],
                    "Source plan": "AI/sample concept" if draft_no <= 2500 else "Supplier sourcing slot",
                    "Image status": "Image required; use original or supplier-authorized image",
                    "Price status": "Price not verified",
                    "Stock status": "Stock not verified",
                    "Publication status": "Draft only - do not sell until verified"
                }
                description = (f"{product_name}. Catalogue draft for {department}. "
                               "Confirm specifications, material, measurements, supplier, "
                               "price and stock before publication.")
                db.execute("""INSERT OR IGNORE INTO products
                    (slug,name,brand,category_id,description,specs,base_price_cents,currency,
                     stock,sku,featured,is_active,source,source_id,delivery_min_days,delivery_max_days)
                    VALUES(?,?,?,?,?,?,0,'USD',0,?,0,0,'catalogue_draft',?,3,7)""",
                    (slug,product_name,"Global Store Draft",cat["id"],description,
                     json.dumps(details,ensure_ascii=False),sku,sku))
        db.commit()

    db.commit()


def create_app():
    app = Flask(__name__)
    app.config.from_object(config)
    # Jinja macros are imported without context in some templates; expose the
    # CSRF helper as a global so ui.csrf() works everywhere.
    app.jinja_env.globals["csrf_token"] = csrf_token
    app.jinja_env.globals["img_url"] = helpers.image_url
    app.jinja_env.globals["img_srcset"] = helpers.image_srcset
    if not app.config.get("SECRET_KEY") or app.config["SECRET_KEY"] == "dev-insecure-change-me":
        # Vercel's bundle is read-only; fall back to the writable /tmp there.
        if os.environ.get("VERCEL"):
            keydir = os.path.join(__import__("tempfile").gettempdir(), "global-store")
        else:
            keydir = os.path.join(app.config["BASE_DIR"], "instance")
        keyfile = os.path.join(keydir, ".secret")
        os.makedirs(os.path.dirname(keyfile), exist_ok=True)
        if os.path.exists(keyfile):
            app.config["SECRET_KEY"] = open(keyfile).read().strip()
        else:
            sk = secrets.token_hex(32)
            open(keyfile, "w").write(sk)
            app.config["SECRET_KEY"] = sk
    app.teardown_appcontext(close_db)

    from auth import bp as auth_bp
    from catalog import bp as catalog_bp
    from cart import bp as cart_bp
    from checkout import bp as checkout_bp
    from admin import bp as admin_bp
    from marketplace import bp as marketplace_bp
    for bp in (auth_bp, catalog_bp, cart_bp, checkout_bp, admin_bp, marketplace_bp):
        app.register_blueprint(bp)

    CSRF_EXEMPT = {"checkout.stripe_webhook"}

    @app.before_request
    def load_user():
        g.user = None
        uid = session.get("user_id")
        if uid:
            u = query("SELECT * FROM users WHERE id=? AND is_active=1", (uid,), one=True)
            if u:
                g.user = u
            else:
                session.pop("user_id", None)
        if g.user and not session.get("currency"):
            session["currency"] = g.user["currency"] or app.config["DEFAULT_CURRENCY"]
        if g.user and not session.get("locale"):
            session["locale"] = g.user["locale"] or "en"

    @app.before_request
    def csrf_protect():
        if request.method == "POST" and request.endpoint not in CSRF_EXEMPT:
            from helpers import validate_csrf
            validate_csrf()

    @app.context_processor
    def inject_globals():
        loc = session.get("locale", "en")
        return {
            "current_user": g.get("user"),
            "settings": all_settings(),
            "nav_categories": helpers.category_tree(),
            "cart_count": cart_count() if True else 0,
            "money": lambda cents, cur=None: helpers.money(cents, cur),
            "sale": helpers.sale_state(),
            "sale_price": helpers.sale_price_cents,
            "price_for_display": helpers.price_for_display,
            "img_url": helpers.image_url,
            "img_srcset": helpers.image_srcset,
            "usd_money": lambda cents: helpers.money(
                helpers.convert_cents(cents, "USD", display_currency()), display_currency()),
            "currency_decimals": helpers.currency_decimals,
            "display_currency": display_currency(),
            "currencies": get_currencies(),
            "locales": LOCALES,
            "current_locale": loc,
            "lang_dir": LOCALES.get(loc, LOCALES["en"])["dir"],
            "t": t,
            "csrf_token": csrf_token,
            "now_year": datetime.now(timezone.utc).year,
        }

    @app.after_request
    def security_and_cache_headers(resp):
        # Security hardening — safe defaults compatible with the storefront.
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        resp.headers.setdefault("Permissions-Policy",
                                 "geolocation=(), microphone=(), camera=()")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "img-src 'self' https: data:; "
            "style-src 'self' 'unsafe-inline' https:; "
            "script-src 'self' 'unsafe-inline' https:; "
            "font-src 'self' https: data:; "
            "connect-src 'self' https:; "
            "frame-ancestors 'self'; base-uri 'self'; form-action 'self' https:",
        )
        # Static assets: images/fonts are effectively immutable and get a
        # longer cache; CSS/JS revalidate daily so deploys are picked up.
        if request.path.startswith("/static/"):
            if request.path.startswith(("/static/img/", "/static/fonts/")):
                resp.headers["Cache-Control"] = "public, max-age=2592000, immutable"
            else:
                resp.headers["Cache-Control"] = "public, max-age=86400"

        # Lightweight gzip for text responses (no extra dependency). Skip
        # streamed files, already-encoded bodies and tiny payloads.
        accept = request.headers.get("Accept-Encoding", "")
        ctype = (resp.mimetype or "").lower()
        compressible = ctype in ("text/html", "text/css", "text/plain",
                                 "application/javascript", "text/javascript", "application/json",
                                 "application/xml", "image/svg+xml")
        if (resp.status_code == 200 and compressible and "gzip" in accept
                and not resp.headers.get("Content-Encoding")
                and (not resp.direct_passthrough
                     or request.path.startswith("/static/"))):
            # send_file() responses stream from disk by default; disable
            # passthrough so the body can be compressed in memory.
            resp.direct_passthrough = False
            data = resp.get_data()
            if len(data) >= 1024:
                resp.set_data(gzip.compress(data, 6))
                resp.headers["Content-Encoding"] = "gzip"
                resp.headers["Vary"] = "Accept-Encoding"
                resp.headers["Content-Length"] = str(len(resp.get_data()))
        return resp

    @app.errorhandler(400)
    def e400(e):
        return render_template("error.html", code=400, msg=getattr(e, "description",
                               "Bad request."), settings=all_settings()), 400

    @app.errorhandler(403)
    def e403(e):
        return render_template("error.html", code=403,
                               msg="You don't have permission to view this page.",
                               settings=all_settings()), 403

    @app.errorhandler(404)
    def e404(e):
        return render_template("error.html", code=404,
                               msg="The page you're looking for doesn't exist.",
                               settings=all_settings()), 404

    @app.errorhandler(500)
    def e500(e):
        app.logger.exception("server error")
        return render_template("error.html", code=500,
                               msg="Something went wrong on our side. Please try again.",
                               settings=all_settings()), 500

    @app.route("/healthz")
    def healthz():
        return jsonify({"ok": True, "store": "GLOBAL STORE"})

    @app.route("/robots.txt")
    def robots():
        return ("User-agent: *\nAllow: /\nSitemap: "
                f"{request.url_root}sitemap.xml\n"), 200, {"Content-Type": "text/plain"}

    @app.route("/sitemap.xml")
    def sitemap():
        urls = [request.url_root]
        for c in query("SELECT slug FROM categories"):
            urls.append(request.url_root + "category/" + c["slug"])
        for p in query("SELECT slug FROM products WHERE is_active=1"):
            urls.append(request.url_root + "product/" + p["slug"])
        body = ['<?xml version="1.0" encoding="UTF-8"?>',
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
        for u in urls:
            body.append(f"<url><loc>{u}</loc></url>")
        body.append("</urlset>")
        return "\n".join(body), 200, {"Content-Type": "application/xml"}

    ensure_defaults(app)
    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
