#requires -Version 5.1
# Starts the already-built BayiOS stack. Intended for Windows Task Scheduler
# at logon. It never builds, never deletes volumes, and never runs migrations.

[CmdletBinding()]
param(
    [string]$RepoPath = '',
    [string]$ProjectName = 'bayios',
    [string]$ComposeFile = '',
    [int]$Port = 0,
    [int]$TimeoutSeconds = 240,
    [switch]$NoMachine
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

Import-Module (Join-Path $PSScriptRoot 'Bayios.Common.psm1') -Force

$root = Get-BayiosRepoRoot -RepoPath $RepoPath
if ([string]::IsNullOrWhiteSpace($ComposeFile)) {
    $ComposeFile = Join-Path $root 'compose.yaml'
}
$port = Get-BayiosPort -RepoPath $root -Port $Port

$null = Start-BayiosLog -RepoPath $root -Action 'start'
$lock = $null

try {
    $lock = New-BayiosLock -RepoPath $root

    if (-not $NoMachine) {
        Start-BayiosPodmanMachine -TimeoutSeconds $TimeoutSeconds
    }

    Assert-BayiosPrerequisites -RepoPath $root -ComposeFile $ComposeFile

    $imageId = Get-BayiosImageId -Image 'localhost/bayios:latest'
    if (-not $imageId) {
        throw 'localhost/bayios:latest is missing. Run update-bayios.ps1 first.'
    }

    # A container name such as bayios-app-1 means another compose tool created
    # the stack. Only those duplicates are removed, and the PostgreSQL volume is
    # verified first so the canonical stack cannot start on an empty database.
    $foreign = @(Get-BayiosForeignContainers -ProjectName $ProjectName)
    if ($foreign.Count -gt 0) {
        Stop-BayiosForeignContainers -ProjectName $ProjectName
    }

    $app = Get-BayiosServiceContainer -ProjectName $ProjectName -Service 'app'
    $runningImageId = $null
    if ($app -and $app.Status -match '^Up') {
        $runningImageId = Get-BayiosContainerImageId -ContainerName $app.Name
    }

    $health = Get-BayiosHealth -Port $port
    $healthy = ($health.Json -and $health.Json.status -eq 'ok' -and
        $health.Json.migrations -and $health.Json.migrations.status -eq 'ok')

    # A healthy stack that already runs localhost/bayios:latest is left
    # completely untouched: no restart, no recreate, no volume change.
    if ($healthy -and $runningImageId -eq $imageId) {
        Write-BayiosLog ('BayiOS is already healthy on port {0} (image {1}).' -f $port, $imageId) 'OK'
        Write-BayiosContainerSummary -ProjectName $ProjectName
        return
    }

    if (-not $healthy -or $runningImageId -ne $imageId) {
        # A running app that is unhealthy, or one on a stale image, must be
        # recreated: "up -d" alone leaves an unchanged running container
        # untouched, so the health wait would otherwise poll the same unhealthy
        # process until it times out.
        $runningBefore = $app -and ($app.Status -match '^Up')
        Write-BayiosLog 'Starting BayiOS containers ...'
        Invoke-BayiosCompose -ComposeFile $ComposeFile -ProjectName $ProjectName -Arguments @('up', '-d') | Out-Null

        $app = Get-BayiosServiceContainer -ProjectName $ProjectName -Service 'app'
        if (-not $app) {
            throw 'The app container was not created.'
        }

        $runningImageId = Get-BayiosContainerImageId -ContainerName $app.Name
        if ($runningImageId -ne $imageId -or ($runningBefore -and -not $healthy)) {
            if ($runningImageId -ne $imageId) {
                # "up -d" does not recreate an existing container when only the
                # image changed, so a stale container would keep serving old code.
                Write-BayiosLog ('Running app image {0} does not match {1}; recreating the app container.' -f $runningImageId, $imageId) 'WARN'
            } else {
                Write-BayiosLog 'App container is running but not healthy; recreating it before waiting.' 'WARN'
            }
            Invoke-BayiosCompose -ComposeFile $ComposeFile -ProjectName $ProjectName -Arguments @(
                'up', '-d', '--force-recreate', '--no-deps', 'app'
            ) | Out-Null

            $app = Get-BayiosServiceContainer -ProjectName $ProjectName -Service 'app'
            if (-not $app) {
                throw 'The app container was not created.'
            }
            $runningImageId = Get-BayiosContainerImageId -ContainerName $app.Name
        }

        if ($runningImageId -ne $imageId) {
            throw ('Running app image {0} does not match localhost/bayios:latest ({1}).' -f $runningImageId, $imageId)
        }
    }

    Write-BayiosContainerSummary -ProjectName $ProjectName

    $health = Wait-BayiosHealth -Port $port -TimeoutSeconds $TimeoutSeconds
    $healthy = ($health -and $health.Json -and $health.Json.status -eq 'ok' -and
        $health.Json.migrations -and $health.Json.migrations.status -eq 'ok')

    if (-not $healthy) {
        $detail = 'health did not become ready'
        if ($health -and $health.Error) { $detail = $health.Error }
        elseif ($health -and $health.Body) { $detail = Protect-BayiosSecrets -Text $health.Body }
        throw ('BayiOS did not become healthy on port {0}: {1}' -f $port, $detail)
    }

    if ($health.Json.build -and $health.Json.build.sha) {
        $buildSha = [string]$health.Json.build.sha
        if (Test-BayiosCommand -Name 'git') {
            $gitInfo = Get-BayiosGitInfo -RepoPath $root
            if ($gitInfo.Commit -ne 'unknown' -and $buildSha -ne $gitInfo.Commit) {
                Write-BayiosLog ('Health build.sha ({0}) differs from checkout commit ({1}). Run update-bayios.ps1 to rebuild the image.' -f $buildSha, $gitInfo.Commit) 'WARN'
            }
        }
    }

    Write-BayiosLog ('BayiOS is healthy on port {0} (image {1}).' -f $port, $imageId) 'OK'
} catch {
    Write-BayiosLog $_.Exception.Message 'ERROR'
    Write-BayiosLog 'Start failed. Check logs with: podman-compose logs --tail=100 app' 'ERROR'
    exit 1
} finally {
    Remove-BayiosLock -Lock $lock
}
