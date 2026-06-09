# Senden

A no-bullshit, console-based P2P chat and voice call app. No servers, no accounts, no Electron, no browser. Just two terminals talking directly to each other.

You open it, your friend opens it, you connect by IP, and you talk. Text and voice. That's it.

---

## Why

Every chat app these days wants you to sign up, install something 400MB, give it your phone number, and agree to seventeen pages of terms. This does none of that. It's a single Python file. You run it, you connect, you're done.

It works over LAN or the internet. If you're on the same network it just works. If you're not, you open two ports on your router (or run admin mode on a machine with a public IP) and it still just works.

---

## What it does

- **Text messaging** — real-time, instant, TCP
- **Voice calls** — low-latency UDP audio, starts when you want
- **Live voice meter** — during a call, both sides see a real-time bar graph showing who's speaking and how loud
- **Automatic firewall rules** — on Windows, it opens the ports it needs when you start, closes them when you quit
- **No accounts, no servers, no internet required** (for LAN use)

---

## How it looks

When you connect, the terminal splits into two zones:

```
[03:14:22] bağlandı  [192.168.1.5]
[03:14:23] /call  /accept  /reject  /hangup  /quit
[03:14:45] admin: yo
[03:14:47] user: hey what's up
──────────────────────────────────────────────────────────────────────────────
                 ADMIN                 │                 USER
  ░░░░░░████████████████░░░░░░░░░░░░  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  ░░░░████████████████████░░░░░░░░░░  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  ░░██████████████████████████░░░░░░  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  ████████████████████████████████░░  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
  ██████████████████████████████████  │  ░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░░
   78%                                │   0%
admin: █
```

The top half scrolls as messages come in. The bottom half stays fixed — it's the voice panel. When you're speaking, your column lights up. When the other person responds, their column lights up. The bars shift left as time passes, like a live waveform.

---

## Setup

You need Python 3.8 or higher. Then install the two dependencies:

```bash
pip install colorama pyaudio
```

That's the entire setup. No config files, no build step, nothing else.

---

## Running it

There are two roles: **admin** (the one who hosts / listens) and **user** (the one who connects).

### Hosting (admin)

Run this on the machine that will receive the connection:

```bash
python senden.py admin
```

It'll print your local IP address and wait. Give that IP to the other person.

You can also specify a custom port:

```bash
python senden.py admin 5555
```

### Connecting (user)

Run this on the other machine:

```bash
python senden.py user 192.168.1.10
```

Or with a custom port:

```bash
python senden.py user 192.168.1.10 5555
```

As soon as the connection is established, you're in. Start typing.

---

## Commands

Once connected, everything is slash commands or plain text:

| Command | What it does |
|---------|-------------|
| *(just type and press Enter)* | Send a message |
| `/call` | Start a voice call |
| `/accept` | Accept an incoming call |
| `/reject` | Decline an incoming call |
| `/hangup` | End the current call |
| `/help` | Show available commands |
| `/quit` | Disconnect and exit |

---

## How it works under the hood

**Messaging** goes over TCP on the configured port (default 9090). Each message is a small binary packet: one byte for the type, four bytes for the payload length, then the payload. This means it handles long messages, Unicode, whatever — no length ambiguity.

**Voice** goes over UDP on the next port up (default 9091). UDP is used here because a dropped audio frame is better than a delayed one — you'd rather have a tiny glitch than a conversation that keeps freezing. Audio is captured from the microphone in 512-sample chunks at 44100 Hz mono, sent raw, and played out on the other end as it arrives.

**The voice meter** works by calculating the RMS amplitude of each audio chunk — both from your microphone (outgoing) and from what you're receiving (incoming). That level gets pushed into a circular buffer of 22 samples and displayed as a scrolling bar chart that updates ~14 times per second.

**Firewall rules** are managed via `netsh advfirewall` on Windows. When admin mode starts, two inbound rules are created (one TCP, one UDP). When the app exits — cleanly or via Ctrl+C — those rules are deleted. If the app crashes before cleanup, you can remove them manually:

```
netsh advfirewall firewall delete rule name=Senden_9090_TCP
netsh advfirewall firewall delete rule name=Senden_9090_UDP
```

**Terminal rendering** uses ANSI escape sequences to split the terminal into a scrolling chat region and a fixed status panel. The scroll region is set via `\033[1;{n}r` so only the chat area scrolls — the voice panel and input line stay pinned to the bottom. Input is read character by character using `msvcrt` on Windows, so the prompt doesn't echo twice and Backspace works properly.

---

## Using over the internet

If both machines are on the same network, it works out of the box. For connections across the internet:

- The admin machine needs a reachable IP (either a public IP, or port forwarding set up on the router)
- Forward ports **9090 (TCP)** and **9091 (UDP)** to the admin machine in your router settings
- The user connects to the admin's **public IP**, not the local one

If you're on a server with a public IP, just run admin mode there and have people connect to it.

---

## Requirements

- Python 3.8+
- `colorama` — colored terminal output
- `pyaudio` — microphone and speaker access (voice calls won't work without this, but text still will)
- Windows 10+ recommended for the ANSI terminal rendering (works on Linux too but firewall management is Windows-only)

If `pyaudio` gives you trouble on Windows:

```bash
pip install pipwin
pipwin install pyaudio
```

---

## Ports used

| Port | Protocol | Purpose |
|------|----------|---------|
| 9090 | TCP | Text messaging |
| 9091 | UDP | Voice audio |

Both are configurable via the command line argument.

---

## Caveats

- One connection at a time. This is a two-person tool, not a group chat.
- No encryption. Don't send anything sensitive over untrusted networks.
- Voice quality depends on your network. On a good LAN connection it's clear. Over a flaky internet connection there'll be some noise.
- The firewall auto-management requires admin privileges on Windows. If you run without them, the app still works — it just won't automatically open the ports for you.

---

## License

Do whatever you want with it.
