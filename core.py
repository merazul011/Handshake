import hashlib
import os
import socket
import threading
import time
import uuid

from protocol import (UDP_PORT, BEACON_INTERVAL, PEER_TIMEOUT, CHUNK,
                      make_beacon, parse_beacon, send_json, read_json,
                      sha256_file, safe_filename, unique_path)


class Discovery:
    """UDP: broadcast our beacon and keep a list of devices we hear."""

    def __init__(self, name, tcp_port, log=print, announce=True):
        self.id = uuid.uuid4().hex[:8]
        self.name = name
        self.tcp_port = tcp_port
        self.log = log
        self.announce = announce
        self.peers = {}
        self.lock = threading.Lock()
        self.running = False
        self.beacons_heard = 0

    def start(self):
        self.running = True
        if self.announce:
            threading.Thread(target=self._broadcast_loop, daemon=True).start()
        threading.Thread(target=self._listen_loop, daemon=True).start()

    def stop(self):
        self.running = False

    def _broadcast_loop(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        beacon = make_beacon(self.id, self.name, self.tcp_port)
        while self.running:
            try:
                udp.sendto(beacon, ("255.255.255.255", UDP_PORT))
            except OSError:
                pass
            time.sleep(BEACON_INTERVAL)
        udp.close()

    def _listen_loop(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):  # allows two copies on one computer
            try:
                udp.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
            except OSError:
                pass
        udp.bind(("", UDP_PORT))
        udp.settimeout(0.5)
        while self.running:
            try:
                data, addr = udp.recvfrom(1024)
            except socket.timeout:
                continue
            except OSError:
                break
            info = parse_beacon(data)
            if not info or info["id"] == self.id:
                continue
            self.beacons_heard += 1
            with self.lock:
                is_new = info["id"] not in self.peers
                info.update(ip=addr[0], last_seen=time.time())
                self.peers[info["id"]] = info
            if is_new:
                self.log(f"[UDP] Found {info['name']} ({info['os']}) at {addr[0]}:{info['port']}")
        udp.close()

    def list_peers(self):
        now = time.time()
        with self.lock:
            for pid in [p for p, v in self.peers.items() if now - v["last_seen"] > PEER_TIMEOUT]:
                self.log(f"[UDP] {self.peers[pid]['name']} left")
                del self.peers[pid]
            return sorted(self.peers.values(), key=lambda p: p["name"].lower())


class Receiver:
    """TCP server that receives files.

    decide(offer, ip) -> bool
    progress(done, total, name)
    on_done(saved_paths, sender, ok)
    """

    def __init__(self, port, folder, decide, progress=None, on_done=None, log=print):
        self.port = port
        self.folder = folder
        self.decide = decide
        self.progress = progress or (lambda *a: None)
        self.on_done = on_done or (lambda *a: None)
        self.log = log
        os.makedirs(folder, exist_ok=True)

    def start(self):
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind(("0.0.0.0", self.port))
        self.server.listen()
        threading.Thread(target=self._accept_loop, daemon=True).start()

    def close(self):
        try:
            self.server.close()
        except OSError:
            pass

    def _accept_loop(self):
        while True:
            try:
                conn, addr = self.server.accept()
            except OSError:
                break
            threading.Thread(target=self._handle, args=(conn, addr), daemon=True).start()

    def _handle(self, conn, addr):
        saved, sender, all_ok = [], "?", False
        part_path = None
        try:
            self.log(f"[TCP] Connection from {addr[0]}:{addr[1]}")
            f = conn.makefile("rb")
            offer = read_json(f)
            if offer.get("type") != "offer":
                return
            sender = str(offer.get("from", "?"))
            files = offer.get("files", [])
            total = sum(int(x["size"]) for x in files)
            self.log(f"[TCP] Offer from {sender}: {len(files)} file(s)")

            if not self.decide(offer, addr[0]):
                send_json(conn, {"type": "reject"})
                self.log("[TCP] Declined")
                return
            send_json(conn, {"type": "accept"})
            self.log("[TCP] Accepted")

            done, all_ok = 0, True
            for info in files:
                name, size = safe_filename(info["name"]), int(info["size"])
                final_path = unique_path(self.folder, name)
                part_path = final_path + ".part"
                h = hashlib.sha256()
                left = size
                with open(part_path, "wb") as out:
                    while left > 0:
                        block = f.read(min(CHUNK, left))
                        if not block:
                            raise ConnectionError("sender disconnected")
                        out.write(block)
                        h.update(block)
                        left -= len(block)
                        done += len(block)
                        self.progress(done, total, name)
                ok = h.hexdigest() == info.get("sha256")
                if ok:
                    os.replace(part_path, final_path)
                    saved.append(final_path)
                    self.log(f"[TCP] Saved {os.path.basename(final_path)} (SHA-256 match)")
                else:
                    os.remove(part_path)
                    all_ok = False
                    self.log(f"[TCP] {name} is damaged (SHA-256 mismatch)")
                part_path = None
                send_json(conn, {"type": "file_ok", "name": name, "ok": ok})
        except (OSError, ValueError, KeyError, ConnectionError) as e:
            all_ok = False
            self.log(f"[TCP] Transfer stopped: {e}")
        finally:
            if part_path and os.path.exists(part_path):
                try:
                    os.remove(part_path)
                except OSError:
                    pass
            conn.close()
            if saved or not all_ok:
                self.on_done(saved, sender, all_ok)


def send_files(ip, port, paths, my_name, progress=None, log=print):
    """Returns dict(accepted, ok, seconds, bytes)."""
    progress = progress or (lambda *a: None)
    files = [{"name": os.path.basename(p), "size": os.path.getsize(p),
              "sha256": sha256_file(p)} for p in paths]
    total = sum(x["size"] for x in files)

    sock = socket.create_connection((ip, port), timeout=10)
    log(f"[TCP] Connected to {ip}:{port}")
    try:
        f = sock.makefile("rb")
        send_json(sock, {"type": "offer", "from": my_name, "files": files})
        log("[TCP] Offer sent")
        sock.settimeout(120)  # time for the other person to answer
        if read_json(f).get("type") != "accept":
            log("[TCP] Declined")
            return {"accepted": False, "ok": False, "seconds": 0, "bytes": 0}
        log("[TCP] Accepted, sending")

        sock.settimeout(30)
        start, done = time.time(), 0
        for p, info in zip(paths, files):
            with open(p, "rb") as fp:
                for block in iter(lambda: fp.read(CHUNK), b""):
                    sock.sendall(block)
                    done += len(block)
                    progress(done, total, info["name"])

        ok = True
        for _ in files:
            ack = read_json(f)
            ok = ok and bool(ack.get("ok"))
            log(f"[TCP] {ack.get('name')}: {'verified' if ack.get('ok') else 'damaged'}")
        return {"accepted": True, "ok": ok, "seconds": time.time() - start, "bytes": total}
    finally:
        sock.close()
