# Launch-time prerequisite check. Reading files/signatures requires no elevation.
$script:MsvcMinimum = [version]'14.44.35211.0'
$script:MsvcDownload = 'https://aka.ms/vc14/vc_redist.x64.exe'
$script:MsvcFiles = @('msvcp140.dll','msvcp140_1.dll','msvcp140_2.dll','vccorlib140.dll','vcruntime140.dll','vcruntime140_1.dll')

function Get-MsvcImageMachine([string]$Path) {
    $stream = [IO.File]::OpenRead($Path)
    $reader = New-Object IO.BinaryReader($stream)
    try {
        if ($stream.Length -lt 64 -or $reader.ReadUInt16() -ne 0x5a4d) { throw 'Not a Windows executable image.' }
        $stream.Position = 60
        $offset = $reader.ReadUInt32()
        if ($offset -lt 64 -or $offset -gt ($stream.Length - 6)) { throw 'Invalid Windows image header.' }
        $stream.Position = $offset
        if ($reader.ReadUInt32() -ne 0x4550) { throw 'Invalid Windows image signature.' }
        return $reader.ReadUInt16()
    } finally { $reader.Dispose() }
}

function Get-MsvcFileObservation([string]$Path) {
    if (-not [IO.File]::Exists($Path)) {
        return [pscustomobject]@{ Exists=$false; Version=$null; Machine=$null; Trusted=$false; Error=$null }
    }
    try {
        $info = [Diagnostics.FileVersionInfo]::GetVersionInfo($Path)
        $version = [version](('{0}.{1}.{2}.{3}' -f $info.FileMajorPart,$info.FileMinorPart,$info.FileBuildPart,$info.FilePrivatePart))
        $machine = Get-MsvcImageMachine $Path
        $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
        $trusted = $signature.Status -eq 'Valid' -and $null -ne $signature.SignerCertificate -and
            $signature.SignerCertificate.Subject -match 'O=Microsoft Corporation(,|$)'
        return [pscustomobject]@{ Exists=$true; Version=$version; Machine=$machine; Trusted=[bool]$trusted; Error=$null }
    } catch {
        return [pscustomobject]@{ Exists=$true; Version=$null; Machine=$null; Trusted=$false; Error=$_.Exception.Message }
    }
}

function Test-MsvcHost {
    return ([Environment]::Is64BitOperatingSystem -and [Environment]::Is64BitProcess -and $env:PROCESSOR_ARCHITECTURE -eq 'AMD64')
}

function Test-MsvcRuntime {
    $issues = @()
    $components = @()
    $supportedHost = Test-MsvcHost
    if (-not $supportedHost) { $issues += 'Use Windows x64 (AMD64) and 64-bit Windows PowerShell. Native ARM64 and 32-bit processes are not supported by this package.' }
    $system = [Environment]::SystemDirectory
    foreach ($name in $script:MsvcFiles) {
        $path = Join-Path $system $name
        $found = Get-MsvcFileObservation $path
        $reason = $null
        if (-not $found.Exists) { $reason = 'missing' }
        elseif ($found.Error) { $reason = 'could not be verified: '+$found.Error }
        elseif ($found.Machine -ne 0x8664) { $reason = ('wrong architecture (PE machine 0x{0:X4}); x64/AMD64 is required' -f $found.Machine) }
        elseif ($found.Version.Major -ne 14) { $reason = "unsupported runtime family $($found.Version); compatible v14 is required" }
        elseif ($found.Version -lt $script:MsvcMinimum) { $reason = "version $($found.Version) is older than $script:MsvcMinimum" }
        elseif (-not $found.Trusted) { $reason = 'Microsoft signature could not be validated' }
        if ($reason) { $issues += ($name+': '+$reason) }
        $components += [pscustomobject]@{ Name=$name; Path=$path; Version=[string]$found.Version; Machine=$found.Machine; Ready=($null -eq $reason); Issue=$reason }
    }
    return [pscustomobject]@{ Ready=($issues.Count -eq 0); HostSupported=$supportedHost; MinimumVersion=[string]$script:MsvcMinimum; Architecture='x64 (AMD64)'; Download=$script:MsvcDownload; Issues=@($issues); Components=@($components) }
}

function Read-MsvcAction {
    if ([Console]::IsInputRedirected) { return 'C' }
    return (Read-Host '[R] Retry check after installation  [D] Open Microsoft download  [C] Close without starting')
}
function Open-MsvcDownload { Start-Process -FilePath $script:MsvcDownload -ErrorAction Stop | Out-Null }

function Invoke-MsvcPrerequisite([switch]$NonInteractive) {
    $attempt = 0
    while ($true) {
        $report = Test-MsvcRuntime
        $attempt++
        if ($report.Ready) {
            Write-Host "Microsoft Visual C++ x64 runtime is ready (supported minimum $script:MsvcMinimum)."
            return 0
        }
        Write-Host ''
        Write-Host "Drive Catalogue requires Microsoft Visual C++ v14 Redistributable, x64, $script:MsvcMinimum or a compatible newer version."
        Write-Host 'This is a standard Microsoft runtime used by Windows applications.'
        Write-Host 'You do NOT need Visual Studio, a compiler, or a development environment.'
        foreach ($issue in $report.Issues) { Write-Host (' - '+$issue) }
        Write-Host ('Official Microsoft download: '+$script:MsvcDownload)
        Write-Host 'Install it directly under Microsoft terms, then choose Retry (or close this window and run DriveCatalogue.cmd again). This check does not need administrator rights.'
        Write-Host 'Drive Catalogue does not download or run the installer for you or change system files.'
        if ($attempt -gt 1) {
            Write-Host 'The prerequisite is still not ready. If installation was cancelled or failed, choose Retry after resolving it, or close.'
        }
        if ($NonInteractive) { return 3 }
        if (-not $report.HostSupported) {
            Write-Host 'This process/Windows architecture is incompatible. Run DriveCatalogue.cmd again from 64-bit Windows (x64).'
            return 3
        }
        while ($true) {
            try { $action = Read-MsvcAction } catch { $action = 'C' }
            if ($null -eq $action) { $action = 'C' }
            switch ($action.Trim().ToUpperInvariant()) {
                'R' { break }
                'D' {
                    try { Open-MsvcDownload } catch {
                        Write-Host ('Could not open the browser: '+$_.Exception.Message)
                        Write-Host ('Open this official link manually: '+$script:MsvcDownload)
                    }
                    continue
                }
                'C' {
                    Write-Host 'Drive Catalogue was not started. Nothing was downloaded or installed and no catalogue data was changed. Install the Microsoft runtime, then run DriveCatalogue.cmd again.'
                    return 2
                }
                default { Write-Host 'Choose R, D, or C.'; continue }
            }
            # Retry leaves the action menu and performs a fresh complete check.
            if ($action.Trim().ToUpperInvariant() -eq 'R') { break }
        }
    }
}
