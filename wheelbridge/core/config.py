# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""Settings, saved as JSON in the platform's usual config folder."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields

from .feel import FeelSettings
from .modes import EncoderSettings, FineSettings, PedalSettings


def config_dir() -> str:
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "wheelbridge")


def _default_pedals() -> list[PedalSettings]:
    return [
        PedalSettings(name="Throttle", axis=1, cc=11),   # expression
        PedalSettings(name="Brake", axis=2, cc=2),       # breath
        PedalSettings(name="Clutch", axis=3, cc=4, enabled=False),  # foot
    ]


@dataclass
class Config:
    mode: str = "encoder"            # "encoder" | "fine"
    rotation_deg: float = 900.0      # must match Pit House / Boxflat
    wheel_axis: int = 0
    invert_wheel: bool = False
    clutch_button: int = -1          # wheel button that disengages (-1 = none)
    clutch_return: float = 0.5       # spring back to centre while clutched (0 = off)
    midi_port: str = ""              # "" = virtual port (or first on Windows)
    device_hint: str = ""            # part of the joystick name to prefer
    encoder: EncoderSettings = field(default_factory=EncoderSettings)
    fine: FineSettings = field(default_factory=FineSettings)
    pedals: list[PedalSettings] = field(default_factory=_default_pedals)
    feel: FeelSettings = field(default_factory=FeelSettings)

    # ---------------------------------------------------------- persistence
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Config":
        c = cls()

        def fill(obj, src):
            names = {f.name for f in fields(obj)}
            for k, v in (src or {}).items():
                if k in names and not isinstance(getattr(obj, k), (list,)) and not hasattr(getattr(obj, k), "__dataclass_fields__"):
                    setattr(obj, k, type(getattr(obj, k))(v) if getattr(obj, k) is not None else v)
            return obj

        fill(c, d)
        fill(c.encoder, d.get("encoder"))
        fill(c.fine, d.get("fine"))
        fill(c.feel, d.get("feel"))
        if isinstance(d.get("pedals"), list):
            c.pedals = [fill(PedalSettings(), p) for p in d["pedals"]]
        return c

    @staticmethod
    def path() -> str:
        return os.path.join(config_dir(), "config.json")

    @classmethod
    def load(cls) -> "Config":
        try:
            with open(cls.path(), encoding="utf-8") as f:
                return cls.from_dict(json.load(f))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        os.makedirs(config_dir(), exist_ok=True)
        tmp = self.path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_dict(), f, indent=2)
        os.replace(tmp, self.path())
