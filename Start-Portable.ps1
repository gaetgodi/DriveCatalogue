# Windows evaluation launcher. Only private process environment and data are changed.
[CmdletBinding()]
param(
    [string]$JBin = '',
    [string]$Python = '',
    [string]$DataDirectory = '',
    [string]$BootstrapDirectory = $env:TEMP,
    [switch]$CheckOnly,
    [switch]$Wait,
    [switch]$NoCache,
    [switch]$ShowTerm   # development: keep the J Term window and do not exit J when the application closes
)
$ErrorActionPreference = 'Stop'
function Write-Utf8([string]$Path, [string]$Value) {
    [IO.File]::WriteAllText($Path, $Value, (New-Object Text.UTF8Encoding($false)))
}
function Byte-Sentence([string]$Path) {
    'load a.{~' + ([Text.Encoding]::UTF8.GetBytes($Path.Replace('\','/')) -join ' ')
}
function Quoted([string]$Value) {
    if ($Value.Contains('"')) { throw 'A runtime path contains an unsupported quote.' }
    '"' + $Value + '"'
}
function Run-Check([string]$Exe, [string]$Arguments, [string]$Name) {
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $Exe
    $info.Arguments = $Arguments
    $info.WorkingDirectory = $appRoot
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $proc = New-Object Diagnostics.Process
    $proc.StartInfo = $info
    $null = $proc.Start()
    $stdout = $proc.StandardOutput.ReadToEndAsync()
    $stderr = $proc.StandardError.ReadToEndAsync()
    if (-not $proc.WaitForExit(30000)) {
        $proc.Kill()
        $proc.WaitForExit()
        Write-Utf8 (Join-Path $session "$Name.stdout.txt") $stdout.Result
        Write-Utf8 (Join-Path $session "$Name.stderr.txt") $stderr.Result
        throw "$Name dependency check timed out. See $session. Restore a complete x64 runtime; see README.md."
    }
    $proc.WaitForExit()
    Write-Utf8 (Join-Path $session "$Name.stdout.txt") $stdout.Result
    Write-Utf8 (Join-Path $session "$Name.stderr.txt") $stderr.Result
    if ($proc.ExitCode -ne 0 -or $stderr.Result.Length -gt 0) {
        if ($proc.ExitCode -eq -1073741515 -or $proc.ExitCode -eq -1073741701) {
            throw "$Name could not load a Windows runtime DLL (missing dependency or wrong architecture). Re-extract the complete Windows x64 ZIP, including runtime folders. See $session and README.md. No catalogue was opened."
        }
        throw "$Name dependency check failed (exit $($proc.ExitCode)). See $session. Install the required runtime/addons described in README.md. No catalogue was opened."
    }

}
# Remove private runtime directories of earlier launches only after a confirmed normal
# shutdown whose JQt process (and therefore its Term, worker and scanner) has exited.
# Anything failed, unfinished, unidentified or still running is retained for diagnosis.
function Remove-FinishedRuntimes([string]$State) {
    foreach ($record in @(Get-ChildItem -LiteralPath $State -Directory -Filter 'launch-*' -ErrorAction SilentlyContinue)) {
        try {
            $id = $record.Name.Substring(7)
            if ($id -notmatch '^[0-9a-f]{16}$') { continue }
            $locator = Join-Path $record.FullName 'runtime-location.txt'
            $identity = Join-Path $record.FullName 'process.txt'
            if (-not (Test-Path -LiteralPath $locator -PathType Leaf) -or -not (Test-Path -LiteralPath $identity -PathType Leaf)) { continue }
            $runtime = [IO.File]::ReadAllText($locator).Trim()
            if ([IO.Path]::GetFileName($runtime) -ne ('dc-' + $id) -or -not (Test-Path -LiteralPath $runtime -PathType Container)) { continue }
            $pidText, $ticksText = [IO.File]::ReadAllText($identity).Trim() -split '\s+'
            $running = Get-Process -Id ([int]$pidText) -ErrorAction SilentlyContinue
            if ($running -and $running.StartTime.ToUniversalTime().Ticks -eq [long]$ticksText) { continue }
            if (Test-Path -LiteralPath (Join-Path $runtime 'gui-startup-error.txt')) { continue }
            $sessions = @(Get-ChildItem -LiteralPath $runtime -Directory -Filter 'drive-catalogue-jqt-*' -ErrorAction Stop)
            if ($sessions.Count -eq 0) { continue }
            $clean = $true
            foreach ($session in $sessions) {
                foreach ($needed in @('native-closed','scan-service-closed')) {
                    if (-not (Test-Path -LiteralPath (Join-Path $session.FullName $needed))) { $clean = $false }
                }
                foreach ($problem in @('native-error.txt','worker.log')) {
                    if (Test-Path -LiteralPath (Join-Path $session.FullName $problem)) { $clean = $false }
                }
                # The scanner service always creates its log; any output in it is a failure.
                $scannerLog = Join-Path $session.FullName 'scan-service.log'
                if ((Test-Path -LiteralPath $scannerLog) -and (Get-Item -LiteralPath $scannerLog).Length -gt 0) { $clean = $false }
            }
            if (-not $clean) { continue }
            Remove-Item -LiteralPath $runtime -Recurse -Force -ErrorAction Stop
            Remove-Item -LiteralPath $record.FullName -Recurse -Force -ErrorAction Stop
        } catch { continue }
    }
}
# The bundled J/JQt/Qt binaries load their DLLs through the classic 259-character Windows path limit (measured with
# this runtime: the launcher works up to a 210-character package folder and fails obscurely beyond it). Say so clearly.
function Assert-PathDepth([string]$Root, [string]$What) {
    # Only the extracted package is judged; a runtime the user points at with -JBin / -Python is their choice.
    if (-not $Root.StartsWith($PSScriptRoot, [StringComparison]::OrdinalIgnoreCase)) { return }
    $deepest = 0
    foreach ($file in [IO.Directory]::EnumerateFiles($Root, '*', [IO.SearchOption]::AllDirectories)) {
        if ($file.Length -gt $deepest) { $deepest = $file.Length }
    }
    if ($deepest -gt 259) {
        throw ("The $What folder is too deep for the bundled J/Qt runtime: its longest file path would be $deepest characters, " +
               "and Windows program DLLs allow 259. Extract the ZIP closer to a drive root (for example C:\DriveCatalogue; spaces are fine) " +
               "or shorten the folder names by at least $($deepest - 259) characters.")
    }
}
try {
    if (-not [Environment]::Is64BitOperatingSystem) { throw '64-bit Windows 10/11 is required.' }
    # Inherited only by this launcher and its children: loader failures return
    # an exit code instead of leaving an unattended Windows error dialog.
    Add-Type -Namespace DriveCatalogue -Name Loader -MemberDefinition '[System.Runtime.InteropServices.DllImport("kernel32.dll")] public static extern uint SetErrorMode(uint mode);'
    $null = [DriveCatalogue.Loader]::SetErrorMode(0x8003)
    $appRoot = Join-Path $PSScriptRoot 'app'
    if (-not $DataDirectory) { $DataDirectory = Join-Path $env:LOCALAPPDATA 'DriveCatalogue/DC6D2A' }
    if (-not (Test-Path -LiteralPath (Join-Path $appRoot 'drive_catalogue.ijs'))) { throw 'Extract the complete ZIP before running DriveCatalogue.cmd.' }
    if (-not $JBin) {
        $JBin = Join-Path $PSScriptRoot 'runtime\j\bin'
    }
    $JBin = [IO.Path]::GetFullPath($JBin)
    $jRoot = Split-Path -Parent $JBin
    if ($JBin -match '[^\x00-\x7F]' -or $JBin.Contains("'")) { throw 'This JQt build requires an ASCII runtime path without apostrophes. Extract the bundled ZIP to an ASCII folder (spaces are supported), or pass -JBin with an ASCII runtime path. Catalogue/data paths may be Unicode.' }
    $required = @('bin/jqt.exe','bin/jqt.dll','bin/Qt6Core.dll','bin/Qt6Gui.dll','bin/Qt6Widgets.dll','bin/platforms/qwindows.dll','bin/jconsole.exe','bin/j.dll','system/util/boot.ijs','addons/ide/qt/qt.ijs','addons/convert/json/json.ijs','addons/data/sqlite/sqlite.ijs','addons/data/sqlite/lib/libjsqlite3.dll')
    foreach ($item in $required) {
        if (-not (Test-Path -LiteralPath (Join-Path $jRoot $item) -PathType Leaf)) {
            throw "Missing J dependency: $item. Use a compatible Windows x64 J/JQt runtime with ide/qt, convert/json and data/sqlite (including libjsqlite3.dll). Pass -JBin '<J root>\bin' to select a validated runtime. Runtime supplier: https://www.jsoftware.com/. See RUNTIME_COMPATIBILITY.md and README.md."
        }
    }
    if (-not $Python) {
        $Python = Join-Path $PSScriptRoot 'runtime\python\python.exe'
        if (-not (Test-Path -LiteralPath $Python)) { throw 'Bundled Python is missing. Extract the complete ZIP, or pass -Python <full x64 Python 3.12+ executable path> explicitly; see README.md.' }
    }
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'Python executable not found. Pass -Python <full python.exe path>; see README.md.' }
    $Python = (Resolve-Path -LiteralPath $Python).Path
    Assert-PathDepth $appRoot 'application'
    Assert-PathDepth $jRoot 'J runtime'
    Assert-PathDepth (Split-Path -Parent $Python) 'Python runtime'
    $state = [IO.Path]::GetFullPath($DataDirectory)
    foreach ($protected in @($PSScriptRoot,$appRoot,$jRoot)) {
        if ($state.TrimEnd('\','/').StartsWith($protected.TrimEnd('\','/') + '\', [StringComparison]::OrdinalIgnoreCase) -or $state -eq $protected) {
            throw 'Choose -DataDirectory outside the app source folder and J runtime installation.'
        }
    }
    try { [IO.Directory]::CreateDirectory($state) | Out-Null }
    catch { throw 'The data directory is not writable. Move the extracted ZIP to a writable folder or pass -DataDirectory <writable folder>.' }
    Remove-FinishedRuntimes $state
    # J's file APIs still have a legacy path-length limit even on long-path Windows.
    # Keep transient worker/bootstrap files out of deeply nested extraction/data paths.
    $shimParent = [IO.Path]::GetFullPath($BootstrapDirectory)
    if ($shimParent -match '[^\x00-\x7F]' -or $shimParent.Contains("'")) { throw 'J needs an ASCII bootstrap directory without apostrophes. Pass -BootstrapDirectory <short writable ASCII path>.' }
    $launchId = [Guid]::NewGuid().ToString('N').Substring(0,16)
    $session = Join-Path $shimParent ('dc-' + $launchId)
    $longestWorkerPath = Join-Path $session ('drive-catalogue-jqt-' + ('0' * 36) + '/runtime-profile.ijs')
    if ($longestWorkerPath.Length -ge 250) { throw 'The runtime path is too long for J. Pass -BootstrapDirectory with a shorter writable ASCII path.' }
    [IO.Directory]::CreateDirectory($session) | Out-Null
    $launchRecord = Join-Path $state ('launch-' + $launchId)
    [IO.Directory]::CreateDirectory($launchRecord) | Out-Null
    Write-Utf8 (Join-Path $launchRecord 'runtime-location.txt') $session
    foreach ($part in @('j-user/config','j-user/break','j-user/snap')) { [IO.Directory]::CreateDirectory((Join-Path $state $part)) | Out-Null }
    [IO.Directory]::CreateDirectory((Join-Path $session 'temp')) | Out-Null
    $boot = [IO.File]::ReadAllText((Join-Path $jRoot 'system/util/boot.ijs'))
    $hook = "f=. jpath '~config/startup.ijs'"
    if (-not $boot.Contains($hook)) { throw 'Unsupported J boot layout: the private startup-isolation hook is missing. See RUNTIME_COMPATIBILITY.md for required dependencies and validation.' }
    Write-Utf8 (Join-Path $session 'boot.ijs') ($boot.Replace($hook,"f=. ''"))
    $env:DRIVE_CATALOGUE_BOOT_ROOT_BYTES = [Text.Encoding]::UTF8.GetBytes($jRoot.Replace('\','/')) -join ' '
    $env:DRIVE_CATALOGUE_BOOT_STATE_BYTES = [Text.Encoding]::UTF8.GetBytes($state.Replace('\','/')) -join ' '
    $env:DRIVE_CATALOGUE_BOOT_SESSION_BYTES = [Text.Encoding]::UTF8.GetBytes($session.Replace('\','/')) -join ' '
    $env:DRIVE_CATALOGUE_PYTHON = $Python
    $env:DRIVE_CATALOGUE_DIRECTORY = Join-Path $state 'catalogues'
    $env:DRIVE_CATALOGUE_PROJECTS = Join-Path $state 'projects'
    $env:DISKCATALOGUE_BROWSER_CACHE = Join-Path $state 'browser-cache'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:DRIVE_CATALOGUE_BROWSE_ENGINE = 'db'
    $env:DRIVE_CATALOGUE_TABLE_BACKEND = 'wd'
    Remove-Item Env:DRIVE_CATALOGUE_DATABASE,Env:DRIVE_CATALOGUE_ARCHIVE,Env:DRIVE_CATALOGUE_ACTIVE,Env:DRIVE_CATALOGUE_KIND,Env:DRIVE_CATALOGUE_SMOKE -ErrorAction SilentlyContinue
    # Optional, disposable acceleration cache (Stage 9). SQLite stays authoritative; delete data\cache any time.
    if ($NoCache) { Remove-Item Env:DRIVE_CATALOGUE_CACHE -ErrorAction SilentlyContinue }
    else { $env:DRIVE_CATALOGUE_CACHE = Join-Path $state 'cache' }
    $env:DRIVE_CATALOGUE_RUNTIME_PARENT = $session
    # Packaged default: the application hides this launch's Term window and closing it ends only this launch's JQt session.
    if ($ShowTerm) { Remove-Item Env:DRIVE_CATALOGUE_EXIT_ON_CLOSE -ErrorAction SilentlyContinue }
    else { $env:DRIVE_CATALOGUE_EXIT_ON_CLOSE = '1' }
    # Do not mix an installed Qt plugin directory with the chosen runtime.
    $env:QT_PLUGIN_PATH = $JBin
    $env:QT_QPA_PLATFORM_PLUGIN_PATH = Join-Path $JBin 'platforms'
    # The short private runtime directory also holds the ASCII profile shim.
    $shimDirectory = $session
    $shim = Join-Path $shimDirectory 'profile.ijs'
    Write-Utf8 $shim ([IO.File]::ReadAllText((Join-Path $appRoot 'catalogue_runtime_profile.ijs')))
    $env:DRIVE_CATALOGUE_PORTABLE_PROFILE = $shim
    $profileArg = '-jprofile ' + (Quoted $shim)
    # ASCII shim decodes the profile path without depending on Windows argv Unicode.
    Write-Utf8 (Join-Path $session 'runtime-profile.ijs') ([IO.File]::ReadAllText((Join-Path $appRoot 'portable_bootstrap.ijs')))
    $checkScript = Join-Path $session 'check.ijs'
    Write-Utf8 $checkScript (Byte-Sentence (Join-Path $appRoot 'portable_preflight.ijs'))
    Run-Check (Join-Path $JBin 'jconsole.exe') ($profileArg + ' -js ' + (Quoted (Byte-Sentence $checkScript))) 'J'
    if (-not (Test-Path -LiteralPath (Join-Path $session 'dependency-ok.txt'))) { throw 'J bootstrap did not complete. See launch diagnostics and README.md.' }
    Run-Check (Join-Path $JBin 'jqt.exe') ($profileArg + ' -js ' + (Quoted (Byte-Sentence $checkScript))) 'JQt'
    if (-not (Test-Path -LiteralPath (Join-Path $session 'qt-dependency-ok.txt'))) { throw 'JQt bootstrap did not complete. See launch diagnostics and README.md.' }
    Run-Check $Python ('-I ' + (Quoted (Join-Path $appRoot 'portable_python_check.py'))) 'Python'
    Write-Host "Dependencies checked. Private launch diagnostics: $session"
    if ($CheckOnly) { exit 0 }
    # Runtime profile shim uses the entry's directory to find runtime-profile.ijs.
    $entry = Join-Path $session 'entry.ijs'
    # This private entry explicitly starts the extracted application; startup.ijs is unused.
    $loadApp = Byte-Sentence (Join-Path $appRoot 'drive_catalogue.ijs')
    $sessionBytes = [Text.Encoding]::UTF8.GetBytes($session.Replace('\','/')) -join ' '
    $guiEntry = @"
NB. Generated private GUI entry; paths come from the extracted distribution.
3 :0 ''
try.
 if. -. $([int]$ShowTerm.IsPresent) do. wd 'ide hide' end.
 $loadApp
 assert. wdisparent 'catalogue'
 wd 'psel catalogue;pshow'
 'started' fwrite (a.{~$sessionBytes),'/catalogue-started'
catch.
 (13!:12'') fwrite (a.{~$sessionBytes),'/gui-startup-error.txt'
 smoutput 'Drive Catalogue startup failed. See gui-startup-error.txt in the private launch directory.'
 exit 1
end.
i.0 0
)
"@
    Write-Utf8 $entry $guiEntry
    $appProcess = Start-Process -FilePath (Join-Path $JBin 'jqt.exe') -ArgumentList ($profileArg + ' -js ' + (Quoted (Byte-Sentence $entry))) -WindowStyle Normal -WorkingDirectory $appRoot -PassThru -RedirectStandardOutput (Join-Path $session 'jqt.stdout.txt') -RedirectStandardError (Join-Path $session 'jqt.stderr.txt')
    $null = $appProcess.Handle
    # Identifies the process so a later launch never cleans a runtime still in use.
    try { Write-Utf8 (Join-Path $launchRecord 'process.txt') ("$($appProcess.Id) $($appProcess.StartTime.ToUniversalTime().Ticks)") } catch { }
    if ($Wait) {
        $appProcess.WaitForExit()
        if (!(Test-Path -LiteralPath (Join-Path $session 'catalogue-started'))) {
            throw "The application window did not start. See diagnostics in $session."
        }
        exit $appProcess.ExitCode
    }
} catch {
    Write-Host ('Drive Catalogue could not start: ' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
