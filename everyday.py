"""Órdenes de todos los días traídas de la versión 1.5, con los mismos nombres y la misma acción:

  SHORTCUTS      deshacer, guardar, buscar, pestañas, zoom, volumen... El atajo de cada orden; en Word cambia con su idioma.
  PageScroller   "bajar página despacio" sin tocar nada: la página anda sola hasta que se diga "parar".
  WindowSnapper  media pantalla (o un cuarto), y "restaurar ventana" devuelve el tamaño que tenía.
  copy_screen    la pantalla entera al portapapeles.
"""
import ctypes
import io
import os
import threading
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = user32.WindowFromPoint.restype = user32.MonitorFromWindow.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
for _name in ("IsIconic", "IsZoomed", "IsWindow"):
    getattr(user32, _name).argtypes = [wintypes.HWND]
user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

# clave -> teclas (las que van juntas) y, si se repite, cuántas veces
SHORTCUTS = {
    "deshacer": ("ctrl", "z"), "rehacer": ("ctrl", "y"), "seleccionar_todo": ("ctrl", "a"), "guardar": ("ctrl", "s"),
    "buscar_texto": ("ctrl", "f"), "nueva_solapa": ("ctrl", "t"), "cerrar_solapa": ("ctrl", "w"), "reabrir_solapa": ("ctrl", "shift", "t"),
    "actualizar_pagina": ("f5",), "navegar_atras": ("alt", "left"), "navegar_adelante": ("alt", "right"),
    "barra_direccion": ("ctrl", "l"), "ampliar_pantalla": ("ctrl", "add"), "reducir_pantalla": ("ctrl", "subtract"),
    "tamano_original": ("ctrl", "0"), "pegar_sin_formato": ("ctrl", "shift", "v"), "ejecutar_windows": ("winleft", "r"),
    "subir_volumen": ("volumeup",), "bajar_volumen": ("volumedown",), "silenciar_sonido": ("volumemute",),
    "negrita": ("ctrl", "b"), "cursiva": ("ctrl", "i"), "subrayar": ("ctrl", "u"),
}
REPEATED = {"subir_volumen": 5, "bajar_volumen": 5}   # cinco pasos por orden, como la 1.5

# En Word en portugués Ctrl+S subraya y Ctrl+A abre un archivo: el atajo de siempre haría otra cosa sin avisar.
# Mayús+F12 guarda en todos los idiomas.
_WORD = {"guardar": ("shift", "f12")}
_WORD_BY_LANGUAGE = {
    "pt": {"seleccionar_todo": ("ctrl", "t"), "buscar_texto": ("ctrl", "l"), "negrita": ("ctrl", "n"), "subrayar": ("ctrl", "s")},
    "es": {"seleccionar_todo": ("ctrl", "e"), "buscar_texto": ("ctrl", "b"), "negrita": ("ctrl", "n"), "cursiva": ("ctrl", "k"),
           "subrayar": ("ctrl", "s")},
}
# en una consola, Ctrl+U borra la línea y Ctrl+B o Ctrl+I son caracteres de control
_CONSOLES = {"windowsterminal.exe", "cmd.exe", "conhost.exe", "openconsole.exe", "powershell.exe", "pwsh.exe"}


def shortcut_for(order, program="", word_language=""):
    """Las teclas de esta orden en este programa, o None si allí haría daño."""
    if program in _CONSOLES and order in ("negrita", "cursiva", "subrayar"):
        return None
    if program == "winword.exe":
        special = {**_WORD, **_WORD_BY_LANGUAGE.get(word_language, {})}
        if order in special:
            return special[order]
    return SHORTCUTS[order]


def foreground_program():
    """El ejecutable de la ventana activa, en minúsculas; "" si no se sabe."""
    import win32api
    import win32process
    try:
        _, pid = win32process.GetWindowThreadProcessId(user32.GetForegroundWindow())
        process = win32api.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
        try:
            return os.path.basename(win32process.GetModuleFileNameEx(process, 0)).lower()
        finally:
            process.Close()
    except Exception:
        return ""


def word_language():
    """'pt', 'es'...: el idioma de Office, que no siempre es el de Windows."""
    import locale
    import winreg
    for version in ("16.0", "15.0", "14.0"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Office\{version}\Common\LanguageResources") as key:
                code = int(winreg.QueryValueEx(key, "UILanguage")[0])
        except (OSError, ValueError):
            continue
        if code:
            return locale.windows_locale.get(code, "")[:2].lower()
    return locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")[:2].lower()


# --- la página anda sola -----------------------------------------------------------------------

def turn_wheel(clicks):
    """Un giro de rueda en el centro de la ventana activa. Es la rueda y no una flecha: ningún programa la usa para otra
    cosa, y no depende de dónde quedó el puntero (que se mueve por voz y suele estar en otra ventana)."""
    window, rect = user32.GetForegroundWindow(), wintypes.RECT()
    if not window or not user32.GetWindowRect(window, ctypes.byref(rect)) or rect.right <= rect.left:
        return False
    x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
    target = user32.WindowFromPoint(wintypes.POINT(x, y)) or window   # Chrome atiende la rueda en una ventana hija
    return bool(user32.PostMessageW(target, 0x020A, ((clicks * 120) & 0xFFFF) << 16, ((y & 0xFFFF) << 16) | (x & 0xFFFF)))


class PageScroller:
    """Un paso de rueda por segundo, la velocidad con la que nace la 1.5."""
    SECONDS_PER_STEP = 1.0

    def __init__(self, turn=turn_wheel):
        self._turn, self._lock = turn, threading.Lock()
        self.direction, self._stop = None, None

    def start(self, direction):
        """'up' o 'down'. Con la página andando, invierte."""
        with self._lock:
            if self._stop:
                self._stop.set()
            self.direction, self._stop = direction, threading.Event()
            threading.Thread(target=self._run, args=(direction, self._stop), daemon=True).start()

    def stop(self):
        """True si estaba andando."""
        with self._lock:
            moving, self.direction = self.direction is not None, None
            if self._stop:
                self._stop.set()
        return moving

    def _run(self, direction, stop):
        while not stop.is_set():
            self._turn(1 if direction == "up" else -1)
            stop.wait(self.SECONDS_PER_STEP)


# --- media pantalla ----------------------------------------------------------------------------

class _MonitorInfo(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("monitor", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]


def snap_box(side, work, current):
    """Dónde va la ventana: la mitad de `work` del lado pedido, o un cuarto si ya ocupaba una mitad del otro eje
    ("ventana derecha" y luego "ventana arriba"). Cajas (izquierda, arriba, derecha, abajo)."""
    left, top, right, bottom = work
    middle_x, middle_y = left + (right - left) // 2, top + (bottom - top) // 2
    halves = {"left": (left, top, middle_x, bottom), "right": (middle_x, top, right, bottom),
              "up": (left, top, right, middle_y), "down": (left, middle_y, right, bottom)}
    box = halves[side]
    now = next((name for name, half in halves.items() if all(abs(a - b) <= 16 for a, b in zip(half, current))), None)
    if now and (now in ("left", "right")) != (side in ("left", "right")):
        other = halves[now]
        box = (max(box[0], other[0]), max(box[1], other[1]), min(box[2], other[2]), min(box[3], other[3]))
    return box


class WindowSnapper:
    """Coloca la ventana sin Win+flecha: ese atajo abre el asistente de Windows, que se queda con el foco y con las
    órdenes que vienen después."""
    def __init__(self):
        self._original = {}   # ventana -> caja que tenía antes

    @staticmethod
    def _rects(window):
        """(la que se ve, la que usa Windows, con sus bordes invisibles)."""
        real, visible = wintypes.RECT(), wintypes.RECT()
        user32.GetWindowRect(window, ctypes.byref(real))
        if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(window), 9, ctypes.byref(visible), ctypes.sizeof(visible)):
            visible = real
        return [(r.left, r.top, r.right, r.bottom) for r in (visible, real)]

    @staticmethod
    def _place(window, box):
        no_zorder_no_activate = 0x0004 | 0x0010
        return bool(user32.SetWindowPos(window, None, box[0], box[1], box[2] - box[0], box[3] - box[1], no_zorder_no_activate))

    def snap(self, side, window=None):
        window = window or user32.GetForegroundWindow()
        if not window:
            return False
        info = _MonitorInfo(size=ctypes.sizeof(_MonitorInfo))
        user32.GetMonitorInfoW(wintypes.HWND(user32.MonitorFromWindow(window, 2)), ctypes.byref(info))
        work = (info.work.left, info.work.top, info.work.right, info.work.bottom)
        if user32.IsZoomed(window) or user32.IsIconic(window):
            user32.ShowWindow(window, 9)
        visible, real = self._rects(window)
        self._original = {w: box for w, box in self._original.items() if user32.IsWindow(w)}
        self._original.setdefault(window, real)
        box = snap_box(side, work, visible)
        return self._place(window, tuple(wanted + (r - v) for wanted, r, v in zip(box, real, visible)))

    def restore(self, window=None):
        """True si la ventana estaba colocada y volvió a su sitio."""
        window = window or user32.GetForegroundWindow()
        if user32.IsZoomed(window) or user32.IsIconic(window) or window not in self._original:
            return False   # de eso se encarga el "restaurar" de Windows
        return self._place(window, self._original.pop(window))


# --- la pantalla al portapapeles ----------------------------------------------------------------

def copy_screen(grab=None):
    """Copia todas las pantallas. No usa ImprPant: en Windows 11 abre el recorte, que espera un arrastre."""
    import win32clipboard
    if grab is None:
        from PIL import ImageGrab
        grab = lambda: ImageGrab.grab(all_screens=True)
    data = io.BytesIO()
    grab().convert("RGB").save(data, "BMP")
    for attempt in range(5):
        try:
            win32clipboard.OpenClipboard()
            break
        except Exception:
            if attempt == 4:
                raise
            time.sleep(0.05)   # otro programa lo tiene abierto
    try:
        win32clipboard.EmptyClipboard()
        win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data.getvalue()[14:])   # sin la cabecera de archivo
    finally:
        win32clipboard.CloseClipboard()
