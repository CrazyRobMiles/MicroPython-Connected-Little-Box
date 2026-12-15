[← Back to README](../../README.md)

# RoverC Manager

Drives an M5Stack RoverC hat (four Mecanum wheels) fitted to an M5StickC. The robot can drive forwards and backwards, slide sideways without turning, spin on the spot, or combine all three.

Speeds are percentages from -100 to 100. Every move command takes an optional time in milliseconds: when it runs out the robot stops and `roverc.stopped` is published. With no time, the robot keeps moving until `stop` is called.

## Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `enabled` | bool | true | Enable/disable the manager |
| `i2c_id` | int | 1 | I2C bus. Bus 0 is used by the M5StickC's own power chip |
| `sda_pin` | int | 0 | Hat connector SDA (G0) |
| `scl_pin` | int | 26 | Hat connector SCL (G26) |
| `address` | int | 56 (0x38) | RoverC I2C address |
| `default_speed` | int | 50 | Speed used when a command is given no speed |
| `max_speed` | int | 100 | Upper limit for any wheel speed (up to 127) |
| `motor_invert` | list of 4 bool | all false | Reverse a wheel that turns the wrong way |

## Services (Commands)

| Service | Description |
|---------|-------------|
| `forward(speed, ms)` | Drive forward |
| `back(speed, ms)` | Drive backward |
| `left(speed, ms)` | Slide left without turning |
| `right(speed, ms)` | Slide right without turning |
| `turn_left(speed, ms)` | Spin anticlockwise on the spot |
| `turn_right(speed, ms)` | Spin clockwise on the spot |
| `drive(forward, sideways, turn, ms)` | Combined move. Positive values are ahead, right and clockwise |
| `motors(m1, m2, m3, m4, ms)` | Set the four wheel speeds directly, with no mixing |
| `stop()` | Stop all wheels |

## Events

| Event | Data | When |
|-------|------|------|
| `roverc.stopped` | None | A timed move finished and the robot stopped |

## Dependencies

This manager has no dependencies.

## States

- `ok` - RoverC found and stopped, ready to move
- `disabled` - Disabled in settings
- `error` - The RoverC did not answer on the I2C bus (hat not fitted, or its power switch is off)

## Motor Layout

Seen from above, front at the top:

```
1 front-left    2 front-right
3 rear-left     4 rear-right
```

## Example Settings

```json
{
    "roverc": {
        "enabled": true,
        "i2c_id": 1,
        "sda_pin": 0,
        "scl_pin": 26,
        "address": 56,
        "default_speed": 50,
        "max_speed": 100,
        "motor_invert": [false, false, false, false]
    }
}
```

## Console Usage

```
roverc.forward(40, 1000)
roverc.right(40, 1000)
roverc.turn_left(30, 500)
roverc.drive(40, 20, 0, 2000)
roverc.stop()
```

## Code Usage

```python
rover = self.get_service_handle("roverc")
rover.forward(50, 1000)

def on_stopped(event, data):
    rover.turn_right(30, 500)

self.clb.get_event("roverc.stopped").subscribe(on_stopped)
```

## Notes

- When the robot is turning and moving at the same time, the forward and sideways speeds are scaled down to leave room for the turn.
- Test new moves with the robot lifted off the table, or with short times.

---

[↑ Back to README](../../README.md)
