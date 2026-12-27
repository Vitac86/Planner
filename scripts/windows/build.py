"""Cross-build a standalone Windows x64 folder from pinned binary wheels.

Tools on the build host only: Python 3.12, pip, ziglang==0.13.0 and pefile.
All inputs to the ZIP are selected explicitly. No developer profile is copied.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import urllib.request
from zipfile import ZIP_DEFLATED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PYTHON = "python-3.12.10-embed-amd64.zip"
PYTHON_HASH = "4acbed6dd1c744b0376e3b1cf57ce906f9dc9e95e68824584c8099a63025a3c3"
LOCK = HERE / "requirements.lock"
PACKAGE = "Planner_Windows_x64.zip"


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return sha256(stream.read()).hexdigest()


def dependencies(cache: Path):
    cache.mkdir(parents=True, exist_ok=True)
    embedded = cache / PYTHON
    if not embedded.exists():
        url = f"https://www.python.org/ftp/python/3.12.10/{PYTHON}"
        urllib.request.urlretrieve(url, embedded)
    if digest(embedded) != PYTHON_HASH:
        raise ValueError("Embedded Python checksum mismatch")
    wheels = cache / "wheels"
    hashes = {line.split("sha256:")[1] for line in LOCK.read_text(encoding="utf-8").splitlines()
              if "sha256:" in line}
    known = {digest(path): path for path in wheels.glob("*.whl")}
    if hashes - known.keys():
        subprocess.run([
            sys.executable, "-m", "pip", "download", "-d", str(wheels),
            "--require-hashes", "--only-binary=:all:", "--no-deps", "--platform",
            "win_amd64", "--implementation", "cp", "--python-version", "3.12",
            "--abi", "cp312", "-r", str(LOCK),
        ], check=True)
        known = {digest(path): path for path in wheels.glob("*.whl")}
    return [embedded] + sorted(known[key] for key in hashes)


def include(path: str) -> bool:
    # Keep only the Calendar API's bundled discovery document.
    if path.startswith("googleapiclient/discovery_cache/documents/"):
        return path.endswith("/calendar.v3.json")
    if path in {"python.exe", "pythonw.exe", "python.cat", "python312._pth"}:
        return False
    if path.startswith(("shiboken6/", "PySide6/")):
        if path.endswith((".pyi", ".pdb", ".lib")) or "/include/" in path:
            return False
    if not path.startswith("PySide6/"):
        return True
    name = path[len("PySide6/"):]
    if "/" not in name:
        if name.endswith(".pyd"):
            return name[:-4] in {"QtCore", "QtGui", "QtNetwork", "QtQml", "QtQmlFeatures",
                                 "QtQuick", "QtQuickControls2", "QtOpenGL", "QtWidgets", "QtSvg"}
        if name.startswith("Qt6") and name.endswith(".dll"):
            return (name[3:-4] in {"Core", "Gui", "Network", "Sql", "OpenGL", "Widgets", "Svg",
                                   "Quick", "QuickLayouts", "QuickEffects", "QuickTemplates2",
                                   "QuickShapes", "QuickParticles", "QuickNativeStyle"} or
                    name.startswith(("Qt6Qml", "Qt6QuickControls2")))
        return name.endswith((".py", ".dll")) and name != "opengl32sw.dll"
    if name.startswith("qml/"):
        parts = name.split("/")
        return (parts[1] in {"QtCore", "QtQml", "QtNetwork", "QtQuick"}
                and parts[2] not in {"DesignSupport", "VirtualKeyboard", "Pdf", "Scene3D",
                                     "Scene2D", "Dialogs", "LocalStorage", "Timeline",
                                     "VectorImage", "tooling", "StateMachine"}
                and "DesignHelpers" not in parts and not name.endswith(".qmltypes"))
    return name.startswith(("plugins/platforms/qwindows.", "plugins/imageformats/qico.",
                            "plugins/iconengines/qsvgicon.", "plugins/imageformats/qsvg.",
                            "plugins/imageformats/qjpeg.", "resources/", "translations/qtbase_ru.",
                            "translations/qtdeclarative_ru.", "translations/qtquickcontrols2_ru."))


def copy_files(output: Path, sources: list[Path]):
    lib = output / "lib"
    lib.mkdir(parents=True)
    for source in sources:
        with ZipFile(source) as archive:
            for info in archive.infolist():
                if not info.is_dir() and include(info.filename):
                    archive.extract(info, lib)
    # Resolve imports relative to the Python DLL. No user site, PYTHONPATH or CWD.
    (lib / "python312._pth").write_bytes(b"python312.zip\r\n.\r\n")
    for src in (ROOT / "planner_desktop").rglob("*"):
        relative = src.relative_to(ROOT)
        if not src.is_file() or src.is_symlink() or relative.parts[1] in {"docs", "scripts"}:
            continue
        if src.suffix in {".py", ".qml", ".js"} or src.name == "qmldir":
            dest = lib / relative
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
    shutil.copyfile(HERE / "planner_start.py", lib / "planner_start.py")
    shutil.copyfile(HERE / "upgrade.py", lib / "planner_upgrade.py")
    shutil.copytree(HERE / "licenses", lib / "licenses")
    shutil.copyfile(LOCK, lib / "licenses" / "packages.txt")
    (lib / "NOTICE.txt").write_text(
        "Planner Desktop\nhttps://github.com/Vitac86/Planner\n\n"
        "Includes CPython 3.12.10 (LICENSE.txt), Qt 6.12.1, Qt for Python and "
        "Shiboken 6.12.1. Qt libraries are dynamically linked and replaceable.\n"
        "Qt and Qt for Python source code and notices:\n"
        "https://download.qt.io/archive/qt/6.12/6.12.1/single/\n"
        "https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.1-src/\n"
        "https://code.qt.io/cgit/pyside/pyside-setup.git/tag/?h=v6.12.1\n"
        "LGPL v3 and GPL v3 texts are in licenses/. See also the component "
        "licenses in *.dist-info and the list of versions in licenses/packages.txt.\n",
        encoding="utf-8")
    text = (HERE / "readme.txt").read_text(encoding="utf-8")
    (output / "Прочти меня.txt").write_text(text, encoding="utf-8-sig", newline="\r\n")


def verify(root: Path):
    import pefile
    for item in ("Planner.exe", "lib/python312.dll", "lib/python312.zip", "lib/_sqlite3.pyd",
                 "lib/PySide6/plugins/platforms/qwindows.dll", "lib/planner_desktop/qml/Main.qml",
                 "lib/planner_desktop/qml/theme/qmldir", "lib/PySide6/qml/QtQuick/Controls/Material/qmldir",
                 "lib/tzdata/zoneinfo/Europe/Moscow", "lib/certifi/cacert.pem",
                 "lib/googleapiclient/discovery_cache/documents/calendar.v3.json"):
        if not (root / item).is_file():
            raise RuntimeError(f"Missing {item}")
    binaries = {f.name.lower(): f for f in root.rglob("*")
                if f.suffix.lower() in {".pyd", ".dll", ".exe"}}
    external = set()
    for name, path in binaries.items():
        with pefile.PE(str(path), fast_load=True) as pe:
            if pe.FILE_HEADER.Machine != 0x8664:
                raise RuntimeError(f"Not x64: {path}")
            if name == "planner.exe" and pe.OPTIONAL_HEADER.Subsystem != 2:
                raise RuntimeError("Planner.exe must be a GUI executable")
            pe.parse_data_directories(directories=[1, 13])
            for directory in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
                for module in getattr(pe, directory, []):
                    dep = module.dll.decode("ascii").lower()
                    if dep not in binaries and not dep.startswith(("api-ms-", "ext-ms-")):
                        external.add(dep)
    print("Windows libraries:", ", ".join(sorted(external)), flush=True)
    missing = sorted(name for name in external if name.startswith(
        ("qt6", "shiboken", "pyside", "python", "msvcp14", "vcruntime14", "libssl", "libcrypto")))
    if missing:
        raise RuntimeError(f"Unresolved dependencies: {missing}")


def build(cache: Path, dist: Path):
    sources = dependencies(cache)
    dist.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dist) as folder:
        stage = Path(folder) / "Planner"
        copy_files(stage, sources)
        subprocess.run([sys.executable, "-m", "ziglang", "cc", "-target", "x86_64-windows-gnu",
                        "-Os", "-s", "-Wl,--subsystem,windows", "launcher.c", "planner.rc",
                        "-luser32", "-lshell32", "-o", str(stage / "Planner.exe")], cwd=HERE, check=True)
        verify(stage)
        if os.name == "nt":
            # Exercise the actual GUI host, with spaces and Cyrillic in its path.
            stage = stage.rename(Path(folder) / "Проверка Planner & Qt")
            result = subprocess.run([str(stage / "Planner.exe"), "--self-test"], timeout=90)
            if result.returncode:
                log = Path(os.environ["LOCALAPPDATA"]) / "PlannerDesktop" / "startup.log"
                if log.exists():
                    print(log.read_text(encoding="utf-8"))
                result.check_returncode()
        temp = Path(folder) / PACKAGE
        with ZipFile(temp, "w", ZIP_DEFLATED, compresslevel=6) as archive:
            for src in sorted(stage.rglob("*")):
                if src.is_file():
                    archive.write(src, Path("Planner") / src.relative_to(stage))
        with ZipFile(temp) as archive:
            if bad := archive.testzip():
                raise ValueError(f"ZIP error: {bad}")
        os.replace(temp, dist / PACKAGE)
    print(dist / PACKAGE, digest(dist / PACKAGE))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=ROOT / "build" / "windows")
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    opts = parser.parse_args()
    build(opts.cache.resolve(), opts.dist.resolve())
