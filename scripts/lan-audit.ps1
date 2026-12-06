#requires -Version 5.1
# READ-ONLY LAN / security audit for BayiOS on Podman (Windows).
#
# Answers the operational questions:
#   - Is the app LAN-only, or is it listening on every host interface?
#   - How does Podman networking publish the app port on this Windows machine?
#   - Are there firewall or exposure problems?
#
# Safety contract: only read-only commands run here (podman ps/machine,
# Get-Net* queries, HTTP GET /health). It never stops/removes containers,
# never changes firewall rules, and never writes to the database.
# Writes a report to <repo>/logs/bayios-lan-audit-<timestamp>.txt

[CmdletBinding()]
param(
    [string]$RepoPath = '',
    [string]$ProjectName = 'bayios',
    [string]$ComposeFile = '',
    [int]$Port = 0
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Import-Module (Join-Path $PSScriptRoot 'Bayios.Common.psm1') -Force

$root = Get-BayiosRepoRoot -RepoPath $RepoPath
if ([string]::IsNullOrWhiteSpace($ComposeFile)) {
    $ComposeFile = Join-Path $root 'compose.yaml'
}
$port = Get-BayiosPort -RepoPath $root -Port $Port

$script:Lines = New-Object 'System.Collections.Generic.List[string]'

function Add-Line {
    param([string]$Text = '')
    $script:Lines.Add($Text) | Out-Null
    Write-Host $Text
}

function Add-Section {
    param([string]$Title)
    Add-Line ''
    Add-Line ('=== {0} ===' -f $Title)
}

Add-Line 'BayiOS LAN / security audit (READ-ONLY)'
Add-Line ('Generated: {0}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss zzz'))
Add-Line ('Computer: {0}' -f $env:COMPUTERNAME)
Add-Line ('User: {0}' -f $env:USERNAME)
Add-Line ('OS: {0}' -f [System.Environment]::OSVersion.VersionString)
Add-Line ('Repo: {0}' -f $root)
Add-Line ('Project: {0}' -f $ProjectName)
Add-Line ('Compose file: {0}' -f $ComposeFile)
Add-Line ('HTTP port: {0}' -f $port)
Add-Line ''
Add-Line 'This report does not modify containers, volumes, databases, or firewall rules.'

# --- Podman machine -------------------------------------------------------
Add-Section 'Podman machine'
if (-not (Test-BayiosCommand -Name 'podman')) {
    Add-Line 'podman: NOT FOUND'
} else {
    $ver = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('--version')
    Add-Line ('podman version: {0}' -f $ver.Output.Trim())

    $machine = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
        'machine', 'list', '--format', '{{.Name}}|{{.VMType}}|{{.Running}}'
    )
    if ($machine.ExitCode -eq 0) {
        $rows = @($machine.Output -split [Environment]::NewLine | Where-Object { $_ -match 'S' })
        if ($rows.Count -eq 0) {
            Add-Line '(no podman machine defined)'
        } else {
            foreach ($row in $rows) { Add-Line ('machine: {0}' -f $row.Trim()) }
        }
    } else {
        Add-Line ('podman machine list failed: {0}' -f $machine.Output.Trim())
    }
}

# --- Published ports (containers) ----------------------------------------
Add-Section 'Published ports (podman ps)'
try {
    $ps = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
        'ps', '-a', '--format', '{{.Names}}|{{.Image}}|{{.Status}}|{{.Ports}}'
    )
    if ($ps.ExitCode -eq 0) {
        $rows = @($ps.Output -split [Environment]::NewLine | Where-Object { $_ -match 'S' })
        if ($rows.Count -eq 0) { Add-Line '(no containers)' }
        else { foreach ($row in $rows) { Add-Line $row.Trim() } }
    } else {
        Add-Line ('podman ps failed: {0}' -f $ps.Output.Trim())
    }
} catch {
    Add-Line ('podman ps failed: {0}' -f $_.Exception.Message)
}

# --- Host network interfaces ---------------------------------------------
Add-Section 'Host IPv4 addresses'
try {
    $hostIps = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '0.0.0.0' })
    if ($hostIps.Count -eq 0) {
        Add-Line '(no IPv4 addresses)'
    } else {
        foreach ($ip in $hostIps) {
            $kind = 'other'
            if ($ip.IPAddress -eq '127.0.0.1') { $kind = 'loopback' }
            Add-Line ('{0,-16} {1,-24} /{2}  [{3}]' -f $ip.IPAddress, $ip.InterfaceAlias, $ip.PrefixLength, $kind)
        }
    }
} catch {
    Add-Line ('IP query failed: {0}' -f $_.Exception.Message)
}

# --- Listener on the app port --------------------------------------------
Add-Section ('Listener on port {0}' -f $port)
$listensAll = $false
try {
    $listeners = @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
    if ($listeners.Count -eq 0) {
        Add-Line '(no listener)'
    } else {
        foreach ($l in $listeners) {
            $proc = '(unknown)'
            try { $proc = (Get-Process -Id $l.OwningProcess -ErrorAction Stop).ProcessName } catch { }
            $localAddr = [string]$l.LocalAddress
            Add-Line ('{0}:{1}  pid={2}  process={3}' -f $localAddr, $l.LocalPort, $l.OwningProcess, $proc)
            if ($localAddr -in @('0.0.0.0', '::')) {
                $listensAll = $true
                Add-Line ('  NOTE: {0} = listening on EVERY host interface (expected with Podman; the firewall is the real boundary).' -f $localAddr)
            }
        }
    }
} catch {
    Add-Line ('listener query failed: {0}' -f $_.Exception.Message)
}

# --- Windows firewall ------------------------------------------------------
Add-Section 'Windows firewall (inbound allow rules for this port)'
try {
    $matching = @(Get-NetFirewallRule -Direction Inbound -Action Allow -Enabled True -ErrorAction SilentlyContinue |
        Where-Object {
            $pf = $_ | Get-NetFirewallPortFilter -ErrorAction SilentlyContinue
            if (-not $pf) { return $false }
            ($pf.Protocol -in @('TCP', 'Any')) -and
            ($pf.LocalPort -in @($port.ToString(), 'Any', 'RPC'))
        })
    if ($matching.Count -eq 0) {
        Add-Line '(no enabled inbound allow rule matches this port; default Windows policy applies)'
    } else {
        foreach ($rule in $matching) {
            $addr = $rule | Get-NetFirewallAddressFilter -ErrorAction SilentlyContinue
            Add-Line ('{0} | remote={1}' -f $rule.DisplayName, (($addr.RemoteAddress -join ',') -replace '^$', '(none)'))
        }
    }

    $allProfiles = @(Get-NetFirewallProfile -ErrorAction SilentlyContinue)
    if ($allProfiles.Count -eq 0) {
        Add-Line '(no firewall profiles returned)'
    } else {
        foreach ($profile in $allProfiles) {
            $profileEnabled = if ($profile.Enabled) { 'enabled' } else { 'disabled' }
            $profileAction = [string]$profile.DefaultInboundAction
            if (-not $profileAction) { $profileAction = '(unknown)' }
            Add-Line ('Profile {0}: {1}, default inbound action: {2}' -f $profile.Name, $profileEnabled, $profileAction)
        }
    }

    $enforcing = @($allProfiles | Where-Object { $_.Enabled -and $_.DefaultInboundAction -eq 'Block' })
    if ($enforcing.Count -eq 0) {
        Add-Line 'WARNING: no enabled firewall profile blocks inbound traffic by default; the app port is not protected by the host firewall.'
    } else {
        Add-Line ('Firewall profiles blocking inbound by default: {0}' -f (($enforcing | ForEach-Object { $_.Name }) -join ', '))
    }
} catch {
    Add-Line ('firewall query failed: {0}' -f $_.Exception.Message)
}

# --- Reachability -----------------------------------------------------------
Add-Section 'Reachability (/health)'
$health = Get-BayiosHealth -Port $port
Add-Line ('http://127.0.0.1:{0}/health -> HTTP {1}' -f $port, $health.StatusCode)
foreach ($ip in @($hostIps | Where-Object { $_.IPAddress -ne '127.0.0.1' })) {
    $uri = 'http://{0}:{1}/health' -f $ip.IPAddress, $port
    try {
        $req = [System.Net.WebRequest]::Create($uri)
        $req.Method = 'GET'
        $req.Timeout = 2000
        $req.Proxy = $null
        $resp = $req.GetResponse()
        Add-Line ('{0} -> HTTP {1}' -f $uri, [int]$resp.StatusCode)
        $resp.Close()
    } catch {
        Add-Line ('{0} -> unreachable ({1})' -f $uri, $_.Exception.Message)
    }
}

# --- Verdict -----------------------------------------------------------------
Add-Section 'Verdict'
Add-Line ('App port listens on 0.0.0.0 (all interfaces): {0}' -f $listensAll)
Add-Line ''
Add-Line 'How to read this report:'
Add-Line '  - A 0.0.0.0 listener is NORMAL on Podman/Windows: the Podman VM forwards the port to the host.'
Add-Line '  - "LAN-only" is therefore enforced by the HOST FIREWALL (only your LAN subnet may reach the port), not by the listener address.'
Add-Line '  - If no firewall rule limits this port to LocalSubnet, treat the app as reachable from every interface on this machine.'
Add-Line '  - Also confirm the modem/router does no port-forwarding for this port (that would expose it to the internet).'

# --- Write report ------------------------------------------------------------
$logDir = Join-Path $root 'logs'
if (-not (Test-Path -LiteralPath $logDir)) {
    New-Item -ItemType Directory -Path $logDir -Force | Out-Null
}
$out = Join-Path $logDir ('bayios-lan-audit-{0}.txt' -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
Set-Content -LiteralPath $out -Value ($script:Lines -join [Environment]::NewLine) -Encoding UTF8

Write-Host ''
Write-Host ('Report written: {0}' -f $out) -ForegroundColor Green
