import hashlib
import json
import os
import platform
import socket

UDP_PORT = 50100   # discovery
TCP_PORT = 50101   # file transfer
BEACON_INTERVAL = 1.0
PEER_TIMEOUT = 4.0
CHUNK = 64 * 1024
PREFIX = "HANDSHAKE"


def os_name():
    s = platform.system()
    return {"Darwin": "macOS"}.get(s, s or "Unknown")


# beacon format: HANDSHAKE|id|name|tcp_port|os
def make_beacon(device_id, name, tcp_port):
    name = name.replace("|", "/")
    return f"{PREFIX}|{device_id}|{name}|{tcp_port}|{os_name()}".encode()


def parse_beacon(data):
    try:
        prefix, dev_id, name, port, osn = data.decode().split("|")
    except (ValueError, UnicodeDecodeError):
        return None
    if prefix != PREFIX:
        return None
    return {"id": dev_id, "name": name, "port": int(port), "os": osn}


# Control messages are one JSON object per line. File bytes are sent raw,
# and the receiver reads exactly the size given in the offer.
def send_json(sock, obj):
    sock.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode())


def read_json(f):
    line = f.readline()
    if not line:
        raise ConnectionError("connection closed")
    return json.loads(line.decode())


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fp:
        for block in iter(lambda: fp.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def safe_filename(name):
    # strip folders so "../../x" can't escape the download folder
    name = os.path.basename(name.replace("\\", "/")).strip()
    return name if name not in ("", ".", "..") else "file"


def unique_path(folder, name):
    base, ext = os.path.splitext(name)
    path, n = os.path.join(folder, name), 1
    while os.path.exists(path):
        path = os.path.join(folder, f"{base} ({n}){ext}")
        n += 1
    return path


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()
