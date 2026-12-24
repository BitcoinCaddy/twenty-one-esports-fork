"""Packs the extract scripts for use on another computer.

Only the scripts that run on a bare Python installation are included. Coinomi
and the second password of Blockchain.com would need extra packages.
"""

import pathlib
import sys
import zipfile

NEEDED = ["extract-scripts/*.py", "lib/ccl_chrome_indexeddb/**/*.py", "LICENSE.txt"]
SKIPPED = {"extract-coinomi-privkey.py", "extract-blockchain-second-hash.py"}

source, target = pathlib.Path(sys.argv[1]), sys.argv[2]
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
    for pattern in NEEDED:
        for path in sorted(source.glob(pattern)):
            if path.name not in SKIPPED:
                archive.write(path, pathlib.Path("btcrecover") / path.relative_to(source))
