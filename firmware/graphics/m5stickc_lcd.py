# graphics/m5stickc_lcd.py
#
# Minimal driver for the M5StickC (original) screen: a 0.96" 80x160
# ST7735S on SPI, powered through the AXP192 power management chip.
#
# The whole screen is held in a framebuf (RGB565, 25.6 KB) and sent to the
# panel by show().

version = "1.0.0"

import framebuf
import time
from machine import Pin, SPI, I2C

AXP192_ADDR = 0x34

# MADCTL values for the two landscape orientations (BGR panel)
_MADCTL = {1: 0xA8, 3: 0x68}


def rgb(r, g, b):
    """RGB888 -> RGB565 with the bytes swapped, because framebuf stores
    pixels little-endian and the panel expects big-endian."""
    c = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
    return ((c & 0xFF) << 8) | (c >> 8)


BLACK = rgb(0, 0, 0)
WHITE = rgb(255, 255, 255)
GREEN = rgb(0, 255, 0)
YELLOW = rgb(255, 255, 0)


def power_on_lcd(i2c, backlight_mv=3000, logic_mv=3000):
    """Turn on AXP192 LDO2 (backlight) and LDO3 (LCD logic).
    Only the LDO2/LDO3 bits are changed, so EXTEN (Grove 5V out) and the
    other rails stay as they are."""
    def step(mv):
        return max(0, min(15, (mv - 1800) // 100))
    i2c.writeto_mem(AXP192_ADDR, 0x28, bytes([(step(backlight_mv) << 4) | step(logic_mv)]))
    enabled = i2c.readfrom_mem(AXP192_ADDR, 0x12, 1)[0]
    i2c.writeto_mem(AXP192_ADDR, 0x12, bytes([enabled | 0x0C]))


class M5StickCLCD:
    WIDTH = 160
    HEIGHT = 80

    def __init__(self, rotation=1, x_offset=1, y_offset=26,
                 sck=13, mosi=15, cs=5, dc=23, rst=18, baudrate=20_000_000):
        self.spi = SPI(1, baudrate=baudrate, polarity=0, phase=0,
                       sck=Pin(sck), mosi=Pin(mosi))
        self.cs = Pin(cs, Pin.OUT, value=1)
        self.dc = Pin(dc, Pin.OUT, value=0)
        self.rst = Pin(rst, Pin.OUT, value=1)
        self.x_offset = x_offset
        self.y_offset = y_offset
        self.buffer = bytearray(self.WIDTH * self.HEIGHT * 2)
        self.fb = framebuf.FrameBuffer(self.buffer, self.WIDTH, self.HEIGHT, framebuf.RGB565)
        self._init_panel(_MADCTL.get(rotation, _MADCTL[1]))

    # -------------------------------------------------------------- panel

    def _cmd(self, command, data=None):
        self.cs.value(0)
        self.dc.value(0)
        self.spi.write(bytes([command]))
        if data is not None:
            self.dc.value(1)
            self.spi.write(data)
        self.cs.value(1)

    def _init_panel(self, madctl):
        self.rst.value(0)
        time.sleep_ms(20)
        self.rst.value(1)
        time.sleep_ms(120)
        self._cmd(0x01)                      # SWRESET
        time.sleep_ms(150)
        self._cmd(0x11)                      # SLPOUT
        time.sleep_ms(120)
        self._cmd(0xB1, b"\x01\x2C\x2D")     # frame rate control
        self._cmd(0xB2, b"\x01\x2C\x2D")
        self._cmd(0xB3, b"\x01\x2C\x2D\x01\x2C\x2D")
        self._cmd(0xB4, b"\x07")             # column inversion
        self._cmd(0xC0, b"\xA2\x02\x84")     # power control
        self._cmd(0xC1, b"\xC5")
        self._cmd(0xC2, b"\x0A\x00")
        self._cmd(0xC3, b"\x8A\x2A")
        self._cmd(0xC4, b"\x8A\xEE")
        self._cmd(0xC5, b"\x0E")             # VCOM
        self._cmd(0x21)                      # INVON - this panel needs inversion
        self._cmd(0x36, bytes([madctl]))     # memory access / orientation
        self._cmd(0x3A, b"\x05")             # 16-bit colour
        self._cmd(0xE0, b"\x02\x1C\x07\x12\x37\x32\x29\x2D\x29\x25\x2B\x39\x00\x01\x03\x10")
        self._cmd(0xE1, b"\x03\x1D\x07\x06\x2E\x2C\x29\x2D\x2E\x2E\x37\x3F\x00\x00\x02\x10")
        self._cmd(0x13)                      # NORON
        time.sleep_ms(10)
        self._cmd(0x29)                      # DISPON
        time.sleep_ms(10)

    def show(self):
        x0, y0 = self.x_offset, self.y_offset
        x1, y1 = x0 + self.WIDTH - 1, y0 + self.HEIGHT - 1
        self._cmd(0x2A, bytes([x0 >> 8, x0 & 0xFF, x1 >> 8, x1 & 0xFF]))
        self._cmd(0x2B, bytes([y0 >> 8, y0 & 0xFF, y1 >> 8, y1 & 0xFF]))
        self._cmd(0x2C, self.buffer)

    # -------------------------------------------------------------- drawing

    def clear(self, colour=BLACK):
        self.fb.fill(colour)

    def text(self, text, x, y, colour=WHITE, scale=1):
        """Draw text with the built-in 8x8 font, optionally scaled up."""
        if scale <= 1:
            self.fb.text(text, x, y, colour)
            return
        glyph = bytearray(8 * 8 * 2)
        small = framebuf.FrameBuffer(glyph, 8, 8, framebuf.RGB565)
        for i, ch in enumerate(text):
            small.fill(0)
            small.text(ch, 0, 0, 1)
            cx = x + i * 8 * scale
            if cx >= self.WIDTH:
                break
            for gy in range(8):
                for gx in range(8):
                    if small.pixel(gx, gy):
                        self.fb.fill_rect(cx + gx * scale, y + gy * scale, scale, scale, colour)

    @staticmethod
    def text_width(text, scale=1):
        return len(text) * 8 * max(1, scale)
