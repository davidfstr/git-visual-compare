"""
Tests the request files that the gvc CLI uses to send diffs to the GUI.
"""

from gvc.ipc import GuiRequest
from pathlib import Path
import pytest


def test_when_request_file_read_then_request_is_returned_and_file_is_deleted() -> None:
    request = GuiRequest(title="gvc – café", diff_bytes=b"line 1\nline 2\xff\n")
    filepath = request.write_to_temp_file()
    try:
        assert GuiRequest.read_from(filepath) == request
        assert not filepath.exists()
    finally:
        filepath.unlink(missing_ok=True)


@pytest.mark.parametrize(("filename", "content"), [
    pytest.param("notes.txt", b'{"title": "x"}\ndiff', id="wrong suffix"),
    pytest.param("a.gvc", b"", id="empty"),
    pytest.param("a.gvc", b"not json\ndiff", id="not json"),
    pytest.param("a.gvc", b"\xff\xfe\ndiff", id="not utf-8"),
    pytest.param("a.gvc", b'["title"]\ndiff', id="not an object"),
    pytest.param("a.gvc", b'{"name": "x"}\ndiff', id="no title"),
    pytest.param("a.gvc", b'{"title": 1}\ndiff', id="title not a string"),
    pytest.param("a.gvc", b'{"title": "x"}', id="no newline"),
])
def test_given_file_does_not_look_like_request_when_read_then_raises_and_file_is_kept(
    tmp_path: Path, filename: str, content: bytes,
) -> None:
    filepath = tmp_path / filename
    filepath.write_bytes(content)
    with pytest.raises(ValueError, match="Not a gvc request file"):
        GuiRequest.read_from(filepath)
    assert filepath.read_bytes() == content
