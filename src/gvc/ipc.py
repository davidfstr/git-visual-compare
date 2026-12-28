"""Shared IPC helpers: socket path and temp-file protocol."""

from contextlib import closing
from dataclasses import dataclass
from gvc import paths
import json
from pathlib import Path
import socket
import tempfile
import traceback


_REQUEST_FILE_SUFFIX = ".gvc"


@dataclass(frozen=True)
class GuiRequest:
    title: str
    diff_bytes: bytes

    def write_to(self, filepath: Path) -> None:
        """Write request to the given filepath."""
        meta = json.dumps({"title": self.title})
        data = meta.encode("utf-8") + b"\n" + self.diff_bytes
        filepath.write_bytes(data)

    def write_to_temp_file(self) -> Path:
        """Write request to a new temp file and return its path."""
        with tempfile.NamedTemporaryFile(delete=False, suffix=_REQUEST_FILE_SUFFIX, mode="wb") as f:
            tmp_path = Path(f.name)
            self.write_to(tmp_path)
        return tmp_path

    @staticmethod
    def read_from(filepath: Path) -> GuiRequest:
        """
        Read and delete a request file.

        Raises ValueError, without deleting the file, if it does not look like
        a request file. This protects unrelated files from accidental deletion,
        but not from a process that deliberately imitates gvc.
        """
        if filepath.suffix != _REQUEST_FILE_SUFFIX:
            raise ValueError(f"Not a gvc request file: {filepath}")
        (meta_bytes, newline, diff_bytes) = filepath.read_bytes().partition(b"\n")
        try:
            meta = json.loads(meta_bytes)
        except ValueError as e:
            raise ValueError(f"Not a gvc request file: {filepath}") from e
        title = meta.get("title") if isinstance(meta, dict) else None
        if not newline or not isinstance(title, str):
            raise ValueError(f"Not a gvc request file: {filepath}")

        filepath.unlink(missing_ok=True)
        return GuiRequest(title=title, diff_bytes=diff_bytes)


def gui_socket_path() -> Path:
    """
    Return the path to the GUI server's Unix domain socket,
    which may or may not exist.
    """
    d = paths.user_runtime_dir()
    d.mkdir(parents=True, exist_ok=True)
    return d / "gui.sock"


def try_send(sock_path: Path, request_filepath: Path) -> bool:
    """
    Try to connect to the GUI server and send the request file path.
    Returns True on success, False if no server is listening.
    
    Removes a stale socket file on ConnectionRefusedError.
    """
    try:
        with closing(socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)) as sock:
            sock.settimeout(2.0)
            sock.connect(str(sock_path))
            sock.sendall(str(request_filepath).encode("utf-8"))
        return True
    except FileNotFoundError:
        return False
    except ConnectionRefusedError:
        # Stale socket file. Remove it so the next launch starts fresh.
        sock_path.unlink(missing_ok=True)
        return False
    except Exception:
        traceback.print_exc()
        return False


def receive(conn: socket.socket) -> Path:
    # Force the conn into Python's timeout mode so recv() goes through
    # poll()/select() before the syscall. Without this (blocking mode,
    # timeout=None), accepted AF_UNIX conns on macOS + Python 3.14
    # intermittently don't wake up on peer writes and recv() hangs
    # indefinitely with zero bytes delivered even though the peer's
    # sendall() has returned.
    # NOTE: Duplicated in _handle_request (testmode.py) and receive (ipc.py)
    conn.settimeout(3.0)
    
    chunks: list[bytes] = []
    while chunk := conn.recv(4096):
        chunks.append(chunk)
    return Path(b"".join(chunks).decode("utf-8").strip())
