# Drive Catalogue 1.0.0

Initial release of Drive Catalogue, a free Windows utility for creating, browsing and searching file and folder catalogues.

- Create a catalogue from a connected drive or selected local folder using Scan / Refresh.
- Browse recorded folders and filter file metadata after disconnecting their original storage.
- Switch Windows drives in the catalogue picker, open a catalogue or register valid catalogues directly inside a folder in one operation. Existing registrations are skipped.
- Search across registered catalogues in Discovery, review grouped matches and their sources, and explore the recorded folder for a match.

The application source is available under the [MIT License](LICENSE). Runtime components retain their independent terms. See [third-party notices](THIRD-PARTY-NOTICES.md).

## Downloads

- `DriveCatalogue-1.0.0-source.zip` contains the application source, launcher and packaging code, build instructions and notices.
- `DriveCatalogue-1.0.0-windows-x64.zip` is the proposed Windows download name, pending redistribution clearance. The accepted archive has SHA-256 `caa5ae3ae58621f332c1e4b6f3a23e08e895f002c281b2e65c40501034f8a58a`. It retains its original DC6D2A labels and bundled documentation.

The Windows package needs the **Microsoft Visual C++ v14 x64 Redistributable** (minimum 14.44.35211.0). Extract the ZIP and launch **DriveCatalogue.exe** for the GUI. See [installation](INSTALL.md) and [first use](FIRST-USE.md).

Windows redistribution still requires exact corresponding source and build materials for MPIR, identification of the `pthreadVC3.dll` build and applicable terms, and matching Qt build, source and notice records. [Source availability and provenance](SOURCE_AVAILABILITY.md)
