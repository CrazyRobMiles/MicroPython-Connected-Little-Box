from managers.base_manager import CLBDeviceManager
from managers.event import Event
import time
import sys


class Manager(CLBDeviceManager):
    """M5Stack RoverC hat (Mecanum wheels) manager.

    The RoverC is an I2C device (address 0x38) on the M5StickC hat
    connector. Registers 0x00-0x03 hold the speed of motors 1-4 as signed
    bytes. This manager mixes forward / sideways / turn speeds into the four
    wheel speeds so the robot can drive, strafe and spin.

    Speeds are percentages, -100 to 100. Every move command takes an
    optional time in milliseconds; when it runs out the robot stops and
    roverc.stopped is published. With no time the robot keeps moving until
    told to stop.

    Motor layout (seen from above, front at the top):
        1 front-left   2 front-right
        3 rear-left    4 rear-right
    If a wheel turns the wrong way, flip it with motor_invert.
    """

    version = "1.0.0"

    REG_MOTORS = 0x00

    device_default_settings = {
        "i2c_id": 1,
        "sda_pin": 0,
        "scl_pin": 26,
        "address": 0x38,
        "default_speed": 50,
        "max_speed": 100,
        "motor_invert": [False, False, False, False],
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.i2c = None
        self.events = {}
        self.speeds = [0, 0, 0, 0]     # last wheel speeds sent
        self.moving = False
        self._stop_at = None           # ticks_ms when a timed move ends, or None

    # ------------------------------------------------------------------ setup

    def setup(self, settings):
        super().setup(settings)

        if not self.enabled:
            self.state = self.STATE_DISABLED
            return

        self.events = {
            "roverc.stopped": Event(
                name="roverc.stopped",
                description="A timed move finished and the robot stopped",
                owner=self),
        }

        try:
            from machine import I2C, Pin
            s = self.settings
            self.i2c = I2C(int(s["i2c_id"]), scl=Pin(int(s["scl_pin"])),
                           sda=Pin(int(s["sda_pin"])), freq=100000)
            address = int(s["address"])
            if address not in self.i2c.scan():
                self.state = self.STATE_ERROR
                self.set_status(8402, f"RoverC not found at 0x{address:02X} - is the hat fitted and switched on?")
                return
            self._write([0, 0, 0, 0])
            self.state = self.STATE_OK
            self.set_status(8401, f"RoverC ready at 0x{address:02X}")

        except Exception as e:
            sys.print_exception(e)
            self.state = self.STATE_ERROR
            self.set_status(8403, f"RoverC setup error: {e}")

    # ------------------------------------------------------------------ motors

    def _write(self, speeds):
        invert = self.settings["motor_invert"]
        out = []
        for i, v in enumerate(speeds):
            v = max(-127, min(127, int(v)))
            if invert[i]:
                v = -v
            out.append(v & 0xFF)
        self.i2c.writeto_mem(int(self.settings["address"]), self.REG_MOTORS, bytes(out))
        self.speeds = list(speeds)

    def _limit(self, value):
        m = int(self.settings["max_speed"])
        return max(-m, min(m, int(value)))

    def drive(self, forward=0, sideways=0, turn=0, ms=0):
        """Mecanum mix: forward (+ = ahead), sideways (+ = right),
        turn (+ = clockwise seen from above)."""
        if self.state != self.STATE_OK:
            print("[roverc] Not ready")
            return
        y, x, z = int(forward), int(sideways), int(turn)
        if z:
            # leave room for the turn so it isn't swamped by the other two
            x = x * (100 - abs(z)) // 100
            y = y * (100 - abs(z)) // 100
        speeds = [
            self._limit(y + x + z),   # 1 front-left
            self._limit(y - x - z),   # 2 front-right
            self._limit(y - x + z),   # 3 rear-left
            self._limit(y + x - z),   # 4 rear-right
        ]
        try:
            self._write(speeds)
        except OSError as e:
            self.set_status(8404, f"RoverC write failed: {e}")
            return
        self.moving = any(speeds)
        ms = int(ms)
        self._stop_at = time.ticks_add(time.ticks_ms(), ms) if (ms > 0 and self.moving) else None
        self.set_status(8405, f"Wheels {speeds}" + (f" for {ms} ms" if self._stop_at else ""))

    def stop(self):
        self._stop_at = None
        self.moving = False
        if self.i2c is None:
            return
        try:
            self._write([0, 0, 0, 0])
            self.set_status(8406, "Stopped")
        except OSError as e:
            self.set_status(8404, f"RoverC write failed: {e}")

    def update(self):
        if self._stop_at is not None and time.ticks_diff(time.ticks_ms(), self._stop_at) >= 0:
            self.stop()
            self.events["roverc.stopped"].publish(None)

    # ------------------------------------------------------------------ commands

    def _speed(self, speed):
        return self.settings["default_speed"] if speed is None else speed

    def forward(self, speed=None, ms=0):
        self.drive(forward=self._speed(speed), ms=ms)

    def back(self, speed=None, ms=0):
        self.drive(forward=-self._speed(speed), ms=ms)

    def left(self, speed=None, ms=0):
        self.drive(sideways=-self._speed(speed), ms=ms)

    def right(self, speed=None, ms=0):
        self.drive(sideways=self._speed(speed), ms=ms)

    def turn_left(self, speed=None, ms=0):
        self.drive(turn=-self._speed(speed), ms=ms)

    def turn_right(self, speed=None, ms=0):
        self.drive(turn=self._speed(speed), ms=ms)

    def motors(self, m1, m2, m3, m4, ms=0):
        """Set the four wheel speeds directly (no mixing)."""
        if self.state != self.STATE_OK:
            print("[roverc] Not ready")
            return
        speeds = [self._limit(m1), self._limit(m2), self._limit(m3), self._limit(m4)]
        try:
            self._write(speeds)
        except OSError as e:
            self.set_status(8404, f"RoverC write failed: {e}")
            return
        self.moving = any(speeds)
        ms = int(ms)
        self._stop_at = time.ticks_add(time.ticks_ms(), ms) if (ms > 0 and self.moving) else None
        self.set_status(8405, f"Wheels {speeds}")

    def get_interface(self):
        return {
            "forward": ("Drive forward: forward(speed, ms)", self.forward),
            "back": ("Drive backward: back(speed, ms)", self.back),
            "left": ("Slide left without turning: left(speed, ms)", self.left),
            "right": ("Slide right without turning: right(speed, ms)", self.right),
            "turn_left": ("Spin anticlockwise on the spot: turn_left(speed, ms)", self.turn_left),
            "turn_right": ("Spin clockwise on the spot: turn_right(speed, ms)", self.turn_right),
            "drive": ("Combined move: drive(forward, sideways, turn, ms)", self.drive),
            "motors": ("Set wheel speeds directly: motors(m1, m2, m3, m4, ms)", self.motors),
            "stop": ("Stop all wheels", self.stop),
        }

    # ------------------------------------------------------------------ events

    def get_published_events(self):
        return [
            {"name": "roverc.stopped", "description": "A timed move finished and the robot stopped"},
        ]

    def teardown(self):
        self.stop()
        self.set_status(8407, "RoverC manager torn down")
