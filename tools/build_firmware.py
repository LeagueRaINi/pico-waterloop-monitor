#!/usr/bin/env python3
"""
Compile firmware-src/monitor.py into firmware/monitor.mpy.

The Pico cannot afford to compile the display program itself any more: the
source is 75 KB, and parsing it takes most of the heap for a moment, right
when the frame buffers want it. Ready-made bytecode skips that moment.

Usage:
    pip install mpy-cross==1.28.0.post2
    python tools/build_firmware.py          # rewrite firmware/monitor.mpy
    python tools/build_firmware.py --check  # fail if it is out of date (CI)

The compiler version is pinned so that the same source always gives the same
bytes, which is what lets CI check the committed file. Its output (.mpy
version 6.3) loads on MicroPython 1.23 and newer. `-march=armv6m` is needed
because the drawing primitives are `@micropython.viper`, which compiles to
machine code: the RP2040's Cortex-M0+.
"""
import argparse
import importlib.metadata
import subprocess
import sys
import tempfile
from pathlib import Path

MPY_CROSS = "1.28.0.post2"
REPO = Path(__file__).resolve().parent.parent
SOURCE = REPO / "firmware-src" / "monitor.py"
OUTPUT = REPO / "firmware" / "monitor.mpy"


def compile_to(out: Path) -> None:
    subprocess.run(
        [sys.executable, "-m", "mpy_cross", "-march=armv6m", "-s", SOURCE.name,
         "-o", str(out), str(SOURCE)],
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--check", action="store_true",
                        help="compare with the committed file instead of writing it")
    args = parser.parse_args()

    try:
        found = importlib.metadata.version("mpy-cross")
    except importlib.metadata.PackageNotFoundError:
        found = None
    if found != MPY_CROSS:
        print(f"needs mpy-cross {MPY_CROSS} (found {found or 'none'}): "
              f"pip install mpy-cross=={MPY_CROSS}", file=sys.stderr)
        return 2

    if not args.check:
        compile_to(OUTPUT)
        print(f"{OUTPUT.relative_to(REPO)}: {OUTPUT.stat().st_size} bytes")
        return 0

    with tempfile.TemporaryDirectory() as tmp:
        fresh = Path(tmp) / OUTPUT.name
        compile_to(fresh)
        if OUTPUT.exists() and fresh.read_bytes() == OUTPUT.read_bytes():
            print(f"{OUTPUT.relative_to(REPO)} is up to date")
            return 0
    print(f"{OUTPUT.relative_to(REPO)} does not match {SOURCE.relative_to(REPO)}: "
          "run python tools/build_firmware.py and commit the result", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
