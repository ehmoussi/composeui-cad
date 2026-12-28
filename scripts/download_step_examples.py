"""Download sample STEP files from the STEP Tools site, for the ComposeUI example.

These files are not part of the project, and some come from other organizations. The terms of the
STEP Tools site allow informational, non-commercial use only:
https://www.steptools.com/copyright.html
"""

from __future__ import annotations

import hashlib
import sys
import urllib.request
from http.client import HTTPException
from pathlib import Path

DIRECTORY = Path(__file__).resolve().parents[1] / "vendors/step-examples"
SOURCE = "https://www.steptools.com/docs/stpfiles"
# The path of each file on the site, and its SHA-256.
FILES = {
    "ap203/as1_pe.stp": "34139ba9867e56cfeef1d128231ddda076218f5e0f1c09830b7dd66a6e0dd35e",
    "ap203/block.stp": "b28fd918992b03d8cb905e178633d082e6e97738bcc8ceb32c7f910d61ab6ce8",
    "ap203/chair.stp": "669c1f0fc181a9210e57d007dc87b6f1b47f2a3cd0861e50dd4f12f8dd61cc61",
    "ap203/gehaeuse.stp": "be121d0a87c6762ca876af9d19ea97de92112960b5211c55d5487d806e355c1c",
    "ap203/moon_buggy_asm.stp": "2afaaf50cd7ec15e36367be0a1e41730e7af5440ed974b62a0a21cf6346289dd",
    "ap203/piston.stp": "42deeaedbca753fa20d1f611e7687c4c039ee25c6c3904ed048f15baf8aedd36",
    "ap203/rear.stp": "1f67f4320773aff0f4e63b8ad8b4af195417337a89b10c6d8f80ae9b4e17fc90",
    "ap203/teampart.stp": "669621408ab08e57066e67daf5048208e1354c82a0ae52b1a3c0144c1ae0362b",
    "ap203/turbine.stp": "8d99c90c451645cdbc50c157d55f6ecb3981e65a87313886071fb3208bb5c9c1",
    "ap214/as1-ug-214.stp": "53c5069f5d6b59435eb32ac743cc82e53bd3607954c94785d989d579d0e29426",
}
TIMEOUT = 30


class ChecksumError(RuntimeError):
    """A file does not have the expected content."""


def _check(content: bytes, sha256: str, origin: str) -> None:
    found = hashlib.sha256(content).hexdigest()
    if found != sha256:
        msg = f"{origin} has the SHA-256 {found}, not {sha256}"
        raise ChecksumError(msg)


def download(url: str, path: Path, sha256: str) -> bool:
    """Download a file and check it. Return whether it was missing.

    Raise ``ChecksumError`` if the content is not the expected one, and ``OSError`` or
    ``HTTPException`` if the download fails. An existing file is checked but never changed.
    """
    if path.exists():
        _check(path.read_bytes(), sha256, f"Delete {path} to download it again: it")
        return False
    with urllib.request.urlopen(url, timeout=TIMEOUT) as response:  # noqa: S310  # The callers give fixed URLs.
        content = response.read()
    _check(content, sha256, url)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_bytes(content)
    partial.replace(path)
    return True


def main() -> None:
    """Download the missing files."""
    failed = False
    for name, sha256 in FILES.items():
        path = DIRECTORY / Path(name).name
        try:
            is_new = download(f"{SOURCE}/{name}", path, sha256)
        except (OSError, HTTPException, ChecksumError) as error:
            failed = True
            sys.stderr.write(f"{path.name}: {error}\n")
        else:
            sys.stdout.write(f"{path.name}: {'downloaded' if is_new else 'already there'}\n")
    sys.stdout.write(
        "Terms of the STEP Tools site: informational, non-commercial use only. See\n"
        "https://www.steptools.com/copyright.html\n"
    )
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
