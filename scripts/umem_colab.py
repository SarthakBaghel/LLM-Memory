#!/usr/bin/env python3
"""Run the pinned official Colab CLI with project-local private state.

The machine's ~/.config is root-owned. Route only the CLI's known config/key
paths to the ignored project cache; never change HOME or system permissions.
Authentication and transport remain the official CLI implementation.
"""
import logging
import os
from pathlib import Path
import shlex
import socket
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
PYTHON = ROOT / ".cache/colab-cli/bin/python"

if Path(sys.prefix).resolve() != PYTHON.parent.parent.resolve():
    if not PYTHON.is_file():
        raise SystemExit("Install google-colab-cli==0.7.5 in .cache/colab-cli first; see README.md")
    os.execv(str(PYTHON), [str(PYTHON), str(Path(__file__).resolve()), *sys.argv[1:]])

os.umask(0o077)
PRIVATE = ROOT / ".cache/colab-state"
PRIVATE.mkdir(parents=True, exist_ok=True, mode=0o700)
os.chmod(PRIVATE, 0o700)
original_expanduser = os.path.expanduser


def project_paths(path):
    if isinstance(path, str):
        for prefix, target in (("~/.config/colab-cli", PRIVATE),
                               ("~/.ssh", PRIVATE / "ssh")):
            if path == prefix or path.startswith(prefix + "/"):
                return str(target) + path[len(prefix):]
    return original_expanduser(path)


os.path.expanduser = project_paths

# Framework Python on macOS may have no configured CA file. Requests uses
# certifi automatically; websocket-client uses Python ssl and needs this path.
# Keep verification enabled and respect an existing explicit CA configuration.
import certifi
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

# The Mac resolver can return NXDOMAIN for an allocated runtime even when
# Google Public DNS has its A record. Fall back only for Colab runtime hosts,
# only after the system lookup fails, and keep the original TLS hostname/SNI.
# This changes neither system DNS nor certificate verification.
original_getaddrinfo = socket.getaddrinfo
runtime_addresses = {}


def colab_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    try:
        return original_getaddrinfo(host, port, family, type, proto, flags)
    except socket.gaierror:
        if not isinstance(host, str) or not host.endswith(".prod.r.colab.dev"):
            raise
        if host not in runtime_addresses:
            import ipaddress
            import requests
            response = requests.get("https://dns.google/resolve",
                                    params={"name": host, "type": "A"}, timeout=15)
            response.raise_for_status()
            result = response.json()
            addresses = [row["data"] for row in result.get("Answer", []) if row.get("type") == 1]
            if result.get("Status") != 0 or not addresses:
                raise socket.gaierror("Allocated Colab host unavailable in public DNS")
            address = ipaddress.ip_address(addresses[0])
            if address.version != 4 or not address.is_global:
                raise socket.gaierror("Colab DNS returned a nonpublic IPv4 address")
            runtime_addresses[host] = str(address)
        return original_getaddrinfo(runtime_addresses[host], port, family, type, proto, flags)


socket.getaddrinfo = colab_getaddrinfo

from colab_cli import cli
from colab_cli.commands import ssh as ssh_commands


def project_proxy_command(session, identity):
    # The upstream SSH subprocess otherwise re-enters an unwrapped module and
    # loses the project-local state paths. Keep its authenticated transport.
    command = [sys.executable, str(Path(__file__).resolve()), "ssh", "--proxy-mode", "-s", session.name]
    if identity:
        command += ["--identity", identity]
    return shlex.join(command)


ssh_commands._proxy_command = project_proxy_command
if "ssh" in sys.argv and "--help" not in sys.argv and not any(x in sys.argv for x in ("--identity", "-i")):
    key = PRIVATE / "ssh/id_ed25519"
    key.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not key.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "umem-colab", "-f", str(key)], check=True)
    sys.argv += ["--identity", str(key)]


def private_logging(log_to_stderr):
    # Upstream DEBUG logging includes HTTP traffic; keep auth out of debug logs.
    logger = logging.getLogger()
    logger.setLevel(logging.INFO)
    for name in ("urllib3", "requests", "oauthlib", "requests_oauthlib"):
        logging.getLogger(name).setLevel(logging.WARNING)
    handler = logging.FileHandler(PRIVATE / "colab.log")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(handler)
    if log_to_stderr:
        logger.addHandler(logging.StreamHandler(sys.stderr))


cli.setup_logging = private_logging
if "--config" not in sys.argv:
    sys.argv[1:1] = ["--config", str(PRIVATE / "sessions.json")]
cli.main()
