# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""The feel engine: turns mode state into force-feedback targets.

All outputs are normalised (-1..1 or 0..1) and then scaled by `torque_cap`,
so no setting here can ask the motor for more than the cap allows.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from .modes import EncoderMode, FineMode, clamp


@dataclass
class FeelSettings:
    enabled: bool = True
    torque_cap: float = 0.30    # hard ceiling, fraction of the base's max
    invert_force: bool = False  # flip if the probe pulse went the wrong way
    wall: float = 1.0           # end-stop strength (fraction of cap)
    clip_push: float = 0.6      # resistance building through the clip zone
    clip_curve: float = 2.0     # >1 = gentle at the knee, steep at the end
    damping: float = 0.15       # viscous drag (passive, always safe)
    friction: float = 0.05
    grit: float = 0.35          # rumble that rises with clip depth
    grit_hz: float = 40.0
    detent: float = 0.35        # fine mode: notch strength


@dataclass
class FeelTarget:
    force: float = 0.0          # -1..1, already capped
    damping: float = 0.0        # 0..1
    friction: float = 0.0       # 0..1
    grit: float = 0.0           # 0..1, already capped
    grit_hz: float = 40.0


def compute(fs: FeelSettings, mode, turning: float) -> FeelTarget:
    """`turning` is the current wheel velocity sign/size in deg/s; used so the
    clip-zone resistance opposes the direction you're pushing."""
    if not fs.enabled:
        return FeelTarget()
    cap = clamp(fs.torque_cap, 0.0, 1.0)
    force = 0.0
    grit = 0.0

    if isinstance(mode, EncoderMode):
        # End stop: spring against over-travel.
        force -= fs.wall * mode.wall
        # Clip zone: pushes back toward the knee (anticlockwise = lower value).
        d = mode.clip_depth
        if d > 0:
            force -= fs.clip_push * (d ** max(fs.clip_curve, 0.1))
            grit = fs.grit * d
    elif isinstance(mode, FineMode):
        force -= fs.wall * mode.wall
        if mode.s.notch_cents > 0 and fs.detent > 0 and not mode.overshoot:
            # Sine detent field: stable at every notch, peak pull halfway.
            force -= fs.detent * math.sin(2 * math.pi * mode.notch_phase)

    force = clamp(force, -1.0, 1.0) * cap
    if fs.invert_force:
        force = -force
    return FeelTarget(
        force=force,
        damping=clamp(fs.damping, 0.0, 1.0) * cap,
        friction=clamp(fs.friction, 0.0, 1.0) * cap,
        grit=clamp(grit, 0.0, 1.0) * cap,
        grit_hz=fs.grit_hz,
    )
