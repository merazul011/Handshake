"""Creates Handshake.app so the app can be opened without Terminal (macOS).

Run once from this folder:  python3 make_app.py
Keep this folder where it is afterwards; the app runs the code from here.
"""

import os
import plistlib
import shlex
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))


def write_png(path, size=1024):
    bg, white = (255, 107, 74), (255, 255, 255)
    pad, radius = size * 0.1, size * 0.18
    lo, hi = pad, size - pad
    # the letter H
    bar_w, bar_h = size * 0.11, size * 0.44
    top = size / 2 - bar_h / 2
    left_x, right_x = size * 0.33, size * 0.67 - bar_w
    mid_y = size / 2 - size * 0.045

    def inside_rounded(x, y):
        if not (lo <= x <= hi and lo <= y <= hi):
            return False
        cx = min(max(x, lo + radius), hi - radius)
        cy = min(max(y, lo + radius), hi - radius)
        return (x - cx) ** 2 + (y - cy) ** 2 <= radius ** 2

    def in_h(x, y):
        if top <= y <= top + bar_h:
            if left_x <= x <= left_x + bar_w or right_x <= x <= right_x + bar_w:
                return True
            if left_x <= x <= right_x + bar_w and mid_y <= y <= mid_y + size * 0.09:
                return True
        return False

    rows = bytearray()
    for y in range(size):
        rows.append(0)
        for x in range(size):
            if not inside_rounded(x, y):
                rows += b"\x00\x00\x00\x00"
            else:
                rows += bytes(white if in_h(x, y) else bg) + b"\xff"

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")
        f.write(chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)))
        f.write(chunk(b"IDAT", zlib.compress(bytes(rows), 9)))
        f.write(chunk(b"IEND", b""))


def make_icns(png, out):
    tmp = tempfile.mkdtemp()
    iconset = os.path.join(tmp, "icon.iconset")
    os.makedirs(iconset)
    for s in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            name = f"icon_{s}x{s}{'@2x' if scale == 2 else ''}.png"
            subprocess.run(["sips", "-z", str(s * scale), str(s * scale), png,
                            "--out", os.path.join(iconset, name)], check=True, capture_output=True)
    subprocess.run(["iconutil", "-c", "icns", iconset, "-o", out], check=True)
    shutil.rmtree(tmp)


def main():
    if sys.platform != "darwin":
        print("This script is for macOS.")
        return
    try:
        import tkinter  # noqa: F401
    except ImportError:
        print("This Python has no tkinter, so the app window can't open.")
        return

    apps = "/Applications" if os.access("/Applications", os.W_OK) else os.path.expanduser("~/Applications")
    os.makedirs(apps, exist_ok=True)
    app = os.path.join(apps, "Handshake.app")
    if os.path.exists(app):
        shutil.rmtree(app)
    macos = os.path.join(app, "Contents", "MacOS")
    res = os.path.join(app, "Contents", "Resources")
    os.makedirs(macos)
    os.makedirs(res)

    print("Drawing icon...")
    png = os.path.join(tempfile.mkdtemp(), "icon.png")
    write_png(png)
    make_icns(png, os.path.join(res, "icon.icns"))

    launcher = os.path.join(macos, "Handshake")
    with open(launcher, "w") as f:
        f.write("#!/bin/bash\n")
        f.write(f"cd {shlex.quote(HERE)} || exit 1\n")
        f.write(f'exec {shlex.quote(sys.executable)} handshake.py >> "$HOME/Library/Logs/Handshake.log" 2>&1\n')
    os.chmod(launcher, 0o755)

    with open(os.path.join(app, "Contents", "Info.plist"), "wb") as f:
        plistlib.dump({
            "CFBundleName": "Handshake",
            "CFBundleDisplayName": "Handshake",
            "CFBundleIdentifier": "local.handshake.app",
            "CFBundleExecutable": "Handshake",
            "CFBundleIconFile": "icon",
            "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0",
            "NSHighResolutionCapable": True,
        }, f)

    subprocess.run(["touch", app])
    print(f"Done: {app}")
    print("Open it from Launchpad or the Applications folder.")
    subprocess.run(["open", "-R", app])


if __name__ == "__main__":
    main()
