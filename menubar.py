#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""KRYLAN CleanMac — строка меню.

Показывает RAM/swap/диск из state.json автопилота (файл обновляется раз в
минуту), управляет им и открывает приложение. Тяжёлых опросов (`top`,
`system_profiler`) здесь нет: это раньше жгло CPU на машине, которую
оптимизатор должен разгружать.

Зависимость: rumps (ставится при сборке CleanMacMenu.app через build_app.sh).
"""
import json
import os
import plistlib
import subprocess
import sys
import time

import rumps

HOME = os.path.expanduser("~")
DIR = os.path.join(HOME, "mac-optimizer")
STATE = os.path.join(DIR, "state.json")
HB = os.path.join(DIR, "heartbeat")
AGENT = "com.macbook.optimizer"
LABEL = "com.krylan.cleanmac.menubar"
LA = os.path.join(HOME, "Library", "LaunchAgents")
PLIST = os.path.join(LA, LABEL + ".plist")


def read_state():
    try:
        with open(STATE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def human_bytes(b):
    b = float(b or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if b < 1024 or unit == "ТБ":
            return f"{b:.0f} {unit}"
        b /= 1024
    return "0 Б"


def autopilot_loaded():
    try:
        return subprocess.run(["launchctl", "print", f"gui/{os.getuid()}/{AGENT}"],
                              capture_output=True, timeout=3).returncode == 0
    except Exception:
        return False


def heartbeat_age():
    try:
        with open(HB) as f:
            return max(0, int(time.time()) - int(f.read().strip()))
    except Exception:
        return None


def open_app():
    for p in ("/Applications/CleanMac.app", os.path.join(HOME, "Applications/CleanMac.app")):
        if os.path.isdir(p):
            subprocess.Popen(["open", p])
            return


def ctl(action):
    subprocess.Popen(["/bin/bash", os.path.join(DIR, "ctl.sh"), action],
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def login_enabled():
    return os.path.exists(PLIST)


def set_login(on):
    """Кладёт/убирает LaunchAgent автозапуска меню-бара."""
    uid = os.getuid()
    if on:
        os.makedirs(LA, exist_ok=True)
        data = {
            "Label": LABEL,
            "ProgramArguments": [sys.executable],
            "RunAtLoad": True,
            "KeepAlive": True,
            "ProcessType": "Interactive",
        }
        with open(PLIST, "wb") as f:
            plistlib.dump(data, f)
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
        subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", PLIST], capture_output=True)
    else:
        subprocess.run(["launchctl", "bootout", f"gui/{uid}/{LABEL}"], capture_output=True)
        try:
            os.remove(PLIST)
        except OSError:
            pass


class KrylanBar(rumps.App):
    def __init__(self):
        super().__init__("KRYLAN", title="🪽 …", quit_button=None)
        self.open_item = rumps.MenuItem("Открыть CleanMac", callback=lambda _: open_app())
        self.opt_item = rumps.MenuItem("⚡️ Оптимизировать сейчас", callback=lambda _: ctl("test"))
        self.ap_item = rumps.MenuItem("Автопилот: …", callback=self.toggle_autopilot)
        self.login_item = rumps.MenuItem("Запускать при входе", callback=self.toggle_login)
        self.login_item.state = 1 if login_enabled() else 0
        self.quit_item = rumps.MenuItem("Выход", callback=lambda _: rumps.quit_application())
        self.menu = [self.open_item, self.opt_item, self.ap_item, None,
                     self.login_item, None, self.quit_item]
        self.timer = rumps.Timer(self.refresh, 5)
        self.timer.start()
        self.refresh()

    def refresh(self, _=None):
        st = read_state()
        parts = []
        if st.get("free_pct") is not None:
            parts.append(f"ОЗУ {int(st['free_pct'])}%")
        if st.get("disk_free_mb") is not None:
            parts.append(f"диск {human_bytes(int(st['disk_free_mb']) * 1024 * 1024)}")
        swap = st.get("swap_mb")
        if swap is not None and int(swap) >= 2048:
            parts.append(f"swap {human_bytes(int(swap) * 1024 * 1024)}")
        self.title = ("🪽 " + " · ".join(parts)) if parts else "🪽 CleanMac"

        loaded = autopilot_loaded()
        age = heartbeat_age()
        if not loaded:
            self.ap_item.title = "Автопилот: выключен — включить"
        elif age is None:
            self.ap_item.title = "Автопилот: запускается…"
        elif age > 600:
            self.ap_item.title = f"Автопилот: молчит {age // 60} мин — перезапустить"
        else:
            self.ap_item.title = "Автопилот: работает — поставить на паузу"
        self.login_item.state = 1 if login_enabled() else 0

    def toggle_autopilot(self, _=None):
        ctl("stop") if autopilot_loaded() else ctl("start")
        self.refresh()

    def toggle_login(self, sender):
        on = not login_enabled()
        set_login(on)
        sender.state = 1 if on else 0


if __name__ == "__main__":
    KrylanBar().run()
