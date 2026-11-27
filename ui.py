import hashlib
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, font as tkfont

from core import Discovery, Receiver, send_files
from phone import PhoneServer
import qr
from protocol import UDP_PORT, human_size, local_ip

BG = "#0e0f13"
PANEL = "#16181d"
RAISED = "#1f222a"
LINE = "#2a2e38"
TEXT = "#eceef2"
MUTED = "#8a90a0"
DIM = "#565c69"
ACCENT = "#ff6b4a"
ACCENT_HI = "#ff8467"
GOOD = "#3ecf8e"
BAD = "#ff5c5c"
UDP_C = "#7aa2ff"
TCP_C = "#ffb454"
AVATARS = ["#ff6b4a", "#7aa2ff", "#3ecf8e", "#ffb454", "#c084fc", "#f472b6"]


def rounded(c, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return c.create_polygon(pts, smooth=True, **kw)


def blend(a, b, t):
    a = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{int(x + (y - x) * t):02x}" for x, y in zip(a, b))


def avatar_color(key):
    return AVATARS[int(hashlib.md5(key.encode()).hexdigest(), 16) % len(AVATARS)]


def shorten(text, n):
    return text if len(text) <= n else text[:n - 1] + "…"


def open_folder(path):
    os.makedirs(path, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


class Button(tk.Canvas):
    # Canvas instead of tk.Button, because macOS ignores button colours
    def __init__(self, parent, text, command, font, bg=ACCENT, hover=ACCENT_HI,
                 fg="white", width=130, height=40, parent_bg=PANEL):
        super().__init__(parent, width=width, height=height, bg=parent_bg,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.bg, self.hover, self.command = bg, hover, command
        self.shape = rounded(self, 1, 1, width - 1, height - 1, 12, fill=bg, outline="")
        self.create_text(width / 2, height / 2, text=text, fill=fg, font=font)
        self.bind("<Enter>", lambda e: self.itemconfig(self.shape, fill=self.hover))
        self.bind("<Leave>", lambda e: self.itemconfig(self.shape, fill=self.bg))
        self.bind("<ButtonRelease-1>", lambda e: self.command())


class App:
    def __init__(self, args):
        self.args = args
        self.events = queue.Queue()
        self.peers = []
        self.selected = None
        self.sending = False
        self.drop_hover = False
        self.phase = 0
        self.t_start = 0

        self.root = tk.Tk()
        self.root.title("Handshake")
        self.root.geometry("960x640")
        self.root.minsize(840, 560)
        self.root.configure(bg=BG)

        fams = set(tkfont.families(self.root))
        sans = next((f for f in ("SF Pro Display", "Helvetica Neue", "Segoe UI", "Inter")
                     if f in fams), "Helvetica")
        mono = next((f for f in ("SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono")
                     if f in fams), "Courier")
        self.f = {
            "title": (sans, 21, "bold"), "big": (sans, 18, "bold"),
            "body": (sans, 13), "bold": (sans, 13, "bold"), "small": (sans, 11),
            "tiny": (sans, 10, "bold"), "mono": (mono, 11), "logo": (sans, 16, "bold"),
        }

        self.receiver = Receiver(args.port, args.dir, self.ask, self.recv_progress,
                                 self.received, log=self.log)
        try:
            self.receiver.start()
        except OSError:
            messagebox.showerror("Handshake", f"Port {args.port} is already in use.\n"
                                 "Close the other Handshake window and try again.")
            self.root.destroy()
            raise SystemExit(1)
        self.disc = Discovery(args.name, args.port, log=self.log)
        self.disc.start()
        self.phone = PhoneServer(args.dir, args.name, self.recv_progress, self.received, log=self.log)
        try:
            self.phone.start()
        except OSError:
            self.phone = None
        self.phone_win = None

        self.build()
        self.render_peers()
        self.idle()
        self.refresh_peers()
        self.animate()
        self.poll()
        self.root.protocol("WM_DELETE_WINDOW", self.close)

    # ---------- layout ----------
    def build(self):
        f = self.f
        head = tk.Frame(self.root, bg=BG)
        head.pack(fill="x", padx=28, pady=(20, 16))
        logo = tk.Canvas(head, width=34, height=34, bg=BG, highlightthickness=0)
        logo.pack(side="left")
        rounded(logo, 0, 0, 34, 34, 10, fill=ACCENT, outline="")
        logo.create_text(17, 17, text="H", fill="white", font=f["logo"])
        tk.Label(head, text="Handshake", bg=BG, fg=TEXT, font=f["title"]).pack(side="left", padx=12)
        tk.Label(head, text=f"{self.args.name}  ·  {local_ip()}", bg=RAISED, fg=MUTED,
                 font=f["small"], padx=12, pady=6).pack(side="right")
        if self.phone:
            Button(head, "Connect phone", self.show_phone, f["small"], bg=RAISED, hover=LINE,
                   fg=TEXT, width=128, height=32, parent_bg=BG).pack(side="right", padx=10)
        tk.Frame(self.root, bg=LINE, height=1).pack(fill="x")

        body = tk.Frame(self.root, bg=BG)
        body.pack(fill="both", expand=True, padx=28, pady=22)

        left = tk.Frame(body, bg=BG, width=260)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        top = tk.Frame(left, bg=BG)
        top.pack(fill="x")
        tk.Label(top, text="NEARBY", bg=BG, fg=MUTED, font=f["tiny"]).pack(side="left")
        self.count = tk.Label(top, text="", bg=BG, fg=DIM, font=f["tiny"])
        self.count.pack(side="right")
        folder = tk.Label(left, text="Received files  →", bg=BG, fg=MUTED,
                          font=f["small"], cursor="hand2")
        folder.pack(side="bottom", anchor="w")
        folder.bind("<Button-1>", lambda e: open_folder(self.args.dir))
        folder.bind("<Enter>", lambda e: folder.config(fg=TEXT))
        folder.bind("<Leave>", lambda e: folder.config(fg=MUTED))
        self.list = tk.Frame(left, bg=BG)
        self.list.pack(fill="both", expand=True, pady=(12, 0))
        self.radar = tk.Canvas(left, width=240, height=210, bg=BG, highlightthickness=0)

        right = tk.Frame(body, bg=BG)
        right.pack(side="left", fill="both", expand=True, padx=(26, 0))

        card = tk.Frame(right, bg=PANEL)
        card.pack(fill="x")
        tk.Label(card, text="SEND TO", bg=PANEL, fg=MUTED, font=f["tiny"]).pack(anchor="w", padx=22, pady=(18, 0))
        self.target = tk.Label(card, text="", bg=PANEL, font=f["big"])
        self.target.pack(anchor="w", padx=22, pady=(2, 12))
        self.drop = tk.Canvas(card, height=140, bg=PANEL, highlightthickness=0)
        self.drop.pack(fill="x", padx=22, pady=(0, 22))
        self.drop.bind("<Configure>", lambda e: self.draw_drop())
        self.drop.bind("<Enter>", lambda e: self.set_drop_hover(True))
        self.drop.bind("<Leave>", lambda e: self.set_drop_hover(False))
        self.drop.bind("<ButtonRelease-1>", lambda e: self.choose_files())

        tcard = tk.Frame(right, bg=PANEL)
        tcard.pack(fill="x", pady=(14, 0))
        self.t_title = tk.Label(tcard, text="", bg=PANEL, font=f["bold"], anchor="w")
        self.t_title.pack(fill="x", padx=22, pady=(16, 2))
        self.t_detail = tk.Label(tcard, text="", bg=PANEL, fg=MUTED, font=f["small"], anchor="w")
        self.t_detail.pack(fill="x", padx=22)
        self.bar = tk.Canvas(tcard, height=8, bg=PANEL, highlightthickness=0)
        self.bar.pack(fill="x", padx=22, pady=(12, 18))
        self.bar.bind("<Configure>", lambda e: self.draw_bar(self.bar_frac, self.bar_color))
        self.bar_frac, self.bar_color = 0, ACCENT

        ahead = tk.Frame(right, bg=BG)
        ahead.pack(fill="x", pady=(18, 8))
        tk.Label(ahead, text="ACTIVITY", bg=BG, fg=MUTED, font=f["tiny"]).pack(side="left")
        tk.Label(ahead, text="TCP", bg=BG, fg=TCP_C, font=f["tiny"]).pack(side="right")
        tk.Label(ahead, text="UDP", bg=BG, fg=UDP_C, font=f["tiny"]).pack(side="right", padx=10)
        self.logbox = tk.Text(right, bg=PANEL, fg=MUTED, font=f["mono"], bd=0, height=7,
                              highlightthickness=0, padx=16, pady=12, wrap="word")
        self.logbox.pack(fill="both", expand=True)
        self.logbox.tag_config("udp", foreground=UDP_C)
        self.logbox.tag_config("tcp", foreground=TCP_C)
        self.logbox.tag_config("time", foreground=DIM)
        self.logbox.config(state="disabled")

    # ---------- devices ----------
    def refresh_peers(self):
        peers = self.disc.list_peers()
        key = lambda ps: [(p["id"], p["name"], p["ip"]) for p in ps]
        if key(peers) != key(self.peers):
            self.peers = peers
            if self.selected not in {p["id"] for p in peers}:
                self.selected = peers[0]["id"] if len(peers) == 1 else None
            self.render_peers()
        self.root.after(1000, self.refresh_peers)

    def render_peers(self):
        for w in self.list.winfo_children():
            w.destroy()
        self.count.config(text=str(len(self.peers)) if self.peers else "")
        if not self.peers:
            self.radar.pack(in_=self.list, pady=24)
        else:
            self.radar.pack_forget()
            for p in self.peers:
                self.peer_row(p)
        self.update_target()

    def peer_row(self, p):
        sel = p["id"] == self.selected
        bg = RAISED if sel else BG
        row = tk.Frame(self.list, bg=bg, cursor="hand2")
        row.pack(fill="x", pady=2)
        edge = tk.Frame(row, bg=ACCENT if sel else bg, width=3)
        edge.pack(side="left", fill="y")
        av = tk.Canvas(row, width=36, height=36, bg=bg, highlightthickness=0)
        av.pack(side="left", padx=12, pady=9)
        av.create_oval(1, 1, 35, 35, fill=avatar_color(p["id"]), outline="")
        av.create_text(18, 18, text=p["name"][:1].upper(), fill="white", font=self.f["bold"])
        txt = tk.Frame(row, bg=bg)
        txt.pack(side="left", fill="x")
        name = tk.Label(txt, text=shorten(p["name"], 22), bg=bg, fg=TEXT, font=self.f["bold"])
        name.pack(anchor="w")
        sub = tk.Label(txt, text=f"{p['os']}  ·  {p['ip']}", bg=bg, fg=MUTED, font=self.f["small"])
        sub.pack(anchor="w")

        parts = (row, av, txt, name, sub)

        def paint(color):
            for w in parts:
                w.config(bg=color)
            if not sel:
                edge.config(bg=color)

        for w in parts + (edge,):
            w.bind("<Button-1>", lambda e, pid=p["id"]: self.select(pid))
            if not sel:
                w.bind("<Enter>", lambda e: paint(PANEL))
                w.bind("<Leave>", lambda e: paint(BG))

    def select(self, pid):
        self.selected = pid
        self.render_peers()

    def current_peer(self):
        return next((p for p in self.peers if p["id"] == self.selected), None)

    def update_target(self):
        p = self.current_peer()
        if p:
            self.target.config(text=p["name"], fg=TEXT)
        else:
            self.target.config(text="Choose a device", fg=DIM)
        self.draw_drop()

    # ---------- send area ----------
    def set_drop_hover(self, on):
        self.drop_hover = on
        self.draw_drop()

    def draw_drop(self):
        c = self.drop
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 10:
            return
        ready = self.current_peer() is not None and not self.sending
        hot = ready and self.drop_hover
        c.config(cursor="hand2" if ready else "")
        if hot:
            rounded(c, 2, 2, w - 2, h - 2, 14, fill=RAISED, outline="")
        c.create_rectangle(2, 2, w - 2, h - 2, outline=ACCENT if hot else LINE, dash=(6, 4), width=2)
        cx, cy = w / 2, h / 2 - 14
        c.create_oval(cx - 22, cy - 22, cx + 22, cy + 22, fill=RAISED if not hot else LINE, outline="")
        c.create_line(cx, cy + 9, cx, cy - 9, fill=ACCENT if ready else DIM, width=3,
                      arrow="last", arrowshape=(9, 10, 5), capstyle="round")
        if self.sending:
            label = "Sending…"
        elif ready:
            label = "Choose files"
        else:
            label = "Pick a device on the left"
        c.create_text(cx, cy + 42, text=label, fill=TEXT if ready else DIM, font=self.f["bold"])

    def choose_files(self):
        peer = self.current_peer()
        if not peer or self.sending:
            return
        paths = filedialog.askopenfilenames(parent=self.root, title=f"Send to {peer['name']}")
        if not paths:
            return
        self.sending = True
        self.draw_drop()
        total = sum(os.path.getsize(p) for p in paths)
        self.show(f"Waiting for {peer['name']}…", f"{len(paths)} file(s) · {human_size(total)}", 0)

        def work():
            try:
                r = send_files(peer["ip"], peer["port"], list(paths), self.args.name,
                               lambda d, t, n: self.events.put(("progress", "Sending", n, d, t)),
                               log=self.log)
            except OSError as e:
                r = {"error": str(e)}
            self.events.put(("sent", peer["name"], len(paths), r))

        threading.Thread(target=work, daemon=True).start()

    # ---------- transfer card ----------
    def show(self, title, detail, frac, color=ACCENT, title_fg=TEXT):
        self.t_title.config(text=title, fg=title_fg)
        self.t_detail.config(text=detail)
        self.draw_bar(frac, color)

    def idle(self):
        self.show("No transfers yet", "Files you send or receive will show up here", 0, title_fg=MUTED)

    def draw_bar(self, frac, color):
        self.bar_frac, self.bar_color = frac, color
        c = self.bar
        c.delete("all")
        w = c.winfo_width()
        if w < 10:
            return
        rounded(c, 0, 0, w, 8, 4, fill=RAISED, outline="")
        if frac > 0:
            rounded(c, 0, 0, max(8, w * frac), 8, 4, fill=color, outline="")

    def on_progress(self, verb, name, done, total):
        if done <= 64 * 1024 or not self.t_start:
            self.t_start = time.time()
        speed = done / max(time.time() - self.t_start, 0.001)
        self.show(f"{verb} {shorten(name, 40)}",
                  f"{human_size(done)} of {human_size(total)}  ·  {human_size(speed)}/s",
                  done / total if total else 1)

    def on_sent(self, name, count, r):
        self.sending = False
        self.t_start = 0
        self.draw_drop()
        if "error" in r:
            hint = r["error"]
            if "timed out" in hint or "refused" in hint:
                hint = "Their firewall may be blocking it. Allow Python on their computer."
            self.show(f"Couldn't reach {name}", hint, 0, title_fg=BAD)
        elif not r["accepted"]:
            self.show(f"{name} declined", "Nothing was sent", 0, title_fg=BAD)
        elif r["ok"]:
            secs = r["seconds"]
            took = f"{secs:.1f}s" if secs >= 0.1 else "under 0.1s"
            self.show(f"Sent to {name}  ✓", f"{count} file(s) · {human_size(r['bytes'])} · {took}",
                      1, GOOD, GOOD)
        else:
            self.show("Some files were damaged", "Please send them again", 1, BAD, BAD)

    def on_received(self, saved, sender, ok):
        self.t_start = 0
        if saved and ok:
            names = ", ".join(os.path.basename(p) for p in saved)
            self.show(f"Received from {sender}  ✓", shorten(names, 70), 1, GOOD, GOOD)
        elif saved:
            self.show(f"Received {len(saved)} file(s) from {sender}", "Some files failed", 1, BAD, BAD)
        else:
            self.show("Transfer stopped", f"Nothing was saved from {sender}", 0, title_fg=BAD)

    # ---------- incoming request ----------
    def ask(self, offer, ip):
        answer, done = {"ok": False}, threading.Event()
        self.events.put(("ask", offer, ip, answer, done))
        done.wait(110)
        return answer["ok"]

    def show_request(self, offer, ip, answer, done):
        f = self.f
        d = tk.Toplevel(self.root, bg=PANEL)
        d.title("Incoming files")
        d.resizable(False, False)
        d.transient(self.root)

        def finish(ok):
            if done.is_set():
                return
            answer["ok"] = ok
            done.set()
            d.destroy()
            if ok:
                self.t_start = 0
                self.show(f"Receiving from {offer['from']}…", "", 0)

        box = tk.Frame(d, bg=PANEL)
        box.pack(padx=30, pady=26)
        who = tk.Frame(box, bg=PANEL)
        who.pack(fill="x")
        av = tk.Canvas(who, width=44, height=44, bg=PANEL, highlightthickness=0)
        av.pack(side="left")
        av.create_oval(1, 1, 43, 43, fill=avatar_color(offer["from"]), outline="")
        av.create_text(22, 22, text=offer["from"][:1].upper(), fill="white", font=f["big"])
        info = tk.Frame(who, bg=PANEL)
        info.pack(side="left", padx=14)
        files = offer["files"]
        total = sum(x["size"] for x in files)
        tk.Label(info, text=offer["from"], bg=PANEL, fg=TEXT, font=f["big"]).pack(anchor="w")
        tk.Label(info, text=f"wants to send you {len(files)} file(s) · {human_size(total)}",
                 bg=PANEL, fg=MUTED, font=f["small"]).pack(anchor="w")

        lst = tk.Frame(box, bg=RAISED)
        lst.pack(fill="x", pady=18)
        for x in files[:5]:
            r = tk.Frame(lst, bg=RAISED)
            r.pack(fill="x", padx=14, pady=4)
            tk.Label(r, text=shorten(x["name"], 34), bg=RAISED, fg=TEXT, font=f["body"]).pack(side="left")
            tk.Label(r, text=human_size(x["size"]), bg=RAISED, fg=MUTED, font=f["small"]).pack(side="right", padx=(16, 0))
        if len(files) > 5:
            tk.Label(lst, text=f"+ {len(files) - 5} more", bg=RAISED, fg=MUTED,
                     font=f["small"]).pack(anchor="w", padx=14, pady=(0, 6))

        btns = tk.Frame(box, bg=PANEL)
        btns.pack(fill="x")
        Button(btns, "Accept", lambda: finish(True), f["bold"]).pack(side="right")
        Button(btns, "Decline", lambda: finish(False), f["bold"], bg=RAISED, hover=LINE,
               fg=TEXT).pack(side="right", padx=10)

        d.protocol("WM_DELETE_WINDOW", lambda: finish(False))
        d.after(100000, lambda: finish(False))
        d.update_idletasks()
        x = self.root.winfo_rootx() + (self.root.winfo_width() - d.winfo_width()) // 2
        y = self.root.winfo_rooty() + (self.root.winfo_height() - d.winfo_height()) // 3
        d.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.root.deiconify()
        d.lift()
        d.focus_force()
        self.root.bell()

    # ---------- phone ----------
    def show_phone(self):
        if self.phone_win and self.phone_win.winfo_exists():
            self.phone_win.lift()
            return
        f = self.f
        d = self.phone_win = tk.Toplevel(self.root, bg=PANEL)
        d.title("Connect phone")
        d.resizable(False, False)
        d.transient(self.root)
        box = tk.Frame(d, bg=PANEL)
        box.pack(padx=32, pady=26)

        url = self.phone.url(local_ip())
        matrix = qr.make(url)
        n, quiet = len(matrix), 3
        cell = max(4, 240 // (n + quiet * 2))
        side = (n + quiet * 2) * cell
        c = tk.Canvas(box, width=side, height=side, bg="white", highlightthickness=0)
        c.pack()
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    x0, y0 = (x + quiet) * cell, (y + quiet) * cell
                    c.create_rectangle(x0, y0, x0 + cell, y0 + cell, fill="black", width=0)

        tk.Label(box, text="Scan with your phone camera", bg=PANEL, fg=TEXT,
                 font=f["bold"]).pack(pady=(18, 2))
        tk.Label(box, text="Phone and laptop must be on the same Wi-Fi", bg=PANEL, fg=MUTED,
                 font=f["small"]).pack()
        tk.Label(box, text=url, bg=PANEL, fg=DIM, font=f["mono"]).pack(pady=(6, 0))

        tk.Frame(box, bg=LINE, height=1).pack(fill="x", pady=20)
        row = tk.Frame(box, bg=PANEL)
        row.pack(fill="x")
        tk.Label(row, text="SHARED WITH PHONE", bg=PANEL, fg=MUTED, font=f["tiny"]).pack(side="left")
        shared = tk.Label(box, text="", bg=PANEL, fg=TEXT, font=f["small"], justify="left", anchor="w")
        shared.pack(fill="x", pady=(8, 14))

        def update():
            names = [os.path.basename(p) for p in self.phone.shared.values()]
            shared.config(text="\n".join(shorten(x, 40) for x in names[:6]) +
                          (f"\n+ {len(names) - 6} more" if len(names) > 6 else "")
                          if names else "Nothing yet", fg=TEXT if names else DIM)

        def add():
            paths = filedialog.askopenfilenames(parent=d, title="Share with phone")
            if paths:
                self.phone.share(paths)
                self.log(f"[TCP] Shared {len(paths)} file(s) with phone")
                update()

        def clear():
            self.phone.clear()
            update()

        btns = tk.Frame(box, bg=PANEL)
        btns.pack(fill="x")
        Button(btns, "Add files", add, f["bold"], width=120).pack(side="right")
        Button(btns, "Clear", clear, f["bold"], bg=RAISED, hover=LINE, fg=TEXT,
               width=90).pack(side="right", padx=10)
        update()

    # ---------- activity log ----------
    def log(self, text):
        self.events.put(("log", time.strftime("%H:%M:%S"), text))

    def write_log(self, stamp, text):
        tag = "udp" if text.startswith("[UDP]") else "tcp" if text.startswith("[TCP]") else None
        self.logbox.config(state="normal")
        self.logbox.insert("end", stamp + "  ", ("time",))
        if tag:
            self.logbox.insert("end", tag.upper() + "  ", (tag,))
            text = text[6:]
        self.logbox.insert("end", text + "\n")
        self.logbox.config(state="disabled")
        self.logbox.see("end")

    # ---------- radar animation ----------
    def animate(self):
        if self.radar.winfo_ismapped():
            c = self.radar
            c.delete("all")
            cx, cy = 120, 88
            self.phase = (self.phase + 1) % 90
            for k in range(3):
                t = ((self.phase + k * 30) % 90) / 90
                r = 10 + t * 70
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=blend(ACCENT, BG, t), width=2)
            c.create_oval(cx - 8, cy - 8, cx + 8, cy + 8, fill=ACCENT, outline="")
            c.create_text(cx, 185, text="Looking for devices…", fill=MUTED, font=self.f["small"])
        self.root.after(33, self.animate)

    # ---------- event loop ----------
    def poll(self):
        try:
            while True:
                e = self.events.get_nowait()
                kind = e[0]
                if kind == "log":
                    self.write_log(e[1], e[2])
                elif kind == "ask":
                    self.show_request(*e[1:])
                elif kind == "progress":
                    self.on_progress(*e[1:])
                elif kind == "sent":
                    self.on_sent(*e[1:])
                elif kind == "received":
                    self.on_received(*e[1:])
        except queue.Empty:
            pass
        self.root.after(40, self.poll)

    def recv_progress(self, done, total, name):
        self.events.put(("progress", "Receiving", name, done, total))

    def received(self, saved, sender, ok):
        self.events.put(("received", saved, sender, ok))

    def close(self):
        if self.phone:
            self.phone.stop()
        self.disc.stop()
        self.receiver.close()
        self.root.destroy()

    def run(self):
        self.log(f"[UDP] Broadcasting on port {UDP_PORT}")
        self.log(f"[TCP] Listening on port {self.args.port}")
        self.root.mainloop()


def run_gui(args):
    App(args).run()
