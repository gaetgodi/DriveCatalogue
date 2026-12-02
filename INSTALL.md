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
