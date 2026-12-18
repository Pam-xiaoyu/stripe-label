"""打包免安装版：PyInstaller --onedir --windowed，再整理成 zip。

    python packaging/build_exe.py

要在装好开发依赖（``pip install -e ".[dev]"``，含 pyinstaller）的环境里跑。产物在 ``dist/``：

- ``StripeLabel/``            整个文件夹拷走就能用，双击 ``StripeLabel.exe``
- ``StripeLabel-<版本>-<平台>.zip``   发到 GitHub Releases 用

第三方组件的许可证文本收在 ``StripeLabel/licenses/``，清单在 ``StripeLabel/THIRD-PARTY-NOTICES.txt``。
"""

from __future__ import annotations

import importlib.metadata as md
import platform
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NAME = "StripeLabel"
BUNDLED = ("stripe-label", "PySide6-Essentials", "shiboken6", "numpy", "scipy", "opencv-python-headless",
           "pyinstaller-hooks-contrib")
LICENSE_FILE = re.compile(r"^(licen[cs]e|copying|notice|authors|gpl|lgpl).*", re.I)


def collect_licenses(target: Path) -> None:
    lic_dir = target / "licenses"
    lic_dir.mkdir(exist_ok=True)
    lines = ["Third-party components bundled in this distribution", ""]
    for name in BUNDLED:
        try:
            dist = md.distribution(name)
        except md.PackageNotFoundError:
            continue
        meta = dist.metadata
        lic = meta.get("License-Expression") or meta.get("License") or "(see license files)"
        lines.append(f"{meta['Name']} {meta['Version']} — {lic}")
        copied = 0
        for f in dist.files or ():
            base = Path(str(f)).name
            if LICENSE_FILE.match(base) and Path(str(f)).suffix.lower() in {".txt", "", ".md", ".html", ".rst"}:
                src = Path(str(dist.locate_file(f)))
                if src.is_file():
                    dst = lic_dir / meta["Name"] / base
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, dst)
                    copied += 1
        if not copied:
            lines.append("    (license text not shipped in the wheel; see the project page)")
    (target / "THIRD-PARTY-NOTICES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[licenses] {sum(1 for _ in lic_dir.rglob('*') if _.is_file())} license files -> {lic_dir}")


def main() -> int:
    sys.path.insert(0, str(ROOT / "src"))
    from stripe_label import __version__

    from PyInstaller.__main__ import run as pyi_run

    dist, build = ROOT / "dist", ROOT / "build"
    shutil.rmtree(dist / NAME, ignore_errors=True)
    pyi_run([
        str(ROOT / "packaging" / "entry.py"),
        "--name", NAME, "--windowed", "--onedir", "--noconfirm", "--clean",
        "--icon", str(ROOT / "src" / "stripe_label" / "assets" / "icon.ico"),
        "--paths", str(ROOT / "src"),
        "--collect-data", "stripe_label",
        "--distpath", str(dist), "--workpath", str(build), "--specpath", str(ROOT / "packaging"),
    ])
    collect_licenses(dist / NAME)
    tag = {"Windows": "win", "Linux": "linux", "Darwin": "macos"}.get(platform.system(), platform.system().lower())
    arch = {"AMD64": "x64", "x86_64": "x64", "ARM64": "arm64", "aarch64": "arm64"}.get(platform.machine(), platform.machine())
    zip_path = dist / f"{NAME}-{__version__}-{tag}-{arch}"
    if zip_path.with_suffix(".zip").exists():
        zip_path.with_suffix(".zip").unlink()
    out = shutil.make_archive(str(zip_path), "zip", root_dir=dist, base_dir=NAME)
    size = Path(out).stat().st_size / 2**20
    print(f"[zip] {out}  ({size:.0f} MB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
