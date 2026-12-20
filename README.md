# Django BnB · API and booking service

Django BnB is a two-repository rental marketplace demo. This repository contains the Django REST API, PostgreSQL migrations, real-time chat, demo data and release tools. The [Next.js client](https://github.com/stevebiczyk/djangobnb) provides the guest and host interfaces.

**Demo only.** Reservations hold inventory but no money changes hands. The examples use USD, a 10% guest service fee and free cancellation before the property's local check-in day.

## Start a new demo

Use PowerShell 7, Docker Compose v2 and the pinned Node and npm versions in the client. Use a fresh checkout and unused ports 8000 and 3000. Keep a single hostname, 127.0.0.1, for both services. The folder layout also works with the release scripts.

```powershell
git clone https://github.com/stevebiczyk/djangobnb_backend.git backend/djangobnb_backend
git clone https://github.com/stevebiczyk/djangobnb.git djangobnb
Set-Location backend/djangobnb_backend
Copy-Item .env.dev.example .env.dev
Copy-Item .env.db.example .env.db
```

In the private copies, set a random SECRET_KEY and replace SQL_PASSWORD and POSTGRES_PASSWORD with the same independent random database password. Keep the database names and roles in sync. Set a separate BNB_DEMO_PASSWORD in this shell before seeding if you want the example accounts to accept logins. Never reuse real credentials. Choose a new Compose project name if the example name is taken.

```powershell
$env:COMPOSE_PROJECT_NAME = "bnb-demo-local"
$env:BNB_DEMO_PASSWORD = Read-Host "New demo-only password" -MaskInput
docker compose build web
docker compose up -d --wait db redis
docker compose run --rm web python manage.py migrate --plan
docker compose run --rm web python manage.py migrate --noinput
docker compose run --rm -e BNB_DEMO_PASSWORD web python manage.py seed_demo --dry-run --with-examples
docker compose run --rm -e BNB_DEMO_PASSWORD web python manage.py seed_demo --with-examples
docker compose up -d web
```

Follow the [web setup](https://github.com/stevebiczyk/djangobnb#run-locally) in a second terminal. Open separate profiles for `guest1@demo.example.test` and `host1@demo.example.test`. Use the password supplied at initial creation. Development mail is written to the private .mail folder. Use `docker compose stop` in the same project to retain the database. Migrations are explicit so a container restart cannot upgrade a database unexpectedly.

## Data and booking decisions

- Django 5.2, DRF and Channels serve HTTP and WebSockets. PostgreSQL owns booking integrity. Redis supports cross-process chat. The client proxies API calls, keeps session tokens in HTTP-only cookies and checks the origin of writes. Users must verify their email. Conversation access is scoped to participants.
- The server calculates rates, fees and totals. Date ranges include arrival and exclude departure. Confirmed reservations, host blocks and unresolved legacy holds share a PostgreSQL exclusion constraint. Cancelling preserves the trip and releases the nights in the same transaction. Public calendars expose date ranges only.
- Search narrows the page to ordered listing IDs before aggregating ratings. In a local 1,000-home synthetic run the browse and combined-filter cases each used three SQL queries. Median times were 17.30 and 32.11 ms respectively. These measurements describe the local fixture only. Price filters compare listing-native amounts without currency conversion.
- Guests can review completed stays. Hosts can report reviews for moderation. The release moderator helper is restricted to the synthetic rehearsal.

## Extend the catalogue

The seed contains 20 homes, five hosts and 60 [credited illustrative photos](property/demo/CREDITS.md). Optional examples add two past trips and four partial blocks. Use **List a home** for independent listings. Rerunning the seed refreshes fixture-owned listings, publication, amenities and photo order. Existing reservations and released blocks are preserved.

To expand the fixture, add a unique numeric string key to [catalogue.json](property/demo/catalogue.json), assign a seed host and include three distinct JPEGs with alt text, checksums and credits. Update expected fixture counts and test the dry run first. The importer is disabled in production.

## Existing databases

Stop writes and verify a private database and media backup on a separate instance. PostgreSQL must support btree_gist. Review the migration plan on the copy. Property migrations 0006–0010 reconcile the legacy price column and preserve historical totals. Check currency and time zone defaults before migrating. Migration 0009 is one-way. Recovery requires the matching snapshot and application versions.

Check reservations with review_reason, unpublished homes and review holds. Overlapping stays hold the union of their nights. Invalid dates can unpublish a listing. Resolve discrepancies against source records through a reviewed migration before releasing holds. Never use the seed as a data repair tool.

## Verification and release

Run `docker compose run --rm web python manage.py test` with test database privileges. The suite covers authentication, migration compatibility, competing reservations, catalogue imports, hosting, chat and reviews. See the [isolated browser baseline](BASELINE.md) and [HTTPS rehearsal and recovery runbook](release/README.md). Deploy both repositories together.

The release rehearsal used synthetic data and tested database and media recovery. Public hosting, external monitoring, scheduled off-site backups and payment integration remain open. Before accepting money, define supported markets and cancellation terms, review legal obligations and test a payment provider sandbox with expiring holds, verified idempotent events, refunds, onboarding, payouts and reconciliation.

Keep secrets, database dumps and uploads outside Git. Treat credentials ever stored in repository history as compromised. Rotate any reused values. Removing a file from the latest tree does not erase historical copies.
