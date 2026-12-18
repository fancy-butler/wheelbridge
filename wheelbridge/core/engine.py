# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""The engine thread: read wheel -> run mode -> send MIDI -> push feel.

Runs at ~500 Hz independent of the UI. The UI reads `snapshot()` and calls
the small command methods; it never touches hardware itself.
"""
from __future__ import annotations

import copy
import threading
import time
import traceback
from dataclasses import dataclass, field

from . import feel as feelmod
from .config import Config
from .midi import MidiOut
from .modes import EncoderMode, FineMode, clamp, pedal_value

TICK_HZ = 500
FEEL_EVERY = 2          # FFB updates at TICK_HZ / FEEL_EVERY = 250 Hz
STALL_S = 0.05          # a tick slower than this zeroes the force


@dataclass
class Snapshot:
    connected: bool = False
    simulated: bool = False
    device: str = "Looking for wheel…"
    has_ffb: bool = False
    ffb_effects: list = field(default_factory=list)
    midi: str = "Not connected"
    mode: str = "encoder"
    angle_deg: float = 0.0
    speed: float = 0.0
    enc_pos: float = 0.0
    enc_out: float = 0.0
    clip_depth: float = 0.0
    wall: float = 0.0
    cents: float = 0.0
    bend14: int = 8192
    pedals: list = field(default_factory=list)     # (name, value01, raw)
    raw_axes: list = field(default_factory=list)
    force: float = 0.0
    grit: float = 0.0
    tick_hz: float = 0.0
    clutch: bool = False
    buttons: list = field(default_factory=list)
    error: str = ""


class Engine(threading.Thread):
    def __init__(self, cfg: Config, simulate: bool = False):
        super().__init__(daemon=True, name="wheelbridge-engine")
        self.cfg = cfg
        self.simulate = simulate
        self.midi = MidiOut()
        self.enc = EncoderMode(cfg.encoder)
        self.fine = FineMode(cfg.fine)
        self.wheel = None
        self._snap = Snapshot()
        self._lock = threading.Lock()
        self._halt = threading.Event()
        self._cmds: list = []
        self._learn_until = 0.0
        self._learn: dict[int, list[int]] = {}
        self.ui_clutch = False      # set by the UI's hold-to-clutch button
        self.learned = 0          # bumps when new pedal calibration lands

    # ------------------------------------------------------------ UI API
    def snapshot(self) -> Snapshot:
        with self._lock:
            return copy.copy(self._snap)

    def post(self, fn) -> None:
        """Run fn() on the engine thread before the next tick."""
        with self._lock:
            self._cmds.append(fn)

    def apply_config(self, cfg: Config) -> None:
        def do():
            old_port, old_rot = self.cfg.midi_port, self.cfg.rotation_deg
            mode_changed = cfg.mode != self.cfg.mode
            self.cfg = cfg
            self.enc.s = cfg.encoder
            self.fine.s = cfg.fine
            if self.wheel is not None:
                self.wheel.rotation_deg = cfg.rotation_deg
            if cfg.midi_port != old_port:
                self.midi.open(cfg.midi_port or None)
            if mode_changed:
                self.enc.overshoot = self.fine.overshoot = 0.0
                if cfg.mode == "fine" and cfg.fine.send_rpn:
                    self.midi.bend_range(cfg.fine.channel, cfg.fine.bend_range)
            if old_rot != cfg.rotation_deg:
                self._last_deg = None
        self.post(do)

    def recenter(self) -> None:
        self.post(self.fine.recenter)

    def set_encoder_value(self, v: float) -> None:
        def do():
            self.enc.pos = clamp(v, 0.0, self.enc.pos_max)
            self.enc.overshoot = 0.0
        self.post(do)

    def send_bend_range(self) -> None:
        self.post(lambda: self.midi.bend_range(self.cfg.fine.channel, self.cfg.fine.bend_range))

    def learn_pedals(self, seconds: float = 6.0) -> None:
        def do():
            self._learn = {}
            self._learn_until = time.monotonic() + seconds
        self.post(do)

    @property
    def learning(self) -> bool:
        return time.monotonic() < self._learn_until

    def stop(self) -> None:
        self._halt.set()

    # ------------------------------------------------------------ thread
    def _connect(self) -> None:
        if self.simulate:
            from ..hw.sim import SimWheel
            self.wheel = SimWheel(self.cfg.rotation_deg)
            return
        from ..hw.sdl_wheel import SdlWheel
        w = SdlWheel(self.cfg.rotation_deg, self.cfg.device_hint or None)
        if w.open():
            self.wheel = w
        else:
            w.close()

    def run(self) -> None:
        self.midi.open(self.cfg.midi_port or None)
        if self.cfg.mode == "fine" and self.cfg.fine.send_rpn:
            self.midi.bend_range(self.cfg.fine.channel, self.cfg.fine.bend_range)
        self._last_deg = None
        period = 1.0 / TICK_HZ
        last_t = time.perf_counter()
        next_retry = 0.0
        tick = 0
        rate_t, rate_n, rate = last_t, 0, 0.0
        err = ""
        try:
            while not self._halt.is_set():
                with self._lock:
                    cmds, self._cmds = self._cmds, []
                for fn in cmds:
                    try:
                        fn()
                    except Exception as e:  # keep running whatever the UI asks
                        err = f"{type(e).__name__}: {e}"

                if self.wheel is None:
                    now = time.monotonic()
                    if now >= next_retry:
                        next_retry = now + 1.0
                        try:
                            self._connect()
                            err = ""
                        except Exception as e:
                            err = str(e)
                    self._publish(None, None, 0.0, err)
                    time.sleep(0.05)
                    continue

                t = time.perf_counter()
                dt = t - last_t
                last_t = t
                try:
                    axes = self.wheel.read_axes()
                except Exception as e:
                    err = str(e)
                    self._drop_wheel()
                    continue

                try:
                    btns = self.wheel.read_buttons()
                except Exception:
                    btns = []
                self._buttons = btns
                target = self._process(axes, dt)
                tick += 1
                if tick % FEEL_EVERY == 0:
                    if dt > STALL_S:
                        target = feelmod.FeelTarget()
                    self.wheel.apply_feel(target)

                rate_n += 1
                if t - rate_t >= 0.5:
                    rate, rate_n, rate_t = rate_n / (t - rate_t), 0, t
                self._publish(axes, target, rate, err)

                slack = period - (time.perf_counter() - t)
                if slack > 0:
                    time.sleep(slack)
        except Exception:
            err = traceback.format_exc(limit=3)
            self._publish(None, None, 0.0, err)
        finally:
            self._drop_wheel()
            self.midi.close()

    def _drop_wheel(self) -> None:
        if self.wheel is not None:
            try:
                self.wheel.stop_feel()
                self.wheel.close()
            except Exception:
                pass
        self.wheel = None
        self._last_deg = None

    # ------------------------------------------------------------ logic
    def _process(self, axes: list[int], dt: float):
        cfg = self.cfg
        wa = cfg.wheel_axis
        raw = axes[wa] if 0 <= wa < len(axes) else 0
        half = cfg.rotation_deg / 2
        deg = raw / 32767.0 * half
        if cfg.invert_wheel:
            deg = -deg
        if self._last_deg is None:
            delta = 0.0
        else:
            delta = deg - self._last_deg
            if abs(delta) > half:      # wrap or re-range: ignore the jump
                delta = 0.0
        self._last_deg = deg
        self._angle = deg
        self._turn_speed = delta / dt if dt > 0 else 0.0

        mode = self.enc if cfg.mode == "encoder" else self.fine
        btns = getattr(self, "_buttons", [])
        cb = cfg.clutch_button
        self._clutch = self.ui_clutch or (0 <= cb < len(btns) and bool(btns[cb]))
        if not self._clutch:
            mode.feed(delta, max(dt, 1e-4))

        if cfg.mode == "encoder":
            s = cfg.encoder
            self.midi.cc(s.channel, s.cc, self.enc.output, s.hires)
            if 0 <= s.velocity_cc <= 127:
                self.midi.cc7(s.channel, s.velocity_cc, self.enc.velocity_value)
        else:
            self.midi.pitch_bend(cfg.fine.channel, self.fine.bend14)

        now = time.monotonic()
        learning = now < self._learn_until
        self._pedal_vals = []
        for p in cfg.pedals:
            if not (0 <= p.axis < len(axes)):
                continue
            r = axes[p.axis]
            if learning:
                lo_hi = self._learn.setdefault(p.axis, [r, r])
                lo_hi[0], lo_hi[1] = min(lo_hi[0], r), max(lo_hi[1], r)
            elif self._learn and p.axis in self._learn:
                lo, hi = self._learn[p.axis]
                if hi - lo > 2000:
                    p.raw_min, p.raw_max = lo, hi
            v = pedal_value(r, p)
            self._pedal_vals.append((p.name, v, r, p.enabled))
            if p.enabled:
                self.midi.cc(p.channel, p.cc, v, p.hires)
        if not learning and self._learn:
            self._learn = {}
            self.learned += 1

        if self._clutch:
            # Clutch: value frozen, the base gently springs the wheel home so
            # you can keep winding in one direction like a ratchet.
            fs = cfg.feel
            pull = clamp(-deg / 90.0, -1.0, 1.0) * cfg.clutch_return
            f = clamp(pull, -1.0, 1.0) * clamp(fs.torque_cap, 0.0, 1.0) if fs.enabled else 0.0
            return feelmod.FeelTarget(force=-f if fs.invert_force else f,
                                      damping=fs.damping * fs.torque_cap if fs.enabled else 0.0)
        return feelmod.compute(cfg.feel, mode, self._turn_speed)

    def _publish(self, axes, target, rate, err) -> None:
        w = self.wheel
        s = Snapshot(
            connected=w is not None,
            simulated=bool(getattr(w, "simulated", False)),
            device=getattr(w, "name", "Looking for wheel…") if w else "Looking for wheel… (plug it in)",
            has_ffb=bool(getattr(w, "has_ffb", False)),
            ffb_effects=list(getattr(w, "ffb_effects", [])),
            midi=self.midi.port_label,
            mode=self.cfg.mode,
            error=err,
            tick_hz=rate,
        )
        if axes is not None:
            s.raw_axes = list(axes)
            s.angle_deg = getattr(self, "_angle", 0.0)
            s.speed = self.enc.speed
            s.enc_pos, s.enc_out = self.enc.pos, self.enc.output
            s.clip_depth = self.enc.clip_depth
            s.wall = self.enc.wall if self.cfg.mode == "encoder" else self.fine.wall
            s.cents, s.bend14 = self.fine.cents, self.fine.bend14
            s.pedals = list(getattr(self, "_pedal_vals", []))
            s.clutch = bool(getattr(self, "_clutch", False))
            s.buttons = list(getattr(self, "_buttons", []))
        if target is not None:
            s.force, s.grit = target.force, target.grit
        with self._lock:
            self._snap = s
