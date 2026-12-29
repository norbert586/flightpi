"""The 2 inch Waveshare screen (ST7789V, 240x320), plus a fake one for testing.

Everything draws on a 320x240 picture. The setup commands below are the ones from
Waveshare's own driver; tests/test_screen.py checks the bytes match.
"""

import os
import time

SIZE = (320, 240)

_SETUP = [
    (0x36, [0x00]), (0x3A, [0x05]), (0x21, []),
    (0x2A, [0x00, 0x00, 0x01, 0x3F]), (0x2B, [0x00, 0x00, 0x00, 0xEF]),
    (0xB2, [0x0C, 0x0C, 0x00, 0x33, 0x33]), (0xB7, [0x35]), (0xBB, [0x1F]),
    (0xC0, [0x2C]), (0xC2, [0x01]), (0xC3, [0x12]), (0xC4, [0x20]), (0xC6, [0x0F]),
    (0xD0, [0xA4, 0xA1]),
    (0xE0, [0xD0, 0x08, 0x11, 0x08, 0x0C, 0x15, 0x39, 0x33, 0x50, 0x36, 0x13, 0x14, 0x29, 0x2D]),
    (0xE1, [0xD0, 0x08, 0x10, 0x08, 0x06, 0x06, 0x39, 0x44, 0x51, 0x0B, 0x16, 0x14, 0x2F, 0x31]),
    (0x21, []), (0x11, []), (0x29, []),
]


class Screen:
    """Wiring: DC 25, reset 27, backlight 18, plus the usual SPI pins."""

    def __init__(self, upside_down=True):
        import numpy
        import spidev
        from gpiozero import DigitalOutputDevice, PWMOutputDevice

        self._np = numpy
        self._turn = 180 if upside_down else 0
        self._reset = DigitalOutputDevice(27)
        self._dc = DigitalOutputDevice(25)
        # PWM, not on/off, so dimming really dims.
        self._light = PWMOutputDevice(18, frequency=1000, initial_value=0)
        self._spi = spidev.SpiDev(0, 0)
        self._spi.max_speed_hz = 40_000_000
        self._spi.mode = 0
        for level in (1, 0, 1):
            self._reset.value = level
            time.sleep(0.01)
        for command, data in _SETUP:
            self._send(command, data)
            if command == 0x11:
                time.sleep(0.12)  # the panel needs this long to wake up

    def _send(self, command, data=()):
        self._dc.off()
        self._spi.writebytes([command])
        if data:
            self._dc.on()
            for byte in data:
                self._spi.writebytes([byte])

    def show(self, image):
        np = self._np
        if self._turn:
            image = image.rotate(self._turn)
        rgb = np.asarray(image.convert("RGB"), dtype=np.uint8)
        out = np.empty((rgb.shape[0], rgb.shape[1], 2), dtype=np.uint8)
        out[..., 0] = (rgb[..., 0] & 0xF8) | (rgb[..., 1] >> 5)
        out[..., 1] = ((rgb[..., 1] << 3) & 0xE0) | (rgb[..., 2] >> 3)
        self._send(0x36, [0x70])
        self._send(0x2A, [0, 0, 1, 0x3F])
        self._send(0x2B, [0, 0, 0, 0xEF])
        self._send(0x2C)
        self._dc.on()
        self._spi.writebytes2(out.tobytes())

    def light(self, percent):
        self._light.value = max(0, min(100, percent)) / 100

    def close(self):
        self._light.close()
        self._spi.close()


class NoScreen:
    """Used when the screen can't be opened, so the web page still works."""

    def show(self, image):
        pass

    def light(self, percent):
        pass

    def close(self):
        pass


class FakeScreen:
    """Saves what would be on the screen to a PNG."""

    def __init__(self, path):
        self.path = str(path)
        self.brightness = None
        self.frames = 0

    def show(self, image):
        assert image.size == SIZE, image.size
        temp = self.path + ".tmp.png"
        image.save(temp)
        os.replace(temp, self.path)
        self.frames += 1

    def light(self, percent):
        self.brightness = percent

    def close(self):
        pass
