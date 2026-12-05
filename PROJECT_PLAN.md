# PROJECT_PLAN — GLOBAL STORE

Track: ADVANCE (full-stack, production). Stack chosen by machine reality: Node is
ABI-broken on this Termux, so **Python 3.14 + Flask 3.1 + SQLite (WAL)** — a real,
deployable production stack (gunicorn + Postgres-ready).

Art direction: "premium · trustworthy · dynamic". Ink `#0B0F14` hero, warm ivory
`#FAF8F5` body, amber `#FF9F1C` → ember accent, emerald success. Display font
Space Grotesk, body DM Sans. Editorial asymmetric hero, horizontal marquee banners,
3D tilt product cards, IntersectionObserver reveals, reduced-motion safe.

Stages (tick as done)
- [x] 1 Idea / 2 Requirements / 3 user journey (marketplace: browse→detail→cart→pay→track)
- [x] 4 PRD written (PRD.md)
- [x] 5 Design direction chosen
- [ ] 6 DB schema + models
- [ ] 7 Auth (register/login/roles/CSRF/scrypt)
- [ ] 8 Catalog (categories, products, images, variants, search/filter/sort, pagination)
- [ ] 9 Cart + Wishlist
- [ ] 10 Checkout (address, shipping zones, tax, coupon, order create)
- [ ] 11 Payments (Stripe Checkout Session + PayPal Orders v2, webhooks, no card storage)
- [ ] 12 Orders (history, tracking, status) + Returns
- [ ] 13 Reviews (verified purchase)
- [ ] 14 Admin (products/images/variants/stock, categories, orders, customers, coupons, shipping, settings)
- [ ] 15 Multi-currency + i18n + shipping zones + tax rates
- [ ] 16 Real data import (OFF/OBF/OPF) + supplier feed adapter
- [ ] 17 Premium responsive UI (3D tilt, marquee, reveals)
- [ ] 18 Seed + run + A-Z self-verify + fix
- [ ] 19 README / .env.example / requirements / AGENTS.md

Data policy: NO invented products/prices/photos. Seed uses real open catalogs with
provenance stored per product. Categories without a free real source stay empty until a
supplier key/feed is configured — clearly shown in admin, never faked.
