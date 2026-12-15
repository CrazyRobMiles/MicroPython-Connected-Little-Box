version = "2.1.0"

from graphics.sprite import Sprite
from graphics.colours import hue_to_rgb

import random
import time

def anim_wandering_sprites(frame, no_of_sprites=30):

    frame.background_manager.start_transitions(((50,0,0),(0,50,0),(0,0,50),(0,0,0),(50,50,50)),500)

    frame.clear_sprites()

    for i in range (no_of_sprites):
        sprite = Sprite(frame)
        sprite.x = random.randint(0, frame.lightPanel.map.width)
        sprite.y = random.randint(0, frame.lightPanel.map.height)
        sprite.setColour((random.randint(0,255),random.randint(0,255),random.randint(0,255)))
        sprite.brightness = 0.3
        sprite.opacity = 0.1
        sprite.enabled = True
        sprite.startBounce(random.uniform(-0.5,0.5), random.uniform(-0.5,0.5))
        frame.add_sprite(sprite)

def anim_robot_sprites(frame, no_of_sprites=5,colour=(255,0,0)):

    frame.clear_sprites()

    for i in range (no_of_sprites):
        sprite = Sprite(frame)
        sprite.x = random.randint(0, frame.lightPanel.map.width)
        sprite.y = random.randint(0, frame.lightPanel.map.height)
        sprite.setColour(colour)
        sprite.brightness = 0.3
        sprite.opacity = 0.1
        sprite.enabled = True
        sprite.startBounce(random.uniform(-0.1,0.1), random.uniform(-0.1,0.1))
        frame.add_sprite(sprite)



class SpinnerSprite(Sprite):
    """One light in a spinner comet. Its position and colour are worked out
    from the clock rather than stepped each frame, so the rotation stays
    smooth and at the right speed even if some frames are late."""

    def __init__(self, frame, start_ms, period_ms, offset, hue, hue_offset, hue_period_ms):
        super().__init__(frame)
        self.start_ms = start_ms
        self.period_ms = period_ms          # time for one full turn of the ring
        self.offset = offset                # pixels behind the head of the comet
        self.hue = int(hue + hue_offset)
        self.hue_period_ms = hue_period_ms  # time for a full colour cycle (0 = no drift)
        self.smooth = True
        self.opacity = 0                    # add light rather than cover what is below
        self.enabled = True
        self.update()

    def update(self):
        t = time.ticks_diff(time.ticks_ms(), self.start_ms)
        turn = (t % self.period_ms) / self.period_ms
        self.x = (turn * self.width - self.offset) % self.width
        hue = self.hue
        if self.hue_period_ms:
            hue += (t % self.hue_period_ms) * 360 // self.hue_period_ms
        self.colour = hue_to_rgb(hue)


def anim_spinner(frame, hue=0, rpm=33, tail_length=0.75, background_level=0.08,
                 colour_spread=120, hue_drift=36, spacing=1.0):
    """A comet of light that circles a ring (or runs along a strip) at rpm
    revolutions per minute. The tail fades out over tail_length of the ring and
    shifts through colour_spread degrees of hue; the whole comet drifts round
    the colour wheel at hue_drift degrees per second. The ring glows at
    background_level in the base hue behind the comet."""

    frame.clear_sprites()

    width = frame.lightPanel.map.width
    start_ms = time.ticks_ms()
    period_ms = max(1, int(60000 / rpm)) if rpm > 0 else 1 << 29
    hue_period_ms = int(360000 / hue_drift) if hue_drift > 0 else 0
    tail = max(spacing, tail_length * width)

    offset = 0.0
    while offset < tail:
        level = 1.0 - offset / tail
        sprite = SpinnerSprite(frame, start_ms, period_ms, offset, hue,
                               colour_spread * offset / width, hue_period_ms)
        # neighbouring lights overlap, so scale by the spacing to keep the
        # overall brightness the same whatever the spacing
        sprite.brightness = level * level * spacing
        frame.add_sprite(sprite)
        offset += spacing

    frame.background_manager.set_col(hue_to_rgb(hue, background_level * frame.lightPanel.brightness))
