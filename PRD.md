# PRD — GLOBAL STORE

## Vision
A worldwide marketplace where customers browse real products across all major
categories, buy securely (Stripe/PayPal/regional), track orders, and leave reviews;
admins fully manage catalog, inventory, orders, payments, shipping, taxes and settings.

## Target users
- Shoppers worldwide (mobile-first; any currency/locale).
- Store admins / operators (catalog + order + payment ops).

## Core user stories
- Browse categories, search, filter (price/brand/rating), sort, paginate.
- View product: multi-image gallery, variants (size/color), specs, stock, shipping ETA, reviews.
- Register/login securely; cart + wishlist persist; guest cart merges on login.
- Checkout: address, shipping zone cost + ETA, tax, coupon, pay via real gateway.
- Order history, status + tracking number; request return.
- Leave a rating/review (verified purchase).
- Admin: CRUD products (+images/variants/stock), categories, coupons, shipping zones,
  tax rates, currencies, customers, orders (status/tracking/refund), returns, settings.

## Functional requirements
- Passwords hashed (Werkzeug scrypt); signed session cookies; CSRF on all mutations; role gates.
- Payments via Stripe Checkout + PayPal Orders v2 REST; webhooks confirm payment; NEVER store
  raw card data; if keys absent → checkout blocked with explicit message (no fake success).
- Multi-currency display + conversion; i18n string table; shipping zones by country; tax rates.
- Inventory decremented atomically on paid order; low-stock surfaced in admin.
- Input validation + parameterized SQL; rate-limit auth endpoints.

## Non-functional
- Mobile/tablet/desktop responsive; accessible (labels, focus, contrast); fast (indexes, lazy images).
- Secure defaults; secrets via env; SQLite WAL; Postgres-migration ready.

## Data honesty (hard rule)
- No fabricated products/photos/prices/stock/reviews/orders.
- Real seed data from Open Food Facts / Open Beauty Facts / Open Products Facts (provenance stored).
- Electronics/fashion etc. populate via supplier adapters (Amazon PA-API / AliExpress / CJ / Shopify CSV)
  once keys/feeds are supplied — documented, never faked.

## Out of scope (this build)
- Live carrier tracking API (admin enters tracking no.; field is carrier-ready).
- Full tax-engine jurisdictional rules (configurable rate table provided).
