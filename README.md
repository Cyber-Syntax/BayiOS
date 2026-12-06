# BayiOS

A LAN-only dealer operations system for a Turkish appliance dealer: products, imports, stock, reservations, campaigns, offers, commissions, and A5 printouts. Built for a trusted local network — the MVP has no authentication or roles by design.

> **Language:** the user interface is Turkish. This document and the code/comments/logs are English.

## Screenshots

|                                                         |                                                             |
| ------------------------------------------------------- | ----------------------------------------------------------- |
| ![Products](docs/screenshots/products.png)              | ![Campaigns](docs/screenshots/campaigns.png)                |
| _Products — real catalog (public names & prices)_       | _Campaigns — scraper-imported, versioned_                   |
| ![Dashboard](docs/screenshots/dashboard-filled.png)            | ![Product detail](docs/screenshots/demo-product-detail.png) |
| _Dashboard (filled)_                                 | _Product detail with cost & margin (demo data)_             |
| ![Offer detail](docs/screenshots/demo-offer-detail.png) | ![Commissions](docs/screenshots/demo-commissions.png)       |
| _Offer detail with commission & profit (demo data)_     | _Commission rates & limits (demo data)_                     |

Screenshots marked **(demo data)** run against a separate seeded database with synthetic customers (e.g. "JOHN DOE", "AHMET MÜMTAZ") and fictional figures, so cost, commission, and limit views can be shown without exposing real cost or commission data. Product names are public and reused.

## Features

- **Products** — catalog with scraper Excel/CSV/JSON import, categories, price history, external-ID/alias resolution, and manual entry.
- **Offers** — create/edit with commission resolution, installment comparison, scenario summaries, and profit/margin; issued offers keep immutable price/commission snapshots.
- **Campaigns** — scraper JSON import, versioned campaigns, conditions, triggers, targets, and payment conditions.
- **Reservations** — open/delivered/cancelled workflow, reminders, idempotent delivery/return stock movements, and JSON import/export.
- **Commissions** — monthly periods, rates, and installment limits scoped by channel, bank, product group, tier, category, and card type.
- **Dealer pricing** — cash/card floor prices with append-only history.
- **Stock counting** — count sessions with completion, reversal, and quick-cancel.
- **Imports/exports** — Excel/CSV/JSON for every module, plus A5 printouts.

## Tech stack

- **Backend:** Python 3.13, FastAPI, SQLAlchemy 2 (async-free), Pydantic, Jinja2 + HTMX + Alpine.js.
- **Database:** PostgreSQL 17, Alembic migrations.
- **Packaging:** uv.

## Architecture

A modular monolith:

- `src/bayios/domain/` — pure rules and value objects (product/category normalization, stock policy, reservation transitions, campaign scenarios, commission math, offer pricing). No framework, DB, filesystem, or clock access.
- `src/bayios/application/` — use cases (commands/queries) and transaction orchestration.
- `src/bayios/adapters/db/` — SQLAlchemy models, repositories, and the unit of work.
- `src/bayios/web/` — FastAPI routers, Jinja templates, static assets.

Route handlers stay thin: parse the request, call an application use case, render. Business rules live in `application/` or `domain/`, never in routers or templates.

## Getting started

```bash
uv sync                                     # install dependencies
cp .env.example .env                        # then set DATABASE_URL
bash scripts/dev.sh                         # dev Postgres + migrations + uvicorn --reload
uv run alembic upgrade head                 # apply migrations (head: 0030)
uv run uvicorn bayios.main:create_app --factory --reload
```

Open http://127.0.0.1:8000.

## Configuration

- `DATABASE_URL` is required and must use `postgresql+psycopg://`; there is no SQLite fallback.
- `BAYIOS_HOST` / `BAYIOS_PORT` / `BAYIOS_LOG_LEVEL` / `BAYIOS_LOG_FORMAT` are optional (defaults: `127.0.0.1`, `8000`, `INFO`, `console`).
- Production runs under Podman Compose (`compose.yaml`); Postgres is never published to the host.

## Testing

```bash
uv run pytest -q                            # full suite
uv run ruff check src tests                 # lint
BAYIOS_TEST_DATABASE_URL=postgresql+psycopg://bayios:bayios@127.0.0.1:5432/bayios_test \
  uv run pytest tests/integration -q        # PostgreSQL integration tests
```

## Status

Alpha. See [CHANGELOG.md](CHANGELOG.md) and the docs under `docs/`.
