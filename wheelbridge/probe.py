# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""`wheelbridge probe`: list what SDL sees, watch axes, optionally test FFB.

Prints a plain-text report you can paste anywhere. Works the same on Linux,
Windows and macOS.
"""
from __future__ import annotations

import argparse
import ctypes
import time


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="wheelbridge probe")
    ap.add_argument("--seconds", type=float, default=15.0, help="how long to watch axes")
    ap.add_argument("--pulse", action="store_true", help="play a gentle force pulse to check direction")
    ap.add_argument("--strength", type=float, default=0.12, help="pulse strength 0-0.3 (default 0.12)")
    a = ap.parse_args(argv)

    from .hw.sdl_wheel import SdlWheel, _load_sdl
    S = _load_sdl()
    S.SDL_SetHint(S.SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, b"1")
    if not S.SDL_Init(S.SDL_INIT_JOYSTICK | S.SDL_INIT_HAPTIC):
        print("SDL_Init failed:", S.SDL_GetError())
        return 1
    v = S.SDL_GetVersion()
    out = ["WHEELBRIDGE PROBE", f"SDL {v // 1000000}.{v // 1000 % 1000}.{v % 1000}"]

    count = ctypes.c_int(0)
    ids = S.SDL_GetJoysticks(ctypes.byref(count))
    if not count.value:
        print("\n".join(out + ["No joysticks found. Is the wheel plugged in and powered?"]))
        return 1
    for i in range(count.value):
        jid = ids[i]
        nm = (S.SDL_GetJoystickNameForID(jid) or b"?").decode(errors="replace")
        out.append(f"  [{i}] {nm}  vid={S.SDL_GetJoystickVendorForID(jid):04x} pid={S.SDL_GetJoystickProductForID(jid):04x}")
    S.SDL_free(ids)

    w = SdlWheel()
    w.sdl = S
    target = w._find()
    w.js = S.SDL_OpenJoystick(target)
    w.name = (S.SDL_GetJoystickName(w.js) or b"?").decode(errors="replace")
    w.n_axes = S.SDL_GetNumJoystickAxes(w.js)
    out.append(f"Using: {w.name}")
    out.append(f"Axes: {w.n_axes}  Buttons: {S.SDL_GetNumJoystickButtons(w.js)}  Hats: {S.SDL_GetNumJoystickHats(w.js)}")
    w._open_haptic()
    if w.haptic:
        out.append(f"Force feedback: yes  effects: {', '.join(w.ffb_effects) or 'none listed'}")
        out.append(f"  max effects: {S.SDL_GetMaxHapticEffects(w.haptic)}  haptic axes: {S.SDL_GetNumHapticAxes(w.haptic)}")
    else:
        out.append("Force feedback: not available through SDL on this system")
    print("\n".join(out))

    print(f"\nFor the next {a.seconds:.0f} s: turn the wheel lock to lock, then press each pedal fully.")
    lo = [32767] * w.n_axes
    hi = [-32768] * w.n_axes
    seen = [set() for _ in range(w.n_axes)]
    end = time.monotonic() + a.seconds
    shown = 0.0
    while time.monotonic() < end:
        ax = w.read_axes()
        for i, r in enumerate(ax):
            lo[i], hi[i] = min(lo[i], r), max(hi[i], r)
            if len(seen[i]) < 70000:
                seen[i].add(r)
        now = time.monotonic()
        if now - shown > 0.05:
            shown = now
            line = "  ".join(f"A{i}:{r:+6d}" for i, r in enumerate(ax))
            print("\r" + line, end="", flush=True)
        time.sleep(0.004)
    print()
    rep = ["", "Axis ranges seen:"]
    moving = []
    for i in range(w.n_axes):
        span = hi[i] - lo[i]
        tag = ""
        if span > 20000:
            moving.append(i)
        rep.append(f"  A{i}: {lo[i]:+6d} .. {hi[i]:+6d}  span {span:5d}  distinct {len(seen[i])}{tag}")
    if moving:
        guess = max(moving, key=lambda i: len(seen[i]))
        rep.append(f"Most likely wheel axis: A{guess} (most distinct positions). Pedals: "
                   + ", ".join(f"A{i}" for i in moving if i != guess))
    print("\n".join(rep))

    if a.pulse and w.has_ffb:
        st = max(0.0, min(0.3, a.strength))
        print(f"\nHands lightly on the wheel. Pulsing at {st:.0%} for 0.4 s in 2 s…")
        time.sleep(2)
        from .core.feel import FeelTarget
        t_end = time.monotonic() + 0.4
        while time.monotonic() < t_end:
            w.apply_feel(FeelTarget(force=st))
            time.sleep(0.02)
        w.stop_feel()
        print("Which way did it pull? If it went LEFT, tick “Reverse force” in Wheel Bridge.")
    elif a.pulse:
        print("\nNo force feedback available, skipping pulse.")
    w.close()
    S.SDL_Quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
