import sys, os, socket, threading, time, struct, subprocess, shutil, ctypes, collections

if os.name == 'nt':
    try:
        k32 = ctypes.windll.kernel32
        k32.SetConsoleMode(k32.GetStdHandle(-11), 7)
    except:
        pass

try:
    from colorama import init, Fore, Style
    init(autoreset=False)
except ImportError:
    class _D:
        def __getattr__(self, _): return ""
    Fore = Style = _D()

try:
    import pyaudio
    HAS_AUDIO = True
except ImportError:
    HAS_AUDIO = False

DEFAULT_PORT   = 9090
VOICE_PORT_OFF = 1
CHUNK          = 512
RATE           = 44100
CHANNELS       = 1
FMT            = pyaudio.paInt16 if HAS_AUDIO else None

MSG_TEXT   = b'\x01'
MSG_CALL   = b'\x02'
MSG_ACCEPT = b'\x03'
MSG_REJECT = b'\x04'
MSG_HANGUP = b'\x05'
MSG_PING   = b'\x06'

BARS    = 22
BAR_H   = 5
PANEL_H = BAR_H + 5

_ui_lock = threading.Lock()


def calc_rms(data: bytes) -> float:
    if len(data) < 2:
        return 0.0
    try:
        import audioop
        return min(1.0, audioop.rms(data, 2) / 5000.0)
    except Exception:
        n = len(data) // 2
        if n == 0: return 0.0
        samples = struct.unpack(f'<{n}h', data[:n*2])
        rms = (sum(s * s for s in samples) / n) ** 0.5
        return min(1.0, rms / 32768.0)


class UI:
    def __init__(self, my_role: str, peer_role: str):
        self.my_role   = my_role
        self.peer_role = peer_role
        self.in_call   = False
        self.my_lvl    = collections.deque([0.0] * BARS, maxlen=BARS)
        self.peer_lvl  = collections.deque([0.0] * BARS, maxlen=BARS)
        self._input    = ""
        self._last_r   = 0.0
        self.w, self.h = shutil.get_terminal_size((120, 30))
        self._setup()

    @property
    def scroll_end(self): return self.h - PANEL_H
    @property
    def sep_row(self):    return self.h - PANEL_H + 1
    @property
    def panel_base(self): return self.h - PANEL_H + 2
    @property
    def half(self):       return (self.w - 3) // 2

    def _at(self, r, c=1): return f"\033[{r};{c}H"
    def _kel(self):        return "\033[K"

    def _setup(self):
        out  = "\033[2J"
        out += f"\033[1;{self.scroll_end}r"
        out += "\033[?25l"
        out += self._render_sep()
        out += self._render_panel()
        out += self._render_input_line()
        out += "\033[?25h"
        sys.stdout.write(out)
        sys.stdout.flush()

    def _render_sep(self):
        return self._at(self.sep_row) + Fore.WHITE + "─" * self.w + Style.RESET_ALL

    def _render_panel(self):
        if not self.in_call:
            return self._render_panel_idle()
        return self._render_panel_voice()

    def _render_panel_idle(self):
        base = self.panel_base
        buf  = ""
        for i in range(PANEL_H - 2):
            buf += self._at(base + i) + self._kel()
        buf += self._at(base)
        buf += (
            f"  {Fore.WHITE}bağlı{Style.RESET_ALL}"
            f"  {Style.DIM}—{Style.RESET_ALL}"
            f"  /call ile sesli arama başlat"
        )
        return buf

    def _render_panel_voice(self):
        half     = self.half
        num_bars = min(BARS, half - 4)
        base     = self.panel_base
        buf      = ""
        my_list   = list(self.my_lvl)
        peer_list = list(self.peer_lvl)

        buf += self._at(base) + self._kel()
        buf += (
            Fore.GREEN + Style.BRIGHT +
            f" {self.my_role.upper()} ".center(half) +
            Style.RESET_ALL + " │ " +
            Fore.CYAN + Style.BRIGHT +
            f" {self.peer_role.upper()} ".center(half) +
            Style.RESET_ALL
        )

        for row in range(BAR_H):
            threshold = 1.0 - row / BAR_H
            buf += self._at(base + 1 + row) + self._kel()
            buf += (
                self._bar_row(my_list,   threshold, num_bars, half, Fore.GREEN) +
                " │ " +
                self._bar_row(peer_list, threshold, num_bars, half, Fore.CYAN)
            )

        my_pct   = int(max(self.my_lvl)   * 100)
        peer_pct = int(max(self.peer_lvl) * 100)
        buf += self._at(base + BAR_H + 1) + self._kel()
        buf += (
            Fore.GREEN + f"  {my_pct:3d}%".ljust(half) + Style.RESET_ALL +
            " │ " +
            Fore.CYAN  + f"  {peer_pct:3d}%".ljust(half) + Style.RESET_ALL
        )

        buf += self._at(base + BAR_H + 2) + self._kel()
        return buf

    def _bar_row(self, levels: list, threshold: float,
                 num_bars: int, width: int, color: str) -> str:
        recent = levels[-num_bars:]
        result = "  "
        step   = 1.0 / BAR_H
        for lv in recent:
            if lv >= threshold:
                result += color + "█" + Style.RESET_ALL
            elif lv >= threshold - step * 0.5:
                result += color + "▄" + Style.RESET_ALL
            else:
                result += Style.DIM + "░" + Style.RESET_ALL
        result += " " * max(0, width - 2 - len(recent))
        return result

    def _render_input_line(self):
        c = Fore.GREEN if self.my_role == "admin" else Fore.CYAN
        return self._at(self.h) + self._kel() + f"{c}{self.my_role}{Style.RESET_ALL}: {self._input}"

    def add_message(self, role: str, text: str, system: bool = False):
        ts  = time.strftime("%H:%M:%S")
        buf = self._at(self.scroll_end) + "\n"
        buf += self._at(self.scroll_end) + self._kel()
        if system:
            buf += f"{Fore.YELLOW}[{ts}] {text}{Style.RESET_ALL}"
        else:
            c = Fore.GREEN if role == self.my_role else Fore.CYAN
            buf += f"{Style.DIM}[{ts}]{Style.RESET_ALL} {c}{role}{Style.RESET_ALL}: {text}"
        buf += self._render_sep()
        buf += self._render_panel()
        buf += self._render_input_line()
        with _ui_lock:
            sys.stdout.write(buf)
            sys.stdout.flush()

    def push_level(self, my: float = None, peer: float = None):
        if my   is not None: self.my_lvl.append(  min(1.0, my))
        if peer is not None: self.peer_lvl.append(min(1.0, peer))
        now = time.monotonic()
        if self.in_call and (now - self._last_r) > 0.07:
            self._last_r = now
            buf = self._render_panel() + self._render_input_line()
            with _ui_lock:
                sys.stdout.write(buf)
                sys.stdout.flush()

    def set_in_call(self, val: bool):
        self.in_call = val
        if not val:
            self.my_lvl   = collections.deque([0.0] * BARS, maxlen=BARS)
            self.peer_lvl = collections.deque([0.0] * BARS, maxlen=BARS)
        buf = self._render_panel() + self._render_input_line()
        with _ui_lock:
            sys.stdout.write(buf)
            sys.stdout.flush()

    def set_input(self, text: str):
        self._input = text
        with _ui_lock:
            sys.stdout.write(self._render_input_line())
            sys.stdout.flush()

    def cleanup(self):
        sys.stdout.write("\033[r")
        sys.stdout.write("\033[?25h")
        sys.stdout.write(self._at(self.h) + "\n")
        sys.stdout.flush()


class Voice:
    def __init__(self, local_port: int, remote: tuple, ui: UI):
        self.local_port = local_port
        self.remote     = remote
        self.ui         = ui
        self.active     = False
        self._pa        = None
        self._sock      = None

    def start(self) -> bool:
        if not HAS_AUDIO:
            self.ui.add_message("", "pyaudio kurulu değil, ses devre dışı", system=True)
            return False
        try:
            self._pa   = pyaudio.PyAudio()
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self._sock.bind(("0.0.0.0", self.local_port))
            self._sock.settimeout(0.3)
            self.active = True
            threading.Thread(target=self._send_loop, daemon=True).start()
            threading.Thread(target=self._recv_loop, daemon=True).start()
            return True
        except Exception as e:
            self.ui.add_message("", f"ses başlatılamadı: {e}", system=True)
            return False

    def stop(self):
        self.active = False
        time.sleep(0.2)
        try: self._sock.close()
        except: pass
        try: self._pa.terminate()
        except: pass

    def _send_loop(self):
        try:
            s = self._pa.open(format=FMT, channels=CHANNELS, rate=RATE,
                              input=True, frames_per_buffer=CHUNK)
            while self.active:
                data = s.read(CHUNK, exception_on_overflow=False)
                self.ui.push_level(my=calc_rms(data))
                try: self._sock.sendto(data, self.remote)
                except: pass
            s.stop_stream(); s.close()
        except: pass

    def _recv_loop(self):
        try:
            s = self._pa.open(format=FMT, channels=CHANNELS, rate=RATE,
                              output=True, frames_per_buffer=CHUNK)
            while self.active:
                try:
                    data, _ = self._sock.recvfrom(CHUNK * 2)
                    self.ui.push_level(peer=calc_rms(data))
                    s.write(data)
                except socket.timeout:
                    self.ui.push_level(peer=0.0)
                except: break
            s.stop_stream(); s.close()
        except: pass


def pack(t: bytes, s: str = "") -> bytes:
    b = s.encode()
    return t + struct.pack(">I", len(b)) + b

def recv_n(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        d = sock.recv(n - len(buf))
        if not d: raise ConnectionResetError
        buf += d
    return buf

def recv_msg(sock: socket.socket):
    h  = recv_n(sock, 5)
    ln = struct.unpack(">I", h[1:])[0]
    return h[:1], recv_n(sock, ln).decode() if ln else ""

def local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80)); ip = s.getsockname()[0]; s.close()
        return ip
    except: return "127.0.0.1"

def fw_open(port: int):
    for proto, p in [("TCP", port), ("UDP", port + VOICE_PORT_OFF)]:
        subprocess.run(
            ["netsh", "advfirewall", "firewall", "add", "rule",
             f"name=Senden_{port}_{proto}", "dir=in", "action=allow",
             f"protocol={proto}", f"localport={p}"],
            capture_output=True, check=False
        )

def fw_close(port: int):
    for proto in ("TCP", "UDP"):
        subprocess.run(
            ["netsh", "advfirewall", "firewall", "delete", "rule",
             f"name=Senden_{port}_{proto}"],
            capture_output=True, check=False
        )


class App:
    def __init__(self, role: str, host: str, port: int):
        self.role      = role
        self.peer_role = "admin" if role == "user" else "user"
        self.host      = host
        self.port      = port
        self.vport     = port + VOICE_PORT_OFF
        self.conn: socket.socket = None
        self.peer_ip   = ""
        self.voice: Voice = None
        self.in_call   = False
        self.running   = True
        self._pending  = False
        self.ui: UI    = None

    def run_admin(self):
        fw_open(self.port)
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("0.0.0.0", self.port))
        srv.listen(1)
        print(f"\nSenden  |  admin")
        print(f"IP     : {local_ip()}")
        print(f"Port   : {self.port}  /  Ses: {self.vport}")
        print(f"\nbekleniyor...\n")
        try:
            conn, addr = srv.accept()
        except KeyboardInterrupt:
            fw_close(self.port); srv.close(); return
        self.conn    = conn
        self.peer_ip = addr[0]
        srv.close()
        self.ui = UI(self.role, self.peer_role)
        self._start(addr[0])

    def run_user(self):
        print(f"\nSenden  |  user")
        print(f"hedef  : {self.host}:{self.port}")
        print("bağlanıyor...")
        conn = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            conn.connect((self.host, self.port))
        except ConnectionRefusedError:
            print("bağlantı reddedildi."); return
        except Exception as e:
            print(f"hata: {e}"); return
        self.conn    = conn
        self.peer_ip = self.host
        self.ui = UI(self.role, self.peer_role)
        self._start(self.host)

    def _start(self, addr: str):
        self.ui.add_message("", f"bağlandı  [{addr}]", system=True)
        self.ui.add_message("", "/call  /accept  /reject  /hangup  /quit", system=True)
        threading.Thread(target=self._recv_loop, daemon=True).start()
        self._input_loop()

    def _recv_loop(self):
        while self.running:
            try:
                t, pay = recv_msg(self.conn)
                if t == MSG_TEXT:
                    self.ui.add_message(self.peer_role, pay)
                elif t == MSG_CALL:
                    if self.in_call:
                        self.conn.send(pack(MSG_REJECT, "zaten aramada"))
                    else:
                        self._pending = True
                        self.ui.add_message("", "gelen arama  —  /accept veya /reject", system=True)
                elif t == MSG_ACCEPT:
                    self.ui.add_message("", "arama kabul edildi", system=True)
                    self._start_voice()
                elif t == MSG_REJECT:
                    self.ui.add_message("", f"arama reddedildi  ({pay})", system=True)
                elif t == MSG_HANGUP:
                    self.ui.add_message("", "arama kapatıldı", system=True)
                    self._stop_voice()
                elif t == MSG_PING:
                    self.conn.send(pack(MSG_PING, "pong"))
            except ConnectionResetError:
                self.ui.add_message("", "bağlantı kesildi", system=True)
                self.running = False; break
            except Exception as e:
                if self.running:
                    self.ui.add_message("", f"hata: {e}", system=True)
                break

    def _start_voice(self):
        if self.in_call: return
        self.in_call = True
        self.ui.set_in_call(True)
        self.voice = Voice(self.vport, (self.peer_ip, self.vport), self.ui)
        if not self.voice.start():
            self.in_call = False
            self.ui.set_in_call(False)

    def _stop_voice(self):
        if self.voice:
            self.voice.stop()
            self.voice = None
        self.in_call = False
        self.ui.set_in_call(False)

    def _handle(self, line: str):
        if not line.startswith("/"):
            try:
                self.conn.send(pack(MSG_TEXT, line))
                self.ui.add_message(self.role, line)
            except Exception as e:
                self.ui.add_message("", f"gönderim hatası: {e}", system=True)
            return

        cmd = line.lower().split()[0]
        if cmd == "/quit":
            self.running = False
        elif cmd == "/help":
            self.ui.add_message("", "/call  /accept  /reject  /hangup  /quit", system=True)
        elif cmd == "/call":
            if self.in_call:
                self.ui.add_message("", "zaten aramadayız", system=True)
            else:
                try:
                    self.conn.send(pack(MSG_CALL))
                    self.ui.add_message("", "arama isteği gönderildi", system=True)
                except Exception as e:
                    self.ui.add_message("", f"hata: {e}", system=True)
        elif cmd == "/accept":
            if self._pending:
                try: self.conn.send(pack(MSG_ACCEPT))
                except: pass
                self._pending = False
                self._start_voice()
            else:
                self.ui.add_message("", "bekleyen arama yok", system=True)
        elif cmd == "/reject":
            if self._pending:
                try: self.conn.send(pack(MSG_REJECT, "reddedildi"))
                except: pass
                self._pending = False
                self.ui.add_message("", "arama reddedildi", system=True)
            else:
                self.ui.add_message("", "bekleyen arama yok", system=True)
        elif cmd == "/hangup":
            if self.in_call:
                try: self.conn.send(pack(MSG_HANGUP))
                except: pass
                self._stop_voice()
                self.ui.add_message("", "arama kapatıldı", system=True)
            else:
                self.ui.add_message("", "aktif arama yok", system=True)
        else:
            self.ui.add_message("", f"bilinmeyen komut: {cmd}", system=True)

    def _input_loop(self):
        import msvcrt
        buf = ""
        while self.running:
            try:
                if not msvcrt.kbhit():
                    time.sleep(0.01)
                    continue
                ch = msvcrt.getwch()
                if ch == '\r':
                    line = buf.strip()
                    buf  = ""
                    self.ui.set_input("")
                    if line:
                        self._handle(line)
                elif ch == '\x08':
                    if buf:
                        buf = buf[:-1]
                        self.ui.set_input(buf)
                elif ch in ('\x00', '\xe0'):
                    msvcrt.getwch()
                elif ch == '\x03':
                    self.running = False; break
                elif ord(ch) >= 32:
                    buf += ch
                    self.ui.set_input(buf)
            except Exception:
                break

        if self.in_call:
            try: self.conn.send(pack(MSG_HANGUP))
            except: pass
            self._stop_voice()
        try: self.conn.close()
        except: pass
        if self.role == "admin":
            fw_close(self.port)
        if self.ui:
            self.ui.cleanup()
        print("kapandı.")


def main():
    args = sys.argv[1:]
    if not args or args[0].lower() not in ("admin", "user"):
        print("kullanım:")
        print("  python senden.py admin [port]")
        print("  python senden.py user <ip> [port]")
        sys.exit(1)
    role = args[0].lower()
    if role == "admin":
        port = int(args[1]) if len(args) >= 2 else DEFAULT_PORT
        App("admin", "0.0.0.0", port).run_admin()
    else:
        if len(args) < 2:
            print("kullanım: python senden.py user <ip> [port]")
            sys.exit(1)
        host = args[1]
        port = int(args[2]) if len(args) >= 3 else DEFAULT_PORT
        App("user", host, port).run_user()

if __name__ == "__main__":
    main()
