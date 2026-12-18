# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""Wheel and pedal modes: pure maths, no hardware, no Qt.

Everything here works in degrees of wheel rotation and 0..1 values, so it
behaves the same whether the input is the real R5, the simulator, or a test.
"""
from __future__ import annotations

import math
from dataclasses import dataclass


def clamp(x: float, lo: float, hi: float) -> float:
    return lo if x < lo else hi if x > hi else x


# ---------------------------------------------------------------- soft clip
def soft_clip(x: float, knee: float, x_max: float) -> float:
    """Identity up to `knee`, then a tanh shoulder that lands exactly on 1.0
    at `x_max` (the end of the over-travel)."""
    if x <= knee:
        return x
    if knee >= 1.0 or x_max <= knee:
        return min(x, 1.0)
    w = 1.0 - knee
    u_max = (x_max - knee) / w
    u = (min(x, x_max) - knee) / w
    return knee + w * math.tanh(u) / math.tanh(u_max)


# ------------------------------------------------------------- encoder mode
@dataclass
class EncoderSettings:
    channel: int = 1            # MIDI channel 1-16
    cc: int = 74                # MSB controller; LSB is cc+32 when hires
    hires: bool = True          # 14-bit CC pair
    degrees_per_sweep: float = 720.0   # wheel travel for 0 -> 1
    accel: float = 0.5          # 0 = none; spinning fast covers more ground
    headroom: float = 0.25      # over-travel past 1.0 into the clip zone
    knee: float = 0.8           # output value where soft clipping starts
    velocity_cc: int = -1       # -1 off; else 7-bit CC carrying spin speed
    stop_slack_deg: float = 45.0  # how far past an end the "wall" builds over


class EncoderMode:
    """Endless encoder. Turning moves an internal position; the output is that
    position through a soft clipper. Past either end the position stops and
    `overshoot` builds instead, which the feel engine turns into a wall."""

    def __init__(self, s: EncoderSettings, start: float = 0.0):
        self.s = s
        self.pos = start
        self.overshoot = 0.0    # degrees pushed past an end (signed)
        self.speed = 0.0        # deg/s, smoothed

    @property
    def pos_max(self) -> float:
        return 1.0 + max(0.0, self.s.headroom)

    def feed(self, delta_deg: float, dt: float) -> None:
        s = self.s
        inst = abs(delta_deg) / dt if dt > 0 else 0.0
        self.speed += (inst - self.speed) * min(1.0, dt * 30.0)

        # Unwind any over-travel first, like slack against a physical stop.
        if self.overshoot and delta_deg:
            if (self.overshoot > 0) != (delta_deg > 0):
                take = min(abs(self.overshoot), abs(delta_deg))
                self.overshoot -= math.copysign(take, self.overshoot)
                delta_deg -= math.copysign(take, delta_deg)
            else:
                self.overshoot += delta_deg
                return

        gain = 1.0 + s.accel * min(self.speed / 720.0, 4.0)
        new = self.pos + delta_deg / max(s.degrees_per_sweep, 1e-6) * gain
        if new > self.pos_max:
            spill = (new - self.pos_max) * s.degrees_per_sweep / gain
            self.pos, self.overshoot = self.pos_max, spill
        elif new < 0.0:
            spill = new * s.degrees_per_sweep / gain
            self.pos, self.overshoot = 0.0, spill
        else:
            self.pos = new

    @property
    def output(self) -> float:
        return soft_clip(self.pos, self.s.knee, self.pos_max)

    @property
    def clip_depth(self) -> float:
        """0 below the knee, 1 at the very end of the over-travel."""
        span = self.pos_max - self.s.knee
        if span <= 0:
            return 0.0
        return clamp((self.pos - self.s.knee) / span, 0.0, 1.0)

    @property
    def wall(self) -> float:
        """-1..1: how hard we're leaning on an end stop (sign = direction)."""
        return clamp(self.overshoot / max(self.s.stop_slack_deg, 1.0), -1.0, 1.0)

    @property
    def velocity_value(self) -> float:
        return clamp(self.speed / 1440.0, 0.0, 1.0)


# --------------------------------------------------------- fine detune mode
@dataclass
class FineSettings:
    channel: int = 1
    degrees_per_semitone: float = 360.0  # one full turn = one semitone
    bend_range: float = 2.0     # must match the synth's pitch-bend range
    send_rpn: bool = True       # tell the synth the bend range on connect
    notch_cents: float = 100.0  # detent spacing for the feel engine (0 = off)
    stop_slack_deg: float = 45.0


class FineMode:
    """Wheel -> 14-bit pitch bend. Hard limits at +/- bend_range with the same
    over-travel wall as the encoder."""

    def __init__(self, s: FineSettings):
        self.s = s
        self.semis = 0.0
        self.overshoot = 0.0

    def feed(self, delta_deg: float, dt: float) -> None:
        s = self.s
        if self.overshoot and delta_deg:
            if (self.overshoot > 0) != (delta_deg > 0):
                take = min(abs(self.overshoot), abs(delta_deg))
                self.overshoot -= math.copysign(take, self.overshoot)
                delta_deg -= math.copysign(take, delta_deg)
            else:
                self.overshoot += delta_deg
                return
        lim = max(s.bend_range, 1e-6)
        new = self.semis + delta_deg / max(s.degrees_per_semitone, 1e-6)
        if abs(new) > lim:
            edge = math.copysign(lim, new)
            self.overshoot = (new - edge) * s.degrees_per_semitone
            self.semis = edge
        else:
            self.semis = new

    def recenter(self) -> None:
        self.semis = 0.0
        self.overshoot = 0.0

    @property
    def bend14(self) -> int:
        v = 8192 + round(self.semis / max(self.s.bend_range, 1e-6) * 8191)
        return int(clamp(v, 0, 16383))

    @property
    def cents(self) -> float:
        return self.semis * 100.0

    @property
    def wall(self) -> float:
        return clamp(self.overshoot / max(self.s.stop_slack_deg, 1.0), -1.0, 1.0)

    @property
    def notch_phase(self) -> float:
        """Signed distance to the nearest detent as a fraction of the spacing
        (-0.5..0.5). The feel engine pulls this towards 0."""
        if self.s.notch_cents <= 0:
            return 0.0
        x = self.cents / self.s.notch_cents
        return x - round(x)


# ------------------------------------------------------------------ pedals
CURVES = ("linear", "soft", "hard", "s-curve")


@dataclass
class PedalSettings:
    name: str = "Pedal"
    enabled: bool = True
    axis: int = 1               # joystick axis index (probe tells you which)
    channel: int = 1
    cc: int = 11                # expression
    hires: bool = True
    invert: bool = False
    curve: str = "linear"
    deadzone: float = 0.02      # trimmed off each end
    raw_min: int = -32768       # calibration
    raw_max: int = 32767


def pedal_value(raw: int, p: PedalSettings) -> float:
    span = p.raw_max - p.raw_min
    v = (raw - p.raw_min) / span if span else 0.0
    if p.invert:
        v = 1.0 - v
    dz = clamp(p.deadzone, 0.0, 0.4)
    v = clamp((v - dz) / (1.0 - 2 * dz), 0.0, 1.0)
    if p.curve == "soft":
        v = math.sqrt(v)
    elif p.curve == "hard":
        v = v * v
    elif p.curve == "s-curve":
        v = v * v * (3 - 2 * v)
    return v
