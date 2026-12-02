# Drive Catalogue 1.0.0

Initial release of Drive Catalogue, a free Windows utility for creating, browsing and searching file and folder catalogues.

- Create a catalogue from a connected drive or selected local folder using Scan / Refresh.
- Browse recorded folders and filter file metadata after disconnecting their original storage.
- Switch Windows drives in the catalogue picker, open a catalogue or register valid catalogues directly inside a folder in one operation. Existing registrations are skipped.
- Search across registered catalogues in Discovery, review grouped matches and their sources, and explore the recorded folder for a match.

The application source is available under the [MIT License](LICENSE). Runtime components retain their independent terms. See [third-party notices](THIRD-PARTY-NOTICES.md).

## Downloads

- [`DriveCatalogue-1.0.0-windows-x64.zip`](https://github.com/gaetgodi/DriveCatalogue/releases/download/v1.0.0/DriveCatalogue-1.0.0-windows-x64.zip) is the ready-to-run Windows x64 application. SHA-256: `c74045d98b6cc53ba67847ba13ea6b4e5baa369c15220c779fd6e3a6ce491c7e`.
- `DriveCatalogue-1.0.0-source.zip` contains application source, launcher and packaging code, build instructions and notices. GitHub's automatically generated **Source code** ZIP/TAR archives are also source snapshots. These source downloads are not the ready-to-run application.

For Windows, download the Windows x64 ZIP, extract the entire ZIP into a folder, install the **Microsoft Visual C++ v14 x64 Redistributable** if required using [Microsoft's official guidance](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist), then double-click **DriveCatalogue.exe**. Select a drive to catalogue or register existing catalogues. J, JQt, Qt and Python are bundled, and the application runs offline. See [installation](INSTALL.md) and [first use](FIRST-USE.md).

The owner has chosen to publish this accepted Windows archive while exact corresponding source and build materials for MPIR, identification of the `pthreadVC3.dll` build and applicable terms, and matching Qt build, source and notice records remain unresolved. Publication does not represent those requirements as satisfied. [Source availability and provenance](SOURCE_AVAILABILITY.md)
