"""Handshake - share files between computers on the same network.

    python handshake.py                       open the app
    python handshake.py receive               wait for files in the terminal
    python handshake.py devices               list nearby devices
    python handshake.py send FILE... [--to NAME or IP]
"""

import argparse
import os
import socket
import sys
import time

from protocol import TCP_PORT, UDP_PORT, human_size, local_ip, os_name
from core import Discovery, Receiver, send_files

DEFAULT_DIR = os.path.join(os.path.expanduser("~"), "Handshake Received")


def log(text):
    print(f"[{time.strftime('%H:%M:%S')}] {text}")


def bar(done, total, width=28):
    frac = done / total if total else 1
    end = "\n" if done >= total else ""
    return "[" + "█" * int(frac * width) + "░" * (width - int(frac * width)) + f"] {frac * 100:5.1f}%" + end


def parse_ip(text, default_port):
    host, _, port = text.partition(":")
    try:
        socket.inet_aton(host)
    except OSError:
        return None
    return host, int(port) if port else default_port


def cmd_receive(args):
    def decide(offer, ip):
        files = offer["files"]
        print(f"\n{offer['from']} ({ip}) wants to send {len(files)} file(s), "
              f"{human_size(sum(f['size'] for f in files))}:")
        for f in files:
            print(f"  {f['name']}  ({human_size(f['size'])})")
        if args.auto_accept:
            return True
        return input("Accept? [y/N] ").strip().lower().startswith("y")

    def progress(done, total, name):
        print(f"\r{name[:24]:<24} {bar(done, total)}", end="", flush=True)

    def done(saved, sender, ok):
        if saved:
            print(f"Saved {len(saved)} file(s) from {sender} in {args.dir}")
        if not ok:
            print("Some files failed.")

    receiver = Receiver(args.port, args.dir, decide, progress, done, log=log)
    try:
        receiver.start()
    except OSError:
        print(f"Port {args.port} is already in use. Try --port 50102.")
        return
    disc = Discovery(args.name, args.port, log=log)
    disc.start()
    print(f"Handshake  ·  {args.name} ({os_name()})  ·  {local_ip()}")
    print(f"TCP {args.port}  ·  UDP {UDP_PORT}  ·  saving to {args.dir}")
    print("Waiting for files. Press Ctrl+C to stop.\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        disc.stop()
        receiver.close()


def cmd_devices(args):
    disc = Discovery(args.name, args.port, log=lambda *_: None, announce=False)
    disc.start()
    print("Searching...")
    time.sleep(args.wait)
    peers = disc.list_peers()
    if not peers:
        print("No devices found.")
    for i, p in enumerate(peers, 1):
        print(f"{i}. {p['name']:<20} {p['os']:<8} {p['ip']}:{p['port']}")
    disc.stop()


def pick_target(args):
    if args.to:
        direct = parse_ip(args.to, TCP_PORT)
        if direct:
            return direct[0], direct[1], args.to

    disc = Discovery(args.name, args.port, log=lambda *_: None, announce=False)
    disc.start()
    print("Searching...")
    deadline = time.time() + args.wait
    peers = []
    while time.time() < deadline:
        time.sleep(0.5)
        peers = disc.list_peers()
        if args.to and any(args.to.lower() in p["name"].lower() for p in peers):
            break
    disc.stop()

    if args.to:
        peers = [p for p in peers if args.to.lower() in p["name"].lower()]
    if not peers:
        print("No device found. Try --to <IP address>.")
        return None
    if len(peers) > 1:
        for i, p in enumerate(peers, 1):
            print(f"{i}. {p['name']} ({p['os']}) {p['ip']}")
        try:
            p = peers[int(input("Send to: ")) - 1]
        except (ValueError, IndexError):
            return None
    else:
        p = peers[0]
    return p["ip"], p["port"], p["name"]


def cmd_send(args):
    paths = [p for p in args.files if os.path.isfile(p)]
    for p in args.files:
        if p not in paths:
            print(f"Skipping {p} (not a file)")
    if not paths:
        return
    target = pick_target(args)
    if not target:
        return
    ip, port, name = target
    print(f"Sending to {name} ({ip}:{port})")
    try:
        r = send_files(ip, port, paths, args.name,
                       lambda d, t, n: print(f"\r{n[:24]:<24} {bar(d, t)}", end="", flush=True),
                       log=log)
    except OSError as e:
        print(f"Could not send: {e}")
        return
    if not r["accepted"]:
        print("Declined.")
    elif r["ok"]:
        speed = r["bytes"] / max(r["seconds"], 1e-6)
        print(f"Done. {human_size(r['bytes'])} in {r['seconds']:.2f}s ({human_size(speed)}/s)")
    else:
        print("Some files were damaged. Try again.")


def main():
    def common(p, top):
        d = (lambda v: v) if top else (lambda v: argparse.SUPPRESS)
        p.add_argument("--name", default=d(socket.gethostname().split(".")[0][:24] or "Computer"))
        p.add_argument("--port", type=int, default=d(TCP_PORT))
        p.add_argument("--dir", default=d(DEFAULT_DIR))
        p.add_argument("--wait", type=float, default=d(4.0))

    ap = argparse.ArgumentParser(description="Handshake file sharing")
    common(ap, True)
    sub = ap.add_subparsers(dest="cmd")
    r = sub.add_parser("receive")
    common(r, False)
    r.add_argument("--auto-accept", action="store_true")
    common(sub.add_parser("devices"), False)
    s = sub.add_parser("send")
    common(s, False)
    s.add_argument("files", nargs="+")
    s.add_argument("--to")
    args = ap.parse_args()

    if args.cmd == "receive":
        cmd_receive(args)
    elif args.cmd == "devices":
        cmd_devices(args)
    elif args.cmd == "send":
        cmd_send(args)
    else:
        try:
            from ui import run_gui
        except ImportError:
            print("tkinter is missing. On Mac: brew install python-tk")
            sys.exit(1)
        run_gui(args)


if __name__ == "__main__":
    main()
