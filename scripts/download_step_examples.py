"""Download sample STEP files from STEP Tools and from NIST, for the ComposeUI example.

These files are not part of the project. Some of those on the STEP Tools site come from other
organizations. The terms of this site allow informational, non-commercial use only:
https://www.steptools.com/copyright.html

NIST allows the use of its files without restrictions.
"""

from __future__ import annotations

import hashlib
import io
import sys
import urllib.request
import zipfile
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
# The archive of the NIST project "MBE PMI Validation and Conformance Testing", and its SHA-256
NIST_ARCHIVE = (
    "https://www.nist.gov/system/files/documents/noindex/2024/06/19/NIST-PMI-STEP-Files.zip"
)
NIST_SHA256 = "8fa78429e6d8d9b0d7681d223b6aa9ec98c3772185c55b1a0e3679b21c181911"
NIST_DIRECTORY = "NIST-PMI-STEP-Files"
# The files of this directory that the example uses, without "nist_" and ".stp", and their SHA-256.
# All have colors.
NIST_FILES = {
    "ctc_01_asme1_ap242-e1": "85a5752da05f53c456ca3a9e038c90358e1d5a3141d1f0d6e5f0970f2356e821",
    "ctc_02_asme1_ap242-e2": "99a0a2079ddeb64d05c2432cbe931fa17c89da60d8b0bcb0b11bd0ed94fa2e68",
    "ctc_03_asme1_ap242-e2": "196b665776e759282f80fc8fb27d7bceb995df77cf78b7ce48347535a4d6cb5f",
    "ctc_04_asme1_ap242-e1": "20b43b54ce25d4ed17cff794084c406e831c687f5b62471d3371eef33669e355",
    "ctc_05_asme1_ap242-e1": "59bbc09a34621c03106e4c1b2a5bc909fdb67463117c16c4965ee7a6fe5c1521",
    "ftc_06_asme1_ap242-e2": "b87afb7f25adc0d44d12e182209d50f0b085b533c0742fb8ffd58f4c87403447",
    "ftc_07_asme1_ap242-e2": "aa8115c12e12a99cc439477cbfd222916f9ec629fbb3c9002b18e0c264c9a892",
    "ftc_08_asme1_ap242-e2": "7b9283b4288d152fd181d76c39285d7c79fbba34fda1e14a41ac4a983f6d68b3",
    "ftc_09_asme1_ap242-e1": "f1215fe15a78085a9fa78dd81714caf774b59071be92580b04ebfdc19f52a1bd",
    "ftc_10_asme1_ap242-e2": "9d7711f48e81831c5d1838fdac5c11c0de1aa9b61f3c1d67930a7638b3b25e69",
    "ftc_11_asme1_ap242-e2": "20a92edf514ae0989d556f9c7b9f065aed741cfbb361b7fe4cb7938a1eb5c232",
}
# The NIST site refuses the default name of Python.
USER_AGENT = "step-examples-downloader/1.0"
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
    if _is_there(path, sha256):
        return False
    _write(path, _fetch(url, sha256))
    return True


def download_members(
    url: str, archive_sha256: str, directory: Path, members: dict[str, str]
) -> list[str]:
    """Download an archive if one of its files is missing. Return the names of these files.

    ``members`` gives the path of each file in the archive, and its SHA-256. The errors are those of
    ``download``, and an existing file is not changed either.
    """
    missing = [
        name
        for name, sha256 in members.items()
        if not _is_there(directory / Path(name).name, sha256)
    ]
    if missing:
        with zipfile.ZipFile(io.BytesIO(_fetch(url, archive_sha256))) as archive:
            for name in missing:
                content = archive.read(name)
                _check(content, members[name], name)
                _write(directory / Path(name).name, content)
    return missing


def _is_there(path: Path, sha256: str) -> bool:
    if not path.exists():
        return False
    _check(path.read_bytes(), sha256, f"Delete {path} to download it again: it")
    return True


def _fetch(url: str, sha256: str) -> bytes:
    # The callers give fixed URLs.
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310  # See above.
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:  # noqa: S310  # See above.
        content: bytes = response.read()
    _check(content, sha256, url)
    return content


def _write(path: Path, content: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_bytes(content)
    partial.replace(path)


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
    members = {f"{NIST_DIRECTORY}/nist_{name}.stp": sha256 for name, sha256 in NIST_FILES.items()}
    try:
        missing = download_members(NIST_ARCHIVE, NIST_SHA256, DIRECTORY, members)
    except (OSError, HTTPException, ChecksumError) as error:
        failed = True
        sys.stderr.write(f"NIST files: {error}\n")
    else:
        sys.stdout.write(f"NIST files: {len(missing)} downloaded, {len(members)} in total\n")
    sys.stdout.write(
        "Terms of the STEP Tools site: informational, non-commercial use only. See\n"
        "https://www.steptools.com/copyright.html\n"
    )
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
