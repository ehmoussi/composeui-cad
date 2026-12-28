"""Check the download of the sample STEP files, without the network."""

from __future__ import annotations

import hashlib
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import TYPE_CHECKING

import pytest

from scripts import download_step_examples
from scripts.download_step_examples import ChecksumError, download, download_members

if TYPE_CHECKING:
    from pathlib import Path

CONTENT = b"ISO-10303-21;"
SHA256 = hashlib.sha256(CONTENT).hexdigest()


def test_missing_file_is_downloaded_once(tmp_path: Path) -> None:
    source = tmp_path / "source.stp"
    source.write_bytes(CONTENT)
    path = tmp_path / "examples/block.stp"
    assert download(source.as_uri(), path, SHA256)
    assert path.read_bytes() == CONTENT
    source.unlink()  # A second download would now fail.
    assert not download(source.as_uri(), path, SHA256)


def test_changed_download_is_not_kept(tmp_path: Path) -> None:
    source = tmp_path / "source.stp"
    source.write_bytes(b"changed")
    path = tmp_path / "examples/block.stp"
    with pytest.raises(ChecksumError, match=r"source\.stp"):
        download(source.as_uri(), path, SHA256)
    assert not path.exists()


def test_unexpected_existing_file_is_left_unchanged(tmp_path: Path) -> None:
    source = tmp_path / "source.stp"
    source.write_bytes(CONTENT)
    path = tmp_path / "block.stp"
    path.write_bytes(b"other")
    with pytest.raises(ChecksumError, match=r"block\.stp"):
        download(source.as_uri(), path, SHA256)
    assert path.read_bytes() == b"other"


def test_archive_gives_only_its_missing_files(tmp_path: Path) -> None:
    source = tmp_path / "source.zip"
    with zipfile.ZipFile(source, "w") as archive:
        for name in ("parts/a.stp", "parts/b.stp", "parts/unused.stp"):
            archive.writestr(name, CONTENT)
    sha256 = hashlib.sha256(source.read_bytes()).hexdigest()
    directory = tmp_path / "examples"
    members = {"parts/a.stp": SHA256, "parts/b.stp": SHA256}
    directory.mkdir()
    (directory / "a.stp").write_bytes(CONTENT)
    assert download_members(source.as_uri(), sha256, directory, members) == ["parts/b.stp"]
    assert sorted(path.name for path in directory.iterdir()) == ["a.stp", "b.stp"]
    assert (directory / "b.stp").read_bytes() == CONTENT
    with pytest.raises(ChecksumError, match=r"parts/unused\.stp"):
        download_members(source.as_uri(), sha256, directory, {"parts/unused.stp": "0"})
    assert not (directory / "unused.stp").exists()
    source.write_bytes(b"changed")
    assert download_members(source.as_uri(), sha256, directory, members) == []
    (directory / "b.stp").unlink()
    with pytest.raises(ChecksumError, match=r"source\.zip"):
        download_members(source.as_uri(), sha256, directory, members)
    assert not (directory / "b.stp").exists()


class _Site(BaseHTTPRequestHandler):
    """Serve one complete file. Close the connection in the middle of the others."""

    def do_GET(self) -> None:
        is_complete = self.path == "/ap203/complete.stp"
        # The NIST site refuses the default name of Python.
        is_refused = self.headers["User-Agent"].startswith("Python")
        self.send_response(403 if is_refused else 200)
        self.send_header("Content-Length", str(len(CONTENT) + (0 if is_complete else 10)))
        self.end_headers()
        self.wfile.write(CONTENT)


def test_command_continues_after_an_interrupted_download(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    files = {"ap203/interrupted.stp": SHA256, "ap203/complete.stp": SHA256}
    monkeypatch.setattr(download_step_examples, "FILES", files)
    monkeypatch.setattr(download_step_examples, "DIRECTORY", tmp_path)
    with HTTPServer(("127.0.0.1", 0), _Site) as server:
        site = f"http://127.0.0.1:{server.server_port}"
        monkeypatch.setattr(download_step_examples, "SOURCE", site)
        monkeypatch.setattr(download_step_examples, "NIST_ARCHIVE", f"{site}/interrupted.zip")
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with pytest.raises(SystemExit) as end:
                download_step_examples.main()
        finally:
            server.shutdown()
    assert end.value.code == 1
    errors = capsys.readouterr().err
    assert "interrupted.stp" in errors
    assert "NIST files" in errors
    assert [path.name for path in tmp_path.iterdir()] == ["complete.stp"]
