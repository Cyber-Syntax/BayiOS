#requires -Version 5.1
# Shared helpers for the BayiOS Windows/PowerShell operational scripts.
# All messages are ASCII-only so Windows PowerShell 5.1 can read this file
# without a UTF-8 BOM. Logs and comments are English; user-facing app text stays
# Turkish in the application itself.

Set-StrictMode -Version Latest

$script:BayiosLogFile = $null

function Write-BayiosLog {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$Message,
        [ValidateSet('INFO', 'OK', 'WARN', 'ERROR')][string]$Level = 'INFO'
    )

    $line = '[{0}] [{1}] {2}' -f (Get-Date -Format 'yyyy-MM-dd HH:mm:ss'), $Level, $Message
    $color = switch ($Level) {
        'OK' { 'Green' }
        'WARN' { 'Yellow' }
        'ERROR' { 'Red' }
        default { 'Gray' }
    }
    Write-Host $line -ForegroundColor $color

    if ($script:BayiosLogFile) {
        try {
            Add-Content -LiteralPath $script:BayiosLogFile -Value $line -Encoding UTF8
        } catch {
            # Logging must never hide the real operation result.
        }
    }
}

function Set-BayiosLogFile {
    param([Parameter(Mandatory = $true)][string]$Path)
    $script:BayiosLogFile = $Path
}

function Start-BayiosLog {
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [Parameter(Mandatory = $true)][string]$Action
    )

    $logDir = Join-Path $RepoPath 'logs'
    if (-not (Test-Path -LiteralPath $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }

    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $path = Join-Path $logDir ('bayios-{0}-{1}.log' -f $Action, $stamp)
    Set-BayiosLogFile -Path $path
    Write-BayiosLog ('Log file: {0}' -f $path)
    return $path
}

function Get-BayiosRepoRoot {
    param([string]$RepoPath = '')

    if (-not [string]::IsNullOrWhiteSpace($RepoPath)) {
        return (Resolve-Path -LiteralPath $RepoPath -ErrorAction Stop).Path
    }

    # Walk up from the scripts directory until compose.yaml is found. This works
    # whether the scripts live in <repo>/scripts or a copied subdirectory.
    $current = (Resolve-Path -LiteralPath $PSScriptRoot -ErrorAction Stop).Path
    for ($i = 0; $i -lt 4; $i++) {
        if (Test-Path -LiteralPath (Join-Path $current 'compose.yaml')) {
            return $current
        }
        $parent = Split-Path -Parent $current
        if ([string]::IsNullOrWhiteSpace($parent) -or $parent -eq $current) { break }
        $current = $parent
    }

    throw 'Could not locate the BayiOS repository root (compose.yaml was not found above the scripts directory).'
}

function Get-BayiosDotEnvValue {
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [Parameter(Mandatory = $true)][string]$Key
    )

    $path = Join-Path $RepoPath '.env'
    if (-not (Test-Path -LiteralPath $path)) {
        return $null
    }

    foreach ($line in (Get-Content -LiteralPath $path -Encoding UTF8)) {
        $trim = $line.Trim()
        if (-not $trim -or $trim.StartsWith('#')) { continue }

        $index = $trim.IndexOf('=')
        if ($index -lt 1) { continue }

        $name = $trim.Substring(0, $index).Trim()
        if ($name -ne $Key) { continue }

        $value = $trim.Substring($index + 1).Trim()
        if ($value.Length -ge 2) {
            $first = $value.Substring(0, 1)
            $last = $value.Substring($value.Length - 1, 1)
            if (($first -eq '"' -and $last -eq '"') -or ($first -eq "'" -and $last -eq "'")) {
                $value = $value.Substring(1, $value.Length - 2)
            }
        }
        return $value
    }

    return $null
}

function Test-BayiosCommand {
    param([Parameter(Mandatory = $true)][string]$Name)
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Invoke-BayiosCapture {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$FilePath,
        [string[]]$Arguments = @()
    )

    $previous = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $global:LASTEXITCODE = 0
        $output = & $FilePath @Arguments 2>&1
        $code = $LASTEXITCODE
    } catch {
        $ErrorActionPreference = $previous
        return [pscustomobject]@{
            ExitCode = 127
            Output   = $_.Exception.Message
        }
    } finally {
        $ErrorActionPreference = $previous
    }

    $text = ($output | ForEach-Object {
        if ($_ -is [System.Management.Automation.ErrorRecord]) {
            $_.ToString()
        } else {
            [string]$_
        }
    }) -join "`n"

    return [pscustomobject]@{
        ExitCode = $code
        Output   = $text
    }
}

function Assert-BayiosPrerequisites {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [switch]$RequireGit
    )

    # Task Scheduler sometimes starts with a PATH that does not include uv's
    # tool directory. Add it before failing on a missing podman-compose.
    if (-not [string]::IsNullOrWhiteSpace($env:USERPROFILE)) {
        $uvBin = Join-Path $env:USERPROFILE '.local\bin'
        if (Test-Path -LiteralPath $uvBin) {
            $env:Path = '{0};{1}' -f $uvBin, $env:Path
        }
    }

    foreach ($command in @('podman', 'podman-compose')) {
        if (-not (Test-BayiosCommand -Name $command)) {
            throw ('Required command not found: {0}' -f $command)
        }
    }

    if ($RequireGit -and -not (Test-BayiosCommand -Name 'git')) {
        throw 'Required command not found: git'
    }

    if (-not (Test-Path -LiteralPath $ComposeFile)) {
        throw ('Compose file not found: {0}' -f $ComposeFile)
    }

    if (-not (Test-Path -LiteralPath (Join-Path $RepoPath '.env'))) {
        Write-BayiosLog ('.env not found at {0}; compose will fail if POSTGRES_PASSWORD is missing.' -f $RepoPath) 'WARN'
    }

    $info = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('info', '--format', '{{.Host.OS}}')
    if ($info.ExitCode -ne 0) {
        throw ('podman info failed: {0}' -f $info.Output)
    }

    $composeVersion = Invoke-BayiosCapture -FilePath 'podman-compose' -Arguments @('--version')
    if ($composeVersion.ExitCode -ne 0) {
        throw ('podman-compose is not usable: {0}' -f $composeVersion.Output)
    }
}

function Start-BayiosPodmanMachine {
    [CmdletBinding()]
    param([int]$TimeoutSeconds = 180)

    if ($env:OS -ne 'Windows_NT') {
        return
    }

    if (-not (Test-BayiosCommand -Name 'podman')) {
        throw 'Required command not found: podman'
    }

    $info = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('info', '--format', '{{.Host.OS}}')
    if ($info.ExitCode -eq 0) {
        return
    }

    Write-BayiosLog 'Podman machine is not reachable; starting it.' 'WARN'
    $null = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('machine', 'start')

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $info = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('info', '--format', '{{.Host.OS}}')
        if ($info.ExitCode -eq 0) {
            Write-BayiosLog 'Podman machine is ready.' 'OK'
            return
        }
        Start-Sleep -Seconds 3
    }

    throw ('Podman machine did not become ready within {0} seconds.' -f $TimeoutSeconds)
}

function Invoke-BayiosCompose {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [string]$ProjectName = 'bayios'
    )

    $composeArgs = @('-f', $ComposeFile, '-p', $ProjectName) + $Arguments
    Write-BayiosLog ('podman-compose {0}' -f ($Arguments -join ' '))
    $result = Invoke-BayiosCapture -FilePath 'podman-compose' -Arguments $composeArgs

    foreach ($line in ($result.Output -split "`r?`n")) {
        if (-not [string]::IsNullOrWhiteSpace($line)) {
            Write-Host $line
        }
    }

    if ($result.ExitCode -ne 0) {
        throw ('podman-compose {0} failed with exit code {1}' -f ($Arguments -join ' '), $result.ExitCode)
    }

    return $result
}

function Invoke-BayiosComposeCapture {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [Parameter(Mandatory = $true)][string[]]$Arguments,
        [string]$ProjectName = 'bayios'
    )

    $composeArgs = @('-f', $ComposeFile, '-p', $ProjectName) + $Arguments
    return Invoke-BayiosCapture -FilePath 'podman-compose' -Arguments $composeArgs
}

function Get-BayiosProjectContainers {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$ProjectName)

    # Use JSON rather than a --format template with quoted label keys.
    # Windows PowerShell 5.1 strips embedded quotes from native arguments,
    # which made Podman interpret the template as "function com not defined".
    $result = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
        'ps', '-a',
        '--filter', ('label=com.docker.compose.project={0}' -f $ProjectName),
        '--format', 'json'
    )

    if ($result.ExitCode -ne 0) {
        throw ('podman ps failed: {0}' -f $result.Output)
    }

    if ([string]::IsNullOrWhiteSpace($result.Output)) {
        return @()
    }

    $jsonText = $result.Output
    # Podman can print a warning such as "WARN[0000] ..." before the JSON.
    # Prefer the first "[{" so the warning's bracket is not mistaken for the
    # start of the array.
    $jsonStart = $jsonText.IndexOf('[{')
    if ($jsonStart -lt 0) { $jsonStart = $jsonText.IndexOf('[') }
    if ($jsonStart -gt 0) {
        $jsonText = $jsonText.Substring($jsonStart)
    }

    try {
        $parsed = $jsonText | ConvertFrom-Json
    } catch {
        throw ('podman ps JSON parse failed: {0}' -f $_.Exception.Message)
    }

    if ($null -eq $parsed) {
        return @()
    }

    $containers = @()
    foreach ($item in @($parsed)) {
        $names = @($item.Names)
        $name = ''
        if ($names.Count -gt 0) {
            $name = [string]$names[0]
        }
        if ([string]::IsNullOrWhiteSpace($name)) {
            continue
        }

        $service = ''
        $oneOff = ''
        $configFiles = ''
        $workingDir = ''
        if ($null -ne $item.Labels) {
            $serviceProperty = $item.Labels.PSObject.Properties['com.docker.compose.service']
            if ($null -ne $serviceProperty) {
                $service = [string]$serviceProperty.Value
            }

            $oneOffProperty = $item.Labels.PSObject.Properties['com.docker.compose.oneoff']
            if ($null -ne $oneOffProperty) {
                $oneOff = [string]$oneOffProperty.Value
            }

            # These two labels reveal which compose file/directory created the
            # container. They are the fastest way to spot a second, stale stack.
            $configFilesProperty = $item.Labels.PSObject.Properties['com.docker.compose.project.config_files']
            if ($null -ne $configFilesProperty) {
                $configFiles = [string]$configFilesProperty.Value
            }

            $workingDirProperty = $item.Labels.PSObject.Properties['com.docker.compose.project.working_dir']
            if ($null -ne $workingDirProperty) {
                $workingDir = [string]$workingDirProperty.Value
            }
        }

        $containers += [pscustomobject]@{
            Name        = $name
            Service     = $service
            OneOff      = $oneOff
            Status      = [string]$item.Status
            Image       = [string]$item.Image
            ConfigFiles = $configFiles
            WorkingDir  = $workingDir
        }
    }

    return $containers
}

function Get-BayiosExpectedContainerName {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [Parameter(Mandatory = $true)][string]$Service
    )

    # podman-compose names containers <project>_<service>_<replica>.
    return ('{0}_{1}_1' -f $ProjectName, $Service)
}

function Get-BayiosExpectedVolumeName {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$ProjectName)

    # compose.yaml declares volume "bayios_pgdata"; compose tools prefix it
    # with the project name. Keep this in sync with compose.yaml.
    return ('{0}_bayios_pgdata' -f $ProjectName)
}

function Get-BayiosContainerMount {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ContainerName,
        [Parameter(Mandatory = $true)][string]$Destination
    )

    $result = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('inspect', $ContainerName)
    if ($result.ExitCode -ne 0) { return $null }

    $jsonText = $result.Output
    $jsonStart = $jsonText.IndexOf('[{')
    if ($jsonStart -lt 0) { $jsonStart = $jsonText.IndexOf('[') }
    if ($jsonStart -gt 0) { $jsonText = $jsonText.Substring($jsonStart) }

    try {
        $parsed = $jsonText | ConvertFrom-Json
    } catch {
        return $null
    }

    if ($null -eq $parsed) { return $null }

    $item = @($parsed)[0]
    if ($null -eq $item -or $null -eq $item.Mounts) { return $null }

    foreach ($mount in @($item.Mounts)) {
        if ($null -ne $mount -and [string]$mount.Destination -eq $Destination) {
            return $mount
        }
    }

    return $null
}

function Get-BayiosForeignContainers {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$ProjectName)

    # A "foreign" container is a BayiOS app/postgres container whose name does
    # not follow the podman-compose naming scheme (for example bayios-app-1,
    # created by Docker Compose or Podman Desktop Compose). One-off migration
    # containers are ignored: they are expected and temporary.
    $foreign = @()
    foreach ($container in @(Get-BayiosProjectContainers -ProjectName $ProjectName)) {
        if ($container.Service -ne 'app' -and $container.Service -ne 'postgres') { continue }
        if ($container.OneOff -eq 'True') { continue }

        $expected = Get-BayiosExpectedContainerName -ProjectName $ProjectName -Service $container.Service
        if ($container.Name -ne $expected) {
            $foreign += $container
        }
    }

    return $foreign
}

function Write-BayiosContainerSummary {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$ProjectName)

    $containers = @(Get-BayiosProjectContainers -ProjectName $ProjectName)
    if ($containers.Count -eq 0) {
        Write-BayiosLog 'No BayiOS project containers found.' 'WARN'
        return
    }

    foreach ($container in $containers) {
        Write-BayiosLog ('Container: {0} | service={1} | oneoff={2} | status={3}' -f
            $container.Name, $container.Service, $container.OneOff, $container.Status)
    }
}

function Get-BayiosServiceContainer {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [Parameter(Mandatory = $true)][string]$Service
    )

    $containers = @(Get-BayiosProjectContainers -ProjectName $ProjectName |
        Where-Object { $_.Service -eq $Service -and $_.OneOff -ne 'True' })

    if ($containers.Count -eq 0) { return $null }

    $expected = Get-BayiosExpectedContainerName -ProjectName $ProjectName -Service $Service
    $running = @($containers | Where-Object { $_.Status -match '^Up' })

    if ($running.Count -eq 1) {
        if ($running[0].Name -ne $expected) {
            Write-BayiosLog ('Using non-canonical {0} container "{1}" (expected "{2}").' -f
                $Service, $running[0].Name, $expected) 'WARN'
        }
        return $running[0]
    }

    if ($running.Count -gt 1) {
        # Prefer the podman-compose container so backup/update always target the
        # same database as the canonical stack. Only fail when the choice is
        # genuinely ambiguous.
        $preferred = @($running | Where-Object { $_.Name -eq $expected })
        if ($preferred.Count -eq 1) {
            $others = (@($running | Where-Object { $_.Name -ne $expected } | ForEach-Object { $_.Name }) -join ', ')
            Write-BayiosLog ('Multiple running containers for service {0}; using "{1}" and ignoring: {2}' -f
                $Service, $expected, $others) 'WARN'
            return $preferred[0]
        }

        $names = ($running | ForEach-Object { $_.Name }) -join ', '
        throw ('Multiple running containers found for service {0}: {1}. Run start-bayios.ps1 to clean up duplicate naming before continuing.' -f $Service, $names)
    }

    # No running container: prefer the canonical stopped one so callers can
    # start it without renaming anything.
    $stoppedCanonical = @($containers | Where-Object { $_.Name -eq $expected })
    if ($stoppedCanonical.Count -gt 0) { return $stoppedCanonical[0] }

    return $containers[0]
}

function Stop-BayiosForeignContainers {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [switch]$WhatIfOnly
    )

    $foreign = @(Get-BayiosForeignContainers -ProjectName $ProjectName)
    if ($foreign.Count -eq 0) { return }

    # The canonical postgres volume is the source of truth. If a foreign
    # postgres container uses anything else, stopping/removing it and letting
    # compose create the canonical one would point the app at an empty database.
    $allowedVolumes = @(Get-BayiosExpectedVolumeName -ProjectName $ProjectName)
    $expectedPostgres = Get-BayiosExpectedContainerName -ProjectName $ProjectName -Service 'postgres'
    $canonicalPostgres = @(Get-BayiosProjectContainers -ProjectName $ProjectName |
        Where-Object { $_.Service -eq 'postgres' -and $_.OneOff -ne 'True' -and $_.Name -eq $expectedPostgres })

    if ($canonicalPostgres.Count -gt 0) {
        $canonicalMount = Get-BayiosContainerMount -ContainerName $canonicalPostgres[0].Name -Destination '/var/lib/postgresql/data'
        if ($canonicalMount -and $canonicalMount.Type -eq 'volume' -and
            -not [string]::IsNullOrWhiteSpace([string]$canonicalMount.Name)) {
            # The existing canonical container is authoritative: only the
            # volume it actually uses is safe to adopt.
            $allowedVolumes = @([string]$canonicalMount.Name)
        }
    }
    $allowedVolumes = @($allowedVolumes | Select-Object -Unique)

    # Inspect every foreign PostgreSQL container BEFORE touching anything.
    foreach ($container in $foreign) {
        if ($container.Service -ne 'postgres') { continue }

        $mount = Get-BayiosContainerMount -ContainerName $container.Name -Destination '/var/lib/postgresql/data'
        if ($null -eq $mount) {
            throw ('Refusing to remove foreign PostgreSQL container {0}: its data mount could not be inspected. Inspect it manually with "podman inspect {0}". Nothing was changed.' -f $container.Name)
        }

        if ($mount.Type -eq 'volume') {
            if ($allowedVolumes -notcontains [string]$mount.Name) {
                throw ('Refusing to remove foreign PostgreSQL container {0}: it uses volume "{1}", expected one of: {2}. Inspect both containers before deciding; nothing was changed.' -f $container.Name, [string]$mount.Name, ($allowedVolumes -join ', '))
            }
        } elseif ($mount.Type -eq 'bind') {
            throw ('Refusing to remove foreign PostgreSQL container {0}: it uses bind mount "{1}". Nothing was changed.' -f $container.Name, [string]$mount.Source)
        } else {
            throw ('Refusing to remove foreign PostgreSQL container {0}: unsupported mount type "{1}". Nothing was changed.' -f $container.Name, [string]$mount.Type)
        }
    }

    foreach ($container in $foreign) {
        if ($WhatIfOnly) {
            Write-BayiosLog ('[WhatIf] would stop/remove foreign container {0} (service={1})' -f $container.Name, $container.Service) 'WARN'
            continue
        }

        Write-BayiosLog ('Stopping foreign/duplicate BayiOS container: {0} (service={1})' -f $container.Name, $container.Service) 'WARN'
        $null = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('stop', '-t', '30', $container.Name)
        $remove = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('rm', '-f', $container.Name)
        if ($remove.ExitCode -ne 0) {
            Write-BayiosLog ('Could not remove {0}: {1}' -f $container.Name, $remove.Output) 'WARN'
        }
    }
}

function Get-BayiosImageId {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$Image)

    $result = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('image', 'inspect', '--format', '{{.Id}}', $Image)
    if ($result.ExitCode -ne 0) { return $null }
    return $result.Output.Trim()
}

function Get-BayiosContainerImageId {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$ContainerName)

    $result = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('inspect', '--format', '{{.Image}}', $ContainerName)
    if ($result.ExitCode -ne 0) { return $null }
    return $result.Output.Trim()
}

function Get-BayiosHealth {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][int]$Port,
        [int]$TimeoutMilliseconds = 3000
    )

    $uri = 'http://127.0.0.1:{0}/health' -f $Port
    $request = [System.Net.WebRequest]::Create($uri)
    $request.Method = 'GET'
    $request.Timeout = $TimeoutMilliseconds
    $request.Proxy = $null

    $statusCode = 0
    $body = $null
    $errorMessage = $null

    try {
        $response = $request.GetResponse()
        $statusCode = [int]$response.StatusCode
        $reader = New-Object System.IO.StreamReader($response.GetResponseStream())
        $body = $reader.ReadToEnd()
        $reader.Close()
        $response.Close()
    } catch [System.Net.WebException] {
        $webResponse = $_.Exception.Response
        if ($webResponse) {
            $statusCode = [int]$webResponse.StatusCode
            $reader = New-Object System.IO.StreamReader($webResponse.GetResponseStream())
            $body = $reader.ReadToEnd()
            $reader.Close()
            $webResponse.Close()
        } else {
            $errorMessage = $_.Exception.Message
        }
    } catch {
        $errorMessage = $_.Exception.Message
    }

    $json = $null
    if (-not [string]::IsNullOrWhiteSpace($body)) {
        try { $json = $body | ConvertFrom-Json } catch { }
    }

    return [pscustomobject]@{
        StatusCode = $statusCode
        Body       = $body
        Json       = $json
        Error      = $errorMessage
    }
}

function Wait-BayiosHealth {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][int]$Port,
        [int]$TimeoutSeconds = 240,
        [bool]$RequireMigrations = $true
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    $last = $null

    while ((Get-Date) -lt $deadline) {
        $last = Get-BayiosHealth -Port $Port
        if ($last.Json -and $last.Json.status -eq 'ok') {
            if (-not $RequireMigrations) { return $last }
            if ($last.Json.migrations -and $last.Json.migrations.status -eq 'ok') { return $last }
        }
        Start-Sleep -Seconds 2
    }

    return $last
}

function Get-BayiosPort {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [int]$Port = 0
    )

    if ($Port -gt 0) { return $Port }

    $value = Get-BayiosDotEnvValue -RepoPath $RepoPath -Key 'BAYIOS_PORT'
    if (-not [string]::IsNullOrWhiteSpace($value)) {
        $parsed = 0
        if ([int]::TryParse($value, [ref]$parsed)) { return $parsed }
    }

    return 8000
}

function Wait-BayiosPostgres {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [int]$TimeoutSeconds = 120
    )

    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        $postgres = Get-BayiosServiceContainer -ProjectName $ProjectName -Service 'postgres'
        if ($postgres -and $postgres.Status -match '^Up') {
            $ready = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
                'exec', $postgres.Name, 'pg_isready', '-U', 'bayios', '-d', 'bayios'
            )
            if ($ready.ExitCode -eq 0) { return $postgres }
        }
        Start-Sleep -Seconds 2
    }

    throw ('PostgreSQL did not become ready within {0} seconds.' -f $TimeoutSeconds)
}

function New-BayiosLock {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$RepoPath)

    $logDir = Join-Path $RepoPath 'logs'
    if (-not (Test-Path -LiteralPath $logDir)) {
        New-Item -ItemType Directory -Path $logDir -Force | Out-Null
    }

    $path = Join-Path $logDir '.bayios-operation.lock'
    try {
        $stream = [System.IO.File]::Open(
            $path,
            [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite,
            [System.IO.FileShare]::None
        )
        return [pscustomobject]@{
            Path   = $path
            Stream = $stream
        }
    } catch [System.IO.IOException] {
        throw ('Another BayiOS operation is already running (lock: {0}).' -f $path)
    }
}

function Remove-BayiosLock {
    param($Lock)
    if ($Lock -and $Lock.Stream) {
        $Lock.Stream.Dispose()
    }
}

function Get-BayiosGitInfo {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$RepoPath)

    $branch = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'rev-parse', '--abbrev-ref', 'HEAD')
    $commit = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'rev-parse', '--short', 'HEAD')
    $status = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'status', '--porcelain')

    $branchValue = 'unknown'
    if ($branch.ExitCode -eq 0) { $branchValue = $branch.Output.Trim() }

    $commitValue = 'unknown'
    if ($commit.ExitCode -eq 0) { $commitValue = $commit.Output.Trim() }

    return [pscustomobject]@{
        Branch     = $branchValue
        Commit     = $commitValue
        IsClean    = ($status.ExitCode -eq 0 -and [string]::IsNullOrWhiteSpace($status.Output))
        StatusText = $status.Output.Trim()
    }
}

function Invoke-BayiosGitPull {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [string]$Branch = ''
    )

    # Ignore untracked files: generated JSON/XLSX files in the repo do not block
    # "git pull --ff-only". Tracked modifications still abort the update.
    $status = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'status', '--porcelain', '--untracked-files=no')
    if ($status.ExitCode -ne 0) {
        throw ('git status failed: {0}' -f $status.Output)
    }
    if (-not [string]::IsNullOrWhiteSpace($status.Output)) {
        throw ('Git working tree has tracked changes. Commit or stash them before updating:{0}{1}' -f "`n", $status.Output)
    }

    $fetch = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'fetch', 'origin')
    if ($fetch.ExitCode -ne 0) {
        throw ('git fetch failed: {0}' -f $fetch.Output)
    }

    if (-not [string]::IsNullOrWhiteSpace($Branch)) {
        $checkout = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'checkout', $Branch)
        if ($checkout.ExitCode -ne 0) {
            throw ('git checkout {0} failed: {1}' -f $Branch, $checkout.Output)
        }
        $pull = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'pull', '--ff-only', 'origin', $Branch)
    } else {
        $pull = Invoke-BayiosCapture -FilePath 'git' -Arguments @('-C', $RepoPath, 'pull', '--ff-only')
    }

    if ($pull.ExitCode -ne 0) {
        throw ('git pull --ff-only failed: {0}' -f $pull.Output)
    }

    Write-BayiosLog $pull.Output
}

function Get-BayiosDiskFreeGB {
    [CmdletBinding()]
    param([Parameter(Mandatory = $true)][string]$Path)

    try {
        $full = [System.IO.Path]::GetFullPath($Path)
        $root = [System.IO.Path]::GetPathRoot($full)
        if ([string]::IsNullOrWhiteSpace($root)) { return $null }
        $drive = New-Object System.IO.DriveInfo($root)
        return [math]::Round($drive.AvailableFreeSpace / 1GB, 2)
    } catch {
        return $null
    }
}

function Protect-BayiosSecrets {
    param([string]$Text)
    if ([string]::IsNullOrEmpty($Text)) { return $Text }
    return ($Text -replace 'postgresql\+psycopg://[^\s]+', 'postgresql+psycopg://***')
}

function Test-BayiosPodmanMachineStopped {
    # On Windows, "podman machine list" reports each VM's running state without
    # needing a live daemon connection, so it can tell "machine already stopped"
    # apart from "daemon temporarily unreachable while containers still run".
    # Returns $true only when it can prove no machine is running; any ambiguity
    # returns $false so callers fail closed.
    if ($env:OS -ne 'Windows_NT') {
        return $false
    }

    $list = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
        'machine', 'list', '--format', '{{.Running}}'
    )
    if ($list.ExitCode -ne 0) {
        return $false
    }

    $lines = @($list.Output -split "`r?`n" | Where-Object { -not [string]::IsNullOrWhiteSpace($_) })
    if ($lines.Count -eq 0) {
        # No machines are defined, so nothing can be running.
        return $true
    }

    foreach ($line in $lines) {
        if ($line.Trim() -ne 'false') {
            # A running machine, or unrecognized output: not a clean stop.
            return $false
        }
    }

    return $true
}

function Invoke-BayiosStop {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$ProjectName,
        [int]$TimeoutSeconds = 30,
        [switch]$StopMachine,
        [switch]$Force
    )

    $stopped = New-Object 'System.Collections.Generic.List[string]'
    $failed = New-Object 'System.Collections.Generic.List[string]'
    $machineRunning = $false
    $machineStopped = $false

    if (-not (Test-BayiosCommand -Name 'podman')) {
        return [pscustomobject]@{
            MachineRunning = $false
            Stopped        = $stopped.ToArray()
            Failed         = $failed.ToArray()
            MachineStopped = $false
            Unreachable    = $false
        }
    }

    $info = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('info', '--format', '{{.Host.OS}}')
    if ($info.ExitCode -ne 0) {
        # A failed "podman info" is ambiguous: the machine may already be stopped,
        # or the daemon may be temporarily unreachable while containers still run.
        # Report a clean stop only when the machine is verifiably stopped;
        # otherwise fail closed so a shutdown cannot leave BayiOS running. Pass
        # -Force to treat an unreachable daemon as an already-stopped machine.
        $machineDown = Test-BayiosPodmanMachineStopped
        return [pscustomobject]@{
            MachineRunning = $false
            Stopped        = $stopped.ToArray()
            Failed         = $failed.ToArray()
            MachineStopped = $false
            Unreachable    = (-not $machineDown -and -not $Force)
        }
    }
    $machineRunning = $true

    # Only the real services are stopped: app first, then postgres. One-off
    # containers (for example an alembic run) are left alone so a shutdown
    # cannot interrupt a migration halfway through.
    $containers = @(Get-BayiosProjectContainers -ProjectName $ProjectName)
    $running = @($containers | Where-Object {
        $_.Status -match '^Up' -and
        $_.OneOff -ne 'True' -and
        ($_.Service -eq 'app' -or $_.Service -eq 'postgres')
    } | Sort-Object -Property @{ Expression = { if ($_.Service -eq 'app') { 0 } else { 1 } } })

    foreach ($container in $running) {
        $expected = Get-BayiosExpectedContainerName -ProjectName $ProjectName -Service $container.Service
        if ($container.Name -ne $expected) {
            Write-BayiosLog ('Stopping non-canonical BayiOS container: {0} (service={1})' -f
                $container.Name, $container.Service) 'WARN'
        }

        $stop = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
            'stop', '-t', [string]$TimeoutSeconds, $container.Name
        )
        if ($stop.ExitCode -eq 0) {
            $stopped.Add($container.Name) | Out-Null
            Write-BayiosLog ('Stopped container: {0}' -f $container.Name) 'OK'
        } else {
            $failed.Add(('{0}: {1}' -f $container.Name, $stop.Output)) | Out-Null
            Write-BayiosLog ('Could not stop {0}: {1}' -f $container.Name, $stop.Output) 'ERROR'
        }
    }

    if ($StopMachine -and $env:OS -eq 'Windows_NT') {
        $machine = Invoke-BayiosCapture -FilePath 'podman' -Arguments @('machine', 'stop')
        if ($machine.ExitCode -eq 0) {
            $machineStopped = $true
            Write-BayiosLog 'Podman machine stopped.' 'OK'
        } else {
            $failed.Add(('machine stop: {0}' -f $machine.Output)) | Out-Null
            Write-BayiosLog ('Podman machine stop failed: {0}' -f $machine.Output) 'ERROR'
        }
    }

    return [pscustomobject]@{
        MachineRunning = $machineRunning
        Stopped        = $stopped.ToArray()
        Failed         = $failed.ToArray()
        MachineStopped = $machineStopped
        Unreachable    = $false
    }
}

function Invoke-BayiosBackup {
    [CmdletBinding()]
    param(
        [Parameter(Mandatory = $true)][string]$RepoPath,
        [Parameter(Mandatory = $true)][string]$ComposeFile,
        [string]$ProjectName = 'bayios',
        [string]$BackupDir = '',
        [string]$ExternalBackupDir = '',
        [int]$RetentionDaily = 14,
        [int]$RetentionWeekly = 8,
        [int]$RetentionMonthly = 12,
        [switch]$NoStartPostgres
    )

    if ([string]::IsNullOrWhiteSpace($BackupDir)) {
        $BackupDir = Join-Path $RepoPath 'backups'
    }

    $daily = Join-Path $BackupDir 'daily'
    $weekly = Join-Path $BackupDir 'weekly'
    $monthly = Join-Path $BackupDir 'monthly'
    foreach ($directory in @($daily, $weekly, $monthly)) {
        if (-not (Test-Path -LiteralPath $directory)) {
            New-Item -ItemType Directory -Path $directory -Force | Out-Null
        }
    }

    $freeGB = Get-BayiosDiskFreeGB -Path $daily
    if ($null -ne $freeGB -and $freeGB -lt 1) {
        throw ('Less than 1 GiB free in {0} ({1} GiB).' -f $daily, $freeGB)
    }

    $postgres = Get-BayiosServiceContainer -ProjectName $ProjectName -Service 'postgres'
    if (-not $postgres -or $postgres.Status -notmatch '^Up') {
        if ($NoStartPostgres) {
            throw 'PostgreSQL is not running; start it before taking a backup.'
        }
        Write-BayiosLog 'PostgreSQL is not running; starting the postgres service only.' 'WARN'
        Invoke-BayiosCompose -ComposeFile $ComposeFile -ProjectName $ProjectName -Arguments @('up', '-d', 'postgres') | Out-Null
        $postgres = Wait-BayiosPostgres -ProjectName $ProjectName
    }

    $stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
    $fileName = 'bayios_{0}.dump' -f $stamp
    $destination = Join-Path $daily $fileName
    $remotePath = '/tmp/{0}' -f $fileName

    Write-BayiosLog ('Dumping database bayios from container {0} ...' -f $postgres.Name)
    try {
        $dump = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
            'exec', $postgres.Name, 'pg_dump', '-U', 'bayios', '-d', 'bayios', '-Fc', '-f', $remotePath
        )
        if ($dump.ExitCode -ne 0) {
            throw ('pg_dump failed: {0}' -f $dump.Output)
        }

        # Validate the dump header without touching the production database.
        $verify = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
            'exec', $postgres.Name, 'pg_restore', '-l', '-f', '/dev/null', $remotePath
        )
        if ($verify.ExitCode -ne 0) {
            throw ('Dump verification failed: {0}' -f $verify.Output)
        }

        $copy = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
            'cp', ('{0}:{1}' -f $postgres.Name, $remotePath), $destination
        )
        if ($copy.ExitCode -ne 0) {
            throw ('podman cp failed: {0}' -f $copy.Output)
        }
    } finally {
        # Remove only the temporary dump file inside the container.
        $null = Invoke-BayiosCapture -FilePath 'podman' -Arguments @(
            'exec', $postgres.Name, 'rm', '-f', $remotePath
        )
    }

    if (-not (Test-Path -LiteralPath $destination)) {
        throw ('Backup file was not created: {0}' -f $destination)
    }

    $size = (Get-Item -LiteralPath $destination).Length
    if ($size -le 0) {
        throw ('Backup file is empty: {0}' -f $destination)
    }

    Write-BayiosLog ('Backup created: {0} ({1:N2} MiB)' -f $destination, ($size / 1MB)) 'OK'

    if (-not [string]::IsNullOrWhiteSpace($ExternalBackupDir)) {
        if (-not (Test-Path -LiteralPath $ExternalBackupDir)) {
            New-Item -ItemType Directory -Path $ExternalBackupDir -Force | Out-Null
        }
        Copy-Item -LiteralPath $destination -Destination (Join-Path $ExternalBackupDir $fileName) -Force
        Write-BayiosLog ('External copy: {0}' -f (Join-Path $ExternalBackupDir $fileName)) 'OK'
    }

    $today = Get-Date
    $monday = $today.Date.AddDays(-(([int]$today.DayOfWeek + 6) % 7))
    $weekFile = 'bayios_week_{0}.dump' -f $monday.ToString('yyyyMMdd')
    $weekDestination = Join-Path $weekly $weekFile
    if (-not (Test-Path -LiteralPath $weekDestination)) {
        Copy-Item -LiteralPath $destination -Destination $weekDestination -Force
        Write-BayiosLog ('Weekly copy: {0}' -f $weekDestination) 'OK'
    }

    $monthFile = 'bayios_month_{0}.dump' -f $today.ToString('yyyy-MM')
    $monthDestination = Join-Path $monthly $monthFile
    if (-not (Test-Path -LiteralPath $monthDestination)) {
        Copy-Item -LiteralPath $destination -Destination $monthDestination -Force
        Write-BayiosLog ('Monthly copy: {0}' -f $monthDestination) 'OK'
    }

    # Retention removes old backup files only. It never removes containers,
    # volumes, databases, or the live data.
    $deleted = 0
    foreach ($item in @(Get-ChildItem -LiteralPath $daily -Filter 'bayios_*.dump' -File)) {
        if ($item.LastWriteTime -lt $today.AddDays(-$RetentionDaily)) {
            Remove-Item -LiteralPath $item.FullName -Force
            $deleted++
        }
    }
    foreach ($item in @(Get-ChildItem -LiteralPath $weekly -Filter 'bayios_*.dump' -File)) {
        if ($item.LastWriteTime -lt $today.AddDays(-($RetentionWeekly * 7))) {
            Remove-Item -LiteralPath $item.FullName -Force
            $deleted++
        }
    }
    foreach ($item in @(Get-ChildItem -LiteralPath $monthly -Filter 'bayios_*.dump' -File)) {
        if ($item.LastWriteTime -lt $today.AddDays(-($RetentionMonthly * 30))) {
            Remove-Item -LiteralPath $item.FullName -Force
            $deleted++
        }
    }

    return [pscustomobject]@{
        DailyPath       = $destination
        SizeBytes       = $size
        WeeklyPath      = $weekDestination
        MonthlyPath     = $monthDestination
        DeletedOldFiles = $deleted
    }
}

Export-ModuleMember -Function Write-BayiosLog, Set-BayiosLogFile, Start-BayiosLog,
    Get-BayiosRepoRoot, Get-BayiosDotEnvValue, Test-BayiosCommand, Invoke-BayiosCapture,
    Assert-BayiosPrerequisites, Start-BayiosPodmanMachine, Invoke-BayiosCompose,
    Invoke-BayiosComposeCapture, Get-BayiosProjectContainers, Get-BayiosServiceContainer,
    Get-BayiosExpectedContainerName, Get-BayiosExpectedVolumeName, Get-BayiosContainerMount,
    Get-BayiosForeignContainers, Write-BayiosContainerSummary,
    Stop-BayiosForeignContainers, Get-BayiosImageId, Get-BayiosContainerImageId,
    Get-BayiosHealth, Wait-BayiosHealth, Get-BayiosPort, Wait-BayiosPostgres,
    New-BayiosLock, Remove-BayiosLock, Get-BayiosGitInfo, Invoke-BayiosGitPull,
    Get-BayiosDiskFreeGB, Protect-BayiosSecrets, Invoke-BayiosStop, Invoke-BayiosBackup
