# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""A fake wheel the UI drives with the mouse. Same interface as SdlWheel."""
from __future__ import annotations

import threading

from ..core.feel import FeelTarget


class SimWheel:
    name = "Simulated wheel"
    simulated = True
    has_ffb = False
    ffb_effects: list[str] = []

    def __init__(self, rotation_deg: float = 900.0, n_axes: int = 4):
        self.rotation_deg = rotation_deg
        self._lock = threading.Lock()
        self._axes = [0] + [-32768] * (n_axes - 1)
        self._buttons = [0] * 16
        self.last_feel = FeelTarget()

    # UI side
    def set_angle(self, deg: float) -> None:
        half = self.rotation_deg / 2
        deg = max(-half, min(half, deg))
        with self._lock:
            self._axes[0] = int(round(deg / half * 32767))

    def angle(self) -> float:
        with self._lock:
            return self._axes[0] / 32767 * self.rotation_deg / 2

    def set_axis(self, i: int, value01: float) -> None:
        with self._lock:
            if 0 <= i < len(self._axes):
                self._axes[i] = int(round(-32768 + value01 * 65535))

    def set_button(self, i: int, down: bool) -> None:
        with self._lock:
            if 0 <= i < len(self._buttons):
                self._buttons[i] = 1 if down else 0

    # engine side
    def read_buttons(self) -> list[int]:
        with self._lock:
            return list(self._buttons)

    def open(self) -> bool:
        return True

    def read_axes(self) -> list[int]:
        with self._lock:
            return list(self._axes)

    def apply_feel(self, f: FeelTarget) -> None:
        self.last_feel = f

    def stop_feel(self) -> None:
        self.last_feel = FeelTarget()

    def close(self) -> None:
        pass
