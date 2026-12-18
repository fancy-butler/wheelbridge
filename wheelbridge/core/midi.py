# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""MIDI output with de-duplication and 14-bit helpers.

Linux and macOS get a virtual port named "Wheel Bridge" that any synth or DAW
can see. Windows can't create virtual ports without a driver, so there you
pick an existing port (loopMIDI, Windows MIDI Services loopback, or a hardware
synth) by name.
"""
from __future__ import annotations

import sys
import threading

PORT_NAME = "Wheel Bridge"
VIRTUAL_OK = sys.platform != "win32"


class MidiOut:
    def __init__(self):
        self._out = None
        self._lock = threading.Lock()
        self._last: dict[tuple, int] = {}
        self.port_label = "Not connected"
        self.sent = 0

    # ------------------------------------------------------------ ports
    @staticmethod
    def list_ports() -> list[str]:
        try:
            import rtmidi
            m = rtmidi.MidiOut()
            ports = m.get_ports()
            del m
            return [p for p in ports if PORT_NAME not in p]
        except Exception:
            return []

    def open(self, port: str | None = None) -> str:
        """port=None -> virtual port (or first port on Windows)."""
        self.close()
        try:
            import rtmidi
        except ImportError:
            self.port_label = "python-rtmidi not installed"
            return self.port_label
        try:
            m = rtmidi.MidiOut(name=PORT_NAME)
        except Exception as e:
            # e.g. Linux without the snd-seq module loaded
            self.port_label = f"MIDI unavailable: {e}"
            return self.port_label
        try:
            if port:
                ports = m.get_ports()
                idx = next((i for i, p in enumerate(ports) if p == port or port in p), None)
                if idx is None:
                    raise RuntimeError(f"MIDI port not found: {port}")
                m.open_port(idx, PORT_NAME)
                self.port_label = ports[idx]
            elif VIRTUAL_OK:
                m.open_virtual_port(PORT_NAME)
                self.port_label = f"Virtual port “{PORT_NAME}”"
            else:
                ports = m.get_ports()
                if not ports:
                    raise RuntimeError("No MIDI ports. Install loopMIDI and make a port.")
                m.open_port(0, PORT_NAME)
                self.port_label = ports[0]
        except Exception as e:
            del m
            self.port_label = f"MIDI error: {e}"
            return self.port_label
        self._out = m
        self._last.clear()
        return self.port_label

    def close(self) -> None:
        with self._lock:
            if self._out is not None:
                try:
                    self._out.close_port()
                except Exception:
                    pass
                self._out = None
        self.port_label = "Not connected"

    @property
    def connected(self) -> bool:
        return self._out is not None

    # ------------------------------------------------------------ send
    def _send(self, msg: list[int]) -> None:
        with self._lock:
            if self._out is not None:
                self._out.send_message(msg)
                self.sent += 1

    def _changed(self, key: tuple, value: int) -> bool:
        if self._last.get(key) == value:
            return False
        self._last[key] = value
        return True

    def cc7(self, ch: int, cc: int, value01: float) -> None:
        v = max(0, min(127, round(value01 * 127)))
        if self._changed(("cc", ch, cc), v):
            self._send([0xB0 | ((ch - 1) & 15), cc & 127, v])

    def cc14(self, ch: int, cc: int, value01: float) -> None:
        """MSB on cc (0-31), LSB on cc+32, per the MIDI spec. Sends LSB first
        only when it changed, then MSB, so receivers latch a clean value."""
        if cc > 31:
            return self.cc7(ch, cc, value01)
        v = max(0, min(16383, round(value01 * 16383)))
        if not self._changed(("cc14", ch, cc), v):
            return
        st = 0xB0 | ((ch - 1) & 15)
        msb, lsb = v >> 7, v & 127
        if self._changed(("msb", ch, cc), msb):
            self._send([st, cc, msb])
        self._send([st, cc + 32, lsb])

    def cc(self, ch: int, cc: int, value01: float, hires: bool) -> None:
        (self.cc14 if hires else self.cc7)(ch, cc, value01)

    def pitch_bend(self, ch: int, v14: int) -> None:
        v = max(0, min(16383, int(v14)))
        if self._changed(("pb", ch), v):
            self._send([0xE0 | ((ch - 1) & 15), v & 127, v >> 7])

    def bend_range(self, ch: int, semitones: float) -> None:
        """RPN 0: pitch-bend sensitivity, then null the RPN."""
        st = 0xB0 | ((ch - 1) & 15)
        semis = int(semitones)
        cents = int(round((semitones - semis) * 100))
        for m in ([st, 101, 0], [st, 100, 0], [st, 6, semis & 127], [st, 38, cents & 127],
                  [st, 101, 127], [st, 100, 127]):
            self._send(m)

    def reset_cache(self) -> None:
        self._last.clear()
