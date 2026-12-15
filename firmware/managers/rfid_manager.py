from managers.base_manager import CLBDeviceManager
from managers.event import Event
import time
import sys


class Manager(CLBDeviceManager):
    """MFRC522 RFID reader manager.

    Polls the reader every poll_interval_ms. When a tag arrives the
    rfid.tag_present event is published, and when it has been missing for
    removal_misses polls in a row rfid.tag_removed is published.

    For MIFARE Ultralight / NTAG tags (SAK 0x00) the manager also reads the
    byte at data_page/data_byte and passes it as "value" in the event. The
    record player uses this byte as the track number.

    Default wiring (Pico, SPI0):
        SDA/SS GP5, SCK GP2, MOSI GP3, MISO GP4, RST GP20, 3V3 power
    """

    version = "1.2.0"

    TAG_TYPES = {
        0x00: "MIFARE Ultralight / NTAG2xx",
        0x08: "MIFARE Classic 1K",
        0x09: "MIFARE Mini",
        0x18: "MIFARE Classic 4K",
        0x88: "MIFARE Classic 1K (Infineon)",
        0x10: "MIFARE Plus 2K",
        0x11: "MIFARE Plus 4K",
        0x20: "ISO 14443-4 (DESFire / smart card / phone)",
        0x28: "SmartMX with Classic 1K emulation",
        0x38: "SmartMX with Classic 4K emulation",
    }

    device_default_settings = {
        "spi_id": 0,
        "sck_pin": 2,
        "mosi_pin": 3,
        "miso_pin": 4,
        "cs_pin": 5,
        "rst_pin": 20,
        "baudrate": 1000000,
        "poll_interval_ms": 100,
        "timeout_ms": 25,
        "removal_misses": 3,
        "data_page": 7,
        "data_byte": 3,
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.reader = None
        self.events = {}
        self._last_poll = 0
        self._poll = None             # the poll in progress (a generator), or None
        self._misses = 0
        self.current_tag = None       # dict describing the tag on the reader, or None
        self.last_tag = None          # most recent tag seen (kept after removal)

    # ------------------------------------------------------------------ setup

    def setup(self, settings):
        super().setup(settings)

        if not self.enabled:
            self.state = self.STATE_DISABLED
            return

        self.events = {
            "rfid.tag_present": Event(
                name="rfid.tag_present",
                description="A tag was placed on the reader",
                owner=self),
            "rfid.tag_removed": Event(
                name="rfid.tag_removed",
                description="The tag was removed from the reader",
                owner=self),
        }

        try:
            from machine import Pin, SPI
            from mfrc522 import MFRC522, MFRC522Error
            self._reader_error = MFRC522Error

            s = self.settings
            spi = SPI(int(s["spi_id"]), baudrate=int(s["baudrate"]), polarity=0, phase=0,
                      sck=Pin(int(s["sck_pin"])),
                      mosi=Pin(int(s["mosi_pin"])),
                      miso=Pin(int(s["miso_pin"])))
            self.reader = MFRC522(spi,
                                  cs=Pin(int(s["cs_pin"]), Pin.OUT),
                                  rst=Pin(int(s["rst_pin"]), Pin.OUT))

            version = self.reader.version()
            if version in (0x00, 0xFF):
                self.reader = None
                self.state = self.STATE_ERROR
                self.set_status(8002, f"MFRC522 not responding (VersionReg=0x{version:02X}) - check the wiring")
                return

            self.reader.set_timeout(float(s["timeout_ms"]))

            self.state = self.STATE_OK
            self.set_status(8001, f"MFRC522 ready (version 0x{version:02X})")

        except Exception as e:
            sys.print_exception(e)
            self.reader = None
            self.state = self.STATE_ERROR
            self.set_status(8003, f"RFID setup error: {e}")

    # ------------------------------------------------------------------ polling

    # A poll is a generator (_poll_steps) that starts each exchange with the
    # tag and then yields until the MFRC522 reports that it has finished.
    # update() advances it one step at a time, so the reader never holds up
    # the other managers while it waits for a tag to answer.

    def update(self):
        if not self.enabled or self.state != self.STATE_OK:
            return

        if self._poll is None:
            now = time.ticks_ms()
            if time.ticks_diff(now, self._last_poll) < int(self.settings["poll_interval_ms"]):
                return
            self._last_poll = now
            self._poll = self._poll_steps()

        try:
            next(self._poll)
        except StopIteration:
            self._poll = None
        except self._reader_error:
            # No tag answered (or the exchange failed) - count it as a miss
            self._poll = None
            self._missed()

    def _cancel_poll(self):
        if self._poll is not None:
            self._poll.close()
            self._poll = None

    def _poll_steps(self):
        reader = self.reader
        atqa = yield from reader.request_steps(wakeup=True)   # WUPA also finds tags we halted
        uid, sak = yield from reader.select_steps()
        self._misses = 0

        if self.current_tag is None or uid != self.current_tag["uid"]:
            tag = {
                "uid": uid,
                "uid_hex": self._hex(uid, ":"),
                "atqa": self._hex(atqa),
                "sak": sak,
                "type": self.TAG_TYPES.get(sak, "unknown"),
                "value": None,
            }
            # Only Ultralight/NTAG tags can be read without authentication
            if sak == 0x00:
                try:
                    data = yield from reader.read_steps(int(self.settings["data_page"]))
                except self._reader_error as e:
                    print(f"[rfid] Error reading tag: {e} - present it again to retry")
                    yield from reader.halt_steps()
                    return
                tag["value"] = data[int(self.settings["data_byte"])]

            self.current_tag = tag
            self.last_tag = tag
            self.set_status(8004, f"Tag {tag['uid_hex']} present")
            self.events["rfid.tag_present"].publish(tag)

        yield from reader.halt_steps()

    def _missed(self):
        self._misses += 1
        if self.current_tag is not None and self._misses >= int(self.settings["removal_misses"]):
            tag = self.current_tag
            self.current_tag = None
            self.set_status(8005, "Tag removed")
            self.events["rfid.tag_removed"].publish(tag)

    @staticmethod
    def _hex(data, sep=" "):
        return sep.join("%02X" % b for b in data)

    # ------------------------------------------------------------------ commands

    def get_interface(self):
        return {
            "tag": ("Show the tag currently on the reader", self.command_tag),
            "last": ("Show the last tag that was read", self.command_last),
            "read": ("Read 16 bytes from an Ultralight/NTAG tag: read(page)", self.command_read),
        }

    def _print_tag(self, tag):
        if tag is None:
            print("[rfid] No tag")
            return
        print(f"[rfid] UID : {tag['uid_hex']}")
        print(f"       ATQA: {tag['atqa']}   SAK: {tag['sak']:02X}")
        print(f"       Type: {tag['type']}")
        if tag["value"] is not None:
            print(f"       Value: {tag['value']} (0x{tag['value']:02X})")

    def command_tag(self):
        self._print_tag(self.current_tag)
        return self.current_tag

    def command_last(self):
        self._print_tag(self.last_tag)
        return self.last_tag

    def command_read(self, page=0):
        """Read 16 bytes (4 pages) from the tag on the reader."""
        from mfrc522 import MFRC522Error

        if self.reader is None:
            print("[rfid] Reader not available")
            return None
        # This command waits for the tag, so abandon any background poll first
        self._cancel_poll()
        try:
            self.reader.request(wakeup=True)
            self.reader.select()
            data = self.reader.read(int(page))
            self.reader.halt()
        except MFRC522Error as e:
            print(f"[rfid] Read failed: {e}")
            return None

        for i in range(4):
            chunk = data[i * 4:i * 4 + 4]
            text = "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)
            print(f"  {int(page) + i:4d}  {self._hex(chunk)}  {text}")
        return data

    # ------------------------------------------------------------------ events

    def get_published_events(self):
        return [
            {"name": "rfid.tag_present", "description": "A tag was placed on the reader"},
            {"name": "rfid.tag_removed", "description": "The tag was removed from the reader"},
        ]

    def teardown(self):
        self._cancel_poll()
        if self.reader:
            try:
                self.reader.antenna_off()
            except Exception:
                pass
        self.reader = None
        self.set_status(8006, "RFID manager torn down")
