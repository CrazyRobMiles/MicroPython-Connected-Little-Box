[← Back to README](../../README.md)

# UnitV Manager

Receives results from an M5Stack UnitV AI camera (Kendryte K210) over a UART and publishes them as CLB events. The UnitV runs a MaixPy `boot.py` that sends one line of text per result:

| Line from the UnitV | Meaning |
|---------------------|---------|
| `QR <payload>` | A QR code was read. `\n`, `\r` and `\\` in the payload stand for newline, carriage return and backslash. |
| `OBJ n class,x,y,w,h,conf ...` | The object detector found `n` objects in the latest frame. |

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `enabled` | bool | true | Enable/disable the manager |
| `uart_id` | int | 1 | UART to use. On ESP32, UART 0 is the USB console, so use 1 or 2 |
| `baud` | int | 115200 | Baud rate. Must match the UnitV `boot.py` |
| `rx_pin` | int | 32 | GPIO that receives from the UnitV's TX |
| `tx_pin` | int | 33 | GPIO that sends to the UnitV's RX |
| `debug` | bool | false | Print every line received from the UnitV |

## Services (Commands)

| Service | Description |
|---------|-------------|
| `qrcode` | Show the last QR code read |
| `objects` | Show the objects currently detected |
| `info` | Show how many lines have been received and when the last one arrived |
| `send` | Send a line of text to the UnitV: `send(text)` |

## Events

| Event | Data | When |
|-------|------|------|
| `unitv.qrcode` | The payload text (str) | Every time the UnitV reports a QR code. The UnitV only reports a code again if it changes, or after it has been out of view for 2 seconds. |
| `unitv.objects` | List of detections: `{"class", "x", "y", "w", "h", "conf"}` | When the set of object classes in view changes (including to an empty list) |

## Dependencies

This manager has no dependencies.

## States

- `ok` - UART open and listening
- `disabled` - Disabled in settings
- `error` - The UART could not be opened

## Wiring (M5StickC)

The M5StickC Grove port has GPIO 32 and 33. A Grove cable joins yellow to yellow and white to white, so one board's TX must be the other's RX in software. If nothing is received, swap `rx_pin` and `tx_pin`.

| Grove wire | Connect |
|------------|---------|
| Black (GND) | Yes |
| Yellow / White | Yes (the UART lines) |
| Red (5V) | Only if the UnitV is powered from the M5StickC. If both boards have their own USB power, leave it unconnected |

## Example Settings

```json
{
    "unitv": {
        "enabled": true,
        "uart_id": 1,
        "baud": 115200,
        "rx_pin": 32,
        "tx_pin": 33,
        "debug": false
    }
}
```

## Console Usage

```
unitv.qrcode()
unitv.objects()
unitv.info()
```

## Code Usage

```python
def on_qrcode(event, payload):
    print("Scanned:", payload)

clb.get_event("unitv.qrcode").subscribe(on_qrcode)
```

## Notes

- The manager reads whatever bytes are waiting and handles at most 8 complete lines per update, so it never holds up other managers.
- Lines longer than 512 characters are discarded.

---

[↑ Back to README](../../README.md)
