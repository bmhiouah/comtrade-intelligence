"""Build/install a macOS app wrapper. The private key is never copied into it."""

from __future__ import annotations

import argparse
import plistlib
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def build_app(destination: Path) -> Path:
    if sys.platform != "darwin":
        raise SystemExit("Ce lanceur est destiné à macOS")
    target = destination / "Comtrade Intelligence.app"
    if target.exists():
        raise SystemExit("Lanceur existant préservé : choisir un autre dossier ou le déplacer avant réinstallation")
    executable = target / "Contents/MacOS/comtrade-launch"
    resources = target / "Contents/Resources"
    executable.parent.mkdir(parents=True)
    resources.mkdir()
    body = ("#!/bin/zsh\nset -eu\ncd " + shlex.quote(str(ROOT)) + "\n"
            "export PYTHONPATH=" + shlex.quote(str(ROOT / "src")) + "\n"
            "export PYTHONDONTWRITEBYTECODE=1\nexec " + shlex.quote(sys.executable)
            + " -m comtrade_intelligence launch\n")
    executable.write_text(body)
    executable.chmod(0o755)
    info = {"CFBundleName": "Comtrade Intelligence", "CFBundleDisplayName": "Comtrade Intelligence",
            "CFBundleIdentifier": "local.comtrade.intelligence", "CFBundleVersion": "1.1",
            "CFBundleShortVersionString": "1.1", "CFBundlePackageType": "APPL",
            "CFBundleExecutable": "comtrade-launch", "LSUIElement": True}
    source = ROOT / "web/public/mark.svg"
    if source.is_file():
        with tempfile.TemporaryDirectory(prefix="comtrade-icon-") as tmp:
            folder = Path(tmp)
            rendered = subprocess.run(["qlmanage", "-t", "-s", "1024", "-o", tmp, str(source)],
                                      capture_output=True, text=True)
            png = folder / (source.name + ".png")
            if rendered.returncode == 0 and png.is_file():
                icons = folder / "Comtrade.iconset"
                icons.mkdir()
                for size in (16, 32, 128, 256, 512):
                    for scale in (1, 2):
                        suffix = "@2x" if scale == 2 else ""
                        out = icons / f"icon_{size}x{size}{suffix}.png"
                        subprocess.run(["sips", "-z", str(size * scale), str(size * scale), str(png),
                                        "--out", str(out)], check=True, capture_output=True)
                output = resources / "ComtradeGlobe.icns"
                subprocess.run(["iconutil", "-c", "icns", str(icons), "-o", str(output)], check=True)
                info["CFBundleIconFile"] = "ComtradeGlobe.icns"
    with (target / "Contents/Info.plist").open("wb") as f:
        plistlib.dump(info, f)
    if "CFBundleIconFile" not in info:
        print("Lanceur créé sans icône personnalisée : rendu SVG indisponible.")
    return target


def main():
    p = argparse.ArgumentParser(description="Créer un lanceur macOS du projet local")
    p.add_argument("--destination", type=Path, default=ROOT / "build")
    args = p.parse_args()
    args.destination.mkdir(parents=True, exist_ok=True)
    print(build_app(args.destination.resolve()))


if __name__ == "__main__":
    main()
