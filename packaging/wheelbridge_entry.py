# Entry script for frozen (PyInstaller) builds.
import multiprocessing

from wheelbridge.app import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    raise SystemExit(main())
