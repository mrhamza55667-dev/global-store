"""Canonical 12-parent category taxonomy and idempotent migration.

The existing flat catalogue categories are preserved as subcategories. Their
ids, slugs, names, products, images, prices and SKUs are never changed. This
module only creates the 12 requested parents and assigns every pre-existing
category to one of them.

The `parent_id` column is kept in sync for older code paths; new code should
use `parent_category_id`.
"""

# (no direct sqlite3 dependency; db layer owns the connection)

# The exact 12 main parents requested by the owner. Slugs avoid collisions with
# the legacy subcategory slugs (electronics, automotive, sports, groceries).
MAIN_CATEGORIES = [
    ("boys-men", "Boys / Men", "users", 5000,
     "Clothing, footwear and everyday essentials for boys and men."),
    ("girls-women", "Girls / Women", "user", 5000,
     "Clothing, watches and accessories for girls and women."),
    ("kids-babies", "Kids / Babies", "baby", 3000,
     "Toys, games and baby products."),
    ("jewellery", "Jewellery", "gem", 3000,
     "Fine and fashion jewellery."),
    ("electronics-hub", "Electronics", "cpu", 3000,
     "Phones, computers and consumer electronics."),
    ("home-kitchen", "Home & Kitchen", "home", 3000,
     "Furniture, appliances, home living, tools, garden and pet supplies."),
    ("sports-fitness-hub", "Sports & Fitness", "dumbbell", 3000,
     "Sports and fitness gear."),
    ("beauty-health", "Beauty & Health", "heart", 3000,
     "Beauty, skincare, health and wellness."),
    ("groceries-food-hub", "Groceries & Food", "bag", 3000,
     "Groceries, food and beverages."),
    ("bags-travel", "Bags & Travel", "truck", 3000,
     "Luggage, backpacks and travel gear."),
    ("automotive-hub", "Automotive", "car", 3000,
     "Automotive products and accessories."),
    ("books-stationery", "Books & Stationery", "book", 3000,
     "Books, office supplies and stationery."),
]

# Every pre-existing category slug -> one of the 12 parent slugs above.
SUBCATEGORY_PARENTS = {
    "electronics": "electronics-hub",
    "smartphones": "electronics-hub",
    "computers": "electronics-hub",
    "fashion": "boys-men",
    "mens-clothing": "boys-men",
    "shoes": "boys-men",
    "womens-clothing": "girls-women",
    "watches": "girls-women",
    "accessories": "girls-women",
    "jewelry": "jewellery",
    "beauty": "beauty-health",
    "skincare": "beauty-health",
    "health": "beauty-health",
    "groceries": "groceries-food-hub",
    "furniture": "home-kitchen",
    "home-appliances": "home-kitchen",
    "home": "home-kitchen",
    "tools": "home-kitchen",
    "garden": "home-kitchen",
    "pet-supplies": "home-kitchen",
    "misc": "home-kitchen",
    "toys": "kids-babies",
    "baby-products": "kids-babies",
    "automotive": "automotive-hub",
    "sports": "sports-fitness-hub",
    "books": "books-stationery",
    "office": "books-stationery",
    "luggage": "bags-travel",
}

# Expanded Girls / Women catalogue for both Indian and Pakistani shoppers.
# These are browse categories only; products are added separately from verified suppliers.
GIRLS_WOMEN_SUBCATEGORIES = [
    ("women-dresses", "Dresses & Gowns"),
    ("women-sarees-lehengas", "Sarees & Lehengas"),
    ("women-kurtis-tunics", "Kurtis & Tunics"),
    ("women-shalwar-kameez", "Shalwar Kameez & Suits"),
    ("women-pakistani-formal", "Pakistani Formal & Bridal Wear"),
    ("women-indian-ethnic", "Indian Ethnic Wear"),
    ("women-abayas-hijabs", "Abayas, Hijabs & Modest Wear"),
    ("women-tops-shirts", "Tops & Shirts"),
    ("women-jeans-trousers", "Jeans & Trousers"),
    ("women-skirts", "Skirts"),
    ("women-partywear", "Party & Occasion Wear"),
    ("women-nightwear", "Nightwear & Loungewear"),
    ("women-activewear", "Activewear & Sportswear"),
    ("women-maternity", "Maternity Wear"),
    ("women-plus-size", "Plus Size Fashion"),
    ("women-bridal", "Wedding & Bridal Collection"),
    ("women-heels", "Heels"),
    ("women-sandals-flats", "Sandals & Flats"),
    ("women-sneakers-boots", "Sneakers & Boots"),
    ("women-handbags", "Handbags & Purses"),
    ("women-wallets-clutches", "Wallets & Clutches"),
    ("women-sunglasses-belts", "Sunglasses & Belts"),
    ("women-hair-accessories", "Hair Accessories & Scarves"),
    ("women-makeup", "Makeup & Cosmetics"),
    ("women-skincare", "Skincare"),
    ("women-haircare", "Haircare"),
    ("women-perfumes", "Perfumes & Fragrances"),
    ("women-lingerie", "Lingerie & Innerwear"),
]

MAIN_SLUGS = tuple(m[0] for m in MAIN_CATEGORIES)
FALLBACK_PARENT_SLUG = "home-kitchen"


def parent_id_for(db, slug):
    row = db.execute("SELECT id FROM categories WHERE slug=?", (slug,)).fetchone()
    return row["id"] if row else None


def ensure_taxonomy(db):
    """Create the 12 parents and reparent legacy categories. Safe to re-run."""
    # Create/update the fixed parents. Slugs are unique; names are allowed to
    # repeat at different levels (e.g. parent Electronics > subcategory
    # Electronics), but never within the same level.
    for sort, (slug, name, icon, target, description) in enumerate(MAIN_CATEGORIES):
        db.execute(
            """INSERT INTO categories(slug,name,parent_category_id,parent_id,icon,
                                      description,sort,product_target)
               VALUES(?,?,NULL,NULL,?,?,?,?)
               ON CONFLICT(slug) DO UPDATE SET
                 parent_category_id=NULL, parent_id=NULL""",
            (slug, name, icon, description, sort, target))

    # Reparent the 28 known legacy categories without touching any product row.
    for child_slug, parent_slug in SUBCATEGORY_PARENTS.items():
        pid = parent_id_for(db, parent_slug)
        if pid is None:
            continue
        db.execute(
            "UPDATE categories SET parent_category_id=?, parent_id=? WHERE slug=?",
            (pid, pid, child_slug))

    # Any other legacy/custom parentless category becomes a child of Home &
    # Kitchen. This keeps the storefront at exactly 12 main parents without
    # deleting or orphaning anything.
    fallback = parent_id_for(db, FALLBACK_PARENT_SLUG)
    if fallback is not None:
        placeholders = ",".join("?" * len(MAIN_SLUGS))
        db.execute(
            f"""UPDATE categories
                SET parent_category_id=?, parent_id=?
                WHERE parent_category_id IS NULL AND slug NOT IN ({placeholders})""",
            (fallback, fallback, *MAIN_SLUGS))

    db.execute("CREATE INDEX IF NOT EXISTS idx_categories_parent "
               "ON categories(parent_category_id)")
    db.execute("CREATE UNIQUE INDEX IF NOT EXISTS uq_categories_parent_name "
               "ON categories(lower(name), ifnull(parent_category_id,0))")
    return True
