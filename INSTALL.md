# Install Drive Catalogue 1.0.0 on Windows

## Windows installation

Use the ready-to-run Windows ZIP from **Releases**. GitHub’s green **Code → Download ZIP** downloads source code only.

1. Download [`DriveCatalogue-1.0.0-windows-x64.zip`](https://github.com/gaetgodi/DriveCatalogue/releases/download/v1.0.0/DriveCatalogue-1.0.0-windows-x64.zip) from the [v1.0.0 GitHub release](https://github.com/gaetgodi/DriveCatalogue/releases/tag/v1.0.0).
2. Extract the entire ZIP into a short, writable folder. Keep the executable and all runtime folders together; do not launch it from inside the ZIP.
3. If required, install the **Microsoft Visual C++ v14 x64 Redistributable**, version **14.44.35211.0 or newer within the v14 series**, using [Microsoft's official download and installation guidance](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
4. Double-click **DriveCatalogue.exe**. The launcher opens the graphical application with the J console hidden. If it reports a missing prerequisite, install or update the x64 Redistributable and launch again.
5. Select a drive to catalogue. To use existing catalogues, open **Browse for catalogue**, select a catalogue or its folder, and use **Register all catalogues in this folder...** when appropriate. See [First use](FIRST-USE.md).

The ready-to-run ZIP has SHA-256 `c74045d98b6cc53ba67847ba13ea6b4e5baa369c15220c779fd6e3a6ce491c7e`; its `.sha256` sidecar is attached to the same release.

Drive Catalogue runs offline. J, JQt, Qt and Python are included, so no separate J or Python installation is needed. The package requires x64 Windows and an AVX2-capable processor. Application settings and registrations default to `%LOCALAPPDATA%\DriveCatalogue\DC6D2A` in this package. Keep catalogue databases and backups outside the application directory.

`DriveCatalogue-1.0.0-source.zip` and GitHub's automatically generated **Source code** archives contain source code for developers. They are not the ready-to-run Windows application. See [Build](BUILD.md) for runtime inputs and source build information.

## Windows Security Warnings

### Smart App Control

Windows 11 may block a file in the bundled J runtime, including `j.dll`, with the message `An Application Control policy has blocked this file`. To check whether Smart App Control is on, open **Windows Security → App & browser control → Smart App Control settings**. On a work or school PC, ask your administrator about application control policies.

Smart App Control has no per-app exception. You can keep it enabled and stop the installation if it blocks Drive Catalogue. Turning it off reduces protection for the entire PC. Recent Windows updates allow it to be turned back on from Windows Security on supported configurations. Depending on your Windows version and settings, re-enabling it may still require resetting the PC or reinstalling Windows. [Microsoft’s Smart App Control FAQ](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/smart-app-control-frequently-asked-questions)

### Microsoft Defender SmartScreen

A **Windows protected your PC** dialog that says SmartScreen prevented an unrecognized app from starting is a reputation warning. If **More info** is available, select it to review the app name and publisher before deciding. **Don’t run** closes the warning without launching the app. **Run anyway**, when offered, launches it despite the warning. Your device policy may prevent that choice. If you’re unsure about the file or its source, choose **Don’t run**. [Microsoft’s SmartScreen reputation guidance](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)

### Microsoft Defender Antivirus

Open **Windows Security → Virus & threat protection → Protection history** and expand the relevant entry to check the detection name, affected file, and action taken. Windows may require administrator access to show the details. Entries such as **Threat found**, **Threat quarantined**, or **Threat blocked** indicate that Defender Antivirus flagged a possible threat. A SmartScreen message about an unrecognized app concerns the app’s reputation. If Defender reports a threat in the download or extracted files, stop installation and follow Windows Security’s remediation guidance. [Microsoft’s Protection History guide](https://support.microsoft.com/en-us/windows/security/windows-security/protection-history-in-the-windows-security-app)

### Verify the ZIP’s SHA-256 checksum

Open PowerShell in the folder where you saved the ZIP and run:

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\DriveCatalogue-1.0.0-windows-x64.zip'
```

Compare the `Hash` value with the first value in the [published checksum file](https://github.com/gaetgodi/DriveCatalogue/releases/download/v1.0.0/DriveCatalogue-1.0.0-windows-x64.zip.sha256). The letters may be uppercase or lowercase. If the values differ, discard the ZIP and download a fresh copy from the release page. A match confirms that the ZIP matches the published artifact. Keep antivirus protections enabled and follow any threat alerts. [Microsoft’s Get-FileHash reference](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.utility/get-filehash?view=powershell-5.1)
