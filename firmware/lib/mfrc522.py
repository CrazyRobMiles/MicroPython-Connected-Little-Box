"""Minimal MFRC522 driver for MicroPython (Raspberry Pi Pico).

Every tag operation is available as a plain method that waits for the result
and as a *_steps() generator that never waits (see "talking to the tag").

Supports ISO 14443A tags:
  * detecting and selecting a tag (4, 7 or 10 byte UIDs)
  * reading MIFARE Ultralight / NTAG2xx pages
  * authenticating to and reading MIFARE Classic blocks
"""

import time

# ---- MFRC522 registers ----
_COMMAND = 0x01
_COM_IRQ = 0x04
_DIV_IRQ = 0x05
_ERROR = 0x06
_STATUS2 = 0x08
_FIFO_DATA = 0x09
_FIFO_LEVEL = 0x0A
_CONTROL = 0x0C
_BIT_FRAMING = 0x0D
_COLL = 0x0E
_MODE = 0x11
_TX_CONTROL = 0x14
_TX_ASK = 0x15
_CRC_RESULT_H = 0x21
_CRC_RESULT_L = 0x22
_RF_CFG = 0x26
_T_MODE = 0x2A
_T_PRESCALER = 0x2B
_T_RELOAD_H = 0x2C
_T_RELOAD_L = 0x2D
_VERSION = 0x37

# ---- MFRC522 commands ----
_CMD_IDLE = 0x00
_CMD_CALC_CRC = 0x03
_CMD_TRANSCEIVE = 0x0C
_CMD_MF_AUTHENT = 0x0E
_CMD_SOFT_RESET = 0x0F

# ---- Tag (PICC) commands ----
PICC_REQA = 0x26
PICC_WUPA = 0x52
PICC_HLTA = 0x50
PICC_READ = 0x30
PICC_AUTH_KEY_A = 0x60
PICC_AUTH_KEY_B = 0x61
_SELECT_CMDS = (0x93, 0x95, 0x97)  # cascade levels 1, 2, 3


class MFRC522Error(Exception):
    pass


class NoTagError(MFRC522Error):
    """No tag answered (timeout)."""
    pass


class MFRC522:
    def __init__(self, spi, cs, rst=None):
        """spi: a configured machine.SPI (mode 0, <= 10 MHz)
        cs:  machine.Pin (output) connected to SDA/SS
        rst: machine.Pin (output) connected to RST, or None
        """
        self.spi = spi
        self.cs = cs
        self.rst = rst
        # Reused for single register reads and writes, which are by far the
        # most common, so they need no memory allocation
        self._tx = bytearray(2)
        self._rx = bytearray(2)
        self.cs(1)
        self.reset()

    # ---------- low level register access ----------

    def _write(self, reg, data):
        if isinstance(data, int):
            tx = self._tx
            tx[0] = (reg << 1) & 0x7E
            tx[1] = data
            self.cs(0)
            self.spi.write(tx)
            self.cs(1)
            return
        self.cs(0)
        self.spi.write(bytes(((reg << 1) & 0x7E,)))
        self.spi.write(bytes(data))
        self.cs(1)

    def _read(self, reg):
        tx = self._tx
        tx[0] = ((reg << 1) & 0x7E) | 0x80
        tx[1] = 0
        self.cs(0)
        self.spi.write_readinto(tx, self._rx)
        self.cs(1)
        return self._rx[1]

    def _set_bits(self, reg, mask):
        self._write(reg, self._read(reg) | mask)

    def _clear_bits(self, reg, mask):
        self._write(reg, self._read(reg) & (~mask & 0xFF))

    # ---------- setup ----------

    def reset(self):
        if self.rst is not None:
            self.rst(0)
            time.sleep_ms(2)
            self.rst(1)
            time.sleep_ms(50)
        self._write(_COMMAND, _CMD_SOFT_RESET)
        time.sleep_ms(50)
        # Timer: starts automatically after each transmission, 25 ms timeout
        self._write(_T_MODE, 0x80)
        self._write(_T_PRESCALER, 0xA9)
        self._write(_T_RELOAD_H, 0x03)
        self._write(_T_RELOAD_L, 0xE8)
        self._write(_TX_ASK, 0x40)  # force 100% ASK modulation
        self._write(_MODE, 0x3D)    # CRC preset 0x6363 (ISO 14443-3)
        self.antenna_on()

    def set_timeout(self, ms):
        """Set how long to wait for a tag to answer (default 25 ms after reset).
        The timer ticks every 25 us. Tags answer within a millisecond or two, and
        polling for an absent tag (or halting a present one) always waits the
        full time, so a short timeout keeps the rest of the program responsive."""
        reload = max(1, min(0xFFFF, int(ms * 40)))
        self._write(_T_RELOAD_H, reload >> 8)
        self._write(_T_RELOAD_L, reload & 0xFF)

    def antenna_on(self):
        if (self._read(_TX_CONTROL) & 0x03) != 0x03:
            self._set_bits(_TX_CONTROL, 0x03)

    def antenna_off(self):
        self._clear_bits(_TX_CONTROL, 0x03)

    def set_gain(self, gain):
        """gain 0-7 (7 = max, 48 dB). Default after reset is 4 (33 dB)."""
        self._write(_RF_CFG, (gain & 0x07) << 4)

    def version(self):
        """Returns the VersionReg value (0x91/0x92 genuine, 0x88/0xB2/0x12 clones)."""
        return self._read(_VERSION)

    # ---------- talking to the tag ----------
    #
    # Every exchange with a tag is split into two parts: _start() loads the
    # FIFO and sets the MFRC522 going, and _check() looks at the interrupt
    # register to see whether it has finished. The chip runs the exchange on
    # its own, so nothing needs to wait in between.
    #
    # The *_steps() methods are generators built on these. Each one yields
    # while the chip is busy and returns its result when done, so a caller
    # can advance it a step at a time (for example once per update of a
    # framework manager) without ever blocking:
    #
    #     steps = reader.request_steps(wakeup=True)
    #     ... on each update:  next(steps)  until StopIteration (result in .value)
    #
    # or chain them inside another generator with "yield from". The plain
    # methods (request, select, read, halt) run the same steps to completion.

    def _start(self, command, data, bit_framing=0x00):
        """Load data into the FIFO and start a Transceive or MFAuthent command."""
        self._write(_COMMAND, _CMD_IDLE)
        self._write(_COM_IRQ, 0x7F)      # clear all interrupt flags
        self._write(_FIFO_LEVEL, 0x80)   # flush FIFO
        self._write(_FIFO_DATA, data)
        self._write(_BIT_FRAMING, bit_framing)
        self._write(_COMMAND, command)
        if command == _CMD_TRANSCEIVE:
            self._set_bits(_BIT_FRAMING, 0x80)  # StartSend
        self._command = command
        # Back-stop in case the chip's own timer never fires
        self._deadline = time.ticks_add(time.ticks_ms(), 100)

    def _check(self):
        """Check on the command started by _start().
        Returns None while it is still running, otherwise
        (received bytes, number of valid bits received).
        Raises NoTagError if no tag answered in time."""
        command = self._command
        wait_irq = 0x10 if command == _CMD_MF_AUTHENT else 0x30  # IdleIRq / RxIRq|IdleIRq

        irq = self._read(_COM_IRQ)
        if not irq & wait_irq:
            if irq & 0x01 or time.ticks_diff(self._deadline, time.ticks_ms()) <= 0:
                self._clear_bits(_BIT_FRAMING, 0x80)
                raise NoTagError("timeout")
            return None
        self._clear_bits(_BIT_FRAMING, 0x80)

        error = self._read(_ERROR)
        if error & 0x08:
            raise MFRC522Error("collision - more than one tag in the field?")
        if error & 0x13:  # buffer overflow, parity error, protocol error
            raise MFRC522Error("communication error (ErrorReg=0x%02X)" % error)

        if command != _CMD_TRANSCEIVE:
            return b"", 0

        n = self._read(_FIFO_LEVEL)
        last_bits = self._read(_CONTROL) & 0x07
        bits = (n - 1) * 8 + last_bits if last_bits else n * 8
        received = bytes([self._read(_FIFO_DATA) for _ in range(n)])
        return received, bits

    def _communicate_steps(self, command, data, bit_framing=0x00):
        self._start(command, data, bit_framing)
        while True:
            result = self._check()
            if result is not None:
                return result
            yield

    @staticmethod
    def _run(steps):
        """Run a *_steps() generator to completion and return its result."""
        try:
            while True:
                next(steps)
        except StopIteration as e:
            return e.value

    def _communicate(self, command, data, bit_framing=0x00):
        """Run a Transceive or MFAuthent command, waiting for it to finish.
        Returns (received bytes, number of valid bits received)."""
        return self._run(self._communicate_steps(command, data, bit_framing))

    def _crc(self, data):
        # The CRC of a few bytes takes microseconds, so this one just waits
        self._write(_COMMAND, _CMD_IDLE)
        self._write(_DIV_IRQ, 0x04)      # clear CRCIRq
        self._write(_FIFO_LEVEL, 0x80)
        self._write(_FIFO_DATA, data)
        self._write(_COMMAND, _CMD_CALC_CRC)
        deadline = time.ticks_add(time.ticks_ms(), 20)
        while not (self._read(_DIV_IRQ) & 0x04):
            if time.ticks_diff(deadline, time.ticks_ms()) <= 0:
                raise MFRC522Error("CRC calculation timeout")
        self._write(_COMMAND, _CMD_IDLE)
        return bytes((self._read(_CRC_RESULT_L), self._read(_CRC_RESULT_H)))

    def _transceive_crc_steps(self, data):
        """Send data + CRC, check and strip the CRC from the response."""
        data = bytes(data)
        response, bits = yield from self._communicate_steps(_CMD_TRANSCEIVE, data + self._crc(data))
        if bits == 4:
            raise MFRC522Error("tag sent NAK 0x%X" % (response[0] & 0x0F))
        if bits < 24 or bits % 8:
            raise MFRC522Error("unexpected response length (%d bits)" % bits)
        if self._crc(response[:-2]) != response[-2:]:
            raise MFRC522Error("CRC error in response")
        return response[:-2]

    def _transceive_crc(self, data):
        return self._run(self._transceive_crc_steps(data))

    # ---------- ISO 14443A ----------

    def request_steps(self, wakeup=False):
        """Send REQA (or WUPA, which also wakes halted tags). Returns ATQA."""
        cmd = PICC_WUPA if wakeup else PICC_REQA
        self._clear_bits(_COLL, 0x80)
        atqa, bits = yield from self._communicate_steps(_CMD_TRANSCEIVE, bytes((cmd,)), 0x07)
        if bits != 16:
            raise MFRC522Error("bad ATQA (%d bits)" % bits)
        return atqa

    def request(self, wakeup=False):
        return self._run(self.request_steps(wakeup))

    def select_steps(self):
        """Anticollision + select through all cascade levels.
        Returns (uid bytes, SAK). Assumes a single tag in the field."""
        uid = bytearray()
        for sel in _SELECT_CMDS:
            data, bits = yield from self._communicate_steps(_CMD_TRANSCEIVE, bytes((sel, 0x20)))
            if len(data) != 5:
                raise MFRC522Error("bad anticollision response")
            if data[0] ^ data[1] ^ data[2] ^ data[3] != data[4]:
                raise MFRC522Error("UID checksum (BCC) error")
            response = yield from self._transceive_crc_steps(bytes((sel, 0x70)) + data)
            sak = response[0]
            if sak & 0x04:          # UID not complete: data[0] is cascade tag 0x88
                uid.extend(data[1:4])
            else:
                uid.extend(data[0:4])
                return bytes(uid), sak
        raise MFRC522Error("UID too long")

    def select(self):
        return self._run(self.select_steps())

    def halt_steps(self):
        """Put the tag into HALT state and end any MIFARE Classic session.
        A halted tag never answers, so rather than waiting for the timeout this
        only waits until the HLTA frame has been sent."""
        frame = bytes((PICC_HLTA, 0x00))
        self._start(_CMD_TRANSCEIVE, frame + self._crc(frame))
        while not self._read(_COM_IRQ) & 0x41:     # TxIRq (sent) or TimerIRq
            if time.ticks_diff(self._deadline, time.ticks_ms()) <= 0:
                break
            yield
        self._clear_bits(_BIT_FRAMING, 0x80)
        self.stop_crypto()

    def halt(self):
        self._run(self.halt_steps())

    # ---------- reading ----------

    def read_steps(self, address):
        """READ command: returns 16 bytes.
        Ultralight/NTAG: 4 pages starting at page `address`.
        MIFARE Classic: block `address` (must be authenticated first)."""
        data = yield from self._transceive_crc_steps((PICC_READ, address))
        if len(data) != 16:
            raise MFRC522Error("read returned %d bytes" % len(data))
        return data

    def read(self, address):
        return self._run(self.read_steps(address))

    def auth(self, block, key, uid, key_type=PICC_AUTH_KEY_A):
        """Authenticate to the sector containing `block` (MIFARE Classic)."""
        data = bytes((key_type, block)) + bytes(key) + bytes(uid[-4:])
        self._communicate(_CMD_MF_AUTHENT, data)
        if not (self._read(_STATUS2) & 0x08):  # MFCrypto1On
            raise MFRC522Error("authentication failed")

    def stop_crypto(self):
        self._clear_bits(_STATUS2, 0x08)
