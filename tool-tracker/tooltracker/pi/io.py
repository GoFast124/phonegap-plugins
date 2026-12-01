"""Ignition sense, acknowledge button and the alerter (buzzer, light, display)."""
from __future__ import annotations

from typing import Protocol


class Ignition(Protocol):
    def is_on(self) -> bool | None: ...


class AckButton(Protocol):
    def pressed(self) -> bool: ...


class Alerter(Protocol):
    def sound(self, names: list[str]) -> None: ...
    def clear(self) -> None: ...


class FakeIgnition:
    def __init__(self, on: bool | None = False):
        self.on = on

    def is_on(self) -> bool | None:
        return self.on


class FakeAckButton:
    def __init__(self):
        self.down = False

    def pressed(self) -> bool:
        return self.down


class FakeAlerter:
    def __init__(self):
        self.calls: list[tuple[str, list[str] | None]] = []

    def sound(self, names: list[str]) -> None:
        self.calls.append(("sound", list(names)))

    def clear(self) -> None:
        self.calls.append(("clear", None))


class GpioIgnition:
    """Ignition 12 V through an optocoupler pulls the GPIO pin low when on."""

    def __init__(self, pin: int = 17):
        from gpiozero import Button
        self._in = Button(pin, pull_up=True)

    def is_on(self) -> bool | None:
        return self._in.is_pressed


class NoIgnition:
    """Use when ignition sense is not wired: departure falls back to GPS speed."""

    def is_on(self) -> bool | None:
        return None


class GpioAckButton:
    """Latches presses, so a short press between two loop rounds is not missed."""

    def __init__(self, pin: int = 27, button=None):
        if button is None:
            from gpiozero import Button
            button = Button(pin, pull_up=True)
        self._btn = button
        self._latched = False
        self._btn.when_pressed = self._on_press

    def _on_press(self, *_args) -> None:
        self._latched = True

    def pressed(self) -> bool:
        was, self._latched = self._latched, False
        return was or bool(self._btn.is_pressed)


class OledAlerter:
    """Beeps the buzzer, lights the LED and lists missing tools on an SSD1306 OLED."""

    def __init__(self, buzzer_pin: int = 22, led_pin: int = 23, i2c_address: int = 0x3C):
        from gpiozero import LED, Buzzer
        from luma.core.interface.serial import i2c
        from luma.oled.device import ssd1306
        self._buzzer = Buzzer(buzzer_pin)
        self._led = LED(led_pin)
        self._display = ssd1306(i2c(port=1, address=i2c_address))

    def sound(self, names: list[str]) -> None:
        from luma.core.render import canvas
        self._led.on()
        self._buzzer.beep(on_time=0.3, off_time=0.2, n=3, background=True)
        with canvas(self._display) as draw:
            draw.text((0, 0), "TOOLS NOT IN TRUCK:", fill="white")
            for i, name in enumerate(names[:5]):
                draw.text((0, 12 + i * 10), name[:21], fill="white")
            if len(names) > 5:
                draw.text((0, 62 - 10), f"+{len(names) - 5} more", fill="white")

    def clear(self) -> None:
        self._led.off()
        self._buzzer.off()
        self._display.clear()
