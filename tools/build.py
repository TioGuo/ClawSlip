"""Build a portable Windows x64 archive from the repository root."""

import json
import os
import shutil
import subprocess
import sys
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

assets = [
    "assets/brand/clawslip/p1/clawslip-header-384.png",
    "assets/brand/clawslip/png/clawslip-horizontal.png",
    "assets/brand/clawslip/web/favicon.ico",
    "assets/brand/youtiaostudio/youtiaostudio.png",
    "assets/fonts/wqy-microhei.ttc",
    "docs/sponsor/alipay.png",
    "docs/sponsor/wechat.png",
]
out = Path("dist")
version = json.loads(Path("integrations/openclaw/package.json").read_text())["version"]
package = out / f"ClawSlip-v{version}-windows-x64.zip"


def build(name, script, flags):
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onefile",
        "--noupx",
        "--log-level",
        "WARN",
        "--name",
        name,
        "--icon",
        assets[2],
        *flags,
    ]
    for path in assets:
        command.extend(["--add-data", f"{path}{os.pathsep}{Path(path).parent.as_posix()}"])
    subprocess.run([*command, script], check=True)


def main():
    if sys.platform != "win32" or sys.maxsize < 2**32:
        raise SystemExit("Use 64-bit Windows Python")
    build("clawslip", "clawslip/__main__.py", ["--exclude-module", "tkinter"])
    build("ClawSlip-Desktop", "clawslip/desktop.py", ["--windowed"])
    with ZipFile(package, "w", compression=ZIP_DEFLATED) as archive:
        for name in ("clawslip.exe", "ClawSlip-Desktop.exe"):
            archive.write(out / name, name)
        for name in (
            "LICENSE",
            "README.md",
            "AGENTS.md",
            "assets/brand/clawslip/svg/clawslip-horizontal.svg",
            "assets/brand/clawslip/svg/clawslip-horizontal-reverse.svg",
            "assets/brand/youtiaostudio/youtiaostudio.svg",
            "assets/brand/youtiaostudio/youtiaostudio-dark-bg.svg",
        ):
            archive.write(name)
        for folder in ("docs", "skills", "integrations"):
            for path in Path(folder).rglob("*"):
                if (
                    path.is_file()
                    and path.suffix in {".png", ".md", ".json", ".js"}
                    and "node_modules" not in path.parts
                ):
                    archive.write(path)
        archive.write(Path(sys.base_prefix) / "LICENSE.txt", "licenses/python.txt")
        archive.write("tools/tcl-license.txt", "licenses/tcl8.6.txt")
        archive.write(
            Path(sys.base_prefix) / "tcl/tk8.6/license.terms", "licenses/tk8.6.txt"
        )
        archive.write(
            "assets/fonts/LICENSE_Apache2.txt", "licenses/wqy-microhei-Apache2.txt"
        )
        for lib in ("pillow", "pywin32"):
            for path in distribution(lib).files:
                if path.name.lower() in {"license", "license.txt"}:
                    archive.write(path.locate(), f"licenses/{lib}/" + path.as_posix())
    with TemporaryDirectory() as directory:
        with ZipFile(package) as archive:
            archive.extractall(directory)
        subprocess.run(
            [
                str(Path(directory) / "clawslip.exe"),
                "send",
                "done",
                "测试完成",
                "--preview",
                "sample.png",
            ],
            cwd=directory,
            check=True,
        )
        shutil.copyfile(Path(directory) / "sample.png", out / "sample.png")
    print(package)


if __name__ == "__main__":
    main()
