from pathlib import Path
import subprocess
import sys

from umem.phase0 import credential_metadata


def test_metadata_inspection_never_reads_secret_contents(tmp_path, monkeypatch):
    paths = [".cache/umem-secrets/gemini_api_key", ".cache/colab-state/ssh/id_ed25519",
             ".cache/colab-state/token.json"]
    for relative in paths:
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("synthetic secret must never be read")
        path.chmod(0o600)
    def forbidden(*_args, **_kwargs):
        raise AssertionError("Credential contents must not be read")
    monkeypatch.setattr(Path, "read_text", forbidden)
    monkeypatch.setattr(Path, "read_bytes", forbidden)
    assert all(v == {"present": True, "owner_only": True} for v in credential_metadata(tmp_path).values())


def test_cli_audit_hook_blocks_network_before_connection():
    code = '''
import socket, sys
from umem.phase0 import deny_network
sys.addaudithook(deny_network)
try:
    socket.getaddrinfo("example.com", 443)
except RuntimeError as exc:
    assert "disabled" in str(exc)
else:
    raise AssertionError("DNS was not blocked")
try:
    socket.socket().connect(("127.0.0.1", 9))
except RuntimeError as exc:
    assert "disabled" in str(exc)
else:
    raise AssertionError("Connection was not blocked")
'''
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
