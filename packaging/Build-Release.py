"""Export Drive Catalogue 1.0.0 source or build a local Windows candidate."""
import argparse
import ast
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import subprocess
import tempfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

BASELINE = "0838cdc0a22ec6776ee788db5c2b4bc26a4ee790"
ACCEPTED = "650fe99a9c73dd8c2e19b3ecd53a095bc44f359e"
VERSION = "1.0.0"
BASE_SHA = "b0739ff841ca59cc7692a0f4e1b69bc155f0ff0fda2c714108b38abecb9d7246"
ENHANCED = {
    "jqt.exe": "695b3c3d75a109ccfa3e2162ec18a4171b10a9b048a6c9db5eb215c499cf7f31",
    "jqt.dll": "cf89a0c69463753a7e34776552baea17df207ce72aa7041b65fe85481c1b7fd6",
}
RELEASE_APP_CHANGES = {"catalogue_app.ijs", "catalogue_sync_ui.ijs", "OFFLINE_HELP.txt"}
HERE = Path(__file__).resolve().parent
APP_FILES = (HERE / "APP_FILES.txt").read_text(encoding="utf-8").split()
LAUNCH = ("Start-Portable.ps1", "Start-Offline.ps1", "Runtime-Prerequisite.ps1")
DOCS = ("README.md", "FIRST-USE.md", "BUILD.md", "INSTALL.md", "RELEASE-NOTES.md",
        "THIRD-PARTY-NOTICES.md", "SOURCE_AVAILABILITY.md")
BUILD_FILES = ("APP_FILES.txt", "Build-Release.py", "GuiLauncher.cs")
FORBIDDEN = {".sqlite", ".sqlite3", ".db", ".bak", ".pem", ".pfx", ".pyc"}
TEXT_SUFFIX = {".md", ".txt", ".ps1", ".cs", ".py", ".ijs"}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def require(ok, message):
    if not ok:
        raise ValueError(message)


def serial(value):
    return (json.dumps(value, indent=2, sort_keys=True) + "\n").encode("utf-8")


def hashes(files):
    return {name: sha(data) for name, data in sorted(files.items())}


def git_bytes(name, revision=BASELINE):
    return subprocess.check_output(["git", "show", f"{revision}:{name}"], cwd=HERE)


def replace_once(text, before, after):
    require(text.count(before) == 1, f"Expected one release edit anchor: {before[:60]}")
    return text.replace(before, after, 1)


def launcher_text(data):
    text = data.decode("utf-8")
    text = replace_once(text, "Join-Path $PSScriptRoot 'data'",
                        "Join-Path $env:LOCALAPPDATA 'DriveCatalogue/DC6D2A'")
    text = replace_once(text, "foreach ($protected in @($appRoot, $jRoot))",
                        "foreach ($protected in @($PSScriptRoot,$appRoot,$jRoot))")
    text = replace_once(text, "$env:DRIVE_CATALOGUE_DIRECTORY = Join-Path $state 'catalogues'",
                        "$env:DRIVE_CATALOGUE_DIRECTORY = Join-Path $state 'catalogues'\n"
                        "    $env:DRIVE_CATALOGUE_PROJECTS = Join-Path $state 'projects'\n"
                        "    $env:DISKCATALOGUE_BROWSER_CACHE = Join-Path $state 'browser-cache'\n"
                        "    $env:PYTHONDONTWRITEBYTECODE = '1'\n"
                        "    $env:DRIVE_CATALOGUE_BROWSE_ENGINE = 'db'\n"
                        "    $env:DRIVE_CATALOGUE_TABLE_BACKEND = 'wd'\n"
                        "    Remove-Item Env:DRIVE_CATALOGUE_DATABASE,Env:DRIVE_CATALOGUE_ARCHIVE,Env:DRIVE_CATALOGUE_ACTIVE,Env:DRIVE_CATALOGUE_KIND,Env:DRIVE_CATALOGUE_SMOKE -ErrorAction SilentlyContinue")
    text = replace_once(text, "try.\n $loadApp", "try.\n if. -. $([int]$ShowTerm.IsPresent) do. wd 'ide hide' end.\n $loadApp")
    text = replace_once(text, " wd 'sm focus term'", " exit 1")
    text = replace_once(text, "if ($Wait) { $appProcess.WaitForExit(); exit $appProcess.ExitCode }",
                        "if ($Wait) {\n"
                        "        $appProcess.WaitForExit()\n"
                        "        if (!(Test-Path -LiteralPath (Join-Path $session 'catalogue-started'))) {\n"
                        "            throw \"The application window did not start. See diagnostics in $session.\"\n"
                        "        }\n"
                        "        exit $appProcess.ExitCode\n"
                        "    }")
    return text.encode("utf-8")


def help_text(data):
    text = data.decode("utf-8").replace("\r\n", "\n")
    text = text.replace("Windows evaluation, RC5 Slim r7", f"Drive Catalogue {VERSION}")
    text = text.replace("DriveCatalogue.cmd", "DriveCatalogue.exe")
    text = replace_once(text, "See README.md for runtime installation or explicit -JBin,\n-Python and -DataDirectory options.",
                        "See INSTALL.md for prerequisites and installation.")
    text = text.replace("data/catalogues", "%LOCALAPPDATA%/DriveCatalogue/DC6D2A/catalogues")
    text = text.replace("data/launch-*", "%LOCALAPPDATA%/DriveCatalogue/DC6D2A/launch-*")
    text = text.replace("See KNOWN_LIMITATIONS.md and LICENSING.md before sharing this evaluation build.",
                        "See INSTALL.md and SOURCE_AVAILABILITY.md.")
    text = re.sub(r"name such as \S+ this is often", "name, this is often", text, count=1)
    start = text.index("The path is: Discover, Explore, Select, Locate sources, Retrieve.")
    end = text.index("Search in:", start)
    text = text[:start] + text[end:]
    start = text.index("EXAMPLE: FIND HISTORICAL")
    end = text.index("WHEN TO USE A REPOSITORY", start)
    text = text[:start] + (
        "EXAMPLE: FIND A FILE ACROSS CATALOGUES\n"
        "Open Discover..., search all registered catalogues for a name such as\n"
        "meeting-notes.txt, and group by filename. Select a result to see which\n"
        "catalogues contain it. Select an occurrence and use Explore this folder\n"
        "to browse the recorded folder. Back to Discovery restores the results.\n\n"
    ) + text[end:]
    start = text.index("WHAT EXISTS NOW AND WHAT IS PLANNED")
    end = text.index("TROUBLESHOOTING", start)
    text = text[:start] + text[end:]
    start = text.index("The JQt Term window is hidden in normal use.")
    end = text.index("STARTING AND CLOSING DRIVE CATALOGUE", start)
    text = text[:start] + text[end:]
    start = text.index("For troubleshooting only, start with:")
    return (text[:start] + "SOURCE CODE AND LICENSES\n"
            "The Drive Catalogue application source is MIT licensed. See LICENSE.\n"
            "Third-party components retain their own terms. See THIRD-PARTY-NOTICES.md\n"
            "and SOURCE_AVAILABILITY.md.\n").encode("utf-8")


def source_files(args):
    if args.source_tree:
        tree = args.source_tree.resolve()
        names = [*(f"app/{n}" for n in APP_FILES), *LAUNCH, *DOCS, "LICENSE",
                 *(f"packaging/{n}" for n in BUILD_FILES)]
        files = {name: (tree / name).read_bytes() for name in names}
        manifest = json.loads((tree / "SOURCE-MANIFEST.json").read_bytes())
        require(manifest["accepted_application_commit"] == BASELINE, "Source baseline differs")
        require(manifest["accepted_candidate_commit"] == ACCEPTED and manifest["version"] == VERSION,
                "Unexpected source release identity")
        require(hashes(files) == manifest["sha256"], "Source export differs from its manifest")
        return files, manifest
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip()
    original = {f"app/{name}": git_bytes(name) for name in APP_FILES}
    files = {f"app/{name}": git_bytes(name, revision) for name in APP_FILES}
    require(all(files[f"app/{name}"] == git_bytes(name, ACCEPTED) for name in APP_FILES),
            "Application source differs from the owner-accepted revision")
    approved = {f"app/{name}" for name in RELEASE_APP_CHANGES}
    require({name for name in original if original[name] != files[name]} == approved,
            "Expected only the approved release application changes in Git HEAD")
    files["app/OFFLINE_HELP.txt"] = help_text(files["app/OFFLINE_HELP.txt"])
    # Normalize script line endings before applying the explicit release wrapper changes.
    files["Start-Portable.ps1"] = launcher_text(git_bytes("Start-Portable.ps1").replace(b"\r\n", b"\n"))
    for name in LAUNCH[1:]:
        files[name] = git_bytes(f"packaging/offline/{name}")
    for name in DOCS:
        files[name] = git_bytes(f"packaging/dc6d2a/{name}", revision)
    files["LICENSE"] = git_bytes("LICENSE", revision)
    for name in BUILD_FILES:
        files[f"packaging/{name}"] = git_bytes(f"packaging/dc6d2a/{name}", revision)
    manifest = dict(accepted_application_commit=BASELINE, accepted_candidate_commit=ACCEPTED,
                    application_revision=ACCEPTED, source_export_revision=revision,
                    version=VERSION, application_licence="MIT",
                    original_application_sha256=hashes(original),
                    changed_application_files=sorted(approved),
                    sha256=hashes(files))
    require({name for name in original if original[name] != files[name]} == set(manifest["changed_application_files"]),
            "Unexpected change to accepted application bytes")
    return files, manifest


def safe_path(name):
    path = PurePosixPath(name)
    require(not path.is_absolute() and str(path) == name and ".." not in path.parts
            and "\\" not in name and ":" not in name and "\0" not in name,
            f"Unsafe ZIP name: {name}")
    require(path.suffix.lower() not in FORBIDDEN and "__pycache__" not in path.parts
            and ".git" not in path.parts and not path.name.startswith(".env"), f"Excluded file: {name}")
    return path


def runtime_files(args):
    require(file_sha(args.base_zip) == BASE_SHA, "Unexpected base ZIP hash")
    with ZipFile(args.base_zip) as archive:
        entries = {}
        prefix = "DriveCatalogue-RC5-offline-Windows-x64-slim-r7/"
        for entry in archive.infolist():
            require(entry.filename.startswith(prefix), "Unexpected base ZIP root")
            if not entry.is_dir():
                name = entry.filename.removeprefix(prefix)
                require(name.casefold() not in entries, "Duplicate base entry")
                require(not stat.S_ISLNK(entry.external_attr >> 16), "Base ZIP contains a link")
                entries[name.casefold()] = (name, entry)
        manifest = json.loads(archive.read(entries["manifest.json"][1]))
        files = {}
        for name, expected in manifest["sha256"].items():
            if name.startswith(("runtime/", "LICENSES/")):
                safe_path(name)
                data = archive.read(entries[name.casefold()][1])
                require(sha(data) == expected, f"Base file hash mismatch: {name}")
                files[name] = data
    require(sum(n.startswith("runtime/") for n in files) == 235, "Unexpected runtime file count")
    for name, expected in ENHANCED.items():
        data = (args.enhanced_bin / name).read_bytes()
        require(sha(data) == expected, f"Unexpected enhanced binary: {name}")
        files[f"runtime/j/bin/{name}"] = data
    for name in ("runtime/j/bin/jconsole.exe", "runtime/j/bin/j.dll", "runtime/j/bin/mpir.dll",
                 "runtime/j/bin/pthreadVC3.dll", "runtime/j/bin/Qt6Core.dll",
                 "runtime/j/bin/platforms/qwindows.dll", "runtime/j/addons/data/sqlite/lib/libjsqlite3.dll",
                 "runtime/j/addons/convert/json/json.ijs", "runtime/j/addons/ide/qt/qt.ijs",
                 "runtime/python/python.exe", "runtime/python/python314.dll", "runtime/python/sqlite3.dll",
                 "runtime/python/_ctypes.pyd", "runtime/python/_sqlite3.pyd", "runtime/python/LICENSE.txt"):
        require(name in files, f"Required runtime file missing: {name}")
    return files


def inspect_source(files):
    names = {Path(n).stem for n in files if n.startswith("app/") and n.endswith(".py")}
    for n, data in files.items():
        if not n.startswith("app/") or not n.endswith(".py"):
            continue
        for node in ast.walk(ast.parse(data, filename=n)):
            if isinstance(node, ast.ImportFrom) and node.module:
                imports = [node.module.split(".")[0]]
            elif isinstance(node, ast.Import):
                imports = [alias.name.split(".")[0] for alias in node.names]
            else:
                continue
            for mod in imports:
                if mod.startswith(("catalogue_", "active_")) or mod == "jqt_catalogue":
                    require(mod in names, f"{n} imports missing local module {mod}")


def build_launcher(source, compiler):
    with tempfile.TemporaryDirectory(prefix="dc-gui-") as tmp:
        path = Path(tmp)
        (path / "GuiLauncher.cs").write_bytes(source)
        subprocess.run([str(compiler), "/nologo", "/target:winexe", "/platform:x64",
                        "/reference:System.Windows.Forms.dll", "/optimize+",
                        "/out:DriveCatalogue.exe", "GuiLauncher.cs"], cwd=path, check=True)
        data = (path / "DriveCatalogue.exe").read_bytes()
    pe = int.from_bytes(data[60:64], "little")
    require(data[pe:pe + 6] == b"PE\0\0\x64\x86" and
            int.from_bytes(data[pe + 92:pe + 94], "little") == 2, "Launcher is not x64 Windows GUI PE")
    return data


def package(path, files):
    expected = hashes(files)
    seen = set()
    for name, data in files.items():
        member = safe_path(name)
        require(name.casefold() not in seen, f"Case collision in output: {name}")
        seen.add(name.casefold())
        if not name.startswith(("LICENSES/", "runtime/")) and member.suffix in TEXT_SUFFIX:
            require(not re.search(rb"(?i)(?:[a-z]:[\\/]dev[\\/]|[a-z]:[\\/]users[\\/](?!<))", data),
                    f"Machine-specific path in export: {name}")
    with ZipFile(path, "x", compression=ZIP_DEFLATED, compresslevel=6) as archive:
        for name, data in sorted(files.items()):
            info = ZipInfo(name, (2026, 11, 28, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            archive.writestr(info, data)
    with ZipFile(path) as archive:
        require(archive.testzip() is None, f"Bad ZIP CRC: {path.name}")
        require({n: sha(archive.read(n)) for n in archive.namelist()} == expected, "Archive failed byte readback")
    digest = file_sha(path)
    with path.with_suffix(".zip.sha256").open("x", encoding="ascii") as stream:
        stream.write(f"{digest}  {path.name}\n")
    print(f"{path.name}  {path.stat().st_size:,} bytes  SHA-256 {digest}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-zip", type=Path)
    parser.add_argument("--enhanced-bin", type=Path)
    parser.add_argument("--source-only", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--source-tree", type=Path)
    parser.add_argument("--csc", type=Path, default=Path(os.environ.get("SystemRoot", "C:/Windows")) /
                        "Microsoft.NET/Framework64/v4.0.30319/csc.exe")
    args = parser.parse_args()
    if not args.source_only and (args.base_zip is None or args.enhanced_bin is None):
        parser.error("A Windows build requires --base-zip and --enhanced-bin")
    files, manifest = source_files(args)
    inspect_source(files)
    source = dict(files, **{"SOURCE-MANIFEST.json": serial(manifest)})
    if args.source_only:
        args.output.mkdir(parents=True, exist_ok=False)
        package(args.output / f"DriveCatalogue-{VERSION}-source.zip", source)
        return
    runtime = runtime_files(args)
    gui = build_launcher(files["packaging/GuiLauncher.cs"], args.csc)
    windows = {n: data for n, data in files.items() if not n.startswith("packaging/")}
    windows.update(runtime)
    windows["DriveCatalogue.exe"] = gui
    revision = manifest.get("application_revision", BASELINE)
    windows["app/BUILD-INFO.json"] = serial({"commit": revision, "version": f"{VERSION} local candidate"})
    release = dict(accepted_application_commit=BASELINE, runtime_base_zip_sha256=BASE_SHA,
                   enhanced_jqt_sha256=ENHANCED, redistribution_cleared=False,
                   application_revision=revision,
                   application_licence="MIT", owner_acceptance="pending",
                   missing_redistribution_evidence=["MPIR exact corresponding source",
                                                    "pthreadVC3.dll build and licence",
                                                    "Qt exact build and source/notice mapping"],
                   sha256=hashes(windows))
    args.output.mkdir(parents=True, exist_ok=False)
    package(args.output / f"DriveCatalogue-{VERSION}-source.zip", source)
    package(args.output / "DriveCatalogue-DC6D2A-windows-x64-local-candidate.zip",
            dict(windows, **{"MANIFEST.json": serial(release)}))


if __name__ == "__main__":
    main()
