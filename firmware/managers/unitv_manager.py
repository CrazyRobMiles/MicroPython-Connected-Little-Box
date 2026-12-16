from managers.base_manager import CLBDeviceManager
from managers.event import Event
import time
import sys


class Manager(CLBDeviceManager):
    """M5Stack UnitV (K210 camera) manager.

    Reads the line-based messages that the UnitV boot.py scripts send over
    the Grove UART and turns them into CLB events:

        QR <payload>                       -> unitv.qrcode
        OBJ n class,x,y,w,h,conf ...       -> unitv.objects (when the set of
                                              detected classes changes)
        MODE qr | MODE obj                 -> unitv.mode (when the mode changes)
        HELLO UnitV <version>              the UnitV has just started
        ERR <text>                         the UnitV rejected a command

    In a QR payload, \\n, \\r and \\\\ are escapes for newline, carriage
    return and backslash; the manager turns them back into the real
    characters before publishing.

    The combined UnitV boot.py switches between QR reading and object
    detection when it is sent "MODE QR" or "MODE OBJ"; use the mode command.
    If start_mode is set, the manager sends it at setup and again whenever
    the UnitV says HELLO, so the UnitV ends up in that mode whichever board
    starts first.

    Default wiring (M5StickC Grove port, UnitV powered separately):
        UnitV TX -> G32 (rx_pin), UnitV RX <- G33 (tx_pin), GND - GND
    Leave the red 5V wire unconnected if both boards have their own USB power.
    """

    version = "1.1.0"

    MODES = ("qr", "obj")

    MAX_LINE = 512          # longest line kept; anything longer is dropped
    MAX_LINES_PER_UPDATE = 8

    device_default_settings = {
        "uart_id": 1,
        "baud": 115200,
        "rx_pin": 32,
        "tx_pin": 33,
        "start_mode": "",   # "qr", "obj", or "" to keep the mode saved on the UnitV
        "debug": False,
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.uart = None
        self.events = {}
        self._buffer = b""
        self._discarding = False      # True while skipping the rest of an over-long line
        self.last_qrcode = None       # most recent QR payload
        self.objects = []             # most recent detections, list of dicts
        self._object_classes = ()     # sorted class names in the last detection set
        self.lines_received = 0
        self.last_line_ms = None
        self.mode = None              # mode last reported by the UnitV
        self.unitv_version = None     # from the UnitV's HELLO line

    # ------------------------------------------------------------------ setup

    def setup(self, settings):
        super().setup(settings)

        if not self.enabled:
            self.state = self.STATE_DISABLED
            return

        self.events = {
            "unitv.qrcode": Event(
                name="unitv.qrcode",
                description="The UnitV read a QR code (data: payload text)",
                owner=self),
            "unitv.objects": Event(
                name="unitv.objects",
                description="The set of object classes the UnitV can see changed (data: list of detections)",
                owner=self),
            "unitv.mode": Event(
                name="unitv.mode",
                description="The UnitV changed mode (data: 'qr' or 'obj')",
                owner=self),
        }

        try:
            from machine import UART, Pin
            s = self.settings
            self.uart = UART(int(s["uart_id"]), baudrate=int(s["baud"]),
                             bits=8, parity=None, stop=1,
                             tx=Pin(int(s["tx_pin"])), rx=Pin(int(s["rx_pin"])),
                             rxbuf=1024)
            self.state = self.STATE_OK
            self.set_status(8101, f"UnitV UART {s['uart_id']} at {s['baud']} baud "
                                  f"(rx G{s['rx_pin']}, tx G{s['tx_pin']})")
            self._send_start_mode()
        except Exception as e:
            sys.print_exception(e)
            self.uart = None
            self.state = self.STATE_ERROR
            self.set_status(8102, f"UnitV UART setup error: {e}")

    # ------------------------------------------------------------------ reading

    def update(self):
        if not self.enabled or self.state != self.STATE_OK:
            return

        waiting = self.uart.any()
        if waiting:
            data = self.uart.read(waiting)
            if data:
                self._buffer += data

        # Handle a few complete lines per update so we never hold up other managers
        for _ in range(self.MAX_LINES_PER_UPDATE):
            end = self._buffer.find(b"\n")
            if end < 0:
                break
            raw = self._buffer[:end]
            self._buffer = self._buffer[end + 1:]
            if self._discarding:
                self._discarding = False
                continue
            self._handle_line(raw)

        if len(self._buffer) > self.MAX_LINE:
            self._buffer = b""
            self._discarding = True

    def _handle_line(self, raw):
        try:
            line = raw.decode("utf-8").rstrip("\r")
        except UnicodeError:
            return
        if not line:
            return

        self.lines_received += 1
        self.last_line_ms = time.ticks_ms()
        if self.settings.get("debug"):
            print(f"[unitv] {line}")

        if line.startswith("QR "):
            self._on_qrcode(self._unescape(line[3:]))
        elif line.startswith("OBJ "):
            self._on_objects(line)
        elif line.startswith("MODE "):
            self._on_mode(line[5:].strip().lower())
        elif line.startswith("HELLO "):
            version = line[6:].strip()
            if version.startswith("UnitV "):
                version = version[6:]
            self.unitv_version = version
            self.set_status(8106, f"UnitV started: version {self.unitv_version}")
            self._send_start_mode()
        elif line.startswith("ERR "):
            self.set_status(8107, f"UnitV error: {line[4:]}")

    def _on_mode(self, mode):
        if mode not in self.MODES or mode == self.mode:
            return
        self.mode = mode
        self.set_status(8108, f"UnitV mode: {mode}")
        if mode != "obj" and self._object_classes:
            # Nothing is being detected any more, so say so
            self.objects = []
            self._object_classes = ()
            self.events["unitv.objects"].publish([])
        self.events["unitv.mode"].publish(mode)

    def _send_start_mode(self):
        mode = str(self.settings.get("start_mode") or "").strip().lower()
        if mode in self.MODES:
            self._write_line("MODE " + mode)
        else:
            self._write_line("MODE")   # just ask which mode it is in

    def _on_qrcode(self, payload):
        self.last_qrcode = payload
        self.set_status(8103, f"QR code: {payload}")
        self.events["unitv.qrcode"].publish(payload)

    def _on_objects(self, line):
        detections = []
        for part in line.split(" ")[2:]:
            fields = part.split(",")
            if len(fields) != 6:
                continue
            try:
                detections.append({
                    "class": fields[0],
                    "x": int(fields[1]), "y": int(fields[2]),
                    "w": int(fields[3]), "h": int(fields[4]),
                    "conf": float(fields[5]),
                })
            except ValueError:
                continue

        self.objects = detections
        classes = tuple(sorted(set(d["class"] for d in detections)))
        if classes != self._object_classes:
            self._object_classes = classes
            self.set_status(8104, "Objects: " + (", ".join(classes) if classes else "none"))
            self.events["unitv.objects"].publish(detections)

    @staticmethod
    def _unescape(text):
        if "\\" not in text:
            return text
        out = []
        i = 0
        while i < len(text):
            c = text[i]
            if c == "\\" and i + 1 < len(text):
                n = text[i + 1]
                out.append({"n": "\n", "r": "\r", "\\": "\\"}.get(n, "\\" + n))
                i += 2
            else:
                out.append(c)
                i += 1
        return "".join(out)

    # ------------------------------------------------------------------ commands

    def get_interface(self):
        return {
            "qrcode": ("Show the last QR code read", self.command_qrcode),
            "objects": ("Show the objects currently detected", self.command_objects),
            "info": ("Show UnitV link statistics", self.command_info),
            "send": ("Send a line of text to the UnitV: send(text)", self.command_send),
            "mode": ("Set the UnitV mode: mode('qr') or mode('obj'); mode() shows it", self.command_mode),
        }

    def command_qrcode(self):
        print(f"[unitv] Last QR code: {self.last_qrcode!r}")
        return self.last_qrcode

    def command_objects(self):
        if not self.objects:
            print("[unitv] No objects")
        for d in self.objects:
            print(f"[unitv] {d['class']} {d['conf']:.2f} at {d['x']},{d['y']} size {d['w']}x{d['h']}")
        return self.objects

    def command_info(self):
        if self.last_line_ms is None:
            age = "never"
        else:
            age = f"{time.ticks_diff(time.ticks_ms(), self.last_line_ms)} ms ago"
        print(f"[unitv] {self.lines_received} lines received, last {age}; "
              f"mode {self.mode or 'unknown'}, UnitV {self.unitv_version or 'unknown'}")
        return self.lines_received

    def command_send(self, text):
        self._write_line(str(text))

    def command_mode(self, mode=None):
        """With no argument, show the mode last reported and ask the UnitV
        to report it again. With 'qr' or 'obj', switch the UnitV to it; the
        unitv.mode event fires when the UnitV confirms."""
        if mode is None:
            print(f"[unitv] Mode: {self.mode or 'unknown'}")
            self._write_line("MODE")
            return self.mode
        mode = str(mode).strip().lower()
        if mode not in self.MODES:
            print(f"[unitv] Unknown mode {mode!r}: use 'qr' or 'obj'")
            return self.mode
        self._write_line("MODE " + mode)
        return mode

    def _write_line(self, text):
        if self.uart is None:
            print("[unitv] UART not available")
            return
        self.uart.write(text + "\n")

    # ------------------------------------------------------------------ events

    def get_published_events(self):
        return [
            {"name": "unitv.qrcode", "description": "The UnitV read a QR code (data: payload text)"},
            {"name": "unitv.objects", "description": "The set of object classes the UnitV can see changed (data: list of detections)"},
            {"name": "unitv.mode", "description": "The UnitV changed mode (data: 'qr' or 'obj')"},
        ]

    def teardown(self):
        if self.uart:
            try:
                self.uart.deinit()
            except Exception:
                pass
        self.uart = None
        self.set_status(8105, "UnitV manager torn down")
