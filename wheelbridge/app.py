# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Fancy Butler
"""Entry point.

    wheelbridge             open the app (looks for a real wheel)
    wheelbridge --sim       open with a simulated wheel you drag with the mouse
    wheelbridge probe       print what the wheel reports (add --pulse to test FFB)
"""
from __future__ import annotations

import argparse
import signal
import sys

from . import __version__

STYLE = """
QWidget{background:#0e1220;color:#e8ecf8;font-size:14px}
QGroupBox{border:1px solid #26304d;border-radius:8px;margin-top:14px;padding:10px 8px 8px}
QGroupBox::title{subcontrol-origin:margin;left:10px;padding:0 4px;color:#9fb3ff;font-weight:600}
QTabWidget::pane{border:1px solid #26304d;border-radius:8px}
QTabBar::tab{background:#151b30;padding:8px 16px;border-top-left-radius:6px;border-top-right-radius:6px;margin-right:2px}
QTabBar::tab:selected{background:#3d6bff;color:white}
QPushButton{background:#1b2440;border:1px solid #33416e;border-radius:6px;padding:7px 12px}
QPushButton:hover{background:#24305a}QPushButton:pressed{background:#3d6bff}
QSpinBox,QDoubleSpinBox,QComboBox{background:#151b30;border:1px solid #33416e;border-radius:5px;padding:4px 6px;min-height:22px}
QLabel#hint{color:#8f98b5;font-size:13px}QLabel#status{font-size:14px}
QScrollArea{background:transparent}
"""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["probe"]:
        from .probe import main as probe_main
        return probe_main(argv[1:])

    ap = argparse.ArgumentParser(prog="wheelbridge", description="Racing wheel → MIDI with force feedback")
    ap.add_argument("--sim", action="store_true", help="simulated wheel (no hardware needed)")
    ap.add_argument("--version", action="version", version=f"Wheel Bridge {__version__}")
    a = ap.parse_args(argv)

    from PySide6.QtWidgets import QApplication

    from .core.config import Config
    from .core.engine import Engine
    from .ui.main_window import MainWindow

    app = QApplication(sys.argv[:1])
    app.setApplicationName("Wheel Bridge")
    app.setDesktopFileName("io.github.fancy_butler.wheelbridge")
    app.setStyle("Fusion")
    app.setStyleSheet(STYLE)

    cfg = Config.load()
    engine = Engine(cfg.__class__.from_dict(cfg.to_dict()), simulate=a.sim)
    engine.start()
    win = MainWindow(cfg, engine)
    win.show()

    # Ctrl+C in a terminal shuts down cleanly (forces off) instead of hanging.
    signal.signal(signal.SIGINT, lambda *_: win.close())
    from PySide6.QtCore import QTimer
    keepalive = QTimer()
    keepalive.timeout.connect(lambda: None)
    keepalive.start(200)

    try:
        return app.exec()
    finally:
        engine.stop()
        engine.join(timeout=1.5)


if __name__ == "__main__":
    raise SystemExit(main())
