"""Which account owns the other end of a loopback connection to the engine.

The engine listens on 127.0.0.1, which every account on the machine can reach. Only processes
of the account that runs Duo may drive its agents, so each connection's client end must belong
to this account. A same-account process is trusted: it could already run the agents directly.

macOS: lsof run without admin rights lists only this account's processes, so another account's
client end is never visible and is refused. Linux and WSL: /proc/net/tcp reports each socket's uid.
Anything that cannot be confirmed is refused.
"""
import os
import subprocess
import sys
from pathlib import Path

LSOF = "/usr/sbin/lsof"
PROC_TCP = Path("/proc/net/tcp")
LOOPBACK_HEX = "0100007F"
LOOKUP_SECONDS = 5


def same_user(client_port, server_port):
    """True when this account owns the client end of 127.0.0.1:client_port -> 127.0.0.1:server_port."""
    if PROC_TCP.exists():
        try:
            return _proc_owner_matches(client_port, server_port, PROC_TCP.read_text())
        except OSError as error:
            print("Could not read socket owners: %s" % error, file=sys.stderr, flush=True)
            return False
    if Path(LSOF).exists():
        return _lsof_owner_matches(client_port, server_port)
    print("Cannot confirm who is connecting: neither /proc/net/tcp nor lsof is available.",
          file=sys.stderr, flush=True)
    return False


def _proc_owner_matches(client_port, server_port, text):
    local = "%s:%04X" % (LOOPBACK_HEX, client_port)
    remote = "%s:%04X" % (LOOPBACK_HEX, server_port)
    for line in text.splitlines()[1:]:
        fields = line.split()
        if len(fields) > 7 and fields[1].upper() == local and fields[2].upper() == remote:
            return fields[7] == str(os.getuid())
    return False


def _lsof_owner_matches(client_port, server_port, run=subprocess.run):
    client_end = "127.0.0.1:%d->127.0.0.1:%d" % (client_port, server_port)
    try:
        result = run([LSOF, "-nP", "-a", "-iTCP@127.0.0.1:%d" % client_port, "-sTCP:ESTABLISHED", "-Fpun"],
                     capture_output=True, text=True, timeout=LOOKUP_SECONDS)
    except (OSError, subprocess.TimeoutExpired) as error:
        print("Could not check who is connecting: %s" % error, file=sys.stderr, flush=True)
        return False
    uid = None
    for line in (result.stdout or "").splitlines():
        if line.startswith("u"):
            uid = line[1:]
        elif line.startswith("p"):
            uid = None
        elif line.startswith("n") and line[1:] == client_end:
            return uid == str(os.getuid())
    return False
