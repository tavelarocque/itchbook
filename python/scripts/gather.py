#!/usr/bin/env python3
"""Make the source archive. An archive can only hold what lies under python/, and the simulator lies beside it, so this
copies the package and the frozen files it is built from into an empty folder and makes the archive there.

    python python/scripts/gather.py OUT        writes OUT/itchbook-VERSION.tar.gz, needs `uv`
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = HERE.parent
# All that m12/CMakeLists.txt names, also for the targets the package does not build: CMake looks for every file.
FROZEN = ("cmake", "include", "m12/*.cpp", "m12/*.hpp", "m12/CMakeLists.txt", "m12/itchsim.py", "m6/itch_slice.cpp",
          "src/source.cpp", "src/fast_book.cpp", "src/reference_book.cpp")  # fmt: skip


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 1
    out = Path(sys.argv[1]).resolve()
    # Only what git knows: no build folder, no stray file.
    files = subprocess.run(["git", "-C", REPO, "ls-files", "--", *FROZEN], capture_output=True, text=True, check=True)
    ours = subprocess.run(["git", "-C", HERE, "ls-files", "--", "."], capture_output=True, text=True, check=True)
    with tempfile.TemporaryDirectory() as tmp:
        for name in ours.stdout.splitlines():
            to = Path(tmp) / name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(HERE / name, to)
        for name in files.stdout.splitlines():
            to = Path(tmp) / "frozen" / name
            to.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(REPO / name, to)
        subprocess.run(["uv", "build", "--sdist", "--out-dir", out, tmp], check=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
