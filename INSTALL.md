# Install Drive Catalogue 1.0.0 on Windows

The Windows package requires x64 Windows, an AVX2-capable processor and the **Microsoft Visual C++ v14 x64 Redistributable**, version **14.44.35211.0 or newer within the v14 series**. Install the [x64 Redistributable from Microsoft](https://aka.ms/vc14/vc_redist.x64.exe) if it is missing or too old. [Microsoft prerequisite details](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist)

1. Use the Windows x64 ZIP when available. Compare its SHA-256 with the checksum in the [release notes](RELEASE-NOTES.md).
2. Extract the entire ZIP to a short, writable path. Keep the application and runtime folders together.
3. Open **DriveCatalogue.exe** from the extracted folder. The normal launcher opens the GUI with the J console hidden. If it reports a missing prerequisite, install the x64 Redistributable and launch again.
4. Follow [First use](FIRST-USE.md) to create or register a catalogue and search it.

J, JQt, Qt and Python are included, and catalogue browsing and search work offline. Application settings and registrations default to `%LOCALAPPDATA%\DriveCatalogue\DC6D2A` in this package. Keep catalogue databases and backups outside the application directory. The source ZIP contains the application and packaging code. See [Build](BUILD.md) for its runtime inputs.
