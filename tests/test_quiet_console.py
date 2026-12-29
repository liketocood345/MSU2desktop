"""VM-6：用真的 app_log 跑一遍"""
import subprocess, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]


def test_window_gets_one_line_and_the_log_gets_everything(tmp_path):
    code = ("import sys,types,pathlib; sys.path[:0]=[%r,%r]; import app_log,quiet_console\n"
            "app_log.config_dir=lambda: pathlib.Path(%r)\n"
            "m=types.SimpleNamespace(install_app_log=app_log.install_app_log); quiet_console.install(m)\n"
            "print('before'); m.install_app_log(); print('devices=1 push_fps=1'); print('oops',file=sys.stderr)") % (str(R / "src"), str(R / "build_kit/mods"), str(tmp_path))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    lines = r.stdout.splitlines()
    assert lines[0] == "before" and len(lines) == 2 and lines[1].endswith("app.log") and r.stderr == ""
    log = (tmp_path / "app.log").read_text("utf8")
    assert "devices=1 push_fps=1" in log and "oops" in log
