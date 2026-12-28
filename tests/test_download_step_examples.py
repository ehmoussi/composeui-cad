"""Check the download of the sample STEP files, without the network."""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from typing import TYPE_CHECKING

import pytest

from scripts import download_step_examples
from scripts.download_step_examples import ChecksumError, download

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


class _Site(BaseHTTPRequestHandler):
    """Serve one complete file. Close the connection in the middle of the others."""

    def do_GET(self) -> None:
        is_complete = self.path == "/ap203/complete.stp"
        self.send_response(200)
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
        monkeypatch.setattr(
            download_step_examples, "SOURCE", f"http://127.0.0.1:{server.server_port}"
        )
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            with pytest.raises(SystemExit) as end:
                download_step_examples.main()
        finally:
            server.shutdown()
    assert end.value.code == 1
    assert "interrupted.stp" in capsys.readouterr().err
    assert [path.name for path in tmp_path.iterdir()] == ["complete.stp"]
