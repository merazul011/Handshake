"""Phone mode: a small web server, so phones can send and receive files in the browser.

HTTP runs on top of TCP. Phones open the page by scanning a QR code,
because a browser can't listen for our UDP beacons.
"""

import html
import json
import os
import secrets
import threading
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler

from protocol import CHUNK, safe_filename, unique_path

WEB_PORT = 50180


def device_from_agent(agent):
    agent = agent or ""
    if "iPhone" in agent:
        return "iPhone"
    if "iPad" in agent:
        return "iPad"
    if "Android" in agent:
        return "Android phone"
    return "Browser"


class PhoneServer:
    def __init__(self, folder, laptop_name, progress=None, on_done=None, log=print):
        self.folder = folder
        self.laptop_name = laptop_name
        self.progress = progress or (lambda *a: None)
        self.on_done = on_done or (lambda *a: None)
        self.log = log
        self.token = secrets.token_urlsafe(6)
        self.shared = {}
        self.port = None
        self.httpd = None

    def start(self):
        handler = self._handler()
        for port in range(WEB_PORT, WEB_PORT + 10):
            try:
                self.httpd = ThreadingHTTPServer(("0.0.0.0", port), handler)
                self.port = port
                break
            except OSError:
                continue
        if not self.httpd:
            raise OSError("no free port for phone mode")
        self.httpd.daemon_threads = True
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        if self.httpd:
            self.httpd.shutdown()

    def url(self, ip):
        return f"http://{ip}:{self.port}/?k={self.token}"

    def share(self, paths):
        for p in paths:
            self.shared[secrets.token_hex(4)] = p

    def clear(self):
        self.shared.clear()

    def _handler(self):
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _query(self):
                q = urllib.parse.urlparse(self.path).query
                return {k: v[0] for k, v in urllib.parse.parse_qs(q).items()}

            def _allowed(self):
                if self._query().get("k") == server.token:
                    return True
                self._send(403, "text/html", b"<h3 style='font-family:sans-serif'>Scan the QR code again.</h3>")
                return False

            def _send(self, code, ctype, body):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _who(self):
                return device_from_agent(self.headers.get("User-Agent"))

            def do_GET(self):
                path = urllib.parse.urlparse(self.path).path
                if not self._allowed():
                    return
                if path == "/":
                    server.log(f"[TCP] HTTP page opened by {self._who()} ({self.client_address[0]})")
                    page = PAGE.replace("{{LAPTOP}}", html.escape(server.laptop_name))
                    self._send(200, "text/html; charset=utf-8", page.encode())
                elif path == "/files":
                    files = [{"id": i, "name": os.path.basename(p), "size": os.path.getsize(p)}
                             for i, p in server.shared.items() if os.path.isfile(p)]
                    self._send(200, "application/json", json.dumps(files).encode())
                elif path == "/get":
                    self._download(self._query().get("id"))
                else:
                    self._send(404, "text/plain", b"not found")

            def _download(self, file_id):
                p = server.shared.get(file_id)
                if not p or not os.path.isfile(p):
                    self._send(404, "text/plain", b"not found")
                    return
                name = os.path.basename(p)
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(os.path.getsize(p)))
                self.send_header("Content-Disposition",
                                 "attachment; filename*=UTF-8''" + urllib.parse.quote(name))
                self.end_headers()
                try:
                    with open(p, "rb") as f:
                        for block in iter(lambda: f.read(CHUNK), b""):
                            self.wfile.write(block)
                    server.log(f"[TCP] HTTP download by {self._who()}: {name}")
                except OSError:
                    pass

            def do_POST(self):
                if urllib.parse.urlparse(self.path).path != "/upload" or not self._allowed():
                    return
                who = self._who()
                name = safe_filename(self._query().get("name", "file"))
                size = int(self.headers.get("Content-Length", 0))
                final_path = unique_path(server.folder, name)
                part = final_path + ".part"
                done = 0
                try:
                    os.makedirs(server.folder, exist_ok=True)
                    with open(part, "wb") as out:
                        while done < size:
                            block = self.rfile.read(min(CHUNK, size - done))
                            if not block:
                                raise ConnectionError("phone disconnected")
                            out.write(block)
                            done += len(block)
                            server.progress(done, size, name)
                    os.replace(part, final_path)
                except (OSError, ConnectionError) as e:
                    if os.path.exists(part):
                        os.remove(part)
                    server.log(f"[TCP] HTTP upload from {who} stopped: {e}")
                    server.on_done([], who, False)
                    return
                server.log(f"[TCP] HTTP upload from {who}: {os.path.basename(final_path)}")
                server.on_done([final_path], who, True)
                self._send(200, "application/json", b'{"ok":true}')

        return Handler


PAGE = """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>Handshake</title>
<style>
:root{--bg:#0e0f13;--panel:#16181d;--raised:#1f222a;--line:#2a2e38;--text:#eceef2;--muted:#8a90a0;--accent:#ff6b4a;--good:#3ecf8e;--bad:#ff5c5c}
*{box-sizing:border-box;margin:0}
body{background:var(--bg);color:var(--text);font:16px/1.4 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;padding:24px 18px calc(24px + env(safe-area-inset-bottom))}
header{display:flex;align-items:center;gap:12px;margin-bottom:28px}
.logo{width:40px;height:40px;border-radius:11px;background:var(--accent);display:grid;place-items:center;font-weight:800;font-size:19px;color:#fff}
h1{font-size:21px}
.sub{color:var(--muted);font-size:13px}
.label{color:var(--muted);font-size:12px;font-weight:700;letter-spacing:.06em;margin:26px 0 10px}
.drop{display:flex;flex-direction:column;align-items:center;gap:10px;padding:34px 16px;border:2px dashed var(--line);border-radius:16px;background:var(--panel);cursor:pointer;-webkit-tap-highlight-color:transparent}
.drop:active{border-color:var(--accent);background:var(--raised)}
.circle{width:52px;height:52px;border-radius:50%;background:var(--raised);display:grid;place-items:center;color:var(--accent);font-size:26px;font-weight:700}
.drop b{font-size:17px}
input{display:none}
.item{background:var(--panel);border-radius:12px;padding:12px 14px;margin-bottom:8px}
.row{display:flex;justify-content:space-between;gap:12px;align-items:center}
.name{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.size{color:var(--muted);font-size:13px;flex:none}
.bar{height:6px;border-radius:3px;background:var(--raised);margin-top:9px;overflow:hidden}
.bar i{display:block;height:100%;width:0;background:var(--accent);transition:width .15s}
.done .bar i{background:var(--good)}
.fail .bar i{background:var(--bad)}
a.item{display:block;color:var(--text);text-decoration:none}
a.item:active{background:var(--raised)}
.get{color:var(--accent);font-size:14px;font-weight:600;flex:none}
.empty{color:var(--muted);font-size:14px;padding:14px;background:var(--panel);border-radius:12px}
</style></head>
<body>
<header><div class="logo">H</div><div><h1>Handshake</h1><div class="sub">Connected to {{LAPTOP}}</div></div></header>

<label class="drop"><input id="pick" type="file" multiple>
<div class="circle">&uarr;</div><b>Send to laptop</b><span class="sub">Photos, videos or any file</span></label>
<div id="up"></div>

<div class="label">FROM LAPTOP</div>
<div id="list"><div class="empty">Nothing shared yet</div></div>

<script>
const k = new URLSearchParams(location.search).get("k");
const size = n => { const u=["B","KB","MB","GB"]; let i=0; while(n>=1024&&i<3){n/=1024;i++} return (i?n.toFixed(1):n)+" "+u[i]; };
const esc = s => s.replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));

document.getElementById("pick").onchange = async e => {
  for (const f of [...e.target.files]) await upload(f);
  e.target.value = "";
};

function upload(file) {
  return new Promise(done => {
    const el = document.createElement("div");
    el.className = "item";
    el.innerHTML = `<div class="row"><span class="name">${esc(file.name)}</span><span class="size">${size(file.size)}</span></div><div class="bar"><i></i></div>`;
    document.getElementById("up").prepend(el);
    const bar = el.querySelector("i"), info = el.querySelector(".size");
    const x = new XMLHttpRequest();
    x.open("POST", `/upload?k=${k}&name=${encodeURIComponent(file.name)}`);
    x.upload.onprogress = p => { bar.style.width = (p.loaded / p.total * 100) + "%"; };
    x.onload = () => { const ok = x.status === 200; el.classList.add(ok ? "done" : "fail"); bar.style.width = "100%"; info.textContent = ok ? "Sent" : "Failed"; done(); };
    x.onerror = () => { el.classList.add("fail"); info.textContent = "Failed"; done(); };
    x.send(file);
  });
}

let last = "";
async function refresh() {
  try {
    const files = await (await fetch(`/files?k=${k}`)).json();
    const key = JSON.stringify(files);
    if (key !== last) {
      last = key;
      document.getElementById("list").innerHTML = files.length
        ? files.map(f => `<a class="item" href="/get?k=${k}&id=${f.id}" download><div class="row"><span class="name">${esc(f.name)}</span><span class="get">${size(f.size)} &darr;</span></div></a>`).join("")
        : `<div class="empty">Nothing shared yet</div>`;
    }
  } catch (e) {}
  setTimeout(refresh, 2000);
}
refresh();
</script>
</body></html>
"""
