# Wheel Bridge

Turn a force-feedback racing wheel and pedals into a MIDI controller for synths. It was built around the Moza R5, but anything SDL sees as a wheel should work.

- **Endless encoder → CC.** Turning moves a value up and down, with optional spin acceleration. Past a knee you choose, the value runs into a **tanh soft clip**: the wheel resists harder the deeper you push, and a rumble ("grit") rises with it. At either end there's a springy wall you can lean into.
- **Fine detune → 14-bit pitch bend.** By default one full turn of the wheel is one semitone. You feel a detent every 100 cents (adjustable). The synth's bend range is sent over RPN, so the numbers line up.
- **Pedals → expression CCs.** Throttle, brake and clutch can each send 14-bit or 7-bit CCs, with curves, deadzone and a learn-the-range button. Wheel and pedals all run at once.
- **Clutch.** Hold a wheel button (or the on-screen Clutch) to turn without changing the value. The base gently springs the wheel back to centre, so you can keep winding one way like a ratchet.
- **Simulation mode** (`wheelbridge --sim`). Drag the on-screen wheel and pedals with the mouse. Let go in the clip zone and the "motor" pushes back.
- **Probe** (`wheelbridge probe --pulse`). Prints axes, ranges, resolution and supported force-feedback effects, then plays a gentle test pulse so you can check the force direction.

Linux first, with Windows and macOS through the same code (SDL3 + RtMidi + Qt).

GPL-3.0-or-later. © 2026 Fancy Butler.

## Safety

The base is a 5.5 Nm direct-drive motor. Wheel Bridge protects you like this:

- **Torque cap.** Every force is scaled by it. The default is 30% and the slider stops at 60%.
- **Short pulses.** Constant forces and rumble go out as 120 ms pulses, renewed 250 times a second. If the app hangs, crashes or is killed, the base stops pushing within 120 ms.
- **Stall guard.** If the engine loop stalls for more than 50 ms, the force goes to zero for that tick.
- **Passive effects only for the rest.** Damping and friction can only resist motion. They never move the wheel.

Turn off Moza's own end-stop ("soft limit") and auto-centre in Pit House or Boxflat, so they don't fight the feel engine.

## Install

### Linux (fish)

From the unpacked folder:

```fish
python -m venv ~/.local/share/wheelbridge-venv; and ~/.local/share/wheelbridge-venv/bin/pip install . ; and mkdir -p ~/.local/bin; and ln -sf ~/.local/share/wheelbridge-venv/bin/wheelbridge ~/.local/bin/wheelbridge; and install -Dm644 packaging/wheelbridge.desktop ~/.local/share/applications/wheelbridge.desktop
```

Then run `wheelbridge`, or `wheelbridge --sim` to try it without the wheel.

- **Force feedback** needs kernel 6.15 or newer, or the `universal-pidff` DKMS module, which ships `hid-universal-pidff` with Moza support.
- **SDL3:** if your distro packages it (`sudo pacman -S sdl3` on Arch/CachyOS), that copy is used. Otherwise PySDL3 downloads its own on first run.
- **MIDI** shows up as the virtual port **"Wheel Bridge"** in any ALSA, JACK or PipeWire app.

### Windows

1. Install Python 3.12 or newer from python.org and tick "Add to PATH".
2. In the unpacked folder, run `py -m pip install .`, then `wheelbridge`.
3. Windows can't create virtual MIDI ports by itself. Install **loopMIDI**, make a port, and pick it under Setup → MIDI output.
4. Keep Pit House installed for firmware and settings, but close it while Wheel Bridge runs.

### macOS

`pip install .` works the same way, and MIDI shows up as a virtual CoreMIDI port. Force feedback on macOS is uncertain: Moza ships no Mac driver, so expect wheel and pedals without the motor feel.

## Set-up checklist

1. **Setup → Rotation set on the base** must match the rotation in Pit House or Boxflat. Degrees are worked out from it.
2. **Run `wheelbridge probe --pulse`.** It shows which axis is the wheel and which are the pedals, and which way a positive force pulls. If it pulls left, tick **Feel → Reverse force direction**.
3. **Pedals → Learn pedal ranges**, then press each pedal fully.
4. **Pick a clutch button** under Setup. The probe's button list shows the numbers.

## Resolution notes

The wheel reaches the computer as a 16-bit axis spread over the whole rotation range. That gives about `65536 × 360 / rotation` steps per turn: about 26,000 at 900° and about 11,800 at 2000°. One turn per semitone at ±2 semitones of bend only needs 4,096, so the wheel always out-resolves pitch bend. CCs 0–31 go out as 14-bit pairs (CC + CC+32); higher CCs are 7-bit by MIDI's rules.

## Layout

```
wheelbridge/core/modes.py   encoder, fine detune, pedals (pure maths)
wheelbridge/core/feel.py    force-feedback design: walls, soft clip, grit, detents
wheelbridge/core/engine.py  500 Hz loop: read → modes → MIDI → feel
wheelbridge/core/midi.py    RtMidi out, 14-bit CC, pitch bend, RPN
wheelbridge/hw/sdl_wheel.py SDL3 joystick + haptic (Linux/Windows/macOS)
wheelbridge/hw/sim.py       mouse-driven stand-in
wheelbridge/ui/             Qt window and custom-drawn dial/pedals
```

Tests: `python -m pytest tests`.
