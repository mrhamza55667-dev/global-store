"""India and Pakistan women's starter catalogue; draft-only until supplier verification."""
import json
from db import query

# (category slug, product title, origin market)
ITEMS = [
    ("women-dresses", "Pakistani Embroidered Lawn Dress", "Pakistan"),
    ("women-dresses", "Indian Anarkali Occasion Dress", "India"),
    ("women-sarees-lehengas", "Banarasi Silk-Style Saree", "India"),
    ("women-sarees-lehengas", "Pakistani Wedding Lehenga Set", "Pakistan"),
    ("women-kurtis-tunics", "Printed Cotton Kurti", "India"),
    ("women-kurtis-tunics", "Pakistani Embroidered Kurti", "Pakistan"),
    ("women-shalwar-kameez", "Pakistani Lawn 3-Piece Suit", "Pakistan"),
    ("women-shalwar-kameez", "Indian Straight-Cut Suit Set", "India"),
    ("women-pakistani-formal", "Pakistani Chiffon Formal Suit", "Pakistan"),
    ("women-pakistani-formal", "Pakistani Embroidered Eid Outfit", "Pakistan"),
    ("women-indian-ethnic", "Indian Printed Anarkali Suit", "India"),
    ("women-indian-ethnic", "Indian Festive Sharara Set", "India"),
    ("women-abayas-hijabs", "Everyday Open Abaya", "Pakistan"),
    ("women-abayas-hijabs", "Soft Georgette Hijab", "India"),
    ("women-tops-shirts", "Women's Casual Cotton Top", "India"),
    ("women-tops-shirts", "Pakistani Embroidered Shirt", "Pakistan"),
    ("women-jeans-trousers", "Women's Straight-Fit Jeans", "India"),
    ("women-jeans-trousers", "Women's Wide-Leg Trousers", "Pakistan"),
    ("women-skirts", "Printed A-Line Skirt", "India"),
    ("women-skirts", "Festive Embroidered Skirt", "Pakistan"),
    ("women-partywear", "Sequin Party Dress", "India"),
    ("women-partywear", "Pakistani Formal Party Suit", "Pakistan"),
    ("women-nightwear", "Cotton Night Suit", "Pakistan"),
    ("women-nightwear", "Women's Lounge Set", "India"),
    ("women-activewear", "Women's Training Leggings", "India"),
    ("women-activewear", "Women's Sports Top", "Pakistan"),
    ("women-maternity", "Maternity Cotton Kurta", "Pakistan"),
    ("women-maternity", "Maternity Lounge Dress", "India"),
    ("women-plus-size", "Plus-Size Printed Kurta", "Pakistan"),
    ("women-plus-size", "Plus-Size Casual Dress", "India"),
    ("women-bridal", "Pakistani Bridal Lehenga Concept", "Pakistan"),
    ("women-bridal", "Indian Bridal Saree Concept", "India"),
    ("women-heels", "Women's Block-Heel Sandals", "Pakistan"),
    ("women-heels", "Women's Classic Court Heels", "India"),
    ("women-sandals-flats", "Embroidered Khussa Flats", "Pakistan"),
    ("women-sandals-flats", "Indian Kolhapuri-Style Sandals", "India"),
    ("women-sneakers-boots", "Women's Everyday Sneakers", "India"),
    ("women-sneakers-boots", "Women's Ankle Boots", "Pakistan"),
    ("women-handbags", "Women's Everyday Tote Bag", "India"),
    ("women-handbags", "Pakistani Embroidered Handbag", "Pakistan"),
    ("women-wallets-clutches", "Embellished Evening Clutch", "Pakistan"),
    ("women-wallets-clutches", "Women's Compact Wallet", "India"),
    ("women-sunglasses-belts", "Women's UV Sunglasses", "India"),
    ("women-sunglasses-belts", "Women's Fashion Belt", "Pakistan"),
    ("women-hair-accessories", "Decorative Hair Clip Set", "India"),
    ("women-hair-accessories", "Embroidered Dupatta Scarf", "Pakistan"),
    ("women-makeup", "Everyday Makeup Starter Kit", "India"),
    ("women-makeup", "Lip Colour Collection", "Pakistan"),
    ("women-skincare", "Gentle Face Cleanser", "India"),
    ("women-skincare", "Daily Moisturizer", "Pakistan"),
    ("women-haircare", "Nourishing Hair Oil", "Pakistan"),
    ("women-haircare", "Hair Care Shampoo", "India"),
    ("women-perfumes", "Floral Eau de Parfum", "India"),
    ("women-perfumes", "Oriental Fragrance Spray", "Pakistan"),
    ("women-lingerie", "Women's Everyday Innerwear Set", "India"),
    ("women-lingerie", "Women's Comfort Sleep Set", "Pakistan"),
]

def seed_women_catalog(db):
    """Idempotently create hidden draft listings; never imply stock or pricing."""
    for index, (cat_slug, name, origin) in enumerate(ITEMS, 1):
        cat = query("SELECT id FROM categories WHERE slug=?", (cat_slug,), one=True)
        if not cat:
            continue
        sku = f"GS-WOMEN-{index:04d}"
        if query("SELECT id FROM products WHERE sku=?", (sku,), one=True):
            continue
        specs = {
            "Target market": origin,
            "Collection": "India & Pakistan Women",
            "Listing status": "Draft only - not for sale",
            "Image status": "Supplier-authorized product photo required",
            "Price status": "Supplier price not verified",
            "Stock status": "Stock not verified",
            "Next step": "Confirm supplier, material, size chart, price, stock and delivery."
        }
        slug = "draft-gs-women-" + str(index).zfill(4)
        db.execute("""INSERT OR IGNORE INTO products
            (slug,name,brand,category_id,description,specs,base_price_cents,currency,
             stock,sku,featured,is_active,source,source_id,delivery_min_days,delivery_max_days)
            VALUES(?,?,?,?,?,?,0,'USD',0,?,0,0,'catalogue_draft',?,5,14)""",
            (slug, name, "Global Store Draft", cat["id"],
             f"{name}. {origin} collection draft. Verify supplier details before sale.",
             json.dumps(specs, ensure_ascii=False), sku, sku))
    db.commit()
