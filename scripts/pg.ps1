<#
.SYNOPSIS
  Project-local, portable PostgreSQL for Windows development without Docker (see docs/adr/0008).

.DESCRIPTION
  Downloads the official EDB PostgreSQL binaries (zip, no installer, no service, no admin rights),
  verifies them against a pinned SHA-256, and runs a cluster whose data lives in .local/pgdata.
  Everything lives under .local/ (git-ignored): delete that folder and nothing remains.

  Usage:  ./scripts/pg.ps1 <install|init|start|stop|status|psql|uninstall>
          ./scripts/pg.ps1 up      # install + init + start, idempotent
#>
param([Parameter(Position = 0)][string]$Command = "status")

$ErrorActionPreference = "Stop"
$Version  = "18.7-4"
$Sha256   = "c9bf7cec5fc3943bd89a3212db22d23394b1b14fa021432395bd1cbd05e77347"  # official .sha256 from get.enterprisedb.com
$Url      = "https://get.enterprisedb.com/postgresql/postgresql-$Version-windows-x64-binaries.zip"
$Port     = 54329          # non-default, avoids clashing with any system Postgres
$Root     = Resolve-Path (Join-Path $PSScriptRoot "..")
$Local    = Join-Path $Root ".local"
$PgHome   = Join-Path $Local "pgsql-$Version"
$Bin      = Join-Path $PgHome "pgsql\bin"
$Data     = Join-Path $Local "pgdata"
$Log      = Join-Path $Local "postgres.log"
$Superuser = "devpilot"
$DevPassword = "devpilot-local-only"   # local dev only; the cluster listens on localhost exclusively

function Invoke-Install {
  if (Test-Path (Join-Path $Bin "pg_ctl.exe")) { Write-Host "PostgreSQL $Version already installed."; return }
  New-Item -ItemType Directory -Force $Local | Out-Null
  $zip = Join-Path $Local "postgresql-$Version.zip"
  if (-not (Test-Path $zip)) {
    Write-Host "Downloading PostgreSQL $Version (~390 MB)..."
    $ProgressPreference = "SilentlyContinue"
    Invoke-WebRequest -Uri $Url -OutFile $zip
  }
  $actual = (Get-FileHash -Algorithm SHA256 $zip).Hash.ToLower()
  if ($actual -ne $Sha256) { Remove-Item $zip; throw "Checksum mismatch: expected $Sha256, got $actual. Download removed." }
  Write-Host "Checksum verified. Extracting (without pgAdmin, StackBuilder and docs)..."
  New-Item -ItemType Directory -Force $PgHome | Out-Null
  & (Join-Path $env:SystemRoot "System32\tar.exe") -xf $zip -C $PgHome --exclude "pgsql/pgAdmin 4" --exclude "pgsql/StackBuilder" --exclude "pgsql/doc"
  if ($LASTEXITCODE -ne 0) { throw "Extraction failed." }
  Remove-Item $zip
  Write-Host "Installed to $PgHome"
}

function Invoke-Init {
  if (Test-Path (Join-Path $Data "PG_VERSION")) { Write-Host "Cluster already initialised."; return }
  $pw = Join-Path $Local "pwfile.tmp"
  Set-Content -Path $pw -Value $DevPassword -NoNewline -Encoding ascii
  try {
    & (Join-Path $Bin "initdb.exe") -D $Data -U $Superuser --pwfile=$pw -A scram-sha-256 -E UTF8 --locale=C
    if ($LASTEXITCODE -ne 0) { throw "initdb failed." }
  } finally { Remove-Item $pw -ErrorAction SilentlyContinue }
  Add-Content (Join-Path $Data "postgresql.conf") "`nlisten_addresses = 'localhost'`nport = $Port`n"
  Write-Host "Cluster initialised in $Data (port $Port)."
}

function Test-Running { & (Join-Path $Bin "pg_ctl.exe") status -D $Data *> $null; return ($LASTEXITCODE -eq 0) }

function Invoke-Start {
  if (Test-Running) { Write-Host "Already running on port $Port."; return }
  # Launch pg_ctl without capturing its output: the postgres child inherits redirected handles
  # and would keep a pipe open forever. Wait only for pg_ctl itself (-w waits until ready).
  $psi = New-Object System.Diagnostics.ProcessStartInfo (Join-Path $Bin "pg_ctl.exe")
  $psi.Arguments = "start -D `"$Data`" -l `"$Log`" -w"
  $psi.UseShellExecute = $false
  $psi.CreateNoWindow = $true
  $p = [System.Diagnostics.Process]::Start($psi)
  $p.WaitForExit()
  if ($p.ExitCode -ne 0) { throw "Start failed; see $Log" }
  $env:PGPASSWORD = $DevPassword
  $exists = & (Join-Path $Bin "psql.exe") -h localhost -p $Port -U $Superuser -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname='devpilot'"
  if ($exists -ne "1") { & (Join-Path $Bin "createdb.exe") -h localhost -p $Port -U $Superuser devpilot }
  Write-Host "PostgreSQL running: postgresql://${Superuser}:***@localhost:$Port/devpilot"
}

switch ($Command) {
  "install"   { Invoke-Install }
  "init"      { Invoke-Init }
  "start"     { Invoke-Start }
  "up"        { Invoke-Install; Invoke-Init; Invoke-Start }
  "stop"      { if (Test-Running) { & (Join-Path $Bin "pg_ctl.exe") stop -D $Data -m fast } else { Write-Host "Not running." } }
  "status"    { if ((Test-Path $Bin) -and (Test-Running)) { Write-Host "Running on port $Port." } else { Write-Host "Not running." } }
  "psql"      { $env:PGPASSWORD = $DevPassword; & (Join-Path $Bin "psql.exe") -h localhost -p $Port -U $Superuser devpilot }
  "uninstall" { if ((Test-Path $Bin) -and (Test-Running)) { & (Join-Path $Bin "pg_ctl.exe") stop -D $Data -m fast }
                Remove-Item -Recurse -Force $PgHome, $Data -ErrorAction SilentlyContinue; Write-Host "Removed." }
  default     { throw "Unknown command '$Command'. Use install|init|start|up|stop|status|psql|uninstall." }
}
