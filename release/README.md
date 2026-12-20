# Django BnB release rehearsal

These steps use PowerShell 7, Python 3.12 or 3.14, Node 26, npm 11, Chrome and Docker Compose. Start in backend/djangobnb_backend with a clean checkout and separate terminals. The browser project is ../../djangobnb. Both repositories must include the migrations, test assets and lockfile. Use local synthetic data only. Keep state, private keys, the mailbox, logs and backups outside Git and outside any served media path.

## 1. Prepare a fresh environment

The supplied Compose file creates PostgreSQL 18 on loopback port 5529 with a named volume and Redis on 6389. It uses the project name bnb-release9. Never point it at a previous installation or initialise a second state directory for an existing volume. For a new machine run the following once, with an unused state directory in your private user profile.

```powershell
py -3.12 -m venv .venv
. ./.venv/Scripts/Activate.ps1
python -m pip install -r requirements.txt
python -m pip check
. ./release/environment.ps1 -Initialize
docker compose up -d --wait
docker compose exec -T db createdb -U stage bnb_baseline
docker compose exec -T db createdb -U stage bnb_scale
docker compose exec -T db createdb -U stage bnb_restore
python manage.py migrate --plan
python manage.py migrate --noinput
python manage.py seed_demo --dry-run --with-examples
python manage.py seed_demo --with-examples
python manage.py seed_demo --with-examples
python manage.py shell -c "exec(open('release/moderator.py').read())"
python manage.py collectstatic --noinput
python manage.py makemigrations --check --dry-run
python manage.py test -v 2
```

New rehearsals generate a private demo login password alongside the database and signing keys. Existing rehearsals without a demo field must supply BNB_DEMO_PASSWORD separately for login tests. Do not reseed to reset passwords. The helper uses $HOME/DjangoBnB-Rehearsal by default. For subsequent shells activate the same virtual environment and dot-source ./release/environment.ps1 without -Initialize. If you override -StateDirectory, pass the same absolute directory every time. Keep the generated private.json private. Never log or share its contents. The short-lived test certificate is pinned in Chrome by the Playwright config, with no system trust changes. Renew by generating a pair in a fresh private folder with release/certificate.py and switching the test files while services are stopped.

The catalogue import supports additional entries by unique key in property/demo/catalogue.json. Do not rerun it on edited live inventory. Hosts can use List a home to expand without changing the fixture. The staff helper is a one-time step for the disposable local database only.

Prepare the independent baseline and scalability databases in the setup terminal.

```powershell
$env:SQL_DATABASE='bnb_baseline'
$env:BNB_MEDIA_ROOT="$BnbState/baseline-media"
python manage.py migrate --noinput
python manage.py shell -c "exec(open('baseline_seed.py').read())"
$env:SQL_DATABASE='bnb_scale'
python manage.py migrate --noinput
python manage.py benchmark_search --size 1000 --runs 30 > "$BnbState/plans.log"
. ./release/environment.ps1
Push-Location $BnbWeb
npm ci
npm run lint
npm run build
npm run typecheck
Pop-Location
```

For a different benchmark size use a fresh isolated bnb_scale database. The benchmark command is restricted to this name with production mode off. It inserts synthetic rows and runs ANALYZE. It does not erase previous data.

## 2. Start the loopback stack

In each server terminal activate the environment and run `. ./release/environment.ps1 -Serve` from the API root. Each of these four commands occupies its own terminal.

1. Run `python manage.py check --deploy --fail-level WARNING` and then `python -m daphne -b 127.0.0.1 -p 8700 djangobnb_backend.asgi:application`.
2. For the baseline set `$env:SQL_DATABASE='bnb_baseline'` and `$env:BNB_MEDIA_ROOT="$BnbState/baseline-media"`, then run `python -m daphne -b 127.0.0.1 -p 8702 djangobnb_backend.asgi:application`.
3. Run `Set-Location $BnbWeb` and `npm run start -- --hostname 127.0.0.1 --port 3700`.
4. Run `Set-Location $BnbState` and `node "$BnbApi/release/loopback.cjs"`.

The loopback proxy serves HTTPS at 127.0.0.1 ports 3701 and 8701, forwarding WebSockets to ASGI. Neither the file-serving staging settings nor this local TLS harness is for public traffic. Staging sends messages only to a private file mailbox. The profile sets production-mode cookies, strict transport options and explicit forwarded headers.

## 3. Check the journeys

In a new activated terminal at the API root load `. ./release/environment.ps1`. Keep other browser clients off the rehearsal during database switching. Each browser suite writes synthetic records. Run baseline and catalogue checks against their respective fixtures.

```powershell
Push-Location $BnbWeb
try {
    Set-Content "$BnbState/active.txt" baseline -Encoding ascii -NoNewline
    npx playwright test --config=playwright.stage.cjs baseline.spec.cjs
    if ($LASTEXITCODE) {throw 'Baseline failed'}
} finally { Set-Content "$BnbState/active.txt" stage -Encoding ascii -NoNewline }
npx playwright test --config=playwright.stage.cjs accessibility.spec.cjs
npx playwright test --config=playwright.stage.cjs catalogue.spec.cjs feedback.spec.cjs journeys.spec.cjs
Pop-Location
./release/watch.ps1 -Once
```

Browse with guest1@demo.example.test and host1@demo.example.test in separate profiles. Use the rehearsal password from BNB_DEMO_PASSWORD. Search Newquay for four guests and two available nights. Save and confirm Driftwood Deck at $264, check the same reference in Hosting, cancel and confirm availability returns. The Django concurrency test verifies a single winner with two simultaneous guests. For monitoring, leave ./release/watch.ps1 running in a dedicated terminal for one sample per minute. Inspect monitor.jsonl for failure status and elapsed times. Forward failures to an approved on-call destination only when configured.

## 4. Snapshot, restore and switch back

Run from the API directory with the development profile. Pause all writers and test jobs. Use a fresh private snapshot name and an empty, pre-created target database. The snapshot command uses the db service in COMPOSE_FILE. It verifies table contents and media hashes and refuses a populated restore target. Keep encrypted off-host copies, keys and retention policy separate from this local rehearsal.

```powershell
$snap="$BnbState/backup/release"
python release/snapshot.py backup $snap --media "$BnbState/media"
python release/snapshot.py restore $snap --target bnb_restore --media "$BnbState/restored-media"
python release/snapshot.py verify $snap --target bnb_restore --media "$BnbState/restored-media"
```

Start a fifth server terminal with -Serve. Set `$env:SQL_DATABASE='bnb_restore'` and `$env:BNB_MEDIA_ROOT="$BnbState/restored-media"`. Run `python -m daphne -b 127.0.0.1 -p 8703 djangobnb_backend.asgi:application`. In the previous terminal run the checks below. The login test writes session data, so compare fingerprints before the browser check.

```powershell
try {
    Set-Content "$BnbState/active.txt" restore -Encoding ascii -NoNewline
    ./release/watch.ps1 -Once
    Push-Location $BnbWeb
    try {
        npx playwright test --config=playwright.stage.cjs recovery.spec.cjs
        if ($LASTEXITCODE) {throw 'Recovery smoke failed'}
    } finally { Pop-Location }
} finally {
    Set-Content "$BnbState/active.txt" stage -Encoding ascii -NoNewline
    ./release/watch.ps1 -Once
}
```

Stop local foreground jobs with Ctrl+C. Use `docker compose stop` with the rehearsal profile to preserve the database. Never use volume deletion as rollback.

## 5. Public release gate

- Record the exact API and web revisions and retain their previous artifacts. Build both together. Supply new independent secrets through private deployment configuration, restrict allowed hosts, configure authenticated Redis and PostgreSQL, and use durable media storage. Avoid the demo accounts, local certificate, example credentials and staff helper.
- Configure the approved public HTTPS origin and the API origin before building Next. The current socket uses the API hostname and a host-only session cookie. Use the same hostname for both with suitable routing. Serve static assets and media separately, proxy WebSockets, and strip client-supplied proxy headers at the trusted edge. Enable TRUST_HTTPS_PROXY only behind that edge. Decide subdomain HSTS and preload separately for the actual domain. The rehearsal flags do not submit a domain to any preload list.
- Use djangobnb_backend.settings with DJANGO_ENV=production. Configure SMTP delivery, provider limits and alerting. Run check --deploy, check migration permissions for btree_gist and pg_trgm, rehearse migrations on a copy and run the test matrix. Verify real certificates, manual screen reader navigation and device behaviour. Set backup frequency and retention, schedule the snapshot job during a consistent write pause and test restoration regularly. Assign an operator and recovery objectives before launch.
- Pause changes, back up, apply migrations, deploy both artifacts and run probes. If a critical smoke check fails, keep writes paused, route back to the known-good pair and verify. For incompatible migrations restore the matching database and media snapshot into new targets before switching. Reconcile any intervening writes before reopening. A local data switch does not prove that a hosted release rollback works.
