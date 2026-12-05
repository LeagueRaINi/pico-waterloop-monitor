#!/usr/bin/env python3
"""
Compile each firmware-src/<name>.py into firmware/<name>.mpy.

The Pico cannot afford to compile the display program itself any more: the
source is 75 KB, and parsing it takes most of the heap for a moment, right
when the frame buffers want it. Ready-made bytecode skips that moment.

Usage:
    pip install mpy-cross==1.28.0.post2
    python tools/build_firmware.py          # rewrite firmware/*.mpy
    python tools/build_firmware.py --check  # fail if any is out of date (CI)

The compiler version is pinned so that the same source always gives the same
bytes, which is what lets CI check the committed files. Its output (.mpy
version 6.3) loads on MicroPython 1.23 and newer. `-march=armv6m` is needed
because the drawing primitives are `@micropython.viper`, which compiles to
machine code: the RP2040's Cortex-M0+.

Every .mpy in firmware/ must have its source here: --check also fails on one
left behind by a module that has since been removed or renamed, since a
deploy would go on copying it to the Pico.
"""
import argparse
import importlib.metadata
import subprocess
import sys
import tempfile
from pathlib import Path

MPY_CROSS = "1.28.0.post2"
REPO = Path(__file__).resolve().parent.parent
SOURCE_DIR = REPO / "firmware-src"
OUTPUT_DIR = REPO / "firmware"


def compile_to(source: Path, out: Path) -> None:
    subprocess.run(
        [sys.executable, "-m", "mpy_cross", "-march=armv6m", "-s", source.name,
         "-o", str(out), str(source)],
        check=True,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0].strip())
    parser.add_argument("--check", action="store_true",
                        help="compare with the committed files instead of writing them")
    args = parser.parse_args()

    try:
        found = importlib.metadata.version("mpy-cross")
    except importlib.metadata.PackageNotFoundError:
        found = None
    if found != MPY_CROSS:
        print(f"needs mpy-cross {MPY_CROSS} (found {found or 'none'}): "
              f"pip install mpy-cross=={MPY_CROSS}", file=sys.stderr)
        return 2

    sources = sorted(SOURCE_DIR.glob("*.py"))
    built = {source.stem for source in sources}

    if not args.check:
        total = 0
        for source in sources:
            output = OUTPUT_DIR / (source.stem + ".mpy")
            compile_to(source, output)
            size = output.stat().st_size
            total += size
            print(f"{output.relative_to(REPO)}: {size} bytes")
        print(f"{len(sources)} modules, {total} bytes")
        for stale in sorted(OUTPUT_DIR.glob("*.mpy")):
            if stale.stem not in built:
                stale.unlink()
                print(f"removed {stale.relative_to(REPO)}: no source for it")
        return 0

    problems = []
    with tempfile.TemporaryDirectory() as tmp:
        for source in sources:
            output = OUTPUT_DIR / (source.stem + ".mpy")
            fresh = Path(tmp) / output.name
            compile_to(source, fresh)
            if not output.exists() or fresh.read_bytes() != output.read_bytes():
                problems.append(f"{output.relative_to(REPO)} does not match "
                                f"{source.relative_to(REPO)}")
    for stale in sorted(OUTPUT_DIR.glob("*.mpy")):
        if stale.stem not in built:
            problems.append(f"{stale.relative_to(REPO)} has no source in "
                            f"{SOURCE_DIR.relative_to(REPO)}")
    if not problems:
        print(f"{len(sources)} modules in {OUTPUT_DIR.relative_to(REPO)} are up to date")
        return 0
    for problem in problems:
        print(problem, file=sys.stderr)
    print("run python tools/build_firmware.py and commit the result", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
