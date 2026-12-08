"""Storefront: home, category/search listing, product detail, reviews, preferences."""
from flask import (Blueprint, abort, flash, g, redirect, render_template,
                   request, session, url_for)

from db import execute, get_db, query
from helpers import (all_categories, all_settings, category_breadcrumb,
                     category_product_count, category_tree, convert_cents,
                     descendant_category_ids, display_currency,
                     get_category, get_currency, get_currencies, is_ajax,
                     log_action, main_category_counts, paginate, price_for_display,
                     sale_price_cents, sale_state, subcategories, validate_csrf)

bp = Blueprint("catalog", __name__)

SORTS = {
    "new": "p.created_at DESC, p.id DESC",
    "price_asc": "usd_price ASC",
    "price_desc": "usd_price DESC",
    "rating": "p.rating_avg DESC, p.rating_count DESC",
    "popular": "p.rating_count DESC, p.id DESC",
    "name": "p.name ASC",
}


def product_card(r, state=None):
    d = dict(r)
    d["image"] = d.get("image") or ""
    if state is None:
        state = sale_state()
    base = d["base_price_cents"]
    if state["enabled"]:
        price = sale_price_cents(base, state)
        d["sale_active"] = True
        d["sale_pct"] = state["pct"]
        d["sale_label"] = state["label"]
        d["display_original"] = price_for_display(base, d["currency"])
        d["display_saving"] = price_for_display(base - price, d["currency"])
    else:
        price = base
        d["sale_active"] = False
        d["sale_pct"] = 0
        d["display_original"] = ""
        d["display_saving"] = ""
    d["display_price"] = price_for_display(price, d["currency"])
    return d


def products_query(where, args, order, limit, offset):
    sql = (f"SELECT p.*, "
           f"(SELECT url FROM product_images i WHERE i.product_id=p.id ORDER BY i.sort,i.id LIMIT 1) AS image, "
           f"((p.base_price_cents * 1.0) / (CASE WHEN pc.decimals=0 THEN 1 ELSE 100 END) / pc.rate_to_usd) AS usd_price "
           f"FROM products p LEFT JOIN currencies pc ON pc.code=p.currency "
           f"WHERE p.is_active=1 AND {where} ORDER BY {order} LIMIT ? OFFSET ?")
    rows = query(sql, (*args, limit, offset))
    state = sale_state()
    return [product_card(r, state=state) for r in rows]


def count_products(where, args):
    return query(f"SELECT COUNT(*) AS n FROM products p "
                 f"LEFT JOIN currencies pc ON pc.code=p.currency "
                 f"WHERE p.is_active=1 AND {where}", args, one=True)["n"]


def _option_match_sql(kind):
    """SQL fragment matching an option kind, backed by the `kind` column."""
    return "po.kind='size'" if kind == "size" else "po.kind='color'"


def option_facets(where_sql, args, kind):
    """Distinct option values (sizes/colours) for the current listing scope."""
    kind_key = "size" if kind == "size" else "color"
    if where_sql.strip() == "1=1":
        # No product filter: read the (kind, value) covering index directly.
        return query(
            "SELECT DISTINCT value AS v FROM product_options "
            "WHERE kind=? ORDER BY value LIMIT 24", (kind_key,))
    join_currency = (" LEFT JOIN currencies pc ON pc.code=p.currency"
                     if "pc." in where_sql else "")
    # Start from the filtered products (category/search is far smaller than the
    # 170k-row options table) and probe the covering index per product.
    # CROSS JOIN pins SQLite's join order so it cannot scan every size/colour.
    return query(
        f"""SELECT DISTINCT po.value AS v
            FROM products p
            CROSS JOIN product_options po ON po.product_id=p.id
            {join_currency}
            WHERE p.is_active=1 AND po.kind=? AND {where_sql}
            ORDER BY po.value LIMIT 24""", (kind_key, *args))


@bp.route("/mobiles")
def mobiles():
    from phone_catalog import PHONE_BRANDS
    brand_filter = (request.args.get("brand") or "").strip().lower()
    brands = [b for b in PHONE_BRANDS if not brand_filter or b["slug"] == brand_filter]
    brand_terms = {
        "apple": ("apple", "iphone"), "samsung": ("samsung", "galaxy"),
        "xiaomi": ("xiaomi", "redmi", "poco"), "vivo": ("vivo", "iqoo"),
        "oppo": ("oppo",), "oneplus": ("oneplus",), "google": ("google", "pixel"),
        "realme": ("realme",), "motorola": ("motorola", "moto"), "honor": ("honor",),
        "huawei": ("huawei",), "infinix": ("infinix",), "tecno": ("tecno",),
        "nothing": ("nothing", "cmf"), "zte": ("zte", "nubia", "redmagic"),
        "itel": ("itel",), "nokia": ("nokia", "hmd"), "sony": ("sony", "xperia"),
    }
    all_phone_terms = tuple(term for terms in brand_terms.values() for term in terms)
    phone_terms = brand_terms.get(brand_filter, all_phone_terms)
    phone_where = " OR ".join(
        "(lower(coalesce(p.brand,'')) LIKE ? OR lower(p.name) LIKE ? OR lower(coalesce(p.model,'')) LIKE ?)"
        for _ in phone_terms
    )
    args = [pattern for term in phone_terms for pattern in (f"%{term}%", f"%{term}%", f"%{term}%")]
    total = query(
        "SELECT COUNT(*) AS n FROM products p WHERE p.is_active=1 AND (" + phone_where + ")",
        tuple(args), one=True
    )["n"]
    per_page = 24
    page = max(1, request.args.get("page", 1, type=int) or 1)
    pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, pages)
    phone_products = [product_card(row) for row in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p WHERE p.is_active=1 AND (""" + phone_where + """)
           ORDER BY p.featured DESC, p.rating_avg DESC, p.id DESC LIMIT ? OFFSET ?""",
        (*args, per_page, (page - 1) * per_page))]
    return render_template("mobiles.html", settings=all_settings(), phone_brands=brands,
                           all_phone_brands=PHONE_BRANDS, selected_brand=brand_filter,
                           phone_products=phone_products, phone_total=total,
                           phone_page=page, phone_pages=pages, phone_per_page=per_page)


@bp.route("/")
def home():
    settings = all_settings()
    cats = category_tree(with_counts=True)
    state = sale_state()
    # one product per featured category for a balanced homepage
    featured = [product_card(r, state=state) for r in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p WHERE p.is_active=1 AND p.featured=1
           ORDER BY p.rating_avg DESC, p.rating_count DESC LIMIT 12""")]
    trending = [product_card(r, state=state) for r in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p WHERE p.is_active=1
           ORDER BY p.rating_count DESC, p.id DESC LIMIT 12""")]
    newest = [product_card(r, state=state) for r in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p WHERE p.is_active=1
           ORDER BY p.created_at DESC, p.id DESC LIMIT 8""")]
    # Mixed marketplace feed: show active products across every category.
    all_products = [product_card(r, state=state) for r in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p JOIN categories c ON c.id=p.category_id
           WHERE p.is_active=1
           ORDER BY c.sort ASC, p.featured DESC, p.rating_avg DESC, p.id DESC
           LIMIT 48""")]
    # parent counts include all descendant subcategories; child counts are direct
    counts = main_category_counts()
    total_products = query("SELECT COUNT(*) n FROM products WHERE is_active=1", one=True)["n"]
    return render_template("home.html", settings=settings, categories=cats,
                           featured=featured, trending=trending, newest=newest,
                           all_products=all_products, counts=counts, total_products=total_products)


@bp.route("/shop")
@bp.route("/category/<slug>")
def shop(slug=None):
    settings = all_settings()
    cats = category_tree()
    cat = get_category(slug) if slug else None
    if slug and not cat:
        abort(404)
    sub_cats = subcategories(cat["id"], with_counts=True) if cat else []
    crumbs = category_breadcrumb(cat) if cat else []
    parent_cat = crumbs[0] if len(crumbs) > 1 else cat

    where = ["1=1"]
    args = []
    if cat:
        # include every descendant, so a parent page shows all its subcategories
        ids = descendant_category_ids(cat["id"])
        placeholders = ",".join("?" * len(ids))
        where.append(f"p.category_id IN ({placeholders})")
        args.extend(ids)

    q = (request.args.get("q") or "").strip()
    if q:
        like = f"%{q}%"
        where.append("(p.name LIKE ? OR p.brand LIKE ? OR p.description LIKE ?)")
        args.extend([like, like, like])

    brand = request.args.get("brand")
    if brand:
        where.append("p.brand = ?")
        args.append(brand)

    min_p = request.args.get("min_price", type=int)
    max_p = request.args.get("max_price", type=int)
    display = get_currency(display_currency())
    display_rate = (display["rate_to_usd"] if display else 1.0) or 1.0
    if min_p is not None:
        where.append("((p.base_price_cents * 1.0) / (CASE WHEN pc.decimals=0 THEN 1 ELSE 100 END) "
                     "/ pc.rate_to_usd) >= ?")
        args.append(min_p / display_rate)
    if max_p is not None:
        where.append("((p.base_price_cents * 1.0) / (CASE WHEN pc.decimals=0 THEN 1 ELSE 100 END) "
                     "/ pc.rate_to_usd) <= ?")
        args.append(max_p / display_rate)

    min_rating = request.args.get("rating", type=float)
    if min_rating:
        where.append("p.rating_avg >= ?")
        args.append(min_rating)

    only_stock = request.args.get("in_stock")
    if only_stock:
        where.append("p.stock > 0")

    # Size / colour facets for the current category + search scope (computed
    # before we narrow by the selected facet so all choices stay visible).
    facet_where = " AND ".join(where)
    facet_args = tuple(args)
    sizes = option_facets(facet_where, facet_args, "size")
    colors = option_facets(facet_where, facet_args, "color")
    size_q = (request.args.get("size") or "").strip()
    color_q = (request.args.get("color") or "").strip()
    if size_q:
        where.append("EXISTS (SELECT 1 FROM product_options po WHERE po.product_id=p.id "
                     f"AND {_option_match_sql('size')} AND lower(po.value)=lower(?))")
        args.append(size_q)
    if color_q:
        where.append("EXISTS (SELECT 1 FROM product_options po WHERE po.product_id=p.id "
                     f"AND {_option_match_sql('color')} AND lower(po.value)=lower(?))")
        args.append(color_q)

    order = SORTS.get(request.args.get("sort", "popular"), SORTS["popular"])
    page = request.args.get("page", 1, type=int)
    per_page = 24
    where_sql = " AND ".join(where)
    total = count_products(where_sql, tuple(args))
    pg = paginate(page, total, per_page)
    items = products_query(where_sql, tuple(args), order, per_page, pg["offset"])

    # facet brands for sidebar
    brand_rows = query(
        f"SELECT p.brand, COUNT(*) n FROM products p "
        f"LEFT JOIN currencies pc ON pc.code=p.currency "
        f"WHERE p.is_active=1 AND p.brand!='' "
        f"AND {where_sql.replace('p.brand = ?','1=1') if brand else where_sql} "
        f"GROUP BY p.brand ORDER BY n DESC LIMIT 15",
        tuple(a for a in args if a != brand)) if not brand else query(
        f"SELECT p.brand, COUNT(*) n FROM products p "
        f"LEFT JOIN currencies pc ON pc.code=p.currency "
        f"WHERE p.is_active=1 AND p.brand!='' AND {where_sql} "
        f"GROUP BY p.brand ORDER BY n DESC LIMIT 15", tuple(args))

    query_params = {k: v for k, v in request.args.items() if k != "page"}
    return render_template("shop.html", settings=settings, categories=cats, cat=cat,
                           sub_cats=sub_cats, crumbs=crumbs, parent_cat=parent_cat,
                           items=items, pg=pg, brands=brand_rows, q=q,
                           sizes=sizes, colors=colors, size_q=size_q, color_q=color_q,
                           query_params=query_params, sort=request.args.get("sort", "popular"))


@bp.route("/search")
def search():
    return shop()


def load_product(slug):
    p = query("SELECT * FROM products WHERE slug=? AND is_active=1", (slug,), one=True)
    if not p:
        abort(404)
    images = query("SELECT * FROM product_images WHERE product_id=? ORDER BY sort,id", (p["id"],))
    variants = query("SELECT * FROM product_variants WHERE product_id=? ORDER BY name,id", (p["id"],))
    return p, images, variants


@bp.route("/product/<slug>")
def product_detail(slug):
    settings = all_settings()
    p, images, variants = load_product(slug)
    cat = query("SELECT * FROM categories WHERE id=?", (p["category_id"],), one=True)
    reviews = query(
        """SELECT r.*, u.full_name FROM reviews r JOIN users u ON u.id=r.user_id
           WHERE r.product_id=? ORDER BY r.created_at DESC LIMIT 30""", (p["id"],))
    state = sale_state()
    related = [product_card(r, state=state) for r in query(
        """SELECT p.*, (SELECT url FROM product_images i WHERE i.product_id=p.id
                        ORDER BY i.sort,i.id LIMIT 1) AS image
           FROM products p WHERE p.is_active=1 AND p.category_id=? AND p.id!=?
           ORDER BY p.rating_avg DESC LIMIT 8""", (p["category_id"], p["id"]))]
    # variant grouping
    variant_groups = {}
    for v in variants:
        variant_groups.setdefault(v["name"], []).append(v)
    option_groups = {}
    for row in query("SELECT name, value FROM product_options WHERE product_id=? "
                     "ORDER BY sort,id", (p["id"],)):
        option_groups.setdefault(row["name"], []).append(row["value"])
    can_review = False
    my_review = None
    if g.user:
        purchased = query(
            """SELECT oi.id FROM order_items oi JOIN orders o ON o.id=oi.order_id
               WHERE o.user_id=? AND oi.product_id=? AND o.status IN
               ('paid','processing','shipped','delivered') LIMIT 1""",
            (g.user["id"], p["id"]), one=True)
        mine = query("SELECT * FROM reviews WHERE product_id=? AND user_id=?",
                     (p["id"], g.user["id"]), one=True)
        my_review = mine
        can_review = bool(purchased) and mine is None
    import json
    specs = {}
    if p["specs"]:
        try:
            specs = json.loads(p["specs"])
        except Exception:
            specs = {}
    state = sale_state()
    base_price = p["base_price_cents"]
    sale_cents = sale_price_cents(base_price, state)
    return render_template("product.html", settings=settings, p=p, images=images,
                           variant_groups=variant_groups, cat=cat,
                           crumbs=category_breadcrumb(cat), reviews=reviews,
                           related=related, specs=specs, can_review=can_review,
                           my_review=my_review, option_groups=option_groups,
                           display_price=price_for_display(sale_cents, p["currency"]),
                           display_original=price_for_display(base_price, p["currency"]),
                           display_saving=price_for_display(base_price - sale_cents, p["currency"]),
                           sale_active=state["enabled"], sale_pct=state["pct"])


@bp.route("/product/<slug>/review", methods=["POST"])
def add_review(slug):
    if not g.user:
        flash("Please sign in to leave a review.", "error")
        return redirect(url_for("auth.login", next=request.path))
    validate_csrf()
    p = query("SELECT * FROM products WHERE slug=?", (slug,), one=True)
    if not p:
        abort(404)
    purchased = query(
        """SELECT oi.id FROM order_items oi JOIN orders o ON o.id=oi.order_id
           WHERE o.user_id=? AND oi.product_id=? AND o.status IN
           ('paid','processing','shipped','delivered') LIMIT 1""",
        (g.user["id"], p["id"]), one=True)
    if not purchased:
        flash("Only verified buyers can review this product.", "error")
        return redirect(url_for("catalog.product_detail", slug=slug))
    try:
        rating = int(request.form.get("rating", 0))
    except ValueError:
        rating = 0
    if not (1 <= rating <= 5):
        flash("Please choose a rating from 1 to 5.", "error")
        return redirect(url_for("catalog.product_detail", slug=slug))
    title = (request.form.get("title") or "").strip()[:120]
    body = (request.form.get("body") or "").strip()[:4000]
    try:
        execute("INSERT INTO reviews(product_id,user_id,rating,title,body,verified) "
                "VALUES(?,?,?,?,?,1)", (p["id"], g.user["id"], rating, title, body))
    except Exception:
        flash("You have already reviewed this product.", "error")
        return redirect(url_for("catalog.product_detail", slug=slug))
    agg = query("SELECT AVG(rating) a, COUNT(*) n FROM reviews WHERE product_id=?",
                (p["id"],), one=True)
    execute("UPDATE products SET rating_avg=?, rating_count=? WHERE id=?",
            (round(agg["a"] or 0, 2), agg["n"], p["id"]))
    log_action("review", f"product:{p['id']} rating:{rating}")
    flash("Thank you — your review is live.", "success")
    return redirect(url_for("catalog.product_detail", slug=slug))


@bp.route("/currency", methods=["POST"])
def set_currency():
    # GLOBAL STORE is configured as a USD-only international storefront.
    session["currency"] = "USD"
    if g.user:
        execute("UPDATE users SET currency='USD' WHERE id=?", (g.user["id"],))
    return redirect(request.referrer or url_for("catalog.home"))


@bp.route("/language", methods=["POST"])
def set_language():
    lang = request.form.get("locale")
    if lang in ("en", "bn", "es", "fr", "ar", "hi", "zh"):
        session["locale"] = lang
        if g.user:
            execute("UPDATE users SET locale=? WHERE id=?", (lang, g.user["id"]))
    return redirect(request.referrer or url_for("catalog.home"))


@bp.route("/page/<name>")
def static_page(name):
    pages = {
        "about": ("About GLOBAL STORE", "GLOBAL STORE is a worldwide marketplace connecting "
                  "customers with verified suppliers across every major category."),
        "shipping": ("Shipping & Delivery", "Orders ship from regional fulfilment centres. "
                     "Delivery time and cost are calculated at checkout by shipping zone."),
        "returns": ("Returns & Refunds", "Most items can be returned within 30 days of delivery. "
                    "Open an order, choose 'Request return', and our team will respond."),
        "privacy": ("Privacy Policy", "We store only what is needed to fulfil orders. Passwords are "
                    "hashed, card data never touches our servers (Stripe/PayPal handle it)."),
        "terms": ("Terms of Service", "By using GLOBAL STORE you agree to place accurate orders and "
                  "follow the returns policy. Prices are shown in your selected currency."),
    }
    if name not in pages:
        abort(404)
    title, body = pages[name]
    return render_template("page.html", title=title, body=body, settings=all_settings())
