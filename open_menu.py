"""Cerrar con "cancelar" el menú que haya quedado abierto.

Lo cierra la tecla Escape, pero solo se pulsa si de verdad hay un menú: sin él, Escape cierra un cuadro a medio rellenar,
deshace lo escrito en una celda o sale de la conversación.
"""
import ctypes
import time
from ctypes import wintypes

import buttons_rules as br
import numbered_buttons as nb

user32 = ctypes.WinDLL('user32')        # propia: otros módulos declaran estas funciones a su manera


class _ThreadInfo(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('flags', wintypes.DWORD)] + \
               [(name, wintypes.HWND) for name in ('active', 'focus', 'capture', 'menu_owner', 'moving', 'caret')] + [('caret_rect', wintypes.RECT)]


user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_ThreadInfo)]
IN_MENU = 0x4 | 0x8 | 0x10              # en un menú, en el del sistema, en uno del botón derecho
CLASSIC = "#32768"
STYLE, CAPTION = -16, 0x00C00000
START_MENU = ('startmenuexperiencehost', 'searchhost')
CLOSING_SECONDS = 0.3                   # lo que se espera a que un nivel se cierre antes de pulsar otra vez
UIA_TIMEOUT_MS = 1000                   # "cancelar" también es el freno: un programa colgado no puede retenerlo
ANCESTORS = 6


def _classic(window):
    """¿Está la ventana en un menú de los de siempre? Lo dice Windows, sin adivinar."""
    info = _ThreadInfo(size=ctypes.sizeof(_ThreadInfo))
    thread = nb.user32.GetWindowThreadProcessId(window, None)
    return bool(thread and user32.GetGUIThreadInfo(thread, ctypes.byref(info)) and info.flags & IN_MENU)


class _Drawn:
    """Los menús que dibuja el propio programa: navegadores, Office, el Explorador."""
    def __init__(self, window):
        self._window = window
        self._uc, self._uia = nb.load_uia()
        limits = self._uia.QueryInterface(self._uc.IUIAutomation2)
        limits.ConnectionTimeout = limits.TransactionTimeout = UIA_TIMEOUT_MS
        self._option = self._uia.CreateOrCondition(*[self._uia.CreatePropertyCondition(self._uc.UIA_ControlTypePropertyId, kind)
                                                     for kind in (br.MENU, br.MENUITEM)])

    def windows(self):
        """Las ventanas sueltas que son menús: una por nivel."""
        found = []
        for loose in nb.loose_windows(self._window):
            if nb.user32.GetWindowLongW(loose, STYLE) & CAPTION == CAPTION:
                continue    # un cuadro u otra ventana: su barra de título lleva dentro el menú del sistema, siempre
            try:
                if self._uia.ElementFromHandle(loose).FindFirst(self._uc.TreeScope_Subtree, self._option):
                    found.append(loose)
            except Exception:
                continue    # se cerró mientras se miraba
        return found

    def around(self, element):
        """¿Está `element` dentro de un menú? Los de una página web no tienen ventana propia, pero sí el foco."""
        for _ in range(ANCESTORS):
            if not element or element.CurrentControlType == br.DOCUMENT:
                return False
            if element.CurrentControlType == br.MENU:
                return True
            element = self._uia.ControlViewWalker.GetParentElement(element)
        return False

    def close(self, press):
        levels = len(self.windows())
        if not levels:
            if not self.around(self._uia.GetFocusedElement()):
                return False
            press('esc')
            return True
        while levels:
            press('esc')
            left = levels
            until = time.monotonic() + CLOSING_SECONDS
            while left == levels and time.monotonic() < until:
                time.sleep(0.02)
                left = len(self.windows())
            if left >= levels:
                break       # no se cerró nada: otro Escape podría ir a parar al programa
            levels = left
        return True


def close(press, window=None):
    """Cierra el menú abierto, con sus submenús. False si no hay ninguno. `press` pulsa la tecla que se le diga."""
    window = window or nb.user32.GetForegroundWindow()
    if not window:
        return False
    if _classic(window):
        levels = sum(nb.class_name(loose) == CLASSIC for loose in nb.loose_windows(window))
        for _ in range(levels + 1):     # uno más: al cerrar el último, la barra de menús sigue esperando
            press('esc')
            until = time.monotonic() + CLOSING_SECONDS
            while _classic(window) and time.monotonic() < until:
                time.sleep(0.02)
            if not _classic(window):
                break
        return True
    try:
        if nb.program_name(window).lower() not in START_MENU:
            return _Drawn(window).close(press)
    except Exception as exc:
        print(f"Menú: no pude mirar si hay uno abierto ({type(exc).__name__})")
        return False
    press('esc')
    return True
