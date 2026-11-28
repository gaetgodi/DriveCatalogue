# Packaging entry point. No J downloads, installer execution, or system changes.
[CmdletBinding()]
param(
    [string]$JBin = '', [string]$Python = '', [string]$DataDirectory = '',
    [string]$BootstrapDirectory = $env:TEMP,
    [switch]$CheckOnly, [switch]$Wait, [switch]$NoCache,
    [switch]$NonInteractive, [switch]$CheckPrerequisiteOnly,
    [switch]$ShowTerm
)
$ErrorActionPreference = 'Stop'
try {
    Import-Module (Join-Path $PSHOME 'Modules/Microsoft.PowerShell.Security/Microsoft.PowerShell.Security.psd1') -ErrorAction Stop
    . (Join-Path $PSScriptRoot 'Runtime-Prerequisite.ps1')
    $result = Invoke-MsvcPrerequisite -NonInteractive:($NonInteractive -or $CheckPrerequisiteOnly)
    if ($result -ne 0) { exit $result }
    if ($CheckPrerequisiteOnly) { exit 0 }
    $bin = $JBin
    if (-not $bin) { $bin = Join-Path $PSScriptRoot 'runtime/j/bin' }
    if (-not [IO.Directory]::Exists($bin)) { throw 'The J runtime is missing. Extract the complete ZIP; see INSTALL.md.' }
    $arguments = @{}
    foreach ($key in @('JBin','Python','DataDirectory','BootstrapDirectory','CheckOnly','Wait','NoCache','ShowTerm')) {
        if ($PSBoundParameters.ContainsKey($key)) { $arguments[$key] = $PSBoundParameters[$key] }
    }
    & (Join-Path $PSScriptRoot 'Start-Portable.ps1') @arguments
    exit $LASTEXITCODE
} catch {
    Write-Host ('Drive Catalogue could not start: '+$_.Exception.Message) -ForegroundColor Red
    Write-Host 'No J installation or internet connection is required by this package. Keep the error for diagnosis; see INSTALL.md.'
    exit 1
}
