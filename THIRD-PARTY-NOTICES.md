# Drive Catalogue third-party notices

The [MIT License](LICENSE) covers the Drive Catalogue application source and its documentation. J and JQt (Jsoftware and contributors), Qt, Python, SQLite and the other third-party components retain their independent terms. The source export ships no dependency binaries. This notice records the remaining MPIR, pthreads and Qt limitations for the archived Windows runtime. [Source delivery and unresolved provenance](SOURCE_AVAILABILITY.md)

## MPIR

Drive Catalogue's Windows runtime uses the MPIR multiple-precision arithmetic library, reported as version 3.0.0. The upstream library is licensed under GNU LGPL v3 or later. Keep the original copyright notices, LGPLv3 and GPLv3 texts from `LICENSES/MPIR/`. The exact source and build materials for the bundled DLL are pending. [MPIR 3.0.0 README](https://raw.githubusercontent.com/wbhart/mpir/mpir-3.0.0/README) · [LGPLv3](https://raw.githubusercontent.com/wbhart/mpir/mpir-3.0.0/COPYING.LIB) · [GPLv3](https://raw.githubusercontent.com/wbhart/mpir/mpir-3.0.0/COPYING)

## POSIX threads DLL

The bundled engine imports `runtime/j/bin/pthreadVC3.dll`. The bundled file's exact release, copyright and licence remain unverified. Before release, replace the placeholder `LICENSES/pthreads/README.txt` with the verified upstream attribution, applicable licence and any required NOTICE. [Pthreads4w release history](https://sourceforge.net/projects/pthreads4w/files/)

## Qt

Drive Catalogue uses Qt 6.10.3. Copyright The Qt Company Ltd. and other contributors. The proposed open-source distribution route for the listed Qt libraries and plugins is GNU LGPL v3. Additional terms apply to third-party code within them. Include the GPLv3 and LGPLv3 texts with the ZIP, retain applicable copyright and attribution notices, and direct users to the source archive and library replacement instructions. Confirm the build-specific notice set before release. [Qt obligations](https://www.qt.io/development/open-source-lgpl-obligations) · [Qt 6.10.3 third-party code](https://doc.qt.io/qt-6.10/licenses-used-in-qt.html)

The JPEG plugin contains libjpeg-turbo 3.1.4. This software is based in part on the work of the Independent JPEG Group. Retain the pinned libjpeg-turbo licence and applicable IJG, BSD and zlib notices with the Qt notices. [libjpeg-turbo 3.1.4 licence](https://raw.githubusercontent.com/libjpeg-turbo/libjpeg-turbo/3.1.4/LICENSE.md)

## Other notices carried forward

Retain the Windows bundle's original component notices and licence files, including for J, JQt, the J SQLite wrapper, Python and its included components, PCRE2 and Phosphor. See `LICENSES/` and the original Python licence in the Windows runtime.
