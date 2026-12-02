# Drive Catalogue

## Download for Windows

**[Download the ready-to-run Windows x64 ZIP](https://github.com/gaetgodi/DriveCatalogue/releases/download/v1.0.0/DriveCatalogue-1.0.0-windows-x64.zip)** from the [Drive Catalogue 1.0.0 release](https://github.com/gaetgodi/DriveCatalogue/releases/tag/v1.0.0).

1. Extract the entire ZIP into a folder, keeping all files and subfolders together.
2. If required, install the **Microsoft Visual C++ v14 x64 Redistributable** using [Microsoft's official download and installation guidance](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).
3. Double-click **DriveCatalogue.exe** in the extracted folder.

Windows 11 may display a security warning or block a bundled runtime file. See [Windows Security Warnings](INSTALL.md#windows-security-warnings) to identify the message and verify your download.

GitHub’s green **Code → Download ZIP** downloads source code only. Use the Windows download above to get the application. See the [installation instructions](INSTALL.md) and [first-use guide](FIRST-USE.md).

## About Drive Catalogue

Drive Catalogue is a free, open-source Windows utility for cataloguing drives and folders and searching their recorded contents while the original storage is disconnected.

Drive Catalogue runs offline. The J, JQt, Qt and Python runtimes are bundled, so separate J or Python installations are not required. The package requires x64 Windows and an AVX2-capable processor.

- **Create a catalogue.** Use Scan / Refresh to record file and folder metadata from a connected drive or a selected local folder.
- **Browse offline.** Open a catalogue to browse its recorded tree and filter the file list. Catalogues store metadata such as names, paths, sizes and timestamps. Opening the original files requires access to the original storage.
- **Search across catalogues.** Register catalogues individually or register the valid catalogues directly inside a folder. Discovery searches across registered catalogues, groups matches, shows which catalogues contain them and lets you explore a matching file's recorded folder.

The application source for version 1.0.0 is licensed under the [MIT License](LICENSE), copyright 2026 Gaetan Godin. J and JQt, Qt, Python, SQLite, MPIR, the pthreads library and other runtime components retain their independent terms. See [third-party notices](THIRD-PARTY-NOTICES.md) and [source availability](SOURCE_AVAILABILITY.md).

The owner has chosen to publish the accepted Windows archive while the documented MPIR, pthreads and Qt provenance and compliance requirements remain unresolved. Publication does not represent those requirements as satisfied. See [1.0.0 release notes](RELEASE-NOTES.md) and [build instructions](BUILD.md).
