# Django BnB · Isolated account and reservation tests

Run only on a local machine with synthetic data.

## Reproduce from a clean checkout

Use Docker Compose v2 or later. Keep ports 8000 and 3000 free. Run commands in PowerShell. These commands use a separate Compose project, an in-memory PostgreSQL database and a dedicated upload volume. No production secrets or old database are needed. The entrypoint leaves migrations to explicit commands. Use a fresh disposable database for these checks.

### Backend terminal

From backend/djangobnb_backend, run the following with BNB_IMAGE unset. Set a unique Compose project name to protect existing databases. The default ports require that no other service is listening there.

```powershell
$env:COMPOSE_PROJECT_NAME = "bnb-account-tests"
$env:COMPOSE_FILE = "compose.baseline.yml"
New-Item -ItemType Directory -Force media,.mail | Out-Null
docker compose build api
docker compose up -d --wait db
docker compose run --rm --entrypoint python api -m pip check
docker compose run --rm api check
docker compose run --rm api showmigrations
docker compose run --rm api migrate --plan
docker compose run --rm api makemigrations --check --dry-run
docker compose run --rm api migrate --noinput
docker compose run --rm api test -v 2
docker compose run --rm api shell -c "import baseline_seed"
docker compose up -d api
```

The seed refuses databases other than bnb_baseline. It creates guest@example.test and host@example.test, both with the synthetic password `Synthetic-Only-248!`, plus one green placeholder image and Baseline Cottage. The local server is deliberately bound to 127.0.0.1. Keep this fixture on loopback.

### Web terminal

From djangobnb use Node 26.15.1 and npm 11.14.1 in a fresh checkout. npm ci replaces node_modules in its current folder. Use the same API origin during build and startup. The build downloads Google fonts.

```powershell
$env:NEXT_PUBLIC_API_HOST = "http://127.0.0.1:8000"
$env:WEB_ORIGIN = "http://127.0.0.1:3000"
$env:BNB_ALLOW_HTTP = "1"
$env:NEXT_TELEMETRY_DISABLED = "1"
npm ci
npm run lint
npm run build
npx tsc --noEmit
node node_modules/next/dist/bin/next start --hostname 127.0.0.1 --port 3000
```

### Browser test terminal

From djangobnb, with Google Chrome installed, run the following against the synthetic instance only. Alternatively install Chromium with npx playwright install chromium and leave BNB_BROWSER unset. Each run creates a test reservation.

```powershell
$env:BNB_BROWSER = "chrome"
$env:EMAIL_FILE_PATH = (Resolve-Path "../backend/djangobnb_backend/.mail").Path
npx playwright test baseline.spec.cjs --workers=1 --reporter=list
```

Visit http://127.0.0.1:3000 to try the same data. Stop Next with Ctrl+C. From the backend directory use `docker compose -f compose.baseline.yml down` to stop the baseline. This discards in-memory test rows. The named test media volume persists. In the first terminal clear the override with `Remove-Item Env:COMPOSE_FILE,Env:COMPOSE_PROJECT_NAME` before other Compose work.

## Verification and limitations

The API and web workflows run separately. The browser suite needs both. Use requirements.txt for the current Python environment.

Use 127.0.0.1 consistently in the browser and API. The .mail directory contains private local verification and recovery links. Do not serve, share or commit it. Existing unverified accounts can use Resend verification email from Login. BNB_ALLOW_HTTP is for loopback testing only. Allow a minute between repeated test runs to avoid the account rate limit.
