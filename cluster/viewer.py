"""Give the private kiosk profile access to the existing link over the owned lab socket."""
import os
import re
import socket
import sys
import struct
from pathlib import Path

lab = Path(os.environ["CLUSTER_LAB"])
location = lab / "viewer.sock"
assert lab.owner() == Path.home().owner() and not lab.is_symlink() and lab.stat().st_mode & 0o777 == 0o700
url = re.search(r"https?://[^\s]+", sys.stdin.read()).group()
if location.is_socket():
    location.unlink()
with socket.socket(socket.AF_UNIX) as server:
    server.bind(str(location))
    server.listen(1)
    server.settimeout(2)
    try:
        while (lab / '111.sock').exists():
            try:
                client, _ = server.accept()
            except TimeoutError:
                continue
            with client:
                pid, uid, gid = struct.unpack('3i', client.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid == os.getuid():
                    client.sendall(url.encode())
    finally:
        location.unlink(missing_ok=True)
