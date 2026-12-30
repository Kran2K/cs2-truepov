from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist"
APP_OUT = DIST_DIR / "TruePOV"
DEFAULT_ZIP_NAME = "TruePOV_Portable.zip"
ICON_ICO = ROOT / "icon.ico"
ICON_PNG = ROOT / "icon.png"

EXCLUDES = [
    "PIL",
    "imageio_ffmpeg",
    "imageio",
    "tqdm",
    "tkinter",
    "_tkinter",
    "matplotlib",
    "scipy",
    "pytest",
    "unittest",
    "doctest",
    "sqlite3",
    "curses",
    "pip",
    "setuptools",
    "wheel",
    "polars",
    "_polars_runtime_32",
    "pandas",
    "numpy",
    "dateutil",
    "tzdata",
    "PySide6.QtQml",
    "PySide6.QtQuick",
    "PySide6.QtQuickWidgets",
    "PySide6.QtMultimedia",
    "PySide6.QtMultimediaWidgets",
    "PySide6.QtNetwork",
    "PySide6.QtWebEngineCore",
    "PySide6.QtWebEngineWidgets",
    "PySide6.QtPdf",
    "PySide6.QtPdfWidgets",
    "PySide6.QtSql",
    "PySide6.QtSvg",
    "PySide6.QtSvgWidgets",
    "PySide6.QtOpenGL",
    "PySide6.QtOpenGLWidgets",
    "PySide6.QtTest",
    "PySide6.QtDBus",
    "PySide6.QtDesigner",
    "PySide6.QtHelp",
    "PySide6.QtPositioning",
    "PySide6.QtPrintSupport",
    "PySide6.QtSensors",
    "PySide6.QtSerialPort",
    "PySide6.QtXml",
    "PySide6.QtCharts",
    "PySide6.Qt3DCore",
    "PySide6.QtWebChannel",
    "PySide6.QtRemoteObjects",
    "PySide6.QtStateMachine",
    "PySide6.QtScxml",
    "PySide6.QtSpatialAudio",
    "PySide6.QtUiTools",
    "PySide6.QtConcurrent",
    "PySide6.QtTextToSpeech",
]

HIDDEN_IMPORTS = [
    "demoparser2",
    "pyarrow",
    "zstandard",
    "lz4.block",
    "vpk",
]

KEEP_QT_PLUGINS = {
    "platforms": {"qwindows.dll"},
    "imageformats": {"qjpeg.dll", "qico.dll"},
    "styles": None,
}


def prune_pyside6(internal_dir: Path):
    pyside_dir = internal_dir / "PySide6"
    if not pyside_dir.exists():
        return

    translations = pyside_dir / "translations"
    if translations.exists():
        shutil.rmtree(translations, ignore_errors=True)

    plugins_dir = pyside_dir / "plugins"
    if plugins_dir.exists():
        for sub in list(plugins_dir.iterdir()):
            if not sub.is_dir():
                sub.unlink(missing_ok=True)
                continue
            if sub.name not in KEEP_QT_PLUGINS:
                shutil.rmtree(sub, ignore_errors=True)
                continue
            keep_files = KEEP_QT_PLUGINS[sub.name]
            if keep_files is not None:
                for f in list(sub.iterdir()):
                    if f.is_file() and f.name.lower() not in keep_files:
                        f.unlink(missing_ok=True)

    allowed_qt_dlls = {
        "qt6core.dll",
        "qt6gui.dll",
        "qt6widgets.dll",
        "pyside6.abi3.dll",
    }
    allowed_qt_pyds = {
        "qtcore.pyd",
        "qtgui.pyd",
        "qtwidgets.pyd",
    }
    for item in list(pyside_dir.iterdir()):
        if not item.is_file():
            continue
        low = item.name.lower()
        if low.endswith(".pyi") or low.endswith(".exe") or low == "opengl32sw.dll":
            item.unlink(missing_ok=True)
        elif low.startswith("qt6") and low.endswith(".dll") and low not in allowed_qt_dlls:
            item.unlink(missing_ok=True)
        elif low.startswith("qt") and low.endswith(".pyd") and low not in allowed_qt_pyds:
            item.unlink(missing_ok=True)


def prune_pyarrow(internal_dir: Path):
    pa_dir = internal_dir / "pyarrow"
    if not pa_dir.exists():
        return

    include_dir = pa_dir / "include"
    if include_dir.exists():
        shutil.rmtree(include_dir, ignore_errors=True)

    unused_dlls = {
        "arrow_flight.dll",
        "parquet.dll",
        "arrow_s3.dll",
        "arrow_substrait.dll",
        "arrow_dataset.dll",
        "arrow_acero.dll",
    }
    unused_pyd_prefixes = (
        "_flight",
        "_parquet",
        "_dataset",
        "_substrait",
        "_acero",
        "_s3fs",
        "_gcsfs",
        "_hdfs",
        "_orc",
        "_feather",
        "_csv",
        "_json",
    )
    for item in list(pa_dir.iterdir()):
        if not item.is_file():
            continue
        low = item.name.lower()
        if low.endswith(".lib") or low in unused_dlls:
            item.unlink(missing_ok=True)
        elif low.endswith(".pyd") and low.startswith(unused_pyd_prefixes):
            item.unlink(missing_ok=True)


def copy_maps():
    src_maps = ROOT / "maps"
    if not src_maps.is_dir():
        raise RuntimeError(f"Required map assets directory is missing: {src_maps}")
    dst_maps = APP_OUT / "maps"
    dst_maps.mkdir(parents=True, exist_ok=True)
    patterns = ("*.json", "*_radar.png", "*_bg.jpg")
    copied = 0
    for pat in patterns:
        for f in src_maps.glob(pat):
            shutil.copy2(f, dst_maps / f.name)
            copied += 1
    if copied == 0:
        raise RuntimeError(f"No map assets found in {src_maps}")
    print(f"Copied {copied} map assets to {dst_maps}")


def copy_openapi_spec():
    src = ROOT / "openapi.yaml"
    if not src.is_file():
        raise RuntimeError(f"Required OpenAPI spec is missing: {src}")
    shutil.copy2(src, APP_OUT / "openapi.yaml")
    print(f"Copied openapi.yaml -> {APP_OUT / 'openapi.yaml'}")


def ensure_and_copy_c4_extractor():
    src_dir = ROOT / "tools" / "c4_extractor"
    csproj = src_dir / "c4_extractor.csproj"
    prog = src_dir / "Program.cs"
    exe_src = ROOT / "tools" / "c4_extractor.exe"

    needs_build = not exe_src.exists()
    if not needs_build and csproj.exists() and prog.exists():
        exe_mtime = exe_src.stat().st_mtime
        needs_build = csproj.stat().st_mtime > exe_mtime or prog.stat().st_mtime > exe_mtime

    if needs_build and csproj.exists():
        if not shutil.which("dotnet"):
            raise RuntimeError(
                f"C4 extractor binary is missing or older than {prog.name}; install dotnet SDK to rebuild."
            )
        pub_dir = ROOT / "tools" / "_c4_pub"
        if pub_dir.exists():
            shutil.rmtree(pub_dir, ignore_errors=True)
        try:
            subprocess.run(
                ["dotnet", "publish", str(csproj), "-c", "Release", "-o", str(pub_dir)],
                cwd=str(ROOT),
                check=True,
            )
            built_exe = pub_dir / "c4_extractor.exe"
            if not built_exe.is_file():
                raise RuntimeError(f"dotnet publish completed without producing {built_exe}")
            shutil.copy2(built_exe, exe_src)
        finally:
            shutil.rmtree(pub_dir, ignore_errors=True)

    if not exe_src.is_file():
        raise RuntimeError(f"Required C4 extractor binary is missing: {exe_src}")
    dst_tools = APP_OUT / "tools"
    dst_tools.mkdir(parents=True, exist_ok=True)
    shutil.copy2(exe_src, dst_tools / "c4_extractor.exe")
    print(f"Copied c4_extractor.exe -> {dst_tools / 'c4_extractor.exe'}")


def write_version_file(tag: str | None) -> None:
    if not tag or not tag.strip():
        return
    clean_tag = tag.strip()
    dst = APP_OUT / "_internal" / "version.txt"
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(f"{clean_tag}\n", encoding="utf-8")
    print(f"Wrote version file: {dst} ({clean_tag})")


def clean_build_artifacts():
    build_dir = ROOT / "build"
    if build_dir.is_dir():
        shutil.rmtree(build_dir, ignore_errors=True)
    spec_file = ROOT / "TruePOV.spec"
    if spec_file.exists():
        spec_file.unlink(missing_ok=True)


def folder_size_bytes(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def _run_git(args: list[str]) -> str | None:
    try:
        res = subprocess.run(
            ["git", *args],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
    except OSError:
        return None
    if res.returncode != 0:
        return None
    out = res.stdout.strip()
    return out or None


def get_latest_git_tag() -> str | None:
    nearest = _run_git(["describe", "--tags", "--abbrev=0"])
    if nearest:
        points = _run_git(["-c", "versionsort.suffix=-", "tag", "--points-at", f"{nearest}^{{commit}}", "--sort=-v:refname"])
        if points:
            for line in points.splitlines():
                stripped = line.strip()
                if stripped:
                    return stripped
        return nearest

    all_tags = _run_git(["-c", "versionsort.suffix=-", "tag", "--sort=-v:refname"])
    if all_tags:
        for line in all_tags.splitlines():
            stripped = line.strip()
            if stripped:
                return stripped
    return None


def sanitize_tag(tag: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", tag.strip()).strip(" .")


def resolve_zip_path(tag: str | None = None) -> tuple[Path, str | None]:
    raw_tag = tag.strip() if tag and tag.strip() else get_latest_git_tag()
    if raw_tag:
        safe_tag = sanitize_tag(raw_tag)
        if safe_tag:
            return DIST_DIR / f"TruePOV_{safe_tag}_win64.zip", safe_tag
    return DIST_DIR / DEFAULT_ZIP_NAME, None


def make_zip(zip_out: Path):
    zip_out.parent.mkdir(parents=True, exist_ok=True)
    if zip_out.exists():
        zip_out.unlink()
    with zipfile.ZipFile(zip_out, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in sorted(APP_OUT.rglob("*")):
            if f.is_file():
                arcname = Path("TruePOV") / f.relative_to(APP_OUT)
                zf.write(f, arcname)


def main():
    parser = argparse.ArgumentParser(description="Build portable TruePOV distribution and zip archive.")
    parser.add_argument("--tag", default=None, help="Override git tag used in the output zip filename.")
    args = parser.parse_args()

    zip_out, resolved_tag = resolve_zip_path(args.tag)
    if resolved_tag:
        print(f"Using tag: {resolved_tag}")
    else:
        print("No git tag found; falling back to default zip name.")
    print(f"Target zip: {zip_out}")

    if APP_OUT.exists():
        shutil.rmtree(APP_OUT)

    icon_asset = ICON_ICO if ICON_ICO.exists() else (ICON_PNG if ICON_PNG.exists() else None)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--onedir",
        "--noconsole",
        "--name",
        "TruePOV",
        "--paths",
        str(ROOT),
        "--clean",
        "--noconfirm",
    ]
    if ICON_ICO.exists():
        cmd.extend(["--icon", str(ICON_ICO)])
    if icon_asset is not None:
        cmd.extend(["--add-data", f"{icon_asset};."])
    locales_dir = ROOT / "truepov" / "locales"
    if not locales_dir.is_dir() or not any(locales_dir.glob("*.json")):
        raise RuntimeError(f"Required locale files are missing in {locales_dir}")
    cmd.extend(["--add-data", f"{locales_dir};truepov/locales"])
    for mod in EXCLUDES:
        cmd.extend(["--exclude-module", mod])
    for mod in HIDDEN_IMPORTS:
        cmd.extend(["--hidden-import", mod])
    cmd.append(str(ROOT / "truepov_launcher.py"))

    print("Running:", " ".join(cmd))
    subprocess.run(cmd, cwd=str(ROOT), check=True)

    prune_pyside6(APP_OUT / "_internal")
    prune_pyarrow(APP_OUT / "_internal")
    write_version_file(resolved_tag)
    copy_maps()
    copy_openapi_spec()
    ensure_and_copy_c4_extractor()
    make_zip(zip_out)
    clean_build_artifacts()

    unpacked_mb = folder_size_bytes(APP_OUT) / (1024 * 1024)
    zip_mb = zip_out.stat().st_size / (1024 * 1024)
    print(f"Unpacked folder: {APP_OUT} ({unpacked_mb:.2f} MB)")
    print(f"Portable zip:    {zip_out} ({zip_mb:.2f} MB)")


if __name__ == "__main__":
    main()
