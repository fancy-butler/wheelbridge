# Double-click entry for WheelBridgeProbe.exe: runs the probe, saves a report
# next to the exe, and waits so the window doesn't vanish.
import io
import os
import sys

from wheelbridge.probe import main


class Tee(io.TextIOBase):
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            st.write(s)
        return len(s)

    def flush(self):
        for st in self.streams:
            st.flush()


def selftest() -> int:
    from wheelbridge.hw.sdl_wheel import _load_sdl
    S = _load_sdl()
    ok = S.SDL_Init(S.SDL_INIT_JOYSTICK | S.SDL_INIT_HAPTIC)
    v = S.SDL_GetVersion()
    print(f"selftest: SDL {v} init={bool(ok)}")
    import rtmidi  # noqa: F401
    print("selftest: rtmidi ok")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    here = os.path.dirname(sys.executable if getattr(sys, "frozen", False) else __file__)
    if not os.access(here, os.W_OK):           # installed under Program Files
        here = os.path.join(os.path.expanduser("~"), "Documents")
        os.makedirs(here, exist_ok=True)
    path = os.path.join(here, "WheelBridge-probe-report.txt")
    print("Wheel Bridge probe\n")
    pulse = input("Test force feedback too? The wheel will tug gently once. "
                  "Keep hands lightly on it. [y/N] ").strip().lower().startswith("y")
    with open(path, "w", encoding="utf-8") as f:
        sys.stdout = Tee(sys.__stdout__, f)
        try:
            main(["--seconds", "20"] + (["--pulse"] if pulse else []))
        except Exception as e:
            print(f"\nProbe failed: {type(e).__name__}: {e}")
        sys.stdout = sys.__stdout__
    print(f"\nReport saved to {path}\nSend that file to Stanley.")
    input("Press Enter to close.")
