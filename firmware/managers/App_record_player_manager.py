from managers.base_manager import CLBAppManager
import random


# Track names for the records, keyed by the track number stored on the tag.
# Track n is the nth file on the DFPlayer's MicroSD card.
TRACKS = {
    0x01: "Kendrick Lamar - Squabble Up",
    0x02: "Lil Baby - Low Down",
    0x03: "Sting - Every Breath You Take",
    0x05: "Fall Out Boy - Dance Dance",
    0x06: "Imagine Dragons - Thunder",
    0x07: "5 Seconds of Summer - Youngblood",
    0x08: "Fall Out Boy - Dance Dance 2",
    0x09: "The Commodores - Brick House",
    0x0A: "Shawn Mendes - Imagination",
    0x0B: "Neil Diamond - Sweet Caroline",
    0x0C: "Jackson 5 - ABC",
    0x0D: "Jonas Brothers - Sucker",
    0x0E: "The Beach Boys - Good Vibrations",
    0x0F: "Katy Perry - Eye of the Tiger",
    0x10: "Shania Twain - Man! I Feel Like A Woman!",
    0x11: "Katy Perry - Last Friday Night",
    0x12: "Kendrick Lamar - Not Like Us",
    0x13: "The Troggs - Wild Thing",
    0x14: "Woah Lil Baby",
    0x15: "Lola Young - Messy",
    0x16: "Lynyrd Skynyrd - Sweet Home Alabama",
    0x17: "Nick Jonas - Delicious",
    0x18: "Smash Mouth - Walking on the Sun",
    0x19: "Shawn Mendes - A Little Too Much",
    0x1A: "Shawn Mendes - Can't Imagine",
    0x1B: "The Mamas & The Papas - California Dreamin'",
    0x1C: "Billie Eilish - Birds of a Feather",
    0x1D: "X Ambassadors - Renegades",
    0x1E: "Peaches & Herb - Shake Your Groove Thing",
    0x1F: "Smash Mouth - All Star",
    0x20: "Steppenwolf - Born to be Wild",
    0x21: "Benson Boone - Beautiful Things",
    0x22: "Alex Warren - Ordinary",
    0x23: "OK Go - Here It Goes Again",
    0x24: "Rose & Bruno Mars - APT",
    0x25: "Chappell Roan - Good Luck, Babe!",
    0x26: "Chappell Roan - Pink Pony Club",
    0x27: "Marian Hill - Down",
    0x28: "Sting - Englishman In New York",
    0x29: "Sting - If I Ever Lose My Faith in You",
    0x2A: "Fall Out Boy - Centuries",
    0x2B: "Fall Out Boy - Light Em Up",
    0x2C: "Kiss - Rock and Roll All Night",
    0x2D: "Rick James - Super Freak",
}


class Manager(CLBAppManager):
    version = "1.3.0"
    name = "RFID Record Player"
    file = "App_record_player"
    desc = "Plays a track from a DFPlayer when an RFID record is placed on the reader, with a spinning neopixel ring"

    app_default_settings = {
        "rfid": {
            "enabled": True,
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
            "data_byte": 3
        },
        "dfplayer": {
            "enabled": True,
            "uart_id": 1,
            "tx_pin": 8,
            "rx_pin": 9,
            "volume": 20
        },
        "pixel": {
            "enabled": True,
            "pixelpin": 19,
            "panel_width": 12,
            "panel_height": 1,
            "x_panels": 1,
            "y_panels": 1,
            "pixeltype": "RGB",
            "animation": "None",
            "panel_type": "Pixel-string"
        },
        "App_record_player": {
            "enabled": True,
            "stop_when_removed": True,
            "brightness": 0.3,
            "rpm": 33,
            "tail_length": 0.75,
            "background_level": 0.08,
            "colour_spread": 120,
            "hue_drift": 36,
            "tag_tracks": {},
            "dependencies": ["rfid", "dfplayer", "pixel"]
        }
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.player = None
        self.pixel_service = None
        self.playing = False
        self.track = None
        self._learn_mapping = None   # track (or [first, last]) for the next tag placed

    # ------------------------------------------------------------------ setup

    def setup(self, settings):
        super().setup(settings)

        if not self.enabled:
            self.state = self.STATE_DISABLED
            return

        # Own copy, so adding tags never changes the class's default template
        self.settings["tag_tracks"] = dict(self.settings.get("tag_tracks") or {})

        self.state = self.STATE_OK
        self.set_status(9101, "Record player ready")

    def setup_services(self):
        self.player = self.get_service_handle("dfplayer")
        if self.player is None:
            print("[RecordPlayer] DFPlayer service unavailable")

        self.pixel_service = self.get_service_handle("pixel")
        if self.pixel_service is None:
            print("[RecordPlayer] Pixel service unavailable")
        else:
            self.pixel_service.set_brightness(float(self.settings["brightness"]))

        self._subscribe("rfid.tag_present", self._on_record_placed)
        self._subscribe("rfid.tag_removed", self._on_record_removed)
        self._subscribe("dfplayer.track_finished", self._on_track_finished)

        self._stop_ring()
        print("[RecordPlayer] Ready. Place a record on the reader...")

    def _subscribe(self, event_name, handler):
        event = self.clb.get_event(event_name)
        if event:
            event.subscribe(handler)
        else:
            print(f"[RecordPlayer] Event {event_name} unavailable")

    # ------------------------------------------------------------------ events

    def _on_record_placed(self, event, tag):
        if self._learn_mapping is not None:
            mapping = self._learn_mapping
            self._learn_mapping = None
            self._map_tag(tag, mapping)
            self.play(self._pick_track(mapping))
            return

        track = self._track_for_tag(tag)
        if not track:
            print(f"[RecordPlayer] Tag {tag['uid_hex']} ({tag['type']}) is not a record "
                  f"and has no track - use App_record_player.learn(track) or "
                  f"learn_random(first, last) to give it one")
            return
        self.play(track)

    # ------------------------------------------------------------------ tag lookup

    @staticmethod
    def _uid_key(uid):
        """Normalise a UID so "04:a9:de..." and "04A9DE..." match."""
        return "".join(c for c in str(uid).upper() if c in "0123456789ABCDEF")

    def _find_mapping(self, uid):
        """Return the key in tag_tracks for this UID, or None."""
        key = self._uid_key(uid)
        for stored in self.settings.get("tag_tracks", {}):
            if self._uid_key(stored) == key:
                return stored
        return None

    # A tag's entry in tag_tracks is either a track number, or a [first, last]
    # list meaning "play a random track from first to last" each time.

    def _pick_track(self, mapping):
        if isinstance(mapping, (list, tuple)):
            first, last = int(mapping[0]), int(mapping[1])
            track = random.randint(first, last)
            # Don't play the same track twice in a row if there is a choice
            while track == self.track and last > first:
                track = random.randint(first, last)
            return track
        return int(mapping)

    @staticmethod
    def _describe(mapping):
        if isinstance(mapping, (list, tuple)):
            return f"a random track from {mapping[0]} to {mapping[1]}"
        name = TRACKS.get(int(mapping), "")
        return f"track {mapping}  {name}".rstrip()

    def _track_for_tag(self, tag):
        """A track given to this tag's UID in tag_tracks wins. Otherwise use
        the track number stored on a record tag (None if there isn't one)."""
        stored = self._find_mapping(tag["uid_hex"])
        if stored is not None:
            return self._pick_track(self.settings["tag_tracks"][stored])
        return tag.get("value")

    def _map_tag(self, tag, mapping):
        tracks = self.settings.setdefault("tag_tracks", {})
        old = self._find_mapping(tag["uid_hex"])
        if old is not None:
            del tracks[old]
        tracks[tag["uid_hex"]] = mapping
        self._save_settings()
        print(f"[RecordPlayer] Tag {tag['uid_hex']} now plays {self._describe(mapping)}")

    def _save_settings(self):
        try:
            self.clb.config.save()
        except Exception as e:
            print(f"[RecordPlayer] Could not save settings: {e}")

    def _tag_on_reader(self):
        for mgr in self.dependency_instances:
            if mgr.name == "rfid":
                return mgr.current_tag
        return None

    def _on_record_removed(self, event, tag):
        print("[RecordPlayer] Record removed")
        if self.settings.get("stop_when_removed", True):
            self.stop()

    def _on_track_finished(self, event, data):
        print("[RecordPlayer] Track finished")
        self._stop_animation()

    # ------------------------------------------------------------------ playback

    def play(self, track):
        track = int(track)
        name = TRACKS.get(track, "unknown track")
        print(f"[RecordPlayer] Track {track}: {name}")
        if self.player:
            self.player.play(track)
        self.track = track
        self.playing = True
        self._start_ring(track)
        self.set_status(9102, f"Playing {track}: {name}")

    def stop(self):
        if self.player:
            self.player.stop()
        self._stop_animation()

    def _stop_animation(self):
        self.playing = False
        self._stop_ring()
        self.set_status(9103, "Stopped")

    # ------------------------------------------------------------------ animation

    def _start_ring(self, track):
        """Start the pixel manager's spinner animation. It runs inside the pixel
        manager, which draws and shows each frame in the same step."""
        if not self.pixel_service:
            return
        s = self.settings
        self.pixel_service.animate(
            "spinner",
            hue=(track * 47) % 360,          # give each record its own colour
            rpm=float(s["rpm"]),
            tail_length=float(s["tail_length"]),
            background_level=float(s["background_level"]),
            colour_spread=float(s["colour_spread"]),
            hue_drift=float(s.get("hue_drift", 36)))

    def _stop_ring(self):
        if self.pixel_service:
            self.pixel_service.stop_animation()

    def update(self):
        pass

    # ------------------------------------------------------------------ commands

    def get_interface(self):
        return {
            "play": ("Play a track with the ring animation: play(track)", self.play),
            "stop": ("Stop playback and the ring animation", self.stop),
            "status": ("Show record player status", self.command_status),
            "learn": ("Give a tag a track: learn(track) - uses the tag on the reader, or the next one placed", self.command_learn),
            "learn_random": ("Make a tag play a random track: learn_random(first, last) - tag on the reader, or the next one placed", self.command_learn_random),
            "forget": ("Remove a tag's track: forget() for the tag on the reader, or forget(\"04:A9:...\")", self.command_forget),
            "tags": ("List the tags that have been given tracks", self.command_tags),
        }

    def command_learn(self, track):
        self._learn(int(track))

    def command_learn_random(self, first, last):
        first, last = int(first), int(last)
        if first > last:
            first, last = last, first
        if first < 1:
            print("[RecordPlayer] Track numbers start at 1")
            return
        self._learn([first, last])

    def _learn(self, mapping):
        tag = self._tag_on_reader()
        if tag is not None:
            self._map_tag(tag, mapping)
            self.play(self._pick_track(mapping))
        else:
            self._learn_mapping = mapping
            print(f"[RecordPlayer] Place a tag on the reader to make it play {self._describe(mapping)}")

    def command_forget(self, uid=None):
        self._learn_mapping = None
        if uid is None:
            tag = self._tag_on_reader()
            if tag is None:
                print("[RecordPlayer] No tag on the reader - use forget(\"04:A9:...\")")
                return
            uid = tag["uid_hex"]
        stored = self._find_mapping(uid)
        if stored is None:
            print(f"[RecordPlayer] Tag {uid} has no track")
            return
        del self.settings["tag_tracks"][stored]
        self._save_settings()
        print(f"[RecordPlayer] Tag {stored} no longer has a track")

    def command_tags(self):
        tracks = self.settings.get("tag_tracks", {})
        if not tracks:
            print("[RecordPlayer] No tags have been given tracks")
            return
        for uid, mapping in tracks.items():
            print(f"  {uid}  ->  {self._describe(mapping)}")

    def command_status(self):
        if self.playing:
            print(f"[RecordPlayer] Playing track {self.track}: {TRACKS.get(self.track, 'unknown track')}")
        else:
            print("[RecordPlayer] Stopped")
        print(f"  Brightness: {self.settings['brightness']}  RPM: {self.settings['rpm']}")

    def teardown(self):
        self.playing = False
        self._stop_ring()
        self.set_status(9104, "Record player torn down")
