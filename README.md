# Handshake: cross-platform file sharing over TCP & UDP

Handshake lets you send files between **Windows, macOS and Linux** computers on the same Wi-Fi. You don't need a USB stick, a messenger app, the internet or an account. It's like AirDrop, but for every computer.

- Devices **find each other automatically** with **UDP broadcast**
- Files are sent over **TCP**, so every byte arrives, in the right order
- Every file is **checked with a SHA-256 fingerprint**, so you know it isn't damaged
- The receiver must **accept** before anything is saved

Built for Computer Networks (003284-008), Assignment No. 4, Sejong University.

## Screenshots

**The app sending a file** (macOS)

![Handshake sending a file](screenshot-1-app.png)

**Windows finds the Mac automatically over UDP**

![Windows laptop showing the Mac under Nearby](screenshot-2-windows.png)

**Phone mode: an iPhone opened the page from the QR code**

![Activity log showing the iPhone connection](screenshot-3-phone.png)

### Wireshark proof

**UDP discovery:** a beacon every second to `255.255.255.255:50100`, with the `HANDSHAKE|...` message inside

![UDP beacons in Wireshark](screenshot-4-udp.png)

**TCP 3-way handshake:** SYN, SYN-ACK, ACK, then the offer, the accept and the file data

![TCP handshake in Wireshark](screenshot-5-tcp-handshake.png)

**Follow TCP Stream:** the offer (red), the accept (blue), then the JPEG data

![Follow TCP Stream](screenshot-6-tcp-stream.png)

**End of the transfer:** data segments, ACKs, and FIN from both sides

![TCP FIN in Wireshark](screenshot-7-tcp-fin.png)

---

## The problem

Moving a file from your laptop to a friend's laptop sitting right next to you is surprisingly annoying:
- AirDrop only works between Apple devices.
- Messenger apps make files smaller or limit the file size, and the file goes through the internet even though your friend is 1 meter away.
- USB sticks get lost and spread viruses.

Handshake sends the file **directly** over the local Wi-Fi, between any operating systems.

---

## How it works

```
 MERAZ (sender)                                   ALI (receiver)
      |                                                 |
      | --- UDP beacon "I'm here" (every 1 second) ---> |
      | <-- UDP beacon "I'm here" (every 1 second) ---- |   both see each other
      |                                                 |
      | <============ TCP 3-way handshake ============> |   SYN, SYN-ACK, ACK
      | ---- OFFER: report.pdf, 2.4 MB, fingerprint --> |   pop-up: "Accept?"
      | <--- ACCEPT ----------------------------------- |
      | ---- file bytes (64 KB pieces) ---------------> |   progress bar
      | <--- "report.pdf OK, fingerprint matches ✓" --- |
      | ---- FIN (close connection) ------------------> |
```

### Step 1: Discovery with UDP (port 50100)
Every device sends a small **beacon** to `255.255.255.255` (everyone on the network) once per second:
```
HANDSHAKE|a1b2c3d4|Ali-MacBook|50101|macOS
          (id)     (name)      (TCP port) (OS)
```
Every device also listens on UDP port 50100 and builds a **live list of nearby devices**. If a device is silent for 10 seconds, it is removed from the list (hotspots can delay broadcasts, so a shorter limit made devices flicker).

**Why UDP?** We don't know who is nearby yet, so we can't open a TCP connection to them. UDP can **broadcast** to everyone without a connection. If one beacon is lost, nothing breaks, because the next one comes 1 second later. Resending an old "I'm here" message (like TCP would) would be useless.

### Step 2: Offer and accept with TCP (port 50101)
The sender opens a TCP connection and sends an **offer**: the file names, sizes and fingerprints. The receiver sees a pop-up and chooses **Accept** or **Reject**.

### Step 3: Sending the file with TCP
The file is sent in 64 KB pieces. **TCP** makes sure that:
- lost pieces are **resent automatically**
- pieces arrive **in the right order**
- a fast sender doesn't flood a slow receiver (**flow control**)

**Why TCP?** A file must arrive **100% complete**. One missing byte can break a PDF, a photo or a ZIP.

### Step 4: Checking the fingerprint (SHA-256)
Before sending, the sender calculates the file's SHA-256 fingerprint. The receiver calculates it again from the bytes it received. If they match, the file is saved. If not, it is deleted and reported as damaged.

### Message framing (an important TCP detail)
TCP is a **byte stream** with no message borders. Handshake uses two simple rules:
1. **Control messages** (offer, accept, file_ok) are one JSON line ending with `\n`.
2. **File data** is raw bytes. The receiver reads **exactly** the number of bytes given in the offer (length-prefixed framing), so it always knows where one file ends and the next begins.

### Messages

| Direction | Protocol | Message |
|---|---|---|
| everyone → everyone | UDP | `HANDSHAKE\|id\|name\|tcp_port\|os` |
| sender → receiver | TCP | `{"type":"offer","from":"Meraz","files":[{"name":"a.pdf","size":2400000,"sha256":"9f2a…"}]}` |
| receiver → sender | TCP | `{"type":"accept"}` or `{"type":"reject"}` |
| sender → receiver | TCP | raw file bytes |
| receiver → sender | TCP | `{"type":"file_ok","name":"a.pdf","ok":true}` (one per file) |

---

## Safety features
- **Ask first:** nothing is saved until the receiver clicks Accept.
- **Safe file names:** a name like `../../system/evil.txt` is cut down to `evil.txt`, so files can never be written outside the download folder.
- **No overwriting:** if `report.pdf` exists, the new one becomes `report (1).pdf`.
- **Damaged files are deleted** when the fingerprint doesn't match.
- **Half-finished files are deleted** if the connection breaks.

---

## How to run

You only need **Python 3.8 or newer**. No extra packages are required. It works on Windows, macOS and Linux.

### Window app (easiest)
Run this on **both** computers:
```bash
python handshake.py
```
1. Wait 1–2 seconds until the other computer appears under **Nearby**.
2. Click it, then click **Choose files**.
3. The other person clicks **Accept** in the pop-up.
4. Received files go into the **Handshake Received** folder in your home folder. Click **Received files →** to open it.

The **Activity** box shows what UDP (blue) and TCP (orange) are doing, which is useful during a demo.

### Phone mode (iPhone and Android)
Phones can't run the Python app, so the laptop also runs a small web page.
1. Click **Connect phone** in the top bar. A QR code appears.
2. Scan it with the phone camera. The Handshake page opens in the browser, with no app to install.
3. **Send to laptop:** tap the big button and pick photos or files. They land in the Received folder.
4. **From laptop:** click **Add files** in the QR window, and they appear on the phone to download.

Phone and laptop must be on the same Wi-Fi or hotspot.

**Why a QR code instead of UDP?** A web browser is not allowed to listen for UDP broadcasts, so the phone can't find the laptop by itself. The QR code gives it the laptop's IP address and port instead. The page and the files then travel over **HTTP, which runs on top of TCP**. The link also contains a random key, so only people who scanned the code can use it.

### Open it like a normal Mac app
Run this once in the handshake folder:
```bash
python3 make_app.py
```
It creates **Handshake.app** in your Applications folder, with its own icon. After that, open it from Launchpad or Spotlight. Keep the handshake folder in the same place, because the app runs the code from there.

### Terminal commands
```bash
python handshake.py receive                    # wait for files (asks before accepting)
python handshake.py receive --auto-accept      # accept everything
python handshake.py devices                    # list nearby devices
python handshake.py send photo.jpg             # send to a nearby device (choose from a list)
python handshake.py send a.pdf b.zip --to Ali  # send to the device whose name contains "Ali"
python handshake.py send a.pdf --to 192.168.0.12   # skip discovery, use the IP directly
```
Options (they can go before or after the command): `--name "My Laptop"`, `--port 50101`, `--dir <folder>`.

On macOS/Linux you may need to type `python3` instead of `python`.

### Testing alone on one computer
Run two copies with different TCP ports:
```bash
python handshake.py receive --name Test1 --port 50101 --dir test1
python handshake.py send somefile.txt --to Test1
```

### Troubleshooting
- **No devices appear:** many campus Wi-Fi networks block broadcast and device-to-device traffic. Turn on a **phone hotspot** and connect both laptops to it. You can also send directly with `--to <IP>` (the IP is shown at the top of the window).
- **Firewall pop-up (Windows/macOS):** click **Allow**, so ports 50100 (UDP) and 50101 (TCP) can receive traffic.
- **"Port is busy":** Handshake is already open. Close it, or start with `--port 50102`.
- **"tkinter is not installed"** (Mac Homebrew / Linux): `brew install python-tk` or `sudo apt install python3-tk`. The terminal commands still work.

---

## Demo: see the protocols in Wireshark

1. Start Wireshark on the receiving laptop and capture on the Wi-Fi interface.
2. Filter `udp.port == 50100`: you'll see beacons every second to `255.255.255.255`. Open one and point out the **8-byte UDP header** and the payload `HANDSHAKE|...`.
3. Filter `tcp.port == 50101` and send a file. You'll see:
   - the **3-way handshake** (SYN → SYN/ACK → ACK), which is where the app's name comes from
   - the JSON **offer**, then the **accept**
   - many full-size TCP segments carrying the file, with **ACKs** coming back
   - the **window size** field (flow control)
   - **FIN** packets at the end
4. Right-click → *Follow → TCP Stream* to read the offer and the replies as text.
5. Optional: *Statistics → TCP Stream Graphs → Throughput* shows the transfer speed.

---

## Files

| File | What it does |
|---|---|
| `handshake.py` | Starts the app, plus the terminal commands |
| `ui.py` | The window (tkinter) |
| `phone.py` | Phone mode: web server (HTTP over TCP) and the phone page |
| `qr.py` | Draws the QR code (written by hand, no extra packages) |
| `make_app.py` | Makes a clickable Handshake.app on macOS |
| `core.py` | Networking engine: `Discovery` (UDP), `Receiver` (TCP server), `send_files` (TCP client) |
| `protocol.py` | Ports, beacon format, JSON-line helpers, SHA-256, safe file names |

---

## Testing done

### On real devices
- **macOS ↔ Windows:** my MacBook and a friend's Windows laptop found each other automatically over UDP on a phone hotspot.
- **File transfer (macOS):** a photo was sent and received, with "SHA-256 match" on the receiving side.
- **Phone mode:** an iPhone scanned the QR code, opened the page and received a file shared from the laptop.
- **Wireshark:** I captured the UDP beacons to `255.255.255.255:50100`, the TCP 3-way handshake (SYN, SYN-ACK, ACK), the offer and accept messages with *Follow TCP Stream*, the data segments with ACKs, and the FIN packets at the end.

### Automated tests
- Discovery: two receivers were found automatically by a third device over UDP.
- A 24 MB file plus two small files were sent, and the received file was **byte-for-byte identical** (checked with `cmp`).
- A duplicate name was saved as `note (1).txt`.
- Rejected offer: the sender is told "the other person said no".
- Dangerous name `../../etc/evil.txt`: saved only as `evil.txt` inside the download folder.
- Wrong fingerprint: the file was deleted and reported as damaged.
- Sender disconnected halfway: the half file was deleted and the receiver kept running.

---

## Development process

I built Handshake using Agentic AI (Claude) as a development partner, as the assignment asks.

- **Idea and direction:** I chose to build a cross-platform file sharing app and named it *Handshake*, after the TCP 3-way handshake.
- **Building step by step:** I worked with the AI to plan the protocol (UDP for discovery, TCP for files) and to write and improve the code. I checked each version by running it myself.
- **Testing on real devices:** I tested on my MacBook, a friend's Windows laptop and my iPhone, and captured the traffic in Wireshark.
- **Improving it:** from my testing, I asked for changes: a more modern design, a real Mac app instead of using Terminal, phone support with a QR code, and fixes for problems I found on a hotspot network.

### What I learned
- Discovery fits UDP: no connection is needed, and a lost beacon doesn't matter.
- Files need TCP: every byte must arrive, in the right order.
- TCP is a byte stream, so an app needs its own message framing.
- Real networks are not perfect: campus Wi-Fi can block broadcasts, and firewalls can block incoming connections.

## Ideas for the future
- Send whole folders
- Pause and resume big transfers
- Encryption (TLS) so nobody on the Wi-Fi can read the files
