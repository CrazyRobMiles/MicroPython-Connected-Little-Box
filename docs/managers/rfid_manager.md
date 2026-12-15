[← Back to README](../../README.md)

# RFID Manager

Reads RFID tags with an MFRC522 reader on SPI. It publishes an event when a tag is placed on the reader and another when the tag is taken away. For MIFARE Ultralight and NTAG tags it also reads one data byte from the tag and includes it in the event; the record player uses this byte as the track number.

The reader is polled in small steps, so waiting for a tag to answer never holds up the other managers. The driver is in `lib/mfrc522.py`.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `enabled` | bool | true | Enable/disable the manager |
| `spi_id` | int | 0 | SPI bus |
| `sck_pin` | int | 2 | SPI clock |
| `mosi_pin` | int | 3 | SPI MOSI |
| `miso_pin` | int | 4 | SPI MISO |
| `cs_pin` | int | 5 | Reader chip select (SDA/SS on the board) |
| `rst_pin` | int | 20 | Reader reset |
| `baudrate` | int | 1000000 | SPI speed |
| `poll_interval_ms` | int | 100 | Time between checks for a tag |
| `timeout_ms` | int | 25 | How long to wait for a tag to answer |
| `removal_misses` | int | 3 | Missed polls in a row before the tag counts as removed |
| `data_page` | int | 7 | Ultralight/NTAG page holding the data byte |
| `data_byte` | int | 3 | Byte within that page (0-3) |

## Services (Commands)

| Service | Description |
|---------|-------------|
| `tag()` | Show the tag currently on the reader |
| `last()` | Show the last tag that was read |
| `read(page)` | Read 16 bytes (4 pages) from an Ultralight/NTAG tag |

## Events

| Event | Data | When |
|-------|------|------|
| `rfid.tag_present` | Tag dictionary (see below) | A tag is placed on the reader |
| `rfid.tag_removed` | The tag dictionary of the tag that left | The tag has been missing for `removal_misses` polls |

The tag dictionary contains:

| Key | Description |
|-----|-------------|
| `uid` / `uid_hex` | The tag's unique ID, as bytes and as text such as `04:A2:1B:...` |
| `atqa`, `sak` | Values the tag returned when it was selected |
| `type` | Tag type, for example "MIFARE Ultralight / NTAG2xx" |
| `value` | The data byte from `data_page`/`data_byte`, or `None` for tags that need authentication |

## Dependencies

This manager has no dependencies.

## States

- `ok` - Reader found and polling
- `disabled` - Disabled in settings
- `error` - The reader did not respond (check the wiring)

## Default Wiring (Pico, SPI0)

| Reader | Pico |
|--------|------|
| SDA/SS | GP5 |
| SCK | GP2 |
| MOSI | GP3 |
| MISO | GP4 |
| RST | GP20 |
| 3.3V | 3V3 |
| GND | GND |

## Example Settings

```json
{
    "rfid": {
        "enabled": true,
        "spi_id": 0,
        "sck_pin": 2,
        "mosi_pin": 3,
        "miso_pin": 4,
        "cs_pin": 5,
        "rst_pin": 20
    }
}
```

## Console Usage

```
rfid.tag()
rfid.last()
rfid.read(4)
```

## Code Usage

```python
def on_tag(event, tag):
    print("Tag", tag["uid_hex"], "value", tag["value"])

self.clb.get_event("rfid.tag_present").subscribe(on_tag)
```

## Notes

- Power the reader from 3.3V, not 5V.
- Only Ultralight/NTAG tags (SAK 0x00) can be read without authentication, so `value` is `None` for MIFARE Classic cards and phones.

---

[↑ Back to README](../../README.md)
