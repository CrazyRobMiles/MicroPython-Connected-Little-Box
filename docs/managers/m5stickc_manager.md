[← Back to README](../../README.md)

# M5StickC Manager

Board support for the original M5Stack M5StickC. It switches on the screen's power and backlight through the AXP192 power management chip, drives the 160x80 colour LCD, and shows a startup message once every manager has been set up, so you can see that the box is running.

The screen driver is in `graphics/m5stickc_lcd.py`. It draws into a framebuf and uses the built-in 8x8 font, scaled up for larger text.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `enabled` | bool | true | Enable/disable the manager |
| `startup_message` | string | "CLB running" | Text shown when all managers have started |
| `rotation` | int | 1 | Screen orientation: 1 or 3 (the two landscape directions) |
| `x_offset` | int | 1 | Column offset of the visible area in the panel's memory |
| `y_offset` | int | 26 | Row offset of the visible area in the panel's memory |
| `text_scale` | int | 2 | Size of text for `message` and `text` |
| `backlight_mv` | int | 3000 | Backlight voltage in millivolts (1800-3300) |

## Services (Commands)

| Service | Description |
|---------|-------------|
| `message(text)` | Clear the screen and show text centred, wrapped onto several lines. Long text switches to the small font |
| `text(x, y, text)` | Draw text at a position |
| `clear()` | Clear the screen |

## Events

This manager does not emit any events.

## Dependencies

This manager has no dependencies.

## States

- `ok` - Screen powered and ready
- `disabled` - Disabled in settings
- `error` - The screen or power chip could not be set up

## Example Settings

```json
{
    "m5stickc": {
        "enabled": true,
        "startup_message": "CLB running",
        "rotation": 1,
        "x_offset": 1,
        "y_offset": 26,
        "text_scale": 2,
        "backlight_mv": 3000
    }
}
```

## Console Usage

```
m5stickc.message("Hello")
m5stickc.text(0, 0, "Top left")
m5stickc.clear()
```

## Code Usage

```python
screen = self.get_service_handle("m5stickc")
screen.message("Ready to scan")
```

## Notes

- Only the AXP192's LCD supply bits are changed, so the Grove 5V output and the other power rails are left as they were.
- The power chip is on I2C bus 0 (G21/G22). The hat connector (G0/G26) is free for other managers, such as the RoverC.
- If the picture is upside down, set `rotation` to 3. If it is shifted or has a stripe of random pixels on one edge, adjust `x_offset` and `y_offset`.

---

[↑ Back to README](../../README.md)
