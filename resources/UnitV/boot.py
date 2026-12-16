# boot.py for M5Stack UnitV (K210, MaixPy 0.6.x) - QR reader + object detector
#
# Runs in one of two modes:
#   qr   reads QR codes and reports each new one:
#            QR <payload>
#        (\n, \r and \\ in the payload are escapes, so a code is always one line)
#   obj  runs the 20-class Pascal VOC YOLOv2 detector stored in flash at
#        0x500000 and reports every frame:
#            OBJ n class,x,y,w,h,conf class,x,y,w,h,conf ...
#
# Results go to the USB serial port and to the Grove UART.
#
# Choosing the mode
#   - At power-up the mode saved in /flash/mode.txt is used (qr if missing).
#   - Press button B (the small side button) to toggle between modes.
#   - Send a line on the Grove UART:
#         MODE QR      switch to QR reading
#         MODE OBJ     switch to object detection
#         MODE         just report the current mode
#     (case doesn't matter)
#   Every change is saved back to /flash/mode.txt.
#
# Lines the UnitV sends about itself:
#     HELLO UnitV <version>   once, at start-up
#     MODE qr | MODE obj      at start-up, after every change, and when asked
#     ERR <text>              a command it didn't understand
#
# LED: flashes blue (qr) or magenta (obj) when a mode starts. After that it
# shows green while a QR code is being read (qr) or a person is in view (obj).
#
# Hold button A while powering up to skip everything and stay at the REPL.
# Ctrl-C over USB also stops it.

import sensor
import KPU as kpu
import time
import gc
from Maix import GPIO
from fpioa_manager import fm
from machine import UART
from modules import ws2812

VERSION = "1.0"

# UnitV pins (set directly rather than relying on board_info)
PIN_LED = 8
PIN_BUTTON_A = 18
PIN_BUTTON_B = 19
PIN_GROVE_TX = 35
PIN_GROVE_RX = 34
GROVE_BAUD = 115200

MODE_FILE = "/flash/mode.txt"
MODES = ("qr", "obj")
DEFAULT_MODE = "qr"

# Camera orientation. QR codes won't decode from a mirror image, so if codes
# are never read, try flipping HMIRROR.
HMIRROR = False
VFLIP = False

# QR mode
REPEAT_MS = 2000   # report the same code again after it has been gone this long

# Object mode
MODEL_ADDR = 0x500000
ANCHOR = (1.08, 1.19, 3.42, 4.41, 6.63, 11.38, 9.42, 5.11, 16.62, 10.52)
CLASSES = ('aeroplane', 'bicycle', 'bird', 'boat', 'bottle', 'bus', 'car',
           'cat', 'chair', 'cow', 'diningtable', 'dog', 'horse', 'motorbike',
           'person', 'pottedplant', 'sheep', 'sofa', 'train', 'tvmonitor')
THRESHOLD = 0.5
NMS = 0.3
LED_CLASS = CLASSES.index('person')

LED_HOLD_MS = 300  # keep the LED on this long after the last hit, to stop flicker
GREEN = (0, 40, 0)
OFF = (0, 0, 0)
MODE_COLOURS = {"qr": (0, 0, 60), "obj": (50, 0, 50)}
MODE_FLASH_MS = 400

BUTTON_DEBOUNCE_MS = 50
MAX_COMMAND = 64

led = ws2812(PIN_LED, 1)


def set_led(colour):
    led.set_led(0, colour)
    led.display()


set_led(OFF)

fm.register(PIN_BUTTON_A, fm.fpioa.GPIO1)
but_a = GPIO(GPIO.GPIO1, GPIO.IN, GPIO.PULL_UP)
fm.register(PIN_BUTTON_B, fm.fpioa.GPIO2)
but_b = GPIO(GPIO.GPIO2, GPIO.IN, GPIO.PULL_UP)


def load_mode():
    try:
        with open(MODE_FILE) as f:
            mode = f.read().strip().lower()
        if mode in MODES:
            return mode
    except Exception:
        pass
    return DEFAULT_MODE


def save_mode(mode):
    try:
        with open(MODE_FILE, "w") as f:
            f.write(mode)
    except Exception as e:
        print("Could not save mode:", e)


def escape(text):
    return text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


class UnitV:
    def __init__(self):
        fm.register(PIN_GROVE_TX, fm.fpioa.UART2_TX, force=True)
        fm.register(PIN_GROVE_RX, fm.fpioa.UART2_RX, force=True)
        self.grove = UART(UART.UART2, GROVE_BAUD, 8, None, 1, timeout=1000, read_buf_len=256)
        self.rx = b""
        self.mode = None
        self.task = None
        self.lit = False
        self.last_hit_ms = 0
        self.last_payload = None
        self.last_obj_line = None
        self.button_was_down = False
        self.button_changed_ms = 0
        self.init_sensor()

    # ------------------------------------------------------------ output

    def send(self, line, echo=True):
        self.grove.write(line + "\n")
        if echo:
            print(line)

    # ------------------------------------------------------------ camera / modes

    def init_sensor(self):
        for _ in range(20):
            try:
                sensor.reset()
                break
            except Exception:
                time.sleep_ms(100)
        else:
            raise RuntimeError("camera init failed")
        sensor.set_framesize(sensor.QVGA)  # 320x240
        sensor.set_hmirror(HMIRROR)
        sensor.set_vflip(VFLIP)

    def set_mode(self, mode, save=True):
        if mode == self.mode:
            self.send("MODE " + mode)
            return
        sensor.run(0)
        if self.task is not None:
            kpu.deinit(self.task)
            self.task = None
            gc.collect()

        if mode == "obj":
            sensor.set_pixformat(sensor.RGB565)
            sensor.set_framesize(sensor.QVGA)
            self.task = kpu.load(MODEL_ADDR)
            kpu.init_yolo2(self.task, THRESHOLD, NMS, 5, ANCHOR)
        else:
            sensor.set_pixformat(sensor.GRAYSCALE)  # QR decoding only needs brightness
            sensor.set_framesize(sensor.QVGA)
        sensor.run(1)
        try:
            sensor.skip_frames(n=3)  # let exposure settle after the format change
        except Exception:
            pass

        self.mode = mode
        self.last_payload = None
        self.last_obj_line = None
        if save:
            save_mode(mode)
        self.send("MODE " + mode)
        set_led(MODE_COLOURS[mode])
        time.sleep_ms(MODE_FLASH_MS)
        set_led(OFF)
        self.lit = False

    # ------------------------------------------------------------ inputs

    def check_button(self, now):
        down = but_b.value() == 0
        if down != self.button_was_down and time.ticks_diff(now, self.button_changed_ms) > BUTTON_DEBOUNCE_MS:
            self.button_was_down = down
            self.button_changed_ms = now
            if down:
                self.set_mode("obj" if self.mode == "qr" else "qr")

    def check_grove(self):
        waiting = self.grove.any()
        if not waiting:
            return
        data = self.grove.read(waiting)
        if not data:
            return
        self.rx += data
        while True:
            end = self.rx.find(b"\n")
            if end < 0:
                break
            # Keep printable ASCII only: the other board's pins can glitch
            # while it resets and leave junk bytes in front of a command
            raw = bytes([b for b in self.rx[:end] if 32 <= b < 127])
            self.rx = self.rx[end + 1:]
            try:
                self.handle_command(raw.decode().strip())
            except Exception as e:
                self.send("ERR " + str(e))
        if len(self.rx) > MAX_COMMAND:
            self.rx = b""

    def handle_command(self, text):
        if not text:
            return
        words = text.split()
        if words[0].upper() != "MODE":
            self.send("ERR unknown command: " + text)
            return
        if len(words) == 1 or words[1] == "?":
            self.send("MODE " + self.mode)
            return
        mode = words[1].lower()
        if mode not in MODES:
            self.send("ERR unknown mode: " + words[1])
            return
        self.set_mode(mode)

    # ------------------------------------------------------------ results

    def update_led(self, hit, now):
        if hit:
            self.last_hit_ms = now
            want = True
        else:
            want = self.lit and time.ticks_diff(now, self.last_hit_ms) < LED_HOLD_MS
        if want != self.lit:  # only touch the LED when the state changes
            self.lit = want
            set_led(GREEN if want else OFF)

    def step_qr(self, img, now):
        codes = img.find_qrcodes()
        for c in codes:
            payload = c.payload()
            if payload != self.last_payload or time.ticks_diff(now, self.last_hit_ms) > REPEAT_MS:
                self.send("QR " + escape(payload))
                self.last_payload = payload
        self.update_led(bool(codes), now)

    def step_obj(self, img, now):
        boxes = kpu.run_yolo2(self.task, img) or []
        parts = ["OBJ %d" % len(boxes)]
        for b in boxes:
            parts.append("%s,%d,%d,%d,%d,%.2f" % (CLASSES[b.classid()], b.x(), b.y(),
                                                  b.w(), b.h(), b.value()))
        line = " ".join(parts)
        # Always send to the Grove port; only echo changes to USB to keep it readable
        self.send(line, echo=(line != self.last_obj_line))
        self.last_obj_line = line
        self.update_led(any(b.classid() == LED_CLASS for b in boxes), now)

    # ------------------------------------------------------------ main loop

    def run(self):
        self.send("HELLO UnitV " + VERSION)
        self.set_mode(load_mode(), save=False)
        try:
            while True:
                now = time.ticks_ms()
                self.check_button(now)
                self.check_grove()
                img = sensor.snapshot()
                now = time.ticks_ms()
                if self.mode == "obj":
                    self.step_obj(img, now)
                else:
                    self.step_qr(img, now)
        finally:
            set_led(OFF)
            if self.task is not None:
                kpu.deinit(self.task)
                self.task = None


if but_a.value() == 0:
    print("Button A held: skipping, REPL ready")
else:
    try:
        UnitV().run()
    except KeyboardInterrupt:
        print("Stopped")
    except Exception as e:
        import sys
        sys.print_exception(e)
