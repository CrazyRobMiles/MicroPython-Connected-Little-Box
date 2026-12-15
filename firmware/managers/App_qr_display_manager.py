from managers.base_manager import CLBAppManager


class Manager(CLBAppManager):
    version = "1.0.0"
    name = "QR Code Display"
    file = "App_qr_display"
    desc = "Shows QR codes read by an M5Stack UnitV on the M5StickC screen"

    app_default_settings = {
        "m5stickc": {
            "enabled": True,
            "startup_message": "CLB running",
            "rotation": 1,
            "x_offset": 1,
            "y_offset": 26,
            "text_scale": 2,
            "backlight_mv": 3000
        },
        "unitv": {
            "enabled": True,
            "uart_id": 1,
            "baud": 115200,
            "rx_pin": 32,
            "tx_pin": 33,
            "debug": False
        },
        "App_qr_display": {
            "enabled": True,
            "dependencies": ["m5stickc", "unitv"]
        }
    }

    def __init__(self, clb):
        super().__init__(clb)
        self.screen = None

    def setup(self, settings):
        super().setup(settings)
        if not self.enabled:
            self.state = self.STATE_DISABLED
            return
        self.state = self.STATE_OK
        self.set_status(1001, "QR Code Display ready")

    def setup_services(self):
        self.screen = self.get_service_handle("m5stickc")

        qrcode = self.clb.get_event("unitv.qrcode")
        if qrcode:
            qrcode.subscribe(self.on_qrcode)
        else:
            print("[App_qr_display] Event unitv.qrcode unavailable")

    def on_qrcode(self, event, payload):
        if self.screen:
            self.screen.message(payload)

    def update(self):
        pass
