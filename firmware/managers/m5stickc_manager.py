from managers.base_manager import CLBDeviceManager
import sys


class Manager(CLBDeviceManager):
    """M5StickC (original) board manager.

    Powers up the screen through the AXP192 and drives the 160x80 LCD.
    Once every manager has been set up it shows startup_message, so the
    screen tells you the box is running.

    Commands:
        m5stickc.message(text)       clear the screen and show text, centred
        m5stickc.text(x, y, text)    draw text at a position
        m5stickc.clear()             clear the screen
    """

    version = "1.0.0"

    device_default_settings = {
        "startup_message": "CLB running",
        "rotation": 1,       # 1 or 3: the two landscape orientations
        "x_offset": 1,
        "y_offset": 26,
        "text_scale": 2,
        "backlight_mv": 3000,
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.lcd = None

    # ------------------------------------------------------------------ setup

    def setup(self, settings):
        super().setup(settings)

        if not self.enabled:
            self.state = self.STATE_DISABLED
            return

        try:
            from machine import I2C, Pin
            from graphics.m5stickc_lcd import M5StickCLCD, power_on_lcd

            i2c = I2C(0, scl=Pin(22), sda=Pin(21), freq=400000)
            power_on_lcd(i2c, backlight_mv=int(self.settings["backlight_mv"]))

            s = self.settings
            self.lcd = M5StickCLCD(rotation=int(s["rotation"]),
                                   x_offset=int(s["x_offset"]),
                                   y_offset=int(s["y_offset"]))
            self.lcd.clear()
            self.lcd.show()

            self.state = self.STATE_OK
            self.set_status(8301, "M5StickC screen ready")

        except Exception as e:
            sys.print_exception(e)
            self.lcd = None
            self.state = self.STATE_ERROR
            self.set_status(8302, f"M5StickC screen error: {e}")

    def setup_services(self):
        # Called once every manager has been set up: the box is now running
        if self.lcd:
            self.message(self.settings["startup_message"])

    # ------------------------------------------------------------------ drawing

    def message(self, text):
        """Clear the screen and show text centred, wrapped onto several lines."""
        if not self.lcd:
            return
        from graphics.m5stickc_lcd import WHITE
        lcd = self.lcd
        scale = int(self.settings["text_scale"])
        per_line = max(1, lcd.WIDTH // (8 * scale))
        if len(str(text)) > per_line * (lcd.HEIGHT // (10 * scale)):
            scale = 1                                    # too long: use the small font
            per_line = lcd.WIDTH // 8

        lines = self._wrap(str(text), per_line)
        line_h = 10 * scale
        y = max(0, (lcd.HEIGHT - line_h * len(lines)) // 2)

        lcd.clear()
        for line in lines:
            x = max(0, (lcd.WIDTH - lcd.text_width(line, scale)) // 2)
            lcd.text(line, x, y, WHITE, scale)
            y += line_h
        lcd.show()
        self.set_status(8303, f"Showing: {text}")

    @staticmethod
    def _wrap(text, width):
        lines = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                while len(word) > width:                 # break very long words
                    if line:
                        lines.append(line)
                        line = ""
                    lines.append(word[:width])
                    word = word[width:]
                candidate = word if not line else line + " " + word
                if len(candidate) <= width:
                    line = candidate
                else:
                    lines.append(line)
                    line = word
            lines.append(line)
        return lines

    # ------------------------------------------------------------------ commands

    def get_interface(self):
        return {
            "message": ("Clear the screen and show a message: message(text)", self.message),
            "text": ("Draw text at a position: text(x, y, text)", self.cmd_text),
            "clear": ("Clear the screen", self.cmd_clear),
        }

    def cmd_text(self, x, y, text):
        if not self.lcd:
            return
        from graphics.m5stickc_lcd import WHITE
        self.lcd.text(str(text), int(x), int(y), WHITE, int(self.settings["text_scale"]))
        self.lcd.show()

    def cmd_clear(self):
        if self.lcd:
            self.lcd.clear()
            self.lcd.show()

    def teardown(self):
        self.cmd_clear()
        self.set_status(8305, "M5StickC manager torn down")
