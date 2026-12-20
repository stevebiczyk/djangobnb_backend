# Dot-source from a project virtual environment. Local rehearsal only.
param([string]$StateDirectory = "$HOME/DjangoBnB-Rehearsal", [switch]$Initialize, [switch]$Serve)
$ErrorActionPreference = 'Stop'
$BnbState = [IO.Path]::GetFullPath($StateDirectory)
$BnbApi = Split-Path -Parent $PSScriptRoot
$BnbWeb = [IO.Path]::GetFullPath((Join-Path $BnbApi "../../djangobnb"))
$env:COMPOSE_FILE = Join-Path $PSScriptRoot "compose.yaml"
if ($Initialize) {
    if (Test-Path -LiteralPath $BnbState) { throw 'Choose a fresh private state directory' }
    New-Item -ItemType Directory -Path $BnbState | Out-Null
    Push-Location $BnbState
    try {
        New-Item -ItemType Directory media,mail,backup,baseline-media | Out-Null
        python -c "import secrets,json;open('private.json','x').write(json.dumps({k:secrets.token_hex(48) for k in ('sql','secret','jwt','redis','demo')}))"
        if ($LASTEXITCODE) {throw 'Could not initialize secrets'}
        python "$PSScriptRoot/certificate.py"
        if ($LASTEXITCODE) {throw 'Could not initialize certificate'}
        Set-Content active.txt 'stage' -NoNewline -Encoding ascii
    } finally { Pop-Location }
}
$BnbKeys = Get-Content -LiteralPath "$BnbState/private.json" -Raw | ConvertFrom-Json
$env:SQL_ENGINE='django.db.backends.postgresql'
$env:SQL_HOST='127.0.0.1'
$env:SQL_PORT='5529'
$env:SQL_USER='stage'
$env:SQL_DATABASE='bnb_stage'
$env:SQL_PASSWORD=$BnbKeys.sql
$env:SECRET_KEY=$BnbKeys.secret
$env:JWT_SIGNING_KEY=$BnbKeys.jwt
$env:REDIS_PASSWORD=$BnbKeys.redis
$env:REDIS_URL="redis://:$($BnbKeys.redis)@127.0.0.1:6389/0"
$env:DEBUG='0'
$env:DJANGO_ALLOWED_HOSTS='127.0.0.1 localhost'
$env:DJANGO_ENV='development'
$env:DJANGO_SETTINGS_MODULE='djangobnb_backend.settings'
$env:BNB_DEMO_PASSWORD = if ($BnbKeys.demo) { $BnbKeys.demo } else { $env:BNB_DEMO_PASSWORD }
$env:BNB_MEDIA_ROOT="$BnbState/media"
$env:BNB_STATIC_ROOT="$BnbState/staticfiles"
$env:EMAIL_FILE_PATH="$BnbState/mail"
$env:FRONTEND_URL='https://127.0.0.1:3701'
$env:WEB_ORIGIN=$env:FRONTEND_URL
$env:BNB_BASE_URL=$env:FRONTEND_URL
$env:WEBSITE_URL='https://127.0.0.1:8701'
$env:NEXT_PUBLIC_API_HOST=$env:WEBSITE_URL
$env:TRUST_HTTPS_PROXY='1'
$env:BNB_HSTS_SUBDOMAINS='1'
$env:BNB_HSTS_PRELOAD='1'
$env:BNB_BROWSER='chrome'
$env:BNB_LOOPBACK_CERT="$BnbState/localhost.pem"
$env:NODE_EXTRA_CA_CERTS=$env:BNB_LOOPBACK_CERT
$env:REQUESTS_CA_BUNDLE=$env:BNB_LOOPBACK_CERT
$env:NEXT_TELEMETRY_DISABLED='1'
if ($Serve) {
    $env:DJANGO_ENV='production'
    $env:DJANGO_SETTINGS_MODULE='djangobnb_backend.staging'
}
