# Build from source

The source export contains the application under app/ and the Windows packaging sources. It contains no runtime binaries. Reproducing the reviewed Windows candidate requires the original slim-r7 base ZIP and the accepted enhanced JQt binary pair, which are controlled release inputs. The source export grants no new permission to obtain or redistribute those inputs.

On Windows x64, use Python 3.12+ and the Microsoft C# compiler for .NET Framework 4.x. Run from the root of the extracted source ZIP:

    python packaging\Build-Release.py --source-tree . --base-zip "<slim-r7 ZIP>" --enhanced-bin "<accepted enhanced JQt bin>" --output "<new output directory>"

The builder checks the pinned archive and runtime hashes, compiles the GUI launcher and produces source and local Windows ZIPs with SHA-256 sidecars. A new Windows build has its own identity. Use the retained, hash-verified ZIP for the exact owner-tested Windows candidate.

To export only the source package from the approved private release branch checkout, run from the repository root:

    python packaging\dc6d2a\Build-Release.py --source-only --output "<new output directory>"

The source-only exporter needs no runtime inputs or C# compiler. It reads the allowlisted files from the committed checkout, checks the application against the accepted revision, applies the package-specific launcher and Help text, and produces the source ZIP, manifest and SHA-256 sidecar.

The application source is licensed under the [MIT License](LICENSE). Runtime components retain their independent terms. See [third-party notices](THIRD-PARTY-NOTICES.md) and [source availability](SOURCE_AVAILABILITY.md) for the Windows redistribution limitations.
