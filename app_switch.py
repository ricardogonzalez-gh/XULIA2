"""Qué ventana toca cuando "siguiente aplicación" se dice varias veces seguidas.

Alt+Tab, pulsado una vez cada vez, solo alterna entre las dos últimas ventanas: para llegar a la tercera hay que
mantener Alt, y con la voz no se mantiene nada. La primera vez se pulsa Alt+Tab como siempre; las siguientes se va
a la primera ventana en la que todavía no se ha estado.
"""
import ctypes
import os
import time
from ctypes import wintypes

user32 = ctypes.WinDLL('user32')        # propia: otros módulos declaran estas funciones a su manera
_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
for _name in ('GetForegroundWindow', 'GetAncestor', 'GetLastActivePopup'):
    getattr(user32, _name).restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
for _name in ('GetLastActivePopup', 'IsWindowVisible', 'IsIconic', 'SetForegroundWindow', 'GetWindowTextLengthW'):
    getattr(user32, _name).argtypes = [wintypes.HWND]

EXTENDED_STYLE, TOOL, NEVER_ACTIVE, ALWAYS_LISTED = -20, 0x80, 0x08000000, 0x40000
ROOT_OWNER, CLOAKED, RESTORE = 3, 14, 9


def foreground():
    return user32.GetForegroundWindow()


def _listed(window):
    """Las mismas que enseña Alt+Tab: ni barras, ni avisos, ni las que están en otro escritorio, ni las nuestras."""
    if not user32.IsWindowVisible(window) or not user32.GetWindowTextLengthW(window):
        return False
    owner, hidden = wintypes.DWORD(), ctypes.c_int(0)
    user32.GetWindowThreadProcessId(window, ctypes.byref(owner))
    ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(window), CLOAKED, ctypes.byref(hidden), 4)
    style = user32.GetWindowLongW(window, EXTENDED_STYLE)
    if hidden.value or owner.value == os.getpid() or style & TOOL:
        return False
    if style & ALWAYS_LISTED:
        return True
    if style & NEVER_ACTIVE:
        return False
    # de un programa con un cuadro abierto, solo cuenta el cuadro
    top = user32.GetAncestor(window, ROOT_OWNER)
    popup = user32.GetLastActivePopup(top)
    if popup and user32.IsWindowVisible(popup) and not user32.GetWindowLongW(popup, EXTENDED_STYLE) & TOOL:
        top = popup
    return top == window


def open_windows():
    """Las ventanas entre las que se puede cambiar, de la más reciente a la más antigua."""
    found = []

    def look(window, _):
        if _listed(window):
            found.append(window)
        return True
    user32.EnumWindows(_ENUM_PROC(look), 0)
    return found


def bring_to_front(window, wait=0.4):
    """True si la ventana quedó delante."""
    if user32.IsIconic(window):
        user32.ShowWindowAsync(window, RESTORE)
    # Windows solo deja hacer esto a quien acaba de mandar una entrada: un evento de ratón vacío, que no mueve nada
    user32.mouse_event(0, 0, 0, 0, 0)
    user32.SetForegroundWindow(window)
    until = time.monotonic() + wait
    while foreground() != window:
        if time.monotonic() > until:
            return False
        time.sleep(0.02)
    return True


def step(path, way):
    """(recorrido, ventana) para dar un paso más. `path` son las ventanas por las que ya se pasó, en orden; `way`, 1 o -1.
    La ventana es None si no hay otra a la que ir."""
    windows, now = open_windows(), foreground()
    if now not in windows or len(windows) < 2:
        return [], None
    path = [window for window in path if window in windows]
    if now not in path:
        path = path + [now] if way > 0 else [now] + path
    at = path.index(now) + way
    if 0 <= at < len(path):
        return path, path[at]
    fresh = [window for window in windows if window not in path]
    if not fresh:
        return path, path[at % len(path)]       # ya se pasó por todas: se vuelve a empezar
    target = fresh[0] if way > 0 else fresh[-1]
    return (path + [target] if way > 0 else [target] + path), target
