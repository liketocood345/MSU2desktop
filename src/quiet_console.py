"""The program's own console window shows only where the log is; everything else goes to app.log. Design manual: docs/画面模式设计手册.md (VM-6)."""

from __future__ import annotations

import os
import sys


def install(main_module=None) -> None:
    if main_module is None:
        import msu2_main as main_module
    original = main_module.install_app_log

    # ----2026-12-30 窗口不刷屏，运行输出只进日志 VM-6s
    def install_app_log():
        window = sys.__stdout__
        sys.__stdout__ = sys.__stderr__ = open(os.devnull, "w", encoding="utf-8")      # the log tee copies to these two
        path = original()
        try:
            window.write(f"MSU2 running. Log: {path}\n")
            window.flush()
        except (AttributeError, OSError, ValueError):
            pass                                                                       # no window
        return path
    # ----2026-12-30 窗口不刷屏，运行输出只进日志 VM-6e

    main_module.install_app_log = install_app_log
