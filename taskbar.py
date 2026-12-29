"""Dónde cabe el panel de estado: en el hueco libre de la barra de tareas, para no tapar nunca el trabajo.

Como en la versión 1.5: si la barra está arriba, a un lado u oculta, es más baja que el panel o está llena, el panel
flota justo encima. La decisión (`fit`) no toca Windows; lo que ocupa la barra se lee aparte.
"""
import ctypes
import os
import threading
import time
from ctypes import wintypes

_ABM_GETSTATE, _ABM_GETTASKBARPOS, _ABS_AUTOHIDE, _BOTTOM = 4, 5, 1, 3
GAP = 8                 # px de 96 ppp que separan el panel de su vecino


def gaps(left, right, occupied):
    """[(izquierda, derecha)] de los trozos libres entre `left` y `right`."""
    free, x = [], left
    for start, end in sorted(occupied):
        if start > x:
            free.append((x, min(start, right)))
        x = max(x, end)
        if x >= right:
            return free
    return free + [(x, right)]


def fit(bar, occupied, wanted, minimum, height, margin=GAP, now_at=None):
    """(x, y, ancho) dentro de la barra `bar` (izquierda, arriba, derecha, abajo), o None si no cabe.

    Va en el primer hueco, desde la izquierda, donde quepa entero, y si no en el más ancho. `now_at` es la x actual:
    mientras su hueco siga sirviendo el panel no salta al otro lado cuando se abre o se cierra un programa."""
    left, top, right, bottom = bar
    if bottom - top < height:
        return None         # encogerlo no es una salida: no se leería
    room = [(a, b) for a, b in gaps(left, right, occupied) if b - a >= minimum + 2 * margin]
    if not room:
        return None
    enough = [(a, b) for a, b in room if b - a >= wanted + 2 * margin]
    here = [(a, b) for a, b in enough if now_at is not None and a <= now_at < b]
    a, b = (here or enough or [max(room, key=lambda gap: gap[1] - gap[0])])[0]
    width = min(wanted, b - a - 2 * margin)
    # junto al vecino que no se mueve: los iconos de los programas, en medio, crecen hacia los dos lados
    x = a + margin if (a + b) / 2 <= (left + right) / 2 else b - margin - width
    return x, top + (bottom - top - height) // 2, width


class _AppBarData(ctypes.Structure):
    _fields_ = [('cbSize', wintypes.DWORD), ('hWnd', wintypes.HWND), ('uCallbackMessage', wintypes.UINT),
                ('uEdge', wintypes.UINT), ('rc', wintypes.RECT), ('lParam', wintypes.LPARAM)]


def bar_at_bottom():
    """El rectángulo de la barra de tareas, o None si no está abajo y siempre a la vista."""
    ask = ctypes.windll.shell32.SHAppBarMessage
    ask.argtypes, ask.restype = [wintypes.DWORD, ctypes.POINTER(_AppBarData)], ctypes.c_size_t
    data = _AppBarData(cbSize=ctypes.sizeof(_AppBarData))
    if not ask(_ABM_GETTASKBARPOS, ctypes.byref(data)) or data.uEdge != _BOTTOM:
        return None
    if ask(_ABM_GETSTATE, ctypes.byref(_AppBarData(cbSize=ctypes.sizeof(_AppBarData)))) & _ABS_AUTOHIDE:
        return None
    return data.rc.left, data.rc.top, data.rc.right, data.rc.bottom


def read_occupied(bar):
    """[(izquierda, derecha)] de lo que hay en la barra, por accesibilidad: el widget del tiempo no tiene ventana.
    Cuenta la geometría y no los nombres, que cambian con el idioma y la versión de Windows."""
    from numbered_buttons import load_uia
    uc, uia = load_uia()
    window = ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None)
    request = uia.CreateCacheRequest()
    request.AddProperty(uc.UIA_BoundingRectanglePropertyId)
    found = uia.ElementFromHandle(window).FindAllBuildCache(uc.TreeScope_Descendants, uia.CreateTrueCondition(), request)
    left, top, right, bottom = bar
    occupied = []
    for i in range(found.Length):
        r = found.GetElement(i).CachedBoundingRectangle
        # lo que cubre casi toda la barra es su marco
        if r.right - r.left >= 20 and r.bottom - r.top >= 8 and r.right - r.left <= (right - left) * 0.6 \
                and r.left < right and r.right > left and r.top < bottom and r.bottom > top:
            occupied.append((r.left, r.right))
    return occupied + _guests(bar) if occupied else []


def _guests(bar):
    """Ventanas de otros programas puestas sobre la barra, como el panel de la versión 1.5."""
    user32, found = ctypes.WinDLL('user32'), []     # propia: otros módulos declaran EnumWindows a su manera
    left, top, right, bottom = bar

    def look(window, _):
        r, owner = wintypes.RECT(), wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(owner))
        if user32.IsWindowVisible(wintypes.HWND(window)) and owner.value != os.getpid() \
                and user32.GetWindowRect(wintypes.HWND(window), ctypes.byref(r)) and r.right - r.left >= 20 \
                and top <= r.top and r.bottom <= bottom and left <= r.left and r.right <= right \
                and r.bottom - r.top >= 8 and r.right - r.left <= (right - left) * 0.6:
            found.append((r.left, r.right))
        return True

    user32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(look), 0)
    return found


class Taskbar:
    """El sitio del panel. La lectura tarda ~0,1 s: se hace en otro hilo y pocas veces."""

    EVERY = 10      # s entre lecturas

    def __init__(self, bar=bar_at_bottom, read=read_occupied):
        self._bar, self._read = bar, read
        self._occupied = None       # None: aún no se sabe, y sin saberlo no se tapa nada
        self._read_for, self._read_at, self._reading = None, 0.0, False
        self._x = None

    def place(self, wanted, minimum, height, margin=GAP):
        """(x, y, ancho) dentro de la barra, o None para flotar encima. No espera a nada."""
        try:
            bar = self._bar()
        except Exception as exc:
            print('Panel: no se pudo leer la barra de tareas:', exc)
            bar = None
        if bar is None:
            return None
        if bar != self._read_for:
            self._occupied, self._x = None, None
        if not self._reading and (bar != self._read_for or time.time() - self._read_at > self.EVERY):
            self._reading, self._read_for, self._read_at = True, bar, time.time()
            threading.Thread(target=self._refresh, args=(bar,), daemon=True, name='barra').start()
        if self._occupied is None:
            return None
        spot = fit(bar, self._occupied, wanted, minimum, height, margin, self._x)
        self._x = spot[0] if spot else None
        return spot

    def _refresh(self, bar):
        try:
            occupied = self._read(bar)
            if bar == self._read_for:
                self._occupied = occupied or None       # una barra sin nada es una lectura fallida
        except Exception as exc:
            print('Panel: no se pudo leer lo que hay en la barra:', exc)
        finally:
            self._reading = False
