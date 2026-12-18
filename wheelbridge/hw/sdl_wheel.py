# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""Real wheel via SDL3: axes in, force feedback out.

SDL3 speaks evdev on Linux, DirectInput on Windows and IOKit on macOS, so this
one file covers all three. Every call happens on the engine thread.

Safety model
------------
* The constant-force and rumble effects are uploaded with a SHORT length
  (EFFECT_MS) and re-triggered every tick. If this process hangs or dies, the
  base stops pushing by itself within EFFECT_MS. That is the watchdog.
* Damper and friction are passive (they only resist motion) so they may run
  with infinite length.
* Every level is already scaled by the torque cap in core.feel; this file
  clamps again anyway.
"""
from __future__ import annotations

import ctypes
import os
import sys

from ..core.feel import FeelTarget

EFFECT_MS = 120
NAME_HINTS = ("moza", "346e")


def _load_sdl():
    # Prefer a system SDL3 if one exists (Arch: `sdl3`), otherwise PySDL3
    # fetches its own build on first run.
    os.environ.setdefault("SDL_CHECK_VERSION", "0")
    os.environ.setdefault("SDL_DOC_GENERATOR", "0")
    import sdl3  # noqa: WPS433
    return sdl3


class WheelError(RuntimeError):
    pass


class SdlWheel:
    simulated = False

    def __init__(self, rotation_deg: float = 900.0, prefer: str | None = None):
        self.rotation_deg = rotation_deg
        self.prefer = prefer
        self.sdl = None
        self.js = None
        self.haptic = None
        self.name = "No wheel"
        self.n_axes = 0
        self.has_ffb = False
        self.ffb_effects: list[str] = []
        self._fx: dict[str, int] = {}
        self._last = FeelTarget()

    # ---------------------------------------------------------------- open
    def open(self) -> bool:
        try:
            S = self.sdl = _load_sdl()
        except Exception as e:  # pragma: no cover - depends on machine
            raise WheelError(f"SDL3 could not load: {e}")
        S.SDL_SetHint(S.SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, b"1")
        if sys.platform == "win32":
            S.SDL_SetHint(S.SDL_HINT_JOYSTICK_THREAD, b"1")
        if not S.SDL_Init(S.SDL_INIT_JOYSTICK | S.SDL_INIT_HAPTIC):
            raise WheelError(f"SDL_Init failed: {S.SDL_GetError().decode(errors='replace')}")

        target = self._find()
        if target is None:
            return False
        self.js = S.SDL_OpenJoystick(target)
        if not self.js:
            raise WheelError(S.SDL_GetError().decode(errors="replace"))
        self.name = (S.SDL_GetJoystickName(self.js) or b"Wheel").decode(errors="replace")
        self.n_axes = S.SDL_GetNumJoystickAxes(self.js)
        self._open_haptic()
        return True

    def _find(self):
        S = self.sdl
        count = ctypes.c_int(0)
        ids = S.SDL_GetJoysticks(ctypes.byref(count))
        found = []
        for i in range(count.value):
            jid = ids[i]
            nm = (S.SDL_GetJoystickNameForID(jid) or b"").decode(errors="replace")
            vid = S.SDL_GetJoystickVendorForID(jid)
            found.append((jid, nm, vid))
        if ids:
            S.SDL_free(ids)
        if not found:
            return None
        if self.prefer:
            for jid, nm, _ in found:
                if self.prefer.lower() in nm.lower():
                    return jid
        for jid, nm, vid in found:
            if vid == 0x346E or any(h in nm.lower() for h in NAME_HINTS):
                return jid
        return found[0][0]

    def _open_haptic(self) -> None:
        S = self.sdl
        if not S.SDL_IsJoystickHaptic(self.js):
            return
        self.haptic = S.SDL_OpenHapticFromJoystick(self.js)
        if not self.haptic:
            return
        feats = S.SDL_GetHapticFeatures(self.haptic)
        names = {"constant": S.SDL_HAPTIC_CONSTANT, "sine": S.SDL_HAPTIC_SINE,
                 "spring": S.SDL_HAPTIC_SPRING, "damper": S.SDL_HAPTIC_DAMPER,
                 "friction": S.SDL_HAPTIC_FRICTION, "inertia": S.SDL_HAPTIC_INERTIA,
                 "gain": S.SDL_HAPTIC_GAIN, "autocenter": S.SDL_HAPTIC_AUTOCENTER}
        self.ffb_effects = [k for k, bit in names.items() if feats & bit]
        self.has_ffb = "constant" in self.ffb_effects
        if feats & S.SDL_HAPTIC_GAIN:
            S.SDL_SetHapticGain(self.haptic, 100)
        if feats & S.SDL_HAPTIC_AUTOCENTER:
            S.SDL_SetHapticAutocenter(self.haptic, 0)  # we decide what centres
        # Passive effects: created once, levels updated in apply_feel.
        for kind in ("damper", "friction"):
            if kind in self.ffb_effects:
                eid = S.SDL_CreateHapticEffect(self.haptic, ctypes.byref(self._condition(kind, 0.0)))
                if eid >= 0:
                    self._fx[kind] = eid
                    S.SDL_RunHapticEffect(self.haptic, eid, 1)
        if self.has_ffb:
            eid = S.SDL_CreateHapticEffect(self.haptic, ctypes.byref(self._constant(0.0)))
            if eid >= 0:
                self._fx["constant"] = eid
        if "sine" in self.ffb_effects:
            eid = S.SDL_CreateHapticEffect(self.haptic, ctypes.byref(self._sine(0.0, 40.0)))
            if eid >= 0:
                self._fx["sine"] = eid

    # ------------------------------------------------------- effect structs
    def _direction(self, d):
        S = self.sdl
        d.type = S.SDL_HAPTIC_STEERING_AXIS
        d.dir[0] = 1

    def _constant(self, level: float):
        S = self.sdl
        e = S.SDL_HapticEffect()
        e.type = S.SDL_HAPTIC_CONSTANT
        c = e.constant
        c.type = S.SDL_HAPTIC_CONSTANT
        self._direction(c.direction)
        c.length = EFFECT_MS
        c.level = int(max(-1.0, min(1.0, level)) * 32767)
        return e

    def _sine(self, mag: float, hz: float):
        S = self.sdl
        e = S.SDL_HapticEffect()
        e.type = S.SDL_HAPTIC_SINE
        p = e.periodic
        p.type = S.SDL_HAPTIC_SINE
        self._direction(p.direction)
        p.length = EFFECT_MS
        p.period = int(max(5, min(1000, 1000.0 / max(hz, 1.0))))
        p.magnitude = int(max(0.0, min(1.0, mag)) * 32767)
        return e

    def _condition(self, kind: str, amount: float):
        S = self.sdl
        bit = S.SDL_HAPTIC_DAMPER if kind == "damper" else S.SDL_HAPTIC_FRICTION
        e = S.SDL_HapticEffect()
        e.type = bit
        c = e.condition
        c.type = bit
        self._direction(c.direction)
        c.length = S.SDL_HAPTIC_INFINITY
        k = int(max(0.0, min(1.0, amount)) * 32767)
        c.right_sat[0] = c.left_sat[0] = 0xFFFF
        c.right_coeff[0] = c.left_coeff[0] = k
        return e

    # ---------------------------------------------------------------- I/O
    def read_axes(self) -> list[int]:
        S = self.sdl
        if self.js is None:
            return []
        S.SDL_UpdateJoysticks()
        if not S.SDL_JoystickConnected(self.js):
            raise WheelError("Wheel disconnected")
        return [S.SDL_GetJoystickAxis(self.js, i) for i in range(self.n_axes)]

    def read_buttons(self) -> list[int]:
        S = self.sdl
        if self.js is None:
            return []
        n = S.SDL_GetNumJoystickButtons(self.js)
        return [1 if S.SDL_GetJoystickButton(self.js, i) else 0 for i in range(n)]

    def apply_feel(self, f: FeelTarget) -> None:
        if not self.haptic:
            return
        S = self.sdl
        if "constant" in self._fx:
            eid = self._fx["constant"]
            S.SDL_UpdateHapticEffect(self.haptic, eid, ctypes.byref(self._constant(f.force)))
            S.SDL_RunHapticEffect(self.haptic, eid, 1)
        if "sine" in self._fx and (f.grit > 0.002 or self._last.grit > 0.002):
            eid = self._fx["sine"]
            S.SDL_UpdateHapticEffect(self.haptic, eid, ctypes.byref(self._sine(f.grit, f.grit_hz)))
            if f.grit > 0.002:
                S.SDL_RunHapticEffect(self.haptic, eid, 1)
        for kind, val, last in (("damper", f.damping, self._last.damping),
                                ("friction", f.friction, self._last.friction)):
            if kind in self._fx and abs(val - last) > 0.005:
                S.SDL_UpdateHapticEffect(self.haptic, self._fx[kind], ctypes.byref(self._condition(kind, val)))
        self._last = f

    def stop_feel(self) -> None:
        if self.haptic:
            try:
                self.sdl.SDL_StopHapticEffects(self.haptic)
            except Exception:
                pass
        self._last = FeelTarget()

    def close(self) -> None:
        S = self.sdl
        if S is None:
            return
        self.stop_feel()
        if self.haptic:
            for eid in self._fx.values():
                S.SDL_DestroyHapticEffect(self.haptic, eid)
            S.SDL_CloseHaptic(self.haptic)
            self.haptic = None
        if self.js:
            S.SDL_CloseJoystick(self.js)
            self.js = None
        self._fx.clear()
