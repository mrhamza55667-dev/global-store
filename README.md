# GLOBAL STORE

A real, working worldwide marketplace built with **Flask + SQLite**. It ships
with a live storefront, customer accounts, cart/wishlist, checkout, order
history and tracking, verified-buyer reviews, and a complete admin dashboard.

No mock products or invented reviews. The catalogue is imported from real
public supplier storefronts and every image URL comes from the source listing.
Live payments are verified gateway transactions; a clearly-labelled, admin-
configurable **test payment simulator** is included for QA and demo use. It
never charges money, never decrements stock and never counts as revenue.

---

## Quick start

```bash
cd global-store
python -m venv .venv && . .venv/bin/activate   # optional
pip install -r requirements.txt
cp .env.example .env                            # edit SECRET_KEY etc.
python seed.py                                  # import real catalogue
python app.py                                   # http://127.0.0.1:5000
```

Admin panel: `http://127.0.0.1:5000/admin/`

Default bootstrap admin (change immediately in `.env`):

- Email: `admin@globalstore.test`
- Password: `ChangeMe123!`

On first run the app creates `instance/store.db`, seeds categories, currencies,
shipping zones and the admin user. `seed.py` is idempotent and can be re-run.

---

## What is included

### Storefront
- Fixed 12-parent category taxonomy; every parent shows its subcategories,
  recursive product counts and breadcrumbs.
- Home page with hero, grouped category rail, featured/trending/new sections,
  promos, newsletter and animated marquee.
- Search across name, brand and description; category browsing by parent or
  subcategory.
- Filters: brand, price range (display currency), minimum rating, in-stock.
- Sorting: popular, newest, rating, price ascending/descending (currency-correct).
- Product page: full gallery, variants, full description, specs, delivery
  estimate, shipping note, source provenance, related products.
- Reviews and star ratings from verified buyers only.
- Mobile-first responsive design, reveal-on-scroll, 3D tilt cards, lazy images,
  reduced-motion support.

### Customer
- Register / sign in with hashed passwords (Werkzeug scrypt), CSRF protection
  and login rate limiting.
- Persistent cart for guests and accounts; guest cart merges on login.
- Wishlist.
- Checkout with saved addresses, country, shipping zone, tax, coupons and real
  gateway redirect.
- Optional test-payment simulator: sandbox card + fixed mobile + fixed OTP,
  with failed/processing/success/cancel states, order receipt and print/PDF.
- Order history, status, tracking number, return requests, account profile,
  password change and address book.

### Admin
- Dashboard: revenue (normalised across currencies), orders, products, low
  stock, customers, reviews.
- Products: create/edit/delete, images, variants, exact stock, featured/active.
- Categories: create/edit/delete.
- Orders: status workflow, carrier + tracking number, payment records.
- Customers: enable/disable, role change.
- Coupons, shipping zones, tax rates, currencies (rate + decimal handling).
- Returns approval/rejection/refund, review moderation.
- Store settings, test-payment simulator configuration and catalogue import.

---

## Real catalogue data

`importers.py` reads live **Shopify `/products.json`** storefronts for verified
brands. `seed.py` imports the catalogue and stores provenance in
`products.source` / `source_id` / `source_url`.

What is real: product names, brands, descriptions, images, variants, prices,
currency and availability, straight from each brand's public storefront.

Supplier feeds expose **availability**, not an exact warehouse count. Imported
products therefore use `stock_mode='availability'` with an order cap (10) and
the storefront shows **In stock** rather than a made-up quantity. Numeric stock
is exact only for admin-created products and CSV feeds that provide a `stock`
column.

Admin → Import supports:
- Live Shopify storefront import.
- CSV upload or paste. Headers:
  `title, brand, price, currency, category, description, image1..image9, sku, stock`.

Third-party supplier APIs (Amazon PA-API/SP-API, AliExpress, CJ) need the
user's own credentials and are not bundled with fake data. Add their adapter in
`importers.py` when keys are available.

---

## Payments

Checkout uses hosted gateways only — card data never touches this server.

### Stripe
Add to `.env`:
```env
STRIPE_SECRET_KEY=sk_test_...
STRIPE_PUBLISHABLE_KEY=pk_test_...
STRIPE_WEBHOOK_SECRET=whsec_...
```
Webhook endpoint: `POST /webhooks/stripe`
(`checkout.session.completed`). Success/cancel returns are also verified
server-side, including order id, amount and currency.

### PayPal
```env
PAYPAL_CLIENT_ID=...
PAYPAL_CLIENT_SECRET=...
PAYPAL_MODE=sandbox        # or live
```
Uses PayPal Orders v2 create + capture, with amount/currency verification.

If no gateway is configured, checkout is blocked with an explicit message.
Orders are never marked paid without verified gateway confirmation.

### Private payment simulator (admin only, no real charge)

Admin → **Payment settings** (`/admin/payment-settings`) is the canonical page.
Both the plain and trailing-slash forms work. The old `/admin/payment-simulator`
URL remains as a compatibility alias. It shows
read-only Stripe/PayPal status and a private simulator cockpit where the admin
enables the simulator and configures the fictional card
reference, expiry, CVV, mobile number and OTP. It never appears on the customer
storefront or customer checkout, and every simulator route rejects non-admins.

Flow: admin checkout → private card + mobile → private OTP → private receipt.
Wrong values show the exact **PAYMENT FAILED** message with a top error summary;
five wrong OTP attempts end the session; cancel returns the order to
`cancelled`. Verification matches the admin-configured fictional card, expiry,
CVV, mobile and OTP in memory only. Expiry accepts `MM/YY` or `MM YY`.
Success shows the exact **PAYMENT SUCCESSFUL** message on a receipt with the unique order ID and `SIM-<order_no>`
reference. Configurable values are discarded — card number, CVV, mobile OTP and
the full mobile number are **not stored**.

Test orders are fully isolated from live money:

- `orders.payment_mode = 'test'` and status `test_paid` (never `paid`)
- `orders.test_payment_status`: `created`, `otp_pending`, `succeeded`,
  `failed`, `cancelled`
- `payments.provider = 'test'`, status `test_succeeded`, ref `SIM-<order_no>`
- no stock reservation, no coupon consumption, excluded from revenue and
  live order counts; admin cannot cross test ↔ live statuses
- Admin → Dashboard shows a **Private payment simulator** panel (admin only,
  never live revenue) with the latest simulator orders, status and order links

Because the simulator is invisible to customers, no storefront switch-off is
needed; disable it on `/admin/payment-settings` for live-only admin checkout.

---

## Multi-currency

Currencies live in the database and are editable in Admin → Currencies.
Each has `rate_to_usd` and `decimals`:

- `decimals=2` → cents (USD, EUR, GBP, BDT, INR, …)
- `decimals=0` → whole units (JPY, KRW, VND, …)

Conversion uses an explicit exponent-aware USD pivot, so `$129.99` becomes
`¥20,408` (not `¥20,408.43`), and Stripe/PayPal receive the correct minor units.

Shipping/tax/coupons are computed in USD and converted for display and for the
order's stored currency.

---

## Internationalisation

`app.py` contains a lightweight string table for English, Bangla, Spanish,
French, Arabic, Hindi and Chinese. Language and currency switch from the header
and persist per account. Product content stays in the supplier's original
language (normal for marketplaces); interface labels are translated.

Arabic switches the document to RTL.

---

## Database

SQLite with WAL, foreign keys and a busy timeout. Tables:

`users`, `categories`, `products`, `product_images`, `product_variants`,
`carts`, `cart_items`, `wishlist`, `addresses`, `orders`, `order_items`,
`payments`, `reviews`, `returns`, `coupons`, `shipping_zones`, `tax_rates`,
`currencies`, `settings`, `audit_log`.

The schema is migration-friendly: `init_db()` adds new columns for existing
databases. All SQL is parameterised.

---

## Tests

```bash
python tests/smoke_test.py
```

The test runs on a temporary database and covers 93 checks: storefront routes,
registration, guest cart, wishlist, checkout blocking, order history, tracking,
verified reviews, returns, the private admin-only simulator (settings page,
admin checkout, card→mobile→OTP→receipt, success/failure/cancel, order ID, no
card storage, status isolation, customer privacy denials), admin dashboard
simulator records, payment settings route/auth/menu checks, desktop/mobile UI
checks, admin login and the admin mutation sweep
(products/images/variants,
categories, coupons, shipping, taxes, currencies, orders, returns, reviews,
customers, settings, CSV import).
Taxonomy checks cover the exact 12 parents, 28 reparented subcategories,
recursive child-product counts, breadcrumbs, duplicate-name blocking and
protected-parent deletion.

---

## Deployment

Any WSGI host (Render, Railway, Fly, VPS). Example:

```bash
gunicorn -w 2 -b 0.0.0.0:8000 app:app
```

Set `BASE_URL` to the public HTTPS URL and configure gateway webhooks:

- Stripe: `https://your-domain/webhooks/stripe`
- PayPal return/cancel URLs are generated from `BASE_URL`.

SQLite is ideal for a single small instance. For multi-instance production,
move to Postgres (the query layer is simple to port) and a shared session store.

---

## Honest limitations

- Live carrier tracking APIs are not integrated; admin stores a carrier +
  tracking number and the customer sees it on the order page.
- Tax is a configurable per-country rate table (no full jurisdictional engine).
- Supplier feeds expose availability, not exact stock (handled explicitly).
- Live payment confirmation requires your own Stripe/PayPal keys. The test
  simulator is a QA/demo feature, not a live payment method.
- Amazon/AliExpress/CJ importers require your own API credentials.

---

## Project layout

```
app.py            Flask factory, i18n, defaults, routes
config.py         env configuration
db.py             SQLite schema + queries + migrations
auth.py           register/login/account
catalog.py        home/shop/search/product/reviews
cart.py           cart + wishlist
checkout.py       totals, orders, stock, live callbacks, test simulator, returns
payments.py       Stripe Checkout + PayPal Orders v2
admin.py          admin dashboard + CRUD + import
importers.py      real Shopify/CSV importers
countries.py      ISO country list
seed.py           real-catalogue seeding
tests/smoke_test.py
templates/        storefront + admin Jinja templates
static/           CSS design system + JS behaviour
```
