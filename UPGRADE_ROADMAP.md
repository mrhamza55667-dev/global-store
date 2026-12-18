# Global Store — Complete Marketplace Upgrade

Target branch: `feature/global-marketplace-upgrade-2026-12-18`

## Non-negotiable preservation rules

- Keep the existing Flask/Python application and its current routes, templates, and visual identity.
- Preserve all existing users, products, categories, variants, images, carts, orders, payment records, reviews, returns, and settings.
- Do not run destructive schema changes, reseed over existing records, or alter historical orders.
- Before any production database migration, take and verify a restorable backup of the active database. The repository's committed SQLite snapshot is not a substitute for a current production/Turso backup.
- Implement additive, idempotent migrations only. Keep live payment verification unchanged; never introduce fake payment success or store card data.
- Product automation must retain supplier provenance and must not fabricate stock, prices, images, reviews, or orders.

## Existing capabilities found in the codebase

- Flask storefront, customer accounts, cart, wishlist, checkout, admin dashboard.
- 12-parent category taxonomy and a large imported catalogue.
- Currency table, currency selector, conversion helpers, and currency-aware order totals.
- Admin order status, carrier name, tracking number, and customer order detail page.
- Shopify/CSV catalogue importers and resumable bulk import.
- Existing role-based admin access, CSRF protection, and SQLite/Turso database abstraction.

These should be extended rather than duplicated.

## Requested upgrade scope

### 1. Multi-vendor seller centre
- Seller application and admin approval workflow.
- Seller profile, store name, contact details, and payout readiness status.
- Seller-owned product listings with moderation before publication.
- Seller order line allocation, fulfilment updates, and commission ledger.
- Enforce ownership checks on every seller read/write; sellers must never access another seller's products, customers, or orders.
- Do not enable seller payouts until a real payout provider and compliance requirements are configured.

### 2. AI shopping assistant
- Ground answers in active catalogue data, current prices, variants, and availability.
- Provide product discovery, category navigation, and comparison.
- Never invent product facts or claim a purchase/order was completed.
- Use a configured AI provider key from server environment only; graceful catalogue-search fallback when no key exists.
- Rate-limit requests and avoid sending personal/order/payment data to an external model.

### 3. Automatic product management
- Extend existing supplier importers with scheduled sync, per-source enable/disable, checkpoints, retry/backoff, and change logs.
- Preserve source/source_id deduplication and provenance.
- Do not overwrite admin-managed fields or replace known data with blanks.
- Treat supplier availability as availability, not an exact stock count.
- Require supplier feeds/credentials for commercial categories; no fabricated catalogue entries.

### 4. International currencies
- Reuse the existing currencies table and exponent-aware conversion helpers.
- Add a controlled exchange-rate refresh source, timestamp/rate provenance, stale-rate warnings, and admin override.
- Keep historical order currency and totals immutable.
- Do not silently change checkout totals after an order is created.

### 5. Order tracking
- Extend existing carrier + tracking-number support with a shipment event timeline.
- Allow admin/seller fulfilment events and customer-visible status history.
- Integrate live carrier APIs only when carrier credentials and supported tracking endpoints are supplied.
- Clearly distinguish manual updates from verified carrier events.

### 6. Customer loyalty rewards
- Append-only points ledger with earning/reversal/redemption entries.
- Award points only for verified paid live orders, not test/simulator records, cancelled orders, or refunded amounts.
- Prevent duplicate awards with unique order references and transactional checks.
- Add customer balance/history and admin adjustment audit trail.
- Define redemption limits and conversion rules before enabling checkout redemption.

### 7. WhatsApp notifications
- Use official WhatsApp Business Platform/Cloud API only.
- Queue messages for order confirmation, shipment, delivery, and support updates.
- Require approved templates where WhatsApp policy requires them; respect customer opt-in and opt-out.
- Keep tokens in environment secrets; never expose them to browser code or logs.
- Retry transient failures safely and avoid duplicate sends.

## Delivery sequence

1. Audit current routes, schema, tests, and deployment configuration. Create a restorable production backup and verify restore procedure.
2. Add additive schema and tests for seller profiles/listings, loyalty ledger, shipment events, notification outbox, and assistant rate/session records.
3. Implement seller application, approval, ownership isolation, and seller order fulfilment.
4. Implement loyalty accrual/reversal and account history.
5. Implement shipment event timeline and admin/seller controls.
6. Implement official WhatsApp outbox and provider adapter (disabled until credentials/opt-in are configured).
7. Implement grounded AI assistant (provider optional; catalogue fallback always available).
8. Extend existing importers with scheduled, observable sync and safe conflict handling.
9. Extend currency rates with source/timestamp and stale-rate safeguards.
10. Run compile checks, the full smoke suite, new authorization/ledger/notification tests, and desktop/mobile route checks. Deploy only after all checks pass.

## External configuration needed before live integrations

- AI provider API key (optional; do not send secrets in chat).
- WhatsApp Business Platform phone-number ID, access token, verified business setup, approved templates, and opt-in policy.
- Supplier feed/API credentials and permitted sync cadence.
- Carrier API credentials for live tracking (manual tracking timeline can work without them).
- Payout provider and legal/compliance configuration before seller payouts.
- A trusted exchange-rate source and refresh policy.

## Current status (branch implementation)

- Upgrade branch created from the existing `main` branch; main remains unchanged.
- Seller application, admin review, seller-only listing creation, product moderation, seller suspension/unpublishing, and seller dashboard are implemented.
- Seller commission percentage and net amount are snapshotted on each order line; seller ledger entries are credited only after verified live payment and are idempotent.
- Customer loyalty points are awarded only after verified live payment; full-refund status creates an idempotent points reversal. Checkout redemption is not implemented.
- Shipment event timeline is available to admins and customers; manual events are clearly labelled.
- AI shopping assistant has a catalogue-only fallback and optional OpenAI-compatible provider. It only sends the public catalogue subset and question, not account/order/payment data.
- WhatsApp consent is explicit at checkout; paid-order and shipment updates are queued only for opted-in customers with valid E.164 numbers. A secured Cloud API worker and admin outbox monitor are included. Messages are not sent until credentials and approved templates are configured.
- Smoke tests now cover the assistant fallback, shipment timeline, opt-in outbox, seller suspension, and seller commission ledger. Latest CI must pass on the final branch head before merge.
- Seller order fulfilment workspace now lists only a seller's own live order lines, supports audited manual shipment updates and tracking details, and deliberately hides customer contact/address and payment data. Seller-entered events are labelled manual, not carrier-verified.
- Loyalty redemption supports 100 points = USD $1.00, capped at 50% of item subtotal. Points are reserved at checkout and released if payment is cancelled. Confirmed partial refunds proportionally reverse earned points and restore redeemed points. The refund record does not issue gateway payments; the actual refund must be processed with the payment provider first.
- Admin loyalty point adjustments/grants are available with balance checks, required reasons, append-only ledger entries, and audit-log records. Automatic expiry of abandoned pending-order point reservations remains outstanding; real carrier API event ingestion; scheduled supplier sync; automatic FX refresh; scheduled supplier sync with per-source checkpoints/retries; exchange-rate source, timestamps and stale-rate controls; carrier API verification.
- No production database migration, deployment, or live customer notification has been run.

## WhatsApp worker configuration

Configure these as server-side environment variables only (never in browser code):

- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_ORDER_TEMPLATE` — approved template with two body text placeholders: order number and formatted total.
- `WHATSAPP_SHIPMENT_TEMPLATE` — approved template with four body text placeholders: order number, status, description, and location.
- Optional: `WHATSAPP_TEMPLATE_LANGUAGE` (default `en_US`) and `WHATSAPP_API_VERSION` (default `v22.0`).

Run `python whatsapp_worker.py` from a secured worker environment after configuring credentials and templates. The worker does not send messages when required settings are missing; ambiguous provider failures are marked for manual review instead of blindly retried.

## AI assistant configuration

Optional server-side variables: `OPENAI_API_KEY`, `OPENAI_BASE_URL` (default OpenAI chat completions endpoint), and `OPENAI_MODEL` (default `gpt-4o-mini`). Without a key, the assistant uses the catalogue search fallback.
