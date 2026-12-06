# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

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
