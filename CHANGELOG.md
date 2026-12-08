# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.4.0-alpha] - 2026-12-08

Offer feasibility reporting, extra hakediş, and campaign product-role improvements.

### Added

- **Offer extra share** — optional offer-level extra share amount and note for campaigns or hakediş not modelled in Bayios. The full amount is added to revenue and profit at 100%.
- **Offer feasibility report** — filter offers by status and date, group daily or monthly, and see sale, commission, campaign/Oliz/extra shares, cost, profit, margin, and missing-cost warnings. Export the same report to Excel or print it to PDF.
- **Offer line product links** — product names in offer profit and line tables link to the product detail page when the product still exists.
- **Campaign product role reuse** — the same product can be both a qualifying and a benefit product. A one-time fixed or percentage benefit models second-unit discounts such as “buy two, get 1.000 TL off”.

### Changed

- The feasibility print/PDF view omits the internal data-completeness disclaimer; the on-screen report keeps it for internal use.
- Campaign product rows now explain the difference between qualifying and benefit products, and the relation, required quantity and row-discount fields have accessible labels.

## [0.3.0-alpha] - 2026-12-08

Manual product entry parity, list-context preservation, and safer offer exports.

### Added

- **Scraper ID on manual products** — the new-product form accepts the external scraper ID, stores it as the product's `external_id`, preserves leading zeros, rejects IDs already used by another current or historical product, and uses the ID for import matching.
- **Full manual product fields** — new-product creation now supports cash/card floor prices and a dealer note, with dealer pricing history created when values are supplied.

### Changed

- The new-product modal mirrors the product edit modal: the same Ürün / Fiyatlar / Bayi Fiyatı / Stok sections, field layout, and responsive behavior.
- Offer Excel/JSON exports and the Excel import template no longer include customer phone numbers. Re-importing an export without the phone column preserves the stored phone.

### Fixed

- Creating a product from a searched or filtered list now keeps the same `q`, status, category, price/stock filters, sort, page, and page size after success and validation errors, including searches performed through HTMX.

## [0.2.0-alpha] - 2026-12-07

Campaign bulk entry and campaign-aware offer pricing.

### Added

- **Campaign bulk product entry** — paste product IDs from Excel, preview matched, missing, duplicate and already-listed IDs, then add only the matched products. Matching uses the current product ID and historical ID aliases; product names are not used for matching.
- **Batch row discounts** — assign a percentage, fixed amount or special price to a whole paste batch, with optional base price and per-unit application. Compact rows show the assigned discount and can be expanded for per-row editing.
- **Product IDs in campaign UI** — IDs are shown in campaign search results, product rows and the bulk paste preview.

### Changed

- Campaign forms submit product rows through a single `products_json` payload and switch to compact rows for large lists, with a 2,000-product campaign limit and a 2,000-ID paste limit.
- Product detail campaign cards now use the matching product-link discount and show its price; campaign-level percentage prices use the campaign rate.
- Offer scenario summaries include campaign rows and campaign names even when Oliz wins, and the offer form shows the winning company on each line.
- Explicit campaign selection no longer suppresses Oliz: the highest discount (campaign or Oliz) always wins.
- The bulk paste box uses numeric ID examples and warns that product names must not be pasted.

### Fixed

- Bulk paste no longer suggests product names in the product-ID placeholder.
- Offer pricing honors per-link campaign discounts and keeps the campaign comparison visible in scenario summaries.

## [0.1.0-alpha] - 2026-12-06

Initial alpha release of the LAN-only dealer operations system.

### Added

- **Products** — catalog management with scraper Excel/CSV/JSON import, categories, price history, external-ID/alias resolution, and manual entry.
- **Offers** — create/edit offers with commission resolution, installment comparison, scenario summaries, and profit/margin breakdown; snapshot pricing so later product or commission changes never alter an issued offer.
- **Campaigns** — scraper JSON import with versioned campaigns, conditions, triggers, targets, payment conditions, and gift scenarios.
- **Reservations** — open/delivered/cancelled workflow, reminders, idempotent delivery/return stock movements, and JSON import/export.
- **Commissions** — monthly periods, rates, and installment limits scoped by channel, bank, product group, tier, category, and card type.
- **Dealer pricing** — cash/card floor prices with append-only history.
- **Stock counting** — count sessions with completion, reversal, and quick-cancel.
- **Settings** — bank and category management with Turkish name normalization.
- **Imports/exports** — Excel/CSV/JSON import and export for every module, plus A5 printouts.

### Changed

- Upgraded core dependencies: FastAPI 0.165.0, SQLAlchemy 2.1.9, Pydantic 2.14.4, psycopg 3.3.9, Uvicorn 0.55.0, httpx 0.29.0, and related transitive packages.
