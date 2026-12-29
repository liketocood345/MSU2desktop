"""Order of several LCDs: the one plugged in first is on top. Design manual: docs/画面模式设计手册.md (VM-7)."""

from __future__ import annotations

import ctypes
import threading
import time
import winreg
from ctypes import wintypes
from typing import Callable, Dict, List, Optional

EPOCH = 116444736000000000                                 # FILETIME of 1970-01-01


class _KEY(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8), ("pid", wintypes.ULONG)]


# DEVPKEY_Device_LastArrivalDate
_ARRIVAL = _KEY(0x83DA6326, 0x97A6, 0x4088, (ctypes.c_ubyte * 8)(0x94, 0x53, 0xA1, 0x92, 0x3F, 0x57, 0x3B, 0x29), 102)


def _children(key) -> List[str]:
    return [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]


def instances(port: str) -> List[str]:
    """USB device instances that were ever given this COM port."""
    out, base = [], r"SYSTEM\CurrentControlSet\Enum\USB"
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as usb:
            for model in _children(usb):
                with winreg.OpenKey(usb, model) as mk:
                    for inst in _children(mk):
                        try:
                            with winreg.OpenKey(mk, inst + r"\Device Parameters") as pk:
                                if str(winreg.QueryValueEx(pk, "PortName")[0]).upper() == port.upper():
                                    out.append(f"USB\\{model}\\{inst}")
                        except OSError:
                            pass
    except OSError:
        pass
    return out


def arrival(port: str) -> Optional[int]:
    """When Windows last saw this port being plugged in (FILETIME), None if unknown."""
    cm = ctypes.WinDLL("cfgmgr32")
    for inst in instances(port):
        node, kind, value, size = wintypes.DWORD(), wintypes.ULONG(), ctypes.c_ulonglong(), wintypes.ULONG(8)
        if cm.CM_Locate_DevNodeW(ctypes.byref(node), ctypes.c_wchar_p(inst), 0):       # only devices present now
            continue
        if cm.CM_Get_DevNode_PropertyW(node, ctypes.byref(_ARRIVAL), ctypes.byref(kind), ctypes.byref(value), ctypes.byref(size), 0) == 0:
            return value.value
    return None


class Order:
    def __init__(self, lookup: Callable[[str], Optional[int]] = arrival) -> None:
        self.lookup, self.times, self.lock = lookup, {}, threading.Lock()              # type: Callable, Dict[str, int], threading.Lock
        self.seen = 0

    def sort(self, online: list) -> list:
        with self.lock:
            ports = {m.port for m in online}
            self.times = {p: t for p, t in self.times.items() if p in ports}
            for p in sorted(ports - set(self.times)):
                try:
                    t = self.lookup(p)
                except OSError:
                    t = None
                if not t:
                    t = self.seen = max(self.seen + 1, int(time.time() * 1e7) + EPOCH)       # the clock may not have moved since the last one
                self.times[p] = t
            return sorted(online, key=lambda m: self.times[m.port])                     # equal times keep the port order


def install(manager_class=None, order: Optional[Order] = None) -> None:
    if manager_class is None:
        from device_manager import DeviceManager as manager_class
    order, original = order or Order(), manager_class.online_ordered

    def online_ordered(self):
        return order.sort(original(self))

    manager_class.online_ordered = online_ordered
