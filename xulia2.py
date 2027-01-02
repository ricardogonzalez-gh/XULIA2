import ctypes
from ctypes import wintypes
import os
import re
import subprocess
import sys
import threading
import itertools
import math
import time
import tkinter as tk
from queue import Empty, Queue

import pyautogui
import pystray
import speech_recognition as sr
from PIL import Image, ImageDraw
import pyperclip
from pywinauto import Desktop
try:
    from win10toast import ToastNotifier as _Win10Toast

    class ToastNotifier(_Win10Toast):
        # win10toast 0.9 devuelve None desde on_destroy; pywin32 reciente exige un entero
        # en el procedimiento de ventana ("WPARAM is simple, so must be an int object").
        def on_destroy(self, hwnd, msg, wparam, lparam):
            _Win10Toast.on_destroy(self, hwnd, msg, wparam, lparam)
            return 0
except Exception:
    # If pkg_resources (setuptools) is missing or win10toast cannot be imported,
    # provide a minimal fallback that prints messages to console so the
    # application can still run without Windows toast support.
    class ToastNotifier:
        def show_toast(self, title, msg, duration=2, threaded=True):
            try:
                print(f"[TOAST] {title}: {msg}")
            except Exception:
                pass
import traceback
import unicodedata
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from status_panel import (FAILURES, StatusPanel, PanelState, accent_glyph, mode_from_state, panel_enabled, texts_for,
                          AMARILLO as PANEL_AMARILLO, BLANCO as PANEL_BLANCO)
import webbrowser
from numbered_buttons import NumberedButtons, _in_time, spoken_number, window_title
from click_by_name import click_by_name
from speech import Speaker, recordings_enabled, speech_enabled, speech_volume
from listening import GoogleSpeech, MicrophoneWatch, PhraseListener, SileroVoiceActivityDetector
import local_commands
import local_dictation
import spelling
from vocabulary import Vocabulary
import voice_editing
from text_editing import Document, TextEditor, in_google_docs
import dictation
import everyday
from help_sheet import HelpSheet
import ia
import message_composer
import web_drafts
import app_switch
import open_menu

# Números en portugués; se suman a las tablas de números de más abajo, que son del español.
NUMEROS_PT = {
    'zero': 0, 'um': 1, 'uma': 1, 'dois': 2, 'duas': 2, 'três': 3, 'quatro': 4, 'cinco': 5,
    'seis': 6, 'sete': 7, 'oito': 8, 'nove': 9, 'dez': 10, 'onze': 11, 'doze': 12,
    'treze': 13, 'catorze': 14, 'quatorze': 14, 'quinze': 15, 'dezesseis': 16,
    'dezasseis': 16, 'dezessete': 17, 'dezassete': 17, 'dezoito': 18, 'dezenove': 19,
    'dezanove': 19, 'vinte': 20, 'vinte e um': 21, 'vinte e dois': 22, 'vinte e três': 23,
    'vinte e tres': 23, 'vinte e quatro': 24, 'vinte e cinco': 25, 'vinte e seis': 26,
    'vinte e sete': 27, 'vinte e oito': 28, 'vinte e nove': 29, 'trinta': 30,
}

# Idiomas con un patterns.<código>.txt junto a patterns.txt (el español es el propio patterns.txt).
SUPPORTED_LANGUAGES = {'es': 'es-ES', 'pt': 'pt-BR'}


def _normalize_language(code):
    """'pt', 'pt_BR', 'PT-br' -> 'pt-BR'; None si está vacío o no está soportado."""
    prefix = (code or '').strip().replace('_', '-').split('-')[0].lower()
    return SUPPORTED_LANGUAGES.get(prefix)


def _windows_language():
    """Idioma principal de la interfaz de Windows ('pt', 'es' o '')."""
    try:
        langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
    except Exception:
        return ''
    return {0x16: 'pt', 0x0A: 'es'}.get(langid & 0x3FF, '')


def resolve_language(requested=None):
    """Elige el idioma: argumento, luego %APPDATA%\\Xulia2\\config.ini, luego Windows y, por defecto, es-ES.

    config.ini se lee del perfil del usuario (no de la carpeta del programa, que el instalador
    reemplaza y puede ser de solo lectura): [general] idioma = pt-BR
    """
    user_value = ''
    try:
        import configparser
        cfg = configparser.ConfigParser()
        cfg.read(os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'Xulia2', 'config.ini'),
                 encoding='utf-8')
        user_value = cfg.get('general', 'idioma', fallback='')
    except Exception:
        pass
    if requested and not _normalize_language(requested):
        print(f"Idioma no soportado: {requested}. Se usará el de la configuración o el de Windows.")
    for candidate in (requested, user_value, _windows_language()):
        language = _normalize_language(candidate)
        if language:
            return language
    return 'es-ES'


# Default patterns used when no external patterns file is present
DEFAULT_PATTERNS = {
    "activate": r"\b(activar|ativar)\b",
    "deactivate": r"\b(desactivar|desativar)\b",
    "pause": r"\b(pausar|silenciar|temporalmente|deshabilitar temporalmente|desativar temporariamente)\b",
    "dictation_on": r"\b(modo dictado)\b",
    "dictation_off": r"\b(salir(?: del| de)?(?: el)? modo(?: de)? dictado|salir(?: del| de)? dictado|fin(?: del| de)? dictado|terminar(?: el)? dictado|sair(?: do| de)?(?: modo(?: de)?)? ditado|sair(?: do| de)? ditado|terminar ditado|fim(?: do)? ditado|parar ditado)\b",
    "grid_show": r"\b(mostrar rejilla|mostrar grade|abrir rejilla|abrir grade)\b",
    "grid_fine": r"\b(?:posici[oó]n|posi[cç][aã]o)\s+([1-9])\b",
    "grid_hide": r"\b(ocultar rejilla|fechar grade|cerrar rejilla|cerrar grade)\b",
    "buttons_show": r"\b(mostrar botones|mostrar bot[oó]nes|ense[nñ]ar botones|buttons show|show buttons)\b",
    "hide_help": r"\b(ocultar ayuda|cerrar ayuda|ocultar la ayuda|cerrar la ayuda)\b",
    "help": r"\b(ayuda|comandos|lista de comandos|ajuda|mostrar ayuda)\b",
    "correct_last": r"\b(corregir( la)? última frase|corrigir( a)? última frase|borrar( la)? última frase|eliminar( la)? última frase)\b",
    "correct_word": r"\b(?:corregir\s+palabra|corrigir\s+palavra)\s+(\d{1,2}|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|dieciseis|dieciséis|diecisiete|dieciocho|diecinueve|veinte|veintiuno|veintidos|veintidós|veintitres|veintitrés|veinticuatro|veinticinco|veintiseis|veintiséis|veintisiete|veintiocho|veintinueve|treinta)\b",
    "click_button": r"\b(bot[oó]n|bot[oó]es|clicar|pulsar|press)\b",
    "button": r"\b(?:bot[oó]n|bot[oó]es|botao|button)\s+(.+)",
    "ribbon": r"\b(cinta|aba|guía|guia|ribbon)\b",
    "office_tab": r"\b(cinta de inicio|insertar|insert|disenar|diseñar|vista|revisar|arquivo|archivo|arquivo|dados|datos|fórmula|formula|arquivos|exibir|visualizar)\b",
    "cell_click": r"\bcelda\s*(?:n[úu]mero\s*)?(\d{1,3})\b",
    "mouse_up": r"\b(rat[oó]n\s+arriba|mouse\s+para\s+cima|mouse\s+cima)\b",
    "mouse_down": r"\b(rat[oó]n\s+abajo|mouse\s+para\s+baixo|mouse\s+baixo)\b",
    "mouse_left": r"\b(rat[oó]n\s+izquierda|mouse\s+para\s+a\s+esquerda|mouse\s+esquerda)\b",
    "mouse_right": r"\b(rat[oó]n\s+derecha|mouse\s+para\s+a\s+direita|mouse\s+direita)\b",
    "mouse_click": r"\b(rat[oó]n\s+clic|rat[oó]n\s+pulsar|mouse\s+clic|mouse\s+click|rat[oó]n\s+clicar)\b",
    "mouse_stop": r"\b(rat[oó]n\s+parado|parar\s+mouse)\b",
    "mouse_show": r"\b(rat[oó]n\s+mostrar|mostrar\s+(?:el\s+)?rat[oó]n|mostrar\s+cursor)\b",
    "mouse_hide": r"\b(rat[oó]n\s+ocultar|ocultar\s+(?:el\s+)?rat[oó]n|ocultar\s+cursor)\b",
    "por_repeticiones": r"\bpor\s+(?:uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|[1-9]|10)\b",
    "raton_cuadrante": r"\brat[oó]n\s+cuadrante\s+(?:uno|1)\b",
    "raton_cuadrante_dos": r"\brat[oó]n\s+cuadrante\s+(?:dos|2)\b",
    "raton_cuadrante_tres": r"\brat[oó]n\s+cuadrante\s+(?:tres|3)\b",
    "raton_cuadrante_cuatro": r"\brat[oó]n\s+cuadrante\s+(?:cuatro|4)\b",
    "menu_contexto": r"^\s*(?:abrir\s+)?(?:el\s+)?men[uú]\s+(?:del?\s+contexto|contextual)\s*$",
    "menu": r"\b(?:men[uú]|menu)\s+(.+)",
    # Keypress commands
    "enter": r"\b(enter|intro|introducir|entrar)\b",
    "tab": r"\b(tabulador|tabulador|tab)\b",
    "escape": r"\b(escape|esc)\b",
    "borrarpalabra": r"\b(borrar\s*palabra|borrarpalabra)\b",
    "borraranteriorpalabra": r"\b(borrar\s*anterior\s*palabra|borrar-anterior-palabra|borraranteriorpalabra)\b",
    "borrarsiguientepalabra": r"\b(borrar\s*siguiente\s*palabra|borrarsiguientepalabra)\b",
    "borrarlinea": r"\b(borrar\s*l[íi]nea|borrarlinea)\b",
    "backspace": r"\b(?:retroceso|backspace|borrar(?!\s*(?:palabra|siguiente\s*palabra|l[íi]nea|ultima\s+frase|última\s+frase|frase)))\b",
    "delete": r"\b(suprimir|supr|del|delete)\b",
    "cursor_up": r"\b(arriba|cursor\s+arriba|flecha\s+arriba)\b",
    "cursor_down": r"\b(abajo|cursor\s+abajo|flecha\s+abajo)\b",
    "cursor_left": r"\b(izquierda|cursor\s+izquierda|flecha\s+izquierda)\b",
    "cursor_right": r"\b(derecha|cursor\s+derecha|flecha\s+derecha)\b",
    "home": r"\b(inicio|home)\b",
    "end": r"\b(final|end|fin)\b",
    "page_next": r"\b(siguiente\s*página|siguientepágina|avanzar\s*página|avanzarpágina)\b",
    "page_prev": r"\b(página\s*anterior|anteriorpágina|retroceder\s*página|retrocederpágina)\b",
    "first_page": r"\b(primera\s*página|primerapágina|primera\s*pagina)\b",
    "last_page": r"\b(última\s*página|ultimapágina|ultimapagina)\b",
    "next_tab": r"\b(siguiente\s*solapa|siguiente\s*pestaña|siguientesolapa)\b",
    "prev_tab": r"\b(anterior\s*solapa|anterior\s*pestaña|anteriorsolapa)\b",
    "next_word": r"\b(siguiente)\b",
    "prev_word": r"\b(anterior)\b",
    "copiar": r"\bcopiar(?:\s*sele[cç][ãa]o)?(?:\s+(?P<slot>\d+|uno|um|dos|dois|tres|tr[eê]s|cuatro|quatro|cinco|seis|siete|sete|ocho|oito|nueve|nove|diez|dez))?\b",
    "cortar": r"\bcortar(?:\s*sele[cç][ãa]o)?(?:\s+(?P<slot>\d+|uno|um|dos|dois|tres|tr[eê]s|cuatro|quatro|cinco|seis|siete|sete|ocho|oito|nueve|nove|diez|dez))?\b",
    "pegar": r"\b(?:pegar|colar)(?:\s*sele[cç][ãa]o)?(?:\s+(?P<slot>\d+|uno|um|dos|dois|tres|tr[eê]s|cuatro|quatro|cinco|seis|siete|sete|ocho|oito|nueve|nove|diez|dez))?\b",
    # Window and application commands
    "activar_ventana": r"\bactivar ventana(?:\s*n[úu]mero)?\s*(\d{1,2}|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|dieciseis|dieciséis|diecisiete|dieciocho|diecinueve|veinte)\b",
    "abrir_programa_numero": r"\babrir\s+programa\s+(\d{1,2}|um|dois|tr[eê]s|quatro|cinco|seis|sete|oito|nove|dez|uno|dos|tres|cuatro|siete|ocho|nueve|diez)\b",
    "siguiente_aplicacion": r"\b(siguiente aplicaci[oó]n|siguiente aplicacion|siguiente app)\b",
    "anterior_aplicacion": r"\b(anterior aplicaci[oó]n|anterior aplicacion|aplicaci[oó]n anterior|anterior app)\b",
    "maximizar_ventana": r"\b(maximizar ventana|maximizar|poner a pantalla completa)\b",
    "minimizar_ventana": r"\b(minimizar ventana|minimizar la ventana|minimizar)\b",
    "ventana_normal": r"\b(ventana normal|restaurar ventana|tama[ñn]o normal|restaurar)\b",
    "cerrar_ventana": r"\b(cerra.*?ventana.*|cerrar la ventana)\b",
    "cerrar_aplicacion": r"\b(cerrar aplicaci[oó]n|cerrar aplicacion|cerrar la aplicaci[oó]n)\b",
    "ventana_derecha": r"\b(ventana derecha|ventana a la derecha|mover ventana derecha)\b",
    "ventana_izquierda": r"\b(ventana izquierda|ventana a la izquierda|mover ventana izquierda)\b",
    "ejecutar_editor": r"\b(ejecutar editor|ejecutar word|abrir word|abrir editor)\b",
    "ejecutar_navegador": r"\b(ejecutar navegador|abrir navegador|abrir navegador predeterminado|abrir navegador por defecto)\b",
    "ejecutar_calculadora": r"\b(ejecutar calculadora|abrir calculadora)\b",
    "panel_control": r"\b(panel de control|painel de controle)\b",
    "ejecutar_notas": r"\b(ejecutar notas|ejecutar notepad|abrir notas|abrir bloc de notas|abrir notepad)\b",
    "monitor_tareas": r"\b(monitor de tareas|administrador de tareas|task manager|monitor tareas)\b",
    "ejecutar_skype": r"\b(ejecutar skype|abrir skype)\b",
    "ejecutar_google_mail": r"\b(ejecutar google mail|ejecutar gmail|abrir gmail|abrir google mail)\b",
    "ejecutar_whatsapp": r"\b(ejecutar whatsapp|ejecutar whatsapp|abrir whatsapp|abrir whatapps|abrir whatsapp web)\b",
    "ejecutar_facebook": r"\b(ejecutar facebook|abrir facebook)\b",
    "explorar_disco": r"\b(explorar disco|abrir explorador|explorar archivos|abrir explorador de archivos)\b",
    "puntoyaparte": r"\bpunto\s+y\s+aparte|puntoyaparte\b",
    }




_NUMBER_WORDS = {word: value for value, words in {
    1: "uno un una um uma", 2: "dos dois duas", 3: "tres", 4: "cuatro quatro", 5: "cinco", 6: "seis", 7: "siete sete", 8: "ocho oito",
    9: "nueve nove", 10: "diez dez", 11: "once onze", 12: "doce doze", 13: "trece treze", 14: "catorce catorze quatorze",
    15: "quince quinze", 16: "dieciseis dezesseis dezasseis", 17: "diecisiete dezessete dezassete", 18: "dieciocho dezoito",
    19: "diecinueve dezenove dezanove", 20: "veinte vinte", 21: "veintiuno veintiun", 22: "veintidos", 23: "veintitres", 24: "veinticuatro",
    25: "veinticinco", 26: "veintiseis", 27: "veintisiete", 28: "veintiocho", 29: "veintinueve", 30: "treinta trinta",
    40: "cuarenta quarenta", 50: "cincuenta cinquenta", 60: "sesenta sessenta", 70: "setenta", 80: "ochenta oitenta", 90: "noventa",
    100: "cien ciento cem cento", 200: "doscientos duzentos", 300: "trescientos trezentos"}.items() for word in words.split()}


def number_from_words(phrase):
    """Número (1-399) si la frase ENTERA es un número en cifras o en palabras, en español o portugués; si no, None.

    Vosk siempre devuelve palabras ("cuarenta y cinco") y Google a veces cifras ("45")."""
    text = "".join(c for c in unicodedata.normalize("NFD", (phrase or "").lower()) if not unicodedata.combining(c))
    words = text.split()
    if len(words) == 1 and words[0].isdigit():
        return int(words[0]) or None
    total, limit = 0, 1000   # cada palabra tiene que ser menor que la anterior: centenas, decenas, unidades
    for i, word in enumerate(words):
        if word in ("y", "e") and 0 < i < len(words) - 1:
            continue
        value = _NUMBER_WORDS.get(word)
        if value is None or value >= limit:
            return None
        total += value
        limit = 100 if value >= 100 else 10 if value >= 20 and value % 10 == 0 else 1
    return total or None


class GridOverlay:
    """Rejilla numerada (20x15) con ajuste fino 3x3 dentro de la casilla elegida.

    Adaptada de la rejilla de la versión 1.5. Flujo: "casilla N" mueve el cursor al centro de la casilla y
    la resalta con una subrejilla 1-9; "posición K" afina dentro de ella y cierra la rejilla; "cancelar" la
    cierra. Si no se dice nada, se cierra sola (FINE_SECONDS tras elegir casilla, IDLE_SECONDS sin elegir):
    quien usa XULIA2 solo por voz no puede cerrarla con un clic.

    La ventana vive en el hilo de Tk de XULIA2 (por `_tk_queue`), no pide el foco y deja pasar el ratón.
    """
    FINE_SECONDS = 15   # incluye decir la posición, la pausa que cierra la frase y la espera del reconocedor
    IDLE_SECONDS = 30
    # sin foco, fuera de Alt+Tab y con el ratón "a través" (WS_EX_LAYERED | TRANSPARENT | TOOLWINDOW | NOACTIVATE)
    _NO_FOCUS_STYLE = 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000

    def __init__(self, rows=15, cols=20, alpha=0.5):
        self.rows = rows
        self.cols = cols
        self.alpha = alpha
        self.visible = False
        self.selected = None          # casilla elegida (1..rows*cols) o None
        self.on_auto_close = None     # se llama cuando la rejilla se cierra sola
        self._queue = None
        self._root_getter = None
        self.window = None
        self.canvas = None
        self._timer = None
        self._lock = threading.RLock()   # el temporizador cierra desde su propio hilo

    def configure_tk(self, tk_queue, tk_root_getter):
        self._queue = tk_queue
        self._root_getter = tk_root_getter

    # --- API (cualquier hilo) ---
    def show(self, legend=""):
        with self._lock:
            self.visible = True
            self.selected = None
            self._queue.put((self._show, (legend,), {}))
            self._restart_timer(self.IDLE_SECONDS)

    def hide(self):
        with self._lock:
            was_visible, self.visible = self.visible, False
            self.selected = None
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if was_visible and self._queue is not None:
                self._queue.put((self._hide, (), {}))

    def select(self, cell):
        """Resalta la casilla y dibuja su subrejilla 1-9."""
        self.selected = cell
        self._queue.put((self._draw_selection, (cell,), {}))
        self._restart_timer(self.FINE_SECONDS)

    def _cell_box(self, cell, size):
        """(izquierda, arriba, derecha, abajo) de la casilla en una pantalla de size=(ancho, alto)."""
        cell = max(1, min(cell, self.rows * self.cols))
        row, col = (cell - 1) // self.cols, (cell - 1) % self.cols
        width, height = size
        return (int(width * col / self.cols), int(height * row / self.rows),
                int(width * (col + 1) / self.cols), int(height * (row + 1) / self.rows))

    def cell_center(self, cell_number):
        left, top, right, bottom = self._cell_box(cell_number, pyautogui.size())
        return (left + right) // 2, (top + bottom) // 2

    def sub_center(self, cell_number, position):
        """Centro de la posición 1-9 (1 2 3 arriba, 4 5 6 en medio, 7 8 9 abajo) dentro de la casilla."""
        left, top, right, bottom = self._cell_box(cell_number, pyautogui.size())
        position = max(1, min(position, 9))
        sub_col, sub_row = (position - 1) % 3, (position - 1) // 3
        width, height = (right - left) / 3, (bottom - top) / 3
        return int(left + (sub_col + 0.5) * width), int(top + (sub_row + 0.5) * height)

    def _restart_timer(self, seconds):
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(seconds, lambda: self._auto_close(timer))
        timer = self._timer
        timer.daemon = True
        timer.start()

    def _auto_close(self, timer):
        with self._lock:
            if self._timer is not timer:
                return   # venció justo cuando se volvió a usar la rejilla
            self.hide()
        if self.on_auto_close:
            try:
                self.on_auto_close()
            except Exception:
                pass

    # --- lo que sigue corre en el hilo de Tk ---
    def _show(self, legend):
        root = self._root_getter() if self._root_getter else None
        if root is None:
            return
        width, height = root.winfo_screenwidth(), root.winfo_screenheight()
        if self.window is None:
            win = tk.Toplevel(root)
            win.withdraw()
            win.title("Rejilla de Xulia2")
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.attributes("-alpha", self.alpha)
            win.configure(background="black")
            self.canvas = tk.Canvas(win, bg="black", highlightthickness=0)
            self.canvas.pack(fill="both", expand=True)
            self.window = win
        self.window.geometry(f"{width}x{height}+0+0")
        self.window.update_idletasks()
        hwnd = ctypes.windll.user32.GetAncestor(self.window.winfo_id(), 2) or self.window.winfo_id()
        user32 = ctypes.windll.user32
        user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
        user32.SetWindowLongW(hwnd, -20, user32.GetWindowLongW(hwnd, -20) | self._NO_FOCUS_STYLE)
        canvas = self.canvas
        canvas.delete("all")
        for r in range(1, self.rows):
            y = int(height * r / self.rows)
            canvas.create_line(0, y, width, y, fill="white", width=2)
        for c in range(1, self.cols):
            x = int(width * c / self.cols)
            canvas.create_line(x, 0, x, height, fill="white", width=2)
        # tamaños en píxeles (fuente negativa), proporcionales a la casilla: en puntos crecían con la escala de Windows
        number_px = max(12, int(height / self.rows * 0.24))
        for r in range(self.rows):
            for c in range(self.cols):
                canvas.create_text(int(width * c / self.cols) + 6, int(height * r / self.rows) + 4,
                                   text=str(r * self.cols + c + 1), fill="white", font=("Arial", -number_px, "bold"), anchor="nw")
        if legend:
            self._draw_legend(legend, width, top=4 + int(number_px * 1.6), bottom=height // self.rows - 2)
        self.window.deiconify()
        self.window.lift()

    def _draw_legend(self, legend, width, top, bottom):
        """La leyenda, en el hueco de la primera fila que queda DEBAJO de sus números: no tapa ninguno."""
        canvas = self.canvas
        for size in range(max(10, int((bottom - top) * 0.62)), 8, -1):
            box = canvas.create_text(width // 2, (top + bottom) // 2, text=legend, fill="white", font=("Arial", -size, "bold"))
            x0, _, x1, _ = canvas.bbox(box)
            if x1 - x0 <= width - 40:
                break
            canvas.delete(box)
        else:
            return
        back = canvas.create_rectangle(x0 - 12, top, x1 + 12, bottom, fill="black", outline="white")
        canvas.tag_lower(back, box)

    def _draw_selection(self, cell):
        if self.window is None or self.canvas is None or not self.visible:
            return
        canvas = self.canvas
        canvas.delete("sel")
        width, height = self.window.winfo_width(), self.window.winfo_height()
        left, top, right, bottom = self._cell_box(cell, (width, height))
        canvas.create_rectangle(left, top, right, bottom, outline="yellow", width=4, fill="#202000", tags="sel")
        for i in (1, 2):   # la subrejilla 3x3: dos líneas por eje
            x = left + (right - left) * i / 3
            y = top + (bottom - top) * i / 3
            canvas.create_line(x, top, x, bottom, fill="yellow", width=1, tags="sel")
            canvas.create_line(left, y, right, y, fill="yellow", width=1, tags="sel")
        size = max(11, int(min(right - left, bottom - top) / 3 * 0.8))
        for position in range(1, 10):
            sub_col, sub_row = (position - 1) % 3, (position - 1) // 3
            cx = left + (right - left) * (sub_col + 0.5) / 3
            cy = top + (bottom - top) * (sub_row + 0.5) / 3
            canvas.create_text(cx, cy, text=str(position), fill="yellow", font=("Arial", -size, "bold"), tags="sel")

    def _hide(self):
        if self.window is not None:
            self.window.withdraw()
            if self.canvas is not None:
                self.canvas.delete("all")


# pyautogui se bloquea a propósito con el cursor en una esquina ("fail-safe", pensado para quien tiene
# ratón y teclado). Aquí el cursor llega a las esquinas por voz ("ratón arriba", "ratón izquierda") y, una
# vez allí, TODAS las teclas y movimientos fallaban, incluido el que lo sacaría de la esquina.
pyautogui.FAILSAFE = False


class VoiceControlAssistant:
    def __init__(self, idioma=None):
        self.recognizer = sr.Recognizer()
        self.recognizer.operation_timeout = self.GOOGLE_TIMEOUT
        # Escucha (ver listening.py): un hilo lee el micrófono y deja aquí cada frase, que ya se está reconociendo
        self._phrase_queue = Queue()
        self._google = GoogleSpeech(self.recognizer)
        self._listener = PhraseListener(self._recognize_phrase, self._phrase_is_complete,
                                        lambda: self.active and (self.dictation_mode or self._compose is not None), on_voice=self._voice_started,
                                        may_go_on=self._may_go_on)
        self._mic_failed = False          # ya se avisó de que el micrófono no responde
        self._google_down_until = 0       # sin Internet: hasta entonces se usa Vosk sin esperar a Google
        self._mouse_held = False          # "ratón mantener"
        self._heard_at = 0                # instante en que terminó de decirse la frase que se está ejecutando
        self.toaster = ToastNotifier()
        self.grid = GridOverlay(rows=15, cols=20)
        self.button_mode = False
        self.active = True
        self.dictation_mode = False
        # Spelling mode
        self.spell_mode = False
        # Pending accent mode: one of 'acento','grave','circunflejo','dieresis' or None
        self.pending_accent = None
        self.mouse_direction = None
        # mouse speed index (1..6) and corresponding step sizes in pixels
        self.mouse_speed_idx = 2
        self.mouse_speed_steps = [4, 8, 12, 20, 36, 60]
        self.last_phrases = []
        self._blind = set()               # ventanas cuyo texto siempre parece vacío
        self.silenced_until = 0
        self.language = resolve_language(idioma)
        # Voz de respuesta: avisos hablados de los eventos importantes (ver speech.py). Apagable con
        # [general] voz = no en %APPDATA%\Xulia2\config.ini o con XULIA2_VOZ=0.
        self.speaker = Speaker(lambda: self.language, enabled=speech_enabled(), volume=speech_volume(), log=print,
                               recorded=recordings_enabled())
        # Prefer Vosk by default if you have local Vosk models under ./models
        # Change to 'sphinx' or 'google' if you prefer those engines.
        self.recognition_engine = "vosk"  # auto, vosk, google or sphinx
        # Track whether the desktop is currently shown via our command
        self._desktop_shown = False
        # Modifier key states
        self._ctrl_down = False
        self._alt_down = False
        self._altgr_down = False
        self._altgr_via_ctypes = False
        # Shift states: locked (mayúsculas) or single-use (una mayúscula)
        self._shift_locked = False
        self._single_shift = False
        # Manual shift hold (pulsar selección)
        self._shift_down = False
        self._pending_repeat = None
        self._scroller = everyday.PageScroller()
        self._snapper = everyday.WindowSnapper()
        self._editor = TextEditor(pyautogui)
        self._words = voice_editing.WordEditor(
            pyautogui.press, lambda text: self._paste_text(text, settle=0.12), lambda: pyautogui.hotkey('ctrl', 'z'),
            lambda: ctypes.windll.user32.GetForegroundWindow(), lambda: self.language,
            self._instead_of, self._sign_called)
        # None makes SpeechRecognition use the operating system's default input.
        self.mic_index = None
        self.commands = self._build_command_patterns()
        # Initialize 10 clipboard memory slots (1..10 mapped to indices 0..9)
        self.clipboard_slots = [None] * 10
        # initialize handlers mapping after commands are built
        self._init_command_handlers()
        self.command_queue = Queue()
        # Habla natural (ver ia.py): apagada salvo que el usuario la encienda
        self._ia_epoch = 0                # cambia con cada comando: una decisión pensada antes ya no vale
        self._ia_confirm = None           # (comando, valor, ventana, hasta) a la espera de un «sí»
        self._ia_notice = None            # ((línea, línea), hasta) para la barra de dica
        self.ia = ia.IA(lambda: self.language, self._listening_engine,
                        lambda decision: self.command_queue.put((decision, decision.momento)), self._ia_say)
        self.icon = None
        self.running = True
        for use in (local_commands.COMMANDS, local_commands.DICTATION):
            self._use_engine(local_commands.chosen_engine(use), use)
        # Correction dialog GUI thread state
        self._tk_queue = Queue()
        # Modo botones numerados: la ventana de números vive en el hilo de Tk (por _tk_queue).
        self.numbered_buttons = NumberedButtons(self._tk_queue, lambda: self._tk_root,
                                                on_auto_hide=self._on_buttons_auto_hide, log=print,
                                                on_page_loaded=self._on_buttons_page_loaded)
        self.grid.configure_tk(self._tk_queue, lambda: self._tk_root)
        self.grid.on_auto_close = lambda: self.notify("Rejilla cerrada por inactividad", toast=False)
        self._tk_thread = None
        self._tk_root = None
        # Correction window state
        self._correction_window = None
        # Help window state
        self._correction_entries = []
        self._correction_active_index = 0
        self._correction_target = None
        self._start_tk_thread()
        # Franja de estado: modo actual, último comando entendido y, según el modo, cómo actuar y salir.
        self._panel_last = None
        self.status_panel = None
        self.help_sheet = HelpSheet(lambda: self._tk_root, lambda action, *args: self._tk_queue.put((action, args, {})))
        if panel_enabled():
            self.status_panel = StatusPanel(lambda: self._tk_root, self._panel_state)
            self._tk_queue.put((self.status_panel.start, (), {}))
        self._create_tray_icon()
        # Try to load a local Vosk model (optional). Models are expected under ./models
        self.vosk_available = False
        self.vosk_model = None
        try:
            from vosk import Model as VoskModel
            models_dir = os.path.join(os.path.dirname(__file__), "models")
            lang = (self.language or "").lower()
            model_map = {"es": "vosk-model-small-es-0.42", "pt": "vosk-model-small-pt-0.3"}
            selected_model = None
            # prefer explicit mapping by language prefix
            for prefix, name in model_map.items():
                if lang.startswith(prefix):
                    candidate = os.path.join(models_dir, name)
                    if os.path.exists(candidate):
                        selected_model = candidate
                        break
            # fallback: try to find any model directory in models_dir that looks like a vosk model
            if selected_model is None and os.path.exists(models_dir):
                for entry in os.listdir(models_dir):
                    if entry.startswith("vosk-model") and os.path.isdir(os.path.join(models_dir, entry)):
                        selected_model = os.path.join(models_dir, entry)
                        break
            if selected_model:
                try:
                    self.vosk_model = VoskModel(selected_model)
                    self.vosk_available = True
                    print(f"Vosk model loaded: {selected_model}")
                except Exception as e:
                    print("Error loading Vosk model:", e)
                    self.vosk_model = None
                    self.vosk_available = False
            else:
                print("No Vosk model found under ./models; Vosk will be disabled until a model is placed there.")
        except Exception:
            # vosk not installed or import failed
            self.vosk_model = None
            self.vosk_available = False

    def _choose_microphone(self):
        try:
            mic_names = sr.Microphone.list_microphone_names()
            print("Micrófonos disponibles:")
            for idx, name in enumerate(mic_names):
                print(f"  [{idx}] {name}")
            preferred = ["italk", "micrófono", "microphone", "usb audio", "input", "mic"]
            for idx, name in enumerate(mic_names):
                lower_name = name.lower()
                if any(pref in lower_name for pref in preferred):
                    print(f"Seleccionando micrófono [{idx}]: {name}")
                    return idx
        except Exception as exc:
            print("No se pudo obtener la lista de micrófonos:", exc)
        return None

    def _language_patterns_path(self):
        """patterns.<idioma>.txt junto a patterns.txt, o None para usar patterns.txt (español)."""
        path = os.path.join(os.path.dirname(__file__), f"patterns.{self.language}.txt")
        return path if os.path.exists(path) else None

    def _build_command_patterns(self):
        # Try to load patterns from a text configuration file first
        try:
            base_path = os.path.join(os.path.dirname(__file__), "patterns.txt")
            lang_path = self._language_patterns_path()
            config_path = lang_path or base_path
            # read raw config values to pick up non-regex settings like vosk_language
            config_vals = self._read_config_values(base_path)
            if lang_path:
                # el archivo de idioma pisa los valores propios del idioma (prefijos, palabra literal);
                # el idioma del reconocedor sale de la elección, no del archivo
                config_vals.update(self._read_config_values(lang_path))
            if config_vals:
                # allow config to override recognizer language for Vosk
                vosk_lang = None if lang_path else (config_vals.get("vosk_language") or config_vals.get("language"))
                if vosk_lang:
                    # normalize simple codes like 'es' -> 'es-ES' if needed
                    v = vosk_lang.strip()
                    if re.fullmatch(r"[a-z]{2}(-[A-Z]{2})?", v) or re.fullmatch(r"[a-z]{2}", v, re.I):
                        self.language = v
                # allow config to override spelling prefix word(s) (e.g. 'tecla' or 'tecla,teclear')
                spell_pref = config_vals.get('spell_prefix') or config_vals.get('spell-prefix')
                if spell_pref:
                    try:
                        parts = [p.strip() for p in re.split(r"[|,;]", spell_pref) if p.strip()]
                        if parts:
                            self.spell_prefixes = parts
                    except Exception:
                        pass
                # allow config to override command prefix word(s) (e.g. 'comando' or 'comando,orden')
                command_pref = config_vals.get('command_prefix') or config_vals.get('command-prefix')
                if command_pref:
                    try:
                        parts = [p.strip() for p in re.split(r"[|,;]", command_pref) if p.strip()]
                        if parts:
                            self.command_prefixes = parts
                    except Exception:
                        pass
                engine_pref = config_vals.get('recognition_engine') or config_vals.get('speech_engine') or config_vals.get('recognizer') or config_vals.get('engine') or config_vals.get('voice_engine')
                if engine_pref:
                    engine = engine_pref.strip().lower()
                    if engine in ('google_free', 'googlecloud', 'google cloud'):
                        engine = 'google'
                    elif engine in ('auto', 'default', 'auto_detect', 'automatic'):
                        engine = 'auto'
                    if engine in ('vosk', 'google', 'auto'):
                        self.recognition_engine = engine
                    else:
                        print(f"Opción de motor de reconocimiento desconocida en patterns.txt: {engine_pref}. Se usará 'auto'.")
                        self.recognition_engine = 'auto'
            patterns = self._load_patterns_from_file(config_path)
            if patterns:
                # also load dictation replacements and literal-word from same config
                try:
                    self.dictation_replacements = self._load_replacements_from_file(config_path)
                except Exception:
                    self.dictation_replacements = []
                # literal-word configurable via 'literal_word' key in patterns.txt
                lw = config_vals.get('literal_word') or config_vals.get('literal-word') or config_vals.get('literal')
                self.literal_word = (lw or 'literal').strip()
                return patterns
        except Exception:
            pass

        # Fallback to built-in defaults
        compiled = {}
        for k, p in DEFAULT_PATTERNS.items():
            compiled[k] = re.compile(p, re.I)
        # defaults for dictation replacements and literal word
        try:
            self.dictation_replacements = [ (re.compile(r"\bpunto\b", re.I), '.') ]
        except Exception:
            self.dictation_replacements = []
        self.literal_word = getattr(self, 'literal_word', 'literal')
        return compiled

    def _load_replacements_from_file(self, path: str):
        """Load replacement rules from patterns file.

        Rules use the '=>' separator: <regex> => <replacement string>
        Lines beginning with '#' are ignored. Returns list of (compiled_regex, repl).
        If no rules found, returns a default list containing 'punto' -> '.'.
        """
        repls = []
        if not os.path.exists(path):
            return [(re.compile(r"\bpunto\b", re.I), '.')]
        with open(path, 'r', encoding='utf-8') as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith('#'):
                    continue
                if '=>' not in line:
                    continue
                left, right = line.split('=>', 1)
                pattern = left.strip()
                replacement = right.strip()
                # allow quoted replacement strings
                if (replacement.startswith('"') and replacement.endswith('"')) or (replacement.startswith("'") and replacement.endswith("'")):
                    replacement = replacement[1:-1]
                try:
                    cre = re.compile(pattern, re.I)
                    repls.append((cre, replacement))
                except re.error:
                    print(f"Patrón de reemplazo inválido en patterns.txt: {pattern}")
                    continue
        if not repls:
            # provide sensible default
            try:
                return [(re.compile(r"\bpunto\b", re.I), '.')]
            except Exception:
                return []
        return repls

    def _load_patterns_from_file(self, path: str):
        """Load key=regex lines from a patterns file. Lines starting with # are ignored."""
        if not os.path.exists(path):
            return None
        config_only_keys = {
            'vosk_language', 'language',
            'spell_prefix', 'spell-prefix', 'spell_prefixes',
            'command_prefix', 'command-prefix', 'command_prefixes',
            'literal_word', 'literal-word', 'literal',
            'recognition_engine', 'speech_engine', 'recognizer', 'engine', 'voice_engine'
        }
        compiled = {}
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#") or "=>" in line:   # con => es una regla del dictado
                    continue
                if "=" not in line:
                    print(f"Línea mal formada en patterns.txt (sin '='): {line}")
                    continue
                key, pattern = line.split("=", 1)
                key = key.strip()
                pattern = pattern.strip()
                if not key:
                    print(f"Línea mal formada en patterns.txt (clave vacía): {line}")
                    continue
                if key.lower() in config_only_keys:
                    continue
                if not pattern:
                    print(f"Línea mal formada en patterns.txt (patrón vacío) para clave '{key}'")
                    continue
                try:
                    compiled[key] = re.compile(pattern, re.I)
                except re.error:
                    print(f"Patrón inválido en patterns.txt para '{key}': {pattern}")
                    continue
        return compiled

    def _read_config_values(self, path: str):
        """Read raw key=value pairs from config file (no regex compilation).

        Returns dict of key->value strings for each non-comment line.
        """
        if not os.path.exists(path):
            return {}
        vals = {}
        with open(path, "r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.strip()
                if not line or line.startswith("#"):
                    continue
                if "=" not in line:
                    continue
                key, value = line.split("=", 1)
                key = key.strip()
                value = value.strip()
                if key:
                    vals[key] = value
        return vals

    def _init_command_handlers(self):
        """Initialize mapping of command keys to handler callables.

        Each handler receives (match, text, normalized) and should return True
        if it handled the command.
        """
        self._command_handlers = {
            "activate": lambda m, t, n: (self.activate() or True),
            "deactivate": lambda m, t, n: (self.deactivate() or True),
            "pause": lambda m, t, n: (self.pause_temporarily(30) or True),
            "help": lambda m, t, n: self.show_help(),
            "hide_help": lambda m, t, n: self.hide_help(),
            "grid_show": self._handle_grid_show,
            "grid_hide": lambda m, t, n: (self.grid.hide() or self.notify("Rejilla oculta") or True),
            "grid_fine": self._handle_grid_fine,
            "buttons_show": self._handle_buttons_show,
            "dictation_off": lambda m, t, n: (setattr(self, 'dictation_mode', False) or self._update_tray_icon() or self.notify("Modo dictado desactivado") or self._say('dictation_off') or True),
            "dictation_on": lambda m, t, n: self._start_dictating(),
            "correct_last": self._handle_correct_last,
            "correct_word": self._select_previous_word,
            "cell_click": self._handle_cell_click,
            "mouse_up": lambda m, t, n: (setattr(self, 'mouse_direction', 'up') or self.notify("Ratón arriba", toast=False) or True),
            "mouse_down": lambda m, t, n: (setattr(self, 'mouse_direction', 'down') or self.notify("Ratón abajo", toast=False) or True),
            "mouse_left": lambda m, t, n: (setattr(self, 'mouse_direction', 'left') or self.notify("Ratón izquierda", toast=False) or True),
            "mouse_right": lambda m, t, n: (setattr(self, 'mouse_direction', 'right') or self.notify("Ratón derecha", toast=False) or True),
            "mouse_click": lambda m, t, n: (setattr(self, 'mouse_direction', None) or (pyautogui.click() or self.notify("Ratón clic", toast=False)) or True),
            "mouse_stop": lambda m, t, n: (setattr(self, 'mouse_direction', None) or self.notify("Ratón parado", toast=False) or True),
            "mouse_show": lambda m, t, n: (self._set_mouse_visibility(True) or True),
            "mouse_hide": lambda m, t, n: (self._set_mouse_visibility(False) or True),
            "por_repeticiones": self._handle_repeat_count,
            "ribbon": self._handle_ribbon,
            "button": self._handle_named_button,
            "menu": self._handle_named_menu,
            "click_button": self._handle_click_button,
            # keyboard and navigation handlers
            "enter": lambda m, t, n: (pyautogui.press('enter') or self.notify('Tecla Enter enviada') or True),
            "tab": lambda m, t, n: (pyautogui.press('tab') or self.notify('Tecla Tab enviada') or True),
            "escape": lambda m, t, n: (pyautogui.press('esc') or self.notify('Tecla Escape enviada') or True),
            # Shift+F10: el menú del botón derecho de lo que está seleccionado, sin llevar el puntero. Sin aviso de Windows: podría cerrarlo
            "ia_sugerir": lambda m, t, n: (self._ia_say(self.ia.cambiar_modo('sugerir')) or True),
            "ia_ejecutar": lambda m, t, n: (self._ia_say(self.ia.cambiar_modo('ejecutar')) or True),
            "ia_no": lambda m, t, n: (self._ia_say(self.ia.cambiar_modo('no')) or True),
            "menu_contexto": lambda m, t, n: (pyautogui.hotkey('shift', 'f10') or self.notify('Menú contextual', toast=False) or True),
            "backspace": lambda m, t, n: (pyautogui.press('backspace') or self.notify('Tecla Borrar enviada') or True),
            "delete": lambda m, t, n: (pyautogui.press('delete') or self.notify('Tecla Suprimir enviada') or True),
            # Letter-key mappings (city-like names -> single-letter key presses)
            "teclaalicante": lambda m, t, n: (pyautogui.press('a') or self.notify('Tecla a enviada') or True),
            "teclaalicante": lambda m, t, n: (self._handle_letter('a') or True),
            "teclabilbao": lambda m, t, n: (self._handle_letter('b') or True),
            "teclacádiz": lambda m, t, n: (self._handle_letter('c') or True),
            "tecladinamarca": lambda m, t, n: (self._handle_letter('d') or True),
            "teclaespaña": lambda m, t, n: (self._handle_letter('e') or True),
            "teclafrancia": lambda m, t, n: (self._handle_letter('f') or True),
            "teclagerona": lambda m, t, n: (self._handle_letter('g') or True),
            "teclahuelva": lambda m, t, n: (self._handle_letter('h') or True),
            "teclaitalia": lambda m, t, n: (self._handle_letter('i') or True),
            "teclajaén": lambda m, t, n: (self._handle_letter('j') or True),
            "teclakilo": lambda m, t, n: (self._handle_letter('k') or True),
            "teclallamar": lambda m, t, n: (self._handle_letter('l') or True),
            "teclamadrid": lambda m, t, n: (self._handle_letter('m') or True),
            "teclanavarra": lambda m, t, n: (self._handle_letter('n') or True),
            "teclaoviedo": lambda m, t, n: (self._handle_letter('o') or True),
            "teclaportugal": lambda m, t, n: (self._handle_letter('p') or True),
            "teclaqueso": lambda m, t, n: (self._handle_letter('q') or True),
            "teclaroma": lambda m, t, n: (self._handle_letter('r') or True),
            "teclasevilla": lambda m, t, n: (self._handle_letter('s') or True),
            "teclatoledo": lambda m, t, n: (self._handle_letter('t') or True),
            "teclaúnico": lambda m, t, n: (self._handle_letter('u') or True),
            "teclavalencia": lambda m, t, n: (self._handle_letter('v') or True),
            "teclauvedoble": lambda m, t, n: (self._handle_letter('w') or True),
            "teclaequis": lambda m, t, n: (self._handle_letter('x') or True),
            "teclayugoslavia": lambda m, t, n: (self._handle_letter('y') or True),
            "teclazaragoza": lambda m, t, n: (self._handle_letter('z') or True),
            "teclañoño": lambda m, t, n: (self._handle_letter('ñ') or True),
            "teclaespacio": lambda m, t, n: (self._handle_letter(' ') or True),
            # Numeric key handler (delegates to _handle_tecla_numero)
            "tecla_numero": self._handle_tecla_numero,
            "borrarpalabra": lambda m, t, n: self._delete_text("words"),
            "borraranteriorpalabra": self._handle_borrar_anterior_palabra,
            "borrarsiguientepalabra": lambda m, t, n: self._delete_text("words", ahead=True),
            "borrarlinea": lambda m, t, n: self._delete_text("lines"),
            "suprimir_linea": lambda m, t, n: self._delete_text("lines", ahead=True),
            "borrar_parrafo": lambda m, t, n: self._delete_text("paragraphs"),
            "suprimir_parrafo": lambda m, t, n: self._delete_text("paragraphs", ahead=True),
            "borrar_varios": lambda m, t, n: self._delete_text(m.lastgroup, m["count"]),
            "suprimir_varios": lambda m, t, n: self._delete_text(m.lastgroup, m["count"], ahead=True),
            # Órdenes de todos los días (everyday.py), con los nombres y la acción de la versión 1.5
            **{order: (lambda m, t, n, order=order: self._send_shortcut(order)) for order in everyday.SHORTCUTS},
            "aplicar_formato": lambda m, t, n: self._send_shortcut(m.lastgroup),
            "copiar_pantalla": lambda m, t, n: self._copy_screen(),
            "desplazar_abajo": lambda m, t, n: self._scroll("down"),
            "desplazar_arriba": lambda m, t, n: self._scroll("up"),
            "desplazar_parar": lambda m, t, n: (self._scroller.stop() or True),
            "cancelar": lambda m, t, n: self._cancel(),
            "salir_xulia": lambda m, t, n: self._leave(),
            "motor_comandos": lambda m, t, n: self._change_engine(m.lastgroup),
            # quien dice con qué quiere dictar, quiere dictar: sin esto, lo siguiente se tomaba por órdenes
            "motor_dictado": lambda m, t, n: self._change_engine(m.lastgroup, local_commands.DICTATION) and self._start_dictating(),
            "cursor_up": lambda m, t, n: (pyautogui.press('up') or True),
            "cursor_down": lambda m, t, n: (pyautogui.press('down') or True),
            "cursor_left": lambda m, t, n: (pyautogui.press('left') or True),
            "cursor_right": lambda m, t, n: (pyautogui.press('right') or True),
            "home": lambda m, t, n: (pyautogui.press('home') or True),
            "end": lambda m, t, n: (pyautogui.press('end') or True),
            "page_next": lambda m, t, n: (pyautogui.press('pagedown') or True),
            "page_prev": lambda m, t, n: (pyautogui.press('pageup') or True),
            "first_page": lambda m, t, n: (pyautogui.hotkey('ctrl', 'home') or True),
            "last_page": lambda m, t, n: (pyautogui.hotkey('ctrl', 'end') or True),
            # Spanish aliases for page navigation
            "next_word": lambda m, t, n: (pyautogui.hotkey('ctrl', 'right') or True),
            "prev_word": lambda m, t, n: (pyautogui.hotkey('ctrl', 'left') or True),
            "next_tab": lambda m, t, n: (pyautogui.hotkey('ctrl', 'tab') or True),
            "prev_tab": lambda m, t, n: (pyautogui.hotkey('ctrl', 'shift', 'tab') or True),
            "solapa_numero": self._handle_solapa_numero,
            "seleccionar_palabra": self._handle_seleccionar_palabra,
            "seleccionar_linea": self._handle_seleccionar_linea,
            # Function keys F1..F12 mapped to 'función uno' .. 'función doce'
            "funcion_uno": lambda m, t, n: (pyautogui.press('f1') or self.notify('F1 enviada') or True),
            "funcion_dos": lambda m, t, n: (pyautogui.press('f2') or self.notify('F2 enviada') or True),
            "funcion_tres": lambda m, t, n: (pyautogui.press('f3') or self.notify('F3 enviada') or True),
            "funcion_cuatro": lambda m, t, n: (pyautogui.press('f4') or self.notify('F4 enviada') or True),
            "funcion_cinco": lambda m, t, n: (pyautogui.press('f5') or self.notify('F5 enviada') or True),
            "funcion_seis": lambda m, t, n: (pyautogui.press('f6') or self.notify('F6 enviada') or True),
            "funcion_siete": lambda m, t, n: (pyautogui.press('f7') or self.notify('F7 enviada') or True),
            "funcion_ocho": lambda m, t, n: (pyautogui.press('f8') or self.notify('F8 enviada') or True),
            "funcion_nueve": lambda m, t, n: (pyautogui.press('f9') or self.notify('F9 enviada') or True),
            "funcion_diez": lambda m, t, n: (pyautogui.press('f10') or self.notify('F10 enviada') or True),
            "funcion_once": lambda m, t, n: (pyautogui.press('f11') or self.notify('F11 enviada') or True),
            "funcion_doce": lambda m, t, n: (pyautogui.press('f12') or self.notify('F12 enviada') or True),
            # field navigation
            "siguiente_campo": lambda m, t, n: (pyautogui.press('tab') or self.notify('Siguiente campo (Tab)') or True),
            "anterior_campo": lambda m, t, n: (pyautogui.hotkey('shift', 'tab') or self.notify('Campo anterior (Shift+Tab)') or True),
            # mouse speed controls
            "raton_uno": lambda m, t, n: (self._set_mouse_speed(1) or True),
            "raton_dos": lambda m, t, n: (self._set_mouse_speed(2) or True),
            "raton_tres": lambda m, t, n: (self._set_mouse_speed(3) or True),
            "raton_cuatro": lambda m, t, n: (self._set_mouse_speed(4) or True),
            "raton_cinco": lambda m, t, n: (self._set_mouse_speed(5) or True),
            "raton_seis": lambda m, t, n: (self._set_mouse_speed(6) or True),
            "raton_rapido": lambda m, t, n: (self._increase_mouse_speed() or True),
            "raton_despacio": lambda m, t, n: (self._decrease_mouse_speed() or True),
            # diagonal movement (continuous until stopped)
            "raton_diagonal": lambda m, t, n: (setattr(self, 'mouse_direction', 'diag1') or self.notify('Ratón diagonal 1', toast=False) or True),
            "raton_diagonal_dos": lambda m, t, n: (setattr(self, 'mouse_direction', 'diag2') or self.notify('Ratón diagonal 2', toast=False) or True),
            "raton_diagonal_tres": lambda m, t, n: (setattr(self, 'mouse_direction', 'diag3') or self.notify('Ratón diagonal 3', toast=False) or True),
            "raton_diagonal_cuatro": lambda m, t, n: (setattr(self, 'mouse_direction', 'diag4') or self.notify('Ratón diagonal 4', toast=False) or True),
            # center and quadrant positioning
            "raton_centro": lambda m, t, n: (self._mouse_center() or True),
            "raton_cuadrante": lambda m, t, n: (self._mouse_quadrant(1) or True),
            "raton_cuadrante_dos": lambda m, t, n: (self._mouse_quadrant(2) or True),
            "raton_cuadrante_tres": lambda m, t, n: (self._mouse_quadrant(3) or True),
            "raton_cuadrante_cuatro": lambda m, t, n: (self._mouse_quadrant(4) or True),
            # mouse click and hold commands
            "raton_pulsar_doble": lambda m, t, n: (self._mouse_double_click() or True),
            "raton_pulsar_derecho": lambda m, t, n: (self._mouse_click_right() or True),
            "raton_pulsar_izquierdo": lambda m, t, n: (self._mouse_click_left() or True),
            "raton_pulsar_centro": lambda m, t, n: (self._mouse_click_middle() or True),
            "raton_mantener": lambda m, t, n: (self._mouse_hold() or True),
            "raton_parar": lambda m, t, n: (self._mouse_release_all_and_stop() or True),
            "raton_levantar": lambda m, t, n: (self._mouse_release_left() or True),
            "raton_arrastrar": lambda m, t, n: (setattr(self, 'mouse_direction', None) or self._mouse_hold() or True),
            "raton_soltar": lambda m, t, n: (setattr(self, 'mouse_direction', None) or self._mouse_release_left() or True),
            # modifier and caps handlers
            "mayusculas": lambda m, t, n: (self._enable_shift_lock() or True),
            "fin_mayusculas": lambda m, t, n: (self._disable_shift_lock() or True),
            "una_mayuscula": lambda m, t, n: (self._single_shift_once() or True),
            "pulsar_control": lambda m, t, n: (self._press_control() or True),
            "levantar_control": lambda m, t, n: (self._release_control() or True),
            "alternativo": lambda m, t, n: (self._press_alt() or True),
            "levantar_alternativo": lambda m, t, n: (self._release_alt() or True),
            "alternativo_grafico": lambda m, t, n: (self._press_altgr() or True),
            "levantar_alternativo_grafico": lambda m, t, n: (self._release_altgr() or True),
            "pulsar_seleccion": lambda m, t, n: (self._press_shift() or True),
            "levantar_seleccion": lambda m, t, n: (self._release_shift() or True),
            # clipboard handlers
            "copiar": self._handle_copy,
            "cortar": self._handle_cut,
            "pegar": self._handle_paste,
            # Start menu and desktop show/restore
            "menu_inicio": lambda m, t, n: (self._open_start_menu(m, t, n) or True),
            "escritorio_mostrar": lambda m, t, n: (self._show_desktop(m, t, n) or True),
            "escritorio_restaurar": lambda m, t, n: (self._restore_desktop(m, t, n) or True),
            # Window / App management
            "activar_ventana": lambda m, t, n: (self._activate_window_by_token(m.group(1) if m else None) or True),
            "abrir_programa_numero": lambda m, t, n: (self._activate_window_by_token(m.group(1) if m else "") or True),
            "siguiente_aplicacion": lambda m, t, n: self._switch_app(1),
            "anterior_aplicacion": lambda m, t, n: self._switch_app(-1),
            "maximizar_ventana": lambda m, t, n: (self._maximize_window() or True),
            "minimizar_ventana": lambda m, t, n: (self._minimize_window() or True),
            "ventana_normal": lambda m, t, n: (self._restore_window() or True),
            "cerrar_ventana": lambda m, t, n: (self._close_window() or True),
            "cerrar_aplicacion": lambda m, t, n: (self._close_application() or True),
            "ventana_derecha": lambda m, t, n: self._snap_window("right"),
            "ventana_izquierda": lambda m, t, n: self._snap_window("left"),
            "ventana_arriba": lambda m, t, n: self._snap_window("up"),
            "ventana_abajo": lambda m, t, n: self._snap_window("down"),
            # Quick app launches
            "ejecutar_editor": lambda m, t, n: (self._exec_word() or True),
            "ejecutar_navegador": lambda m, t, n: (self._exec_browser() or True),
            "ejecutar_calculadora": lambda m, t, n: (self._exec_calc() or True),
            "panel_control": lambda m, t, n: (self._exec_control_panel() or True),
            "ejecutar_notas": lambda m, t, n: (self._exec_notepad() or True),
            "monitor_tareas": lambda m, t, n: (self._exec_taskmgr() or True),
            "ejecutar_skype": lambda m, t, n: (self._exec_skype() or True),
            "ejecutar_google_mail": lambda m, t, n: (self._exec_gmail() or True),
            "ejecutar_whatsapp": lambda m, t, n: (self._exec_whatsapp() or True),
            "ejecutar_facebook": lambda m, t, n: (self._exec_facebook() or True),
            "explorar_disco": lambda m, t, n: (self._exec_explorer() or True),
        }

        # Spelling mode toggle handlers
        self._command_handlers["modo_deletrear"] = lambda m, t, n: self._enter_spelling()
        self._command_handlers["salir_modo_deletrear"] = lambda m, t, n: self._leave_spelling()

        # Map simple spelling words to characters
        spell_map = {
            'alicante':'a','bilbao':'b','cadiz':'c','dinamarca':'d','españa':'e','espana':'e','francia':'f','gerona':'g','huelva':'h','italia':'i','jaen':'j',
            'kilo':'k','llamar':'l','madrid':'m','navarra':'n','oviedo':'o','portugal':'p','queso':'q','roma':'r','sevilla':'s','toledo':'t','unico':'u',
            'valencia':'v','uvedoble':'w','equis':'x','yugoslavia':'y','zaragoza':'z','nono':'ñ','espacio':' ',
        }
        for k, ch in spell_map.items():
            self._command_handlers[k] = (lambda m, t, n, ch=ch: (self._handle_letter(ch) or True))

        # Ensure simple regex patterns exist for spelled keys so they can be matched
        try:
            for k in list(spell_map.keys()):
                if k not in self.commands:
                    self.commands[k] = re.compile(rf"\b{re.escape(k)}\b", re.I)
        except Exception:
            pass

        # punctuation and special symbols handlers
        raw_special_map = {
            'comillas simples':'\'','comillas':'"','más':'+','menos':'-','asterisco':'*','dolar':'$','abrirparéntesis':'(',
            # Variantes sin acentos ni espacios para coincidir con patterns.txt
            'abrirparentesis':'(',
            'cerrar paréntesis':')','cerrarparéntesis':')','cerrar parentesis':')',
            'abrirllave':'{','cerrar llave':'}','abrir corchete':'[','cerrar corchete':']','subrayado':'_','subrrayado':'_','barrainvertida':'\\',
            'barra':'/','arroba':'@','porcentaje':'%','sostenido':'#','euro':'€','mayor que':'>','menor que':'<','iguala':'=','ampersan':'&',
            'abrir exclamacion':'¡','cerrar exclamacion':'!','abrir interrogacion':'¿','cerrar interrogacion':'?','barravertical':'|','cerilla':'ç','primero':'º','primera':'ª','angulo':'^',
            'punto':'.','coma':',','punto y coma':';','dos puntos':':'
        }

        def _normalize_key(k: str) -> str:
            nk = (k or '').lower()
            nk = nk.replace(' ', '')
            nk = nk.replace('á', 'a').replace('é', 'e').replace('í', 'i').replace('ó', 'o').replace('ú', 'u')
            nk = nk.replace('ñ', 'n').replace('ü', 'u').replace('º', 'o').replace('ª', 'a').replace('ç', 'c')
            nk = re.sub(r'[^a-z0-9]', '', nk)
            return nk

        # Register handlers under normalized command keys (so matching returns command keys)
        for k, ch in raw_special_map.items():
            cmd_key = _normalize_key(k)
            self._command_handlers[cmd_key] = (lambda m, t, n, ch=ch: (self._paste_text(ch) or self.notify(f"Símbolo '{ch}' enviado") or True))

        # Ensure regex patterns exist under the normalized command key so _get_recognized_command
        # returns the normalized key (command) instead of the raw recognized text.
        try:
            for k in list(raw_special_map.keys()):
                key_normalized = _normalize_key(k)
                if key_normalized not in self.commands:
                    # Pattern should match either the original phrase or the normalized variant
                    pattern = rf"\b(?:{re.escape(k)}|{re.escape(key_normalized)})\b"
                    self.commands[key_normalized] = re.compile(pattern, re.I)
        except Exception:
            pass

        # puntoyaparte = '.' + Enter
        self._command_handlers['puntoyaparte'] = lambda m, t, n: (self._paste_text('.') or pyautogui.press('enter') or self.notify('Punto y aparte enviado') or True)

        # Accent commands: enter accent mode and wait for next vowel
        self._command_handlers['acento'] = lambda m, t, n: (setattr(self, 'pending_accent', 'acento') or self._update_tray_icon() or self.notify('Modo acento activado (agudo)') or True)
        self._command_handlers['grave'] = lambda m, t, n: (setattr(self, 'pending_accent', 'grave') or self._update_tray_icon() or self.notify('Modo acento activado (grave)') or True)
        self._command_handlers['circunflejo'] = lambda m, t, n: (setattr(self, 'pending_accent', 'circunflejo') or self._update_tray_icon() or self.notify('Modo acento activado (circunflejo)') or True)
        self._command_handlers['acentotilde'] = lambda m, t, n: (setattr(self, 'pending_accent', 'tilde') or self._update_tray_icon() or self.notify('Modo acento activado (tilde)') or True)
        self._command_handlers['dieresis'] = lambda m, t, n: (setattr(self, 'pending_accent', 'dieresis') or self._update_tray_icon() or self.notify('Modo acento activado (diéresis)') or True)

        self._repeatable_command_keys = {
            'enter', 'tab', 'escape', 'backspace', 'delete',
            'tecla_numero', 'borrarpalabra', 'borraranteriorpalabra',
            'borrarsiguientepalabra', 'borrarlinea', 'suprimir_linea',
            'deshacer', 'rehacer', 'navegar_atras', 'navegar_adelante',
            'ampliar_pantalla', 'reducir_pantalla', 'subir_volumen', 'bajar_volumen',
            'cursor_up', 'cursor_down', 'cursor_left', 'cursor_right',
            'home', 'end', 'page_next', 'page_prev', 'first_page', 'last_page',
            'next_word', 'prev_word', 'next_tab', 'prev_tab',
            'seleccionar_palabra', 'seleccionar_linea',
            'siguiente_campo', 'anterior_campo',
            'funcion_uno', 'funcion_dos', 'funcion_tres', 'funcion_cuatro',
            'funcion_cinco', 'funcion_seis', 'funcion_siete', 'funcion_ocho',
            'funcion_nueve', 'funcion_diez', 'funcion_once', 'funcion_doce',
            'puntoyaparte',
        }
        self._repeatable_command_keys.update(
            key for key in self._command_handlers
            if key.startswith('tecla')
        )
        self._repeatable_command_keys.update(spell_map.keys())
        self._repeatable_command_keys.update({
            'comillassimples', 'comillas', 'mas', 'menos', 'asterisco', 'dolar',
            'abrirparentesis', 'cerrarparentesis', 'abrirllave', 'cerrarllave',
            'abrircorchete', 'cerrarcorchete', 'subrayado', 'barrainvertida',
            'barra', 'arroba', 'porcentaje', 'sostenido', 'euro', 'mayorque',
            'menorque', 'iguala', 'ampersan', 'abrirexclamacion',
            'cerrarexclamacion', 'abririnterrogacion', 'cerrarinterrogacion',
            'barravertical', 'cerilla', 'primero', 'primera', 'angulo',
            'punto', 'coma', 'puntoycoma', 'dospuntos',
        })

    def _create_tray_icon(self):
        icon_image = self._create_icon_image()
        menu = pystray.Menu(
            pystray.MenuItem("Activar", lambda _, __: self.activate()),
            pystray.MenuItem("Desactivar", lambda _, __: self.deactivate()),
            pystray.MenuItem("Mostrar ayuda", lambda _, __: self.show_help()),
            pystray.MenuItem("Ocultar ayuda", lambda _, __: self.hide_help()),
            pystray.MenuItem("Salir", lambda _, __: self.stop()),
        )
        self.icon = pystray.Icon("xulia2", icon_image, "Xulia2 - Control por voz", menu)
        threading.Thread(target=self.icon.run, daemon=True).start()

    def _create_icon_image(self, color=(20, 100, 220, 255)):
        size = 64
        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((8, 8, 56, 56), fill=color, outline=(255, 255, 255, 255), width=3)
        draw.text((18, 18), "V", fill=(255, 255, 255, 255))
        return image

    def _panel_state(self):
        """PanelState para el panel de estado (modo, idioma, lo último que se oyó y las fichas); se llama
        desde el hilo de Tk."""
        mode = mode_from_state(
            active=getattr(self, 'active', True),
            paused=time.time() < getattr(self, 'silenced_until', 0),
            grid=self.grid.visible,
            buttons=getattr(self, 'button_mode', False),
            dictation=getattr(self, 'dictation_mode', False),
            spell=getattr(self, 'spell_mode', False),
            accent=bool(getattr(self, 'pending_accent', None)),
            scroll=bool(self._scroller.direction),
            no_mic=getattr(self, '_mic_failed', False),
            message=self._compose is not None,
        )
        # fichas por orden de importancia: lo que sigue "armado" y afectará a lo próximo que se haga
        chips = []
        if self._armed_repeat():
            chips.append(("×%d" % self._pending_repeat, True, PANEL_AMARILLO))
        if self._scroller.direction:
            chips.append(({'up': "↑", 'down': "↓"}[self._scroller.direction], True, PANEL_AMARILLO))
        if getattr(self, 'mouse_direction', None):
            chips.append((texts_for(self.language)['mouse'], True, PANEL_AMARILLO))
        for flag, label in (('_ctrl_down', 'Ctrl'), ('_alt_down', 'Alt'), ('_altgr_down', 'AltGr')):
            if getattr(self, flag, False):
                chips.append((label, True, PANEL_AMARILLO))
        if getattr(self, '_shift_locked', False):
            chips.append(("AA", True, PANEL_BLANCO))
        elif getattr(self, '_single_shift', False):
            chips.append(("Aa", True, PANEL_BLANCO))
        if getattr(self, '_shift_down', False):
            chips.append(("SEL", True, PANEL_BLANCO))
        if getattr(self, 'pending_accent', None):
            chips.append((accent_glyph(self.pending_accent), True, PANEL_AMARILLO))
        last = self._panel_last   # (instante, texto oído, 'done' | 'refused') o None
        heard_time, heard, verdict = last if last else (0.0, '', None)
        lines, until = getattr(self, '_ia_notice', None) or ((), 0)
        listener = getattr(self, '_listener', None)
        return PanelState(mode, self.language, heard, heard_time, verdict, chips,
                          listener.now() if listener else (None, 0.0), bool(getattr(self, '_google_down_until', 0)),
                          lines if time.time() < until else (), card=self._words.card if mode == 'dictation' else None)

    def _update_tray_icon(self):
        if self.icon is not None:
            # If assistant is inactive show a neutral/gray icon
            if not getattr(self, 'active', True):
                color = (140, 140, 140, 255)
            # Accent pending: show yellow icon
            elif getattr(self, 'pending_accent', None):
                color = (220, 200, 20, 255)
            elif getattr(self, 'spell_mode', False):
                color = (20, 220, 20, 255)
            else:
                color = (220, 20, 20, 255) if self.dictation_mode else (20, 100, 220, 255)
            self.icon.icon = self._create_icon_image(color)

    _outcome = None

    def notify(self, message: str, toast: bool = True, failed=None):
        """Aviso. Con el panel a la vista no sale el globo de Windows: tapa la pantalla, suena y repite lo que el panel
        ya dice. `failed`: el comando no hizo lo que se pidió, y el panel lo cuenta ('failed', 'not_found'...)."""
        print(f"Xulia2: {message}")
        if failed:
            self._outcome = failed
        if not toast or getattr(self, 'status_panel', None) is not None:
            return

        # Only attempt GUI toasts if we have a tray icon (running in GUI mode)
        if self.icon is None:
            return

        # Prefer win10toast if available; increase duration so Windows has time to display
        try:
            duration = 5
            # If an icon file is present next to the script, prefer passing it
            icon_path = None
            try:
                candidate = os.path.join(os.path.dirname(__file__), "icon.ico")
                if os.path.exists(candidate):
                    icon_path = candidate
            except Exception:
                icon_path = None

            # Some ToastNotifier implementations accept icon_path, others don't.
            try:
                if icon_path is not None:
                    self.toaster.show_toast("Xulia2", message, duration=duration, icon_path=icon_path, threaded=True)
                else:
                    self.toaster.show_toast("Xulia2", message, duration=duration, threaded=True)
            except TypeError:
                # fallback if show_toast doesn't accept icon_path kw
                self.toaster.show_toast("Xulia2", message, duration=duration, threaded=True)
        except Exception:
            # As a last resort try plyer.notification (if installed)
            try:
                from plyer import notification
                notification.notify(title="Xulia2", message=message, app_name="Xulia2", timeout=5)
            except Exception:
                # give up silently (we already printed the message to console)
                pass

    # --- ¿La frase es un comando? ---
    # Cuenta la FRASE ENTERA: "final" pulsa Fin, pero "el resultado final fue bueno" no hace nada. Casando en
    # cualquier punto, casi toda conversación que oía el micrófono ejecutaba algo.
    _TAKES_NAME = ('button', 'menu', 'click_button')   # "botón guardar": tras la regla viene un nombre libre
    MAX_NAME_WORDS = 6
    MAX_SEQUENCE_WORDS = 8
    _TIMES_AFTER = re.compile(r"(?P<order>.+?)\s+(?P<count>\w+(?:\s+[ey]\s+\w+)?)\s+ve(?:ces|zes)", re.I)   # "abajo tres veces"
    MAX_TIMES = 20
    REPEAT_SECONDS = 10    # lo que espera "tres veces" a que se diga la tecla

    def _whole_commands(self, text, keys=None):
        """Genera (clave, match, frase) de las reglas con acción que casan con la frase entera, por orden."""
        phrase = (self._strip_command_prefix(text) or "").strip()
        phrase = phrase.strip(" .,;:!?¡¿…") or phrase
        without_tecla = (self._strip_tecla_prefix(phrase) or "").strip()   # "tecla intro"
        for candidate in dict.fromkeys((phrase, without_tecla)):
            if not candidate:
                continue
            for key, pattern in list(self.commands.items()):
                if key not in self._command_handlers or (keys is not None and key not in keys):
                    continue
                if key not in self._TAKES_NAME:
                    match = pattern.fullmatch(candidate)
                else:
                    match = pattern.match(candidate) if len(candidate.split()) <= self.MAX_NAME_WORDS else None
                if match:
                    yield key, match, candidate

    def _command_sequence(self, text, keys=None):
        """Teclas dichas seguidas, sin pausa ("abajo abajo intro"): [(clave, match, frase)]. Vacía si sobra
        alguna palabra o si algo no es una tecla o un símbolo: solo se encadena lo que no hace daño."""
        words = (self._strip_command_prefix(text) or "").split()
        if not 2 <= len(words) <= self.MAX_SEQUENCE_WORDS:
            return []
        allowed = self._repeatable_command_keys if keys is None else self._repeatable_command_keys & set(keys)
        times = self._TIMES_AFTER.fullmatch(" ".join(words))
        count = number_from_words(times["count"]) if times else None
        if count:
            command = next(self._whole_commands(times["order"], allowed), None)
            return [command] * min(count, self.MAX_TIMES) if command else []
        found = []
        while words:
            for size in range(len(words), 0, -1):
                command = next(self._whole_commands(" ".join(words[:size]), allowed), None)
                if command:
                    found.append(command)
                    words = words[size:]
                    break
            else:
                return []
        return found

    def _get_recognized_command(self, text: str):
        """La clave del comando que es la frase, o None. No ejecuta nada."""
        keys = self._spell_keys() if getattr(self, 'spell_mode', False) else None
        command = next(self._whole_commands(text, keys), None) or next(iter(self._command_sequence(text, keys)), None)
        return command[0] if command else None

    # lo que se puede decir deletreando
    _SPELL_KEYS = frozenset([
        'alicante','bilbao','cadiz','dinamarca','espana','francia','gerona','huelva','italia','jaen',
        'kilo','llamar','madrid','navarra','oviedo','portugal','queso','roma','sevilla','toledo','unico','valencia','uvedoble',
        'equis','yugoslavia','zaragoza','nono','espacio',
        'comillas','comillassimples','mas','menos','asterisco','dolar','abrirparentesis','cerrarparentesis','abrirllave','cerrarllave',
        'abrircorchete','cerrarcorchete','subrayado','subrrayado','barrainvertida','barra','arroba','porcentaje','sostenido','euro','mayorque','menorque','iguala','ampersan',
        'abrirexclamacion','cerrarexclamacion','abririnterrogacion','cerrarinterrogacion','barravertical','cerilla','primero','primera','angulo',
        'punto','coma','puntoycoma','dospuntos','puntoyaparte','acento','acentotilde','grave','circunflejo','dieresis',
        'una_mayuscula', 'backspace', 'delete', 'borrarpalabra', 'borraranteriorpalabra', 'borrarsiguientepalabra',
        'salir_modo_deletrear', 'modo_deletrear', 'por_repeticiones', 'cancelar', 'help', 'hide_help',
    ])

    def _enter_spelling(self):
        """Desde el dictado, al terminar se vuelve a dictar."""
        if self.dictation_mode:
            self._spelling_from_dictation = True
            self.dictation_mode = False
            if (self._text_before_cursor(self._place()) or "")[-1:].isalnum():
                self._paste_text(" ")     # lo deletreado no se pega a la última palabra dictada
        self.spell_mode = True
        self._update_tray_icon()
        self.notify('Modo deletrear activado')
        return True

    def _leave_spelling(self):
        if not self.spell_mode:
            return False
        self.spell_mode = False
        if self._spelling_from_dictation:
            self._spelling_from_dictation, self.dictation_mode = False, True
            place = self._place()
            self._dictated = (place, ((self._text_before_cursor(place) or "") + "a")[-self.BEFORE_CURSOR:])   # acaba en letra
        self._update_tray_icon()
        self.notify('Modo deletrear desactivado')
        return True

    def _spell_keys(self):
        """Las reglas que valen en el modo deletrear, con las claves tal como están en el archivo."""
        allowed = self._SPELL_KEYS
        plain = str.maketrans({' ': None, 'á': 'a', 'é': 'e', 'í': 'i', 'ó': 'o', 'ú': 'u', 'ñ': 'n'})
        return {key for key in self.commands if key in allowed or key.translate(plain) in allowed}

    def _handle_repeat_count(self, match, text, normalized):
        """Guarda para la tecla siguiente las veces de "por tres" o "tres veces"."""
        number_words = {
            'uno': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5,
            'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10,
        }
        number_words.update(NUMEROS_PT)
        token = match.group(0) if match else normalized
        token = re.sub(r'^.*?\bpor\s+|\s+ve(?:ces|zes)\s*$', '', token, flags=re.I).strip().lower()
        count = int(token) if token.isdigit() else number_words.get(token)
        if count is None or not 1 <= count <= 10:
            return False
        self._pending_repeat, self._repeat_until = count, time.time() + self.REPEAT_SECONDS
        self.notify(f'Repetición preparada: {count}', toast=False)
        return True

    def _armed_repeat(self):
        """Las veces pendientes, si no caducaron: no pueden multiplicar una tecla dicha minutos después."""
        return self._pending_repeat if self._pending_repeat and time.time() < self._repeat_until else None

    def _dispatch_command_handler(self, key, handler, match, text, normalized):
        """Run a command, applying a pending repeat only to key/symbol commands."""
        pending = self._armed_repeat()
        self._pending_repeat = None
        repeat_count = pending if pending and key in self._repeatable_command_keys else 1
        if pending and repeat_count == 1 and key not in self._repeatable_command_keys:
            self.notify('El siguiente comando no admite repetición', toast=False)

        if key in self._CLOSES_GRID and self.grid.visible:
            self.grid.hide()   # otro modo: los números que se digan ya no son casillas
        self._ia_epoch = getattr(self, '_ia_epoch', 0) + 1
        if key in self._CLOSES_GRID or key == "grid_show":
            self._scroller.stop()   # numerar o escribir con la página andando no tiene sentido
        handled = False
        for _ in range(repeat_count):
            handled = handler(match, text, normalized)
        return handled

    def _strip_command_prefix(self, text: str):
        """If text begins with the word 'comando', remove it and any following separators.

        Examples removed: leading 'comando ', 'comando:', 'comando -', etc.
        """
        if not text:
            return text
        try:
            prefixes = getattr(self, 'command_prefixes', None)
            if not prefixes:
                prefix = getattr(self, 'command_prefix', 'comando') or 'comando'
                prefixes = [prefix]
            # build an alternation group with escaped prefixes
            p = "|".join(re.escape(x) for x in prefixes)
            group = f"(?:{p})"
            return re.sub(rf"^\s*{group}\b[\s,:-]*", "", text, flags=re.I)
        except Exception:
            return text

    def _strip_tecla_prefix(self, text: str):
        """If text begins with the word 'tecla', remove it and following separators.

        Used in spell mode so phrases like 'tecla alicante' are treated as 'alicante'.
        """
        if not text:
            return text
        try:
            prefixes = getattr(self, 'spell_prefixes', None)
            if not prefixes:
                prefix = getattr(self, 'spell_prefix', 'tecla') or 'tecla'
                prefixes = [prefix]
            p = "|".join(re.escape(x) for x in prefixes)
            group = f"(?:{p})"
            return re.sub(rf"^\s*{group}\b[\s,:-]*", "", text, flags=re.I)
        except Exception:
            return text

    def _show_recognition_system_message(self, engine: str, text: str):
        """Show a system notification with the engine in brackets, the first 50 chars and the command info."""
        try:
            display = (text or "")[:50]
            eng = (engine or "unknown")
            if getattr(self, 'dictation_mode', False) or self._compose:
                # lo dictado es texto privado: ni en el aviso (que Windows guarda en su centro de
                # notificaciones) ni en la consola
                print(f"Xulia2: [{eng}] dictado, {len(text or '')} caracteres")
                return
            cmd = self._get_recognized_command(text)
            cmd_text = cmd if cmd else "no reconocido"
            msg = f"[{eng}] {display}\ncomando: {cmd_text}"
            # Use notify to print and show toast (if available)
            self.notify(msg, toast=True)
        except Exception as e:
            print("Error mostrando mensaje de sistema:", e)

    def start(self):
        recognizer_thread = threading.Thread(target=self._recognize_loop, daemon=True)
        processor_thread = threading.Thread(target=self._process_commands, daemon=True)
        mouse_thread = threading.Thread(target=self._mouse_move_loop, daemon=True)
        self._start_listening()
        threading.Thread(target=self._watch_microphone, daemon=True).start()
        recognizer_thread.start()
        processor_thread.start()
        mouse_thread.start()
        self.ia.arrancar()

        try:
            while self.running:
                time.sleep(0.1)
        except KeyboardInterrupt:
            self.stop()

    def _mouse_move_loop(self):
        delay = 0.015
        while self.running:
            if self.active and self.mouse_direction:
                try:
                    x, y = pyautogui.position()
                    screen_width, screen_height = pyautogui.size()
                    step = self.mouse_speed_steps[max(0, min(self.mouse_speed_idx - 1, len(self.mouse_speed_steps)-1))]
                    if self.mouse_direction == "up":
                        y = max(0, y - step)
                    elif self.mouse_direction == "down":
                        y = min(screen_height - 1, y + step)
                    elif self.mouse_direction == "left":
                        x = max(0, x - step)
                    elif self.mouse_direction == "right":
                        x = min(screen_width - 1, x + step)
                    elif self.mouse_direction == 'diag1':
                        # first quadrant: right and up
                        d = int(step / math.sqrt(2))
                        x = min(screen_width - 1, x + d)
                        y = max(0, y - d)
                    elif self.mouse_direction == 'diag2':
                        # second quadrant: left and up
                        d = int(step / math.sqrt(2))
                        x = max(0, x - d)
                        y = max(0, y - d)
                    elif self.mouse_direction == 'diag3':
                        # third quadrant: left and down
                        d = int(step / math.sqrt(2))
                        x = max(0, x - d)
                        y = min(screen_height - 1, y + d)
                    elif self.mouse_direction == 'diag4':
                        # fourth quadrant: right and down
                        d = int(step / math.sqrt(2))
                        x = min(screen_width - 1, x + d)
                        y = min(screen_height - 1, y + d)
                    pyautogui.moveTo(x, y)
                except Exception as e:
                    # sin parar aquí, el mismo error se repetiría en cada vuelta (cada 15 ms)
                    self.mouse_direction = None
                    print(f"Error al mover el ratón: {e}")
                    self.notify("El ratón se detuvo: Windows no permitió moverlo")
            time.sleep(delay)

    def stop(self):
        self.running = False
        self.active = False
        if self._local is not None:
            self._local.stop()
        self._release_inputs()
        self.speaker.stop()
        self.ia.cerrar()
        self.grid.hide()
        self.button_mode = False
        self.numbered_buttons.hide()
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass
        sys.exit(0)

    def _release_inputs(self):
        """Suelta las teclas y botones que un comando dejó pulsados y detiene el ratón.

        Al desactivar o salir ya no hay voz que los suelte: un Control o un Shift pulsado deja el teclado
        inservible para cualquiera (y para el siguiente programa que controle el equipo).
        """
        self.mouse_direction = None
        self._scroller.stop()
        for flag, key in (('_ctrl_down', 'ctrl'), ('_alt_down', 'alt'), ('_shift_down', 'shift'), ('_single_shift', 'shift')):
            if getattr(self, flag, False):
                try:
                    pyautogui.keyUp(key)
                except Exception as exc:
                    print(f"No se pudo soltar {key}: {exc}")
                setattr(self, flag, False)
                if flag == '_single_shift':
                    self._shift_locked = False
        if getattr(self, '_altgr_down', False):
            self._release_altgr()
        if getattr(self, '_mouse_held', False):
            self._mouse_release_left()

    def _say(self, event):
        """Habla un aviso (no bloquea). Un fallo de la voz nunca puede afectar a lo que se está haciendo."""
        try:
            self.speaker.say(event)
        except Exception:
            pass

    def activate(self):
        self.active = True
        self.silenced_until = 0
        self.notify("Asistente activado")
        self._say('activated')
        try:
            self._update_tray_icon()
        except Exception:
            pass

    def deactivate(self):
        self.active = False
        self._release_inputs()
        self.notify("Asistente desactivado")
        self._say('deactivated')
        try:
            self._update_tray_icon()
        except Exception:
            pass

    def pause_temporarily(self, seconds=30):
        self.active = False
        self._release_inputs()
        self.silenced_until = time.time() + seconds
        self.notify(f"Asistente desactivado temporalmente {seconds}s")
        self._say('paused')
        try:
            self._update_tray_icon()
        except Exception:
            pass

    def _process_commands(self):
        while self.running:
            try:
                text, self._heard_at = self.command_queue.get(timeout=0.5)
            except Exception:
                continue
            try:
                if isinstance(text, ia.Decision):
                    self._handle_ia_decision(text)
                elif callable(text):        # el mensaje que escribió la IA
                    text()
                else:
                    started, private = time.time(), self._is_private()
                    self._handle_command(text)
                    last = getattr(self, '_panel_last', None)
                    if not (private or self._is_private()) and last and last[0] >= started and last[2]:
                        self.ia.anotar(text, resultado=last[2])
            except Exception as exc:
                # si este hilo muere, el programa sigue oyendo pero no vuelve a obedecer
                print(f"Error al ejecutar el comando: {exc}")
                traceback.print_exc()

    # --- Escucha ---
    # Un hilo solo lee el micrófono y otros reconocen (listening.py). En un mismo hilo, mientras se esperaba la
    # respuesta de Google nadie leía el micrófono y se perdía el comienzo de la frase siguiente.
    MIC_RETRY_SECONDS = (2, 5, 10)   # esperas entre intentos de abrir el micrófono
    GOOGLE_TIMEOUT = 6               # sin límite, una conexión colgada dejaba el programa sordo
    GOOGLE_RETRY_SECONDS = 30        # tras un fallo de red, tiempo usando Vosk antes de volver a probar

    _mic_turn = 0            # el hilo que lee el micrófono: los de antes, si despiertan, ven que ya no les toca
    _mic_thread = None
    _mic_watch = None

    def _start_listening(self):
        """Abre el micrófono en un hilo nuevo. El de antes puede estar colgado dentro de una lectura: se le abandona."""
        self._mic_turn += 1
        old, turn = self._mic_thread, self._mic_turn

        def listen():
            if old is not None:
                old.join(2)     # mientras siga abierto, el sistema no vuelve a mirar qué micrófonos hay
            self._listen_loop(turn)
        self._mic_thread = threading.Thread(target=listen, daemon=True)
        self._mic_thread.start()

    def _watch_microphone(self, every=1.0):
        """Un micrófono abierto que no oye no da error (ver MicrophoneWatch)."""
        watch = self._mic_watch = MicrophoneWatch()
        while self.running:
            time.sleep(every)
            what = watch.look(self._listener.beats, self._listener.heard, self._listener.mute)
            if what == 'reopen':
                print("Micrófono: abierto, pero no llega ningún sonido; se vuelve a abrir")
                self._start_listening()
            elif what == 'lost':
                self._mic_failed = True
                self.notify("El micrófono está abierto, pero no llega ningún sonido")
                if watch.stuck:
                    self._say('mic_error')
            elif what == 'back':
                self._mic_failed = False
                self.notify("Micrófono recuperado")

    def _listen_loop(self, turn=None):
        """Mantiene el micrófono abierto; si falla o se desconecta, lo vuelve a abrir."""
        turn, attempt = turn or self._mic_turn, 0
        while self.running and turn == self._mic_turn:
            started = time.time()
            self._listener.beats += 1
            try:
                self._capture_from_microphone(turn)
            except Exception as exc:
                print("Error de micrófono:", exc)
            if not self.running or turn != self._mic_turn:
                return
            if time.time() - started > 60:
                attempt = 0   # funcionó un buen rato: es un fallo nuevo
            if not self._mic_failed:
                self._mic_failed = True
                self.notify("Error de micrófono: se reintenta solo")
                self._say('mic_error')
            time.sleep(self.MIC_RETRY_SECONDS[min(attempt, len(self.MIC_RETRY_SECONDS) - 1)])
            attempt += 1

    def _open_microphone(self):
        if self.mic_index is not None:
            return sr.Microphone(device_index=self.mic_index)
        return sr.Microphone()

    def _capture_from_microphone(self, turn=0):
        """Lee frases del micrófono y las deja en `_phrase_queue`. Sale con una excepción si el micrófono falla."""
        source = self._open_microphone().__enter__()
        # SpeechRecognition no avisa si no pudo abrir el dispositivo: deja `stream` en None
        if source.stream is None:
            raise OSError("no se pudo abrir el micrófono")
        try:
            if self._mic_watch is None or not self._mic_watch.lost:     # si no, hasta que se oiga algo no está recuperado
                self.notify("Micrófono recuperado" if self._mic_failed else "Xulia2 listo para escuchar")
                self._mic_failed = False
            # en pausa no se escucha: ni se graba ni se envía nada a reconocer
            for phrase in self._listener.phrases(source, lambda: self.running and turn == self._mic_turn,
                                                 lambda: not self.active and time.time() < self.silenced_until):
                self._phrase_queue.put(phrase)
        finally:
            try:
                source.__exit__(None, None, None)
            except Exception:
                pass

    def _recognize_loop(self):
        """Entrega las frases en el orden en que se dijeron."""
        while self.running:
            try:
                phrase = self._phrase_queue.get(timeout=0.5)
            except Empty:
                continue
            try:
                self._process_phrase(phrase)
            except Exception as exc:
                print("Error al reconocer:", exc)
                traceback.print_exc()

    def _listening_engine(self):
        """El reconocedor que oye las órdenes: el permiso de la IA para ejecutar vale solo para el que pasó la prueba de voz."""
        local = self._local
        return local.engine if local is not None and local.ready else self.recognition_engine

    def _voice_started(self):
        if self.recognition_engine != 'vosk':
            self._google.warm()

    def _recognize_phrase(self, audio, captured_end):
        """(motor, texto), o None si solo se oyó la propia voz de respuesta. Se llama desde listening.py."""
        audio = self.speaker.without_own_voice(audio, captured_end)
        if audio is None:
            return None
        if self.active and (self.dictation_mode or self._compose):     # cualquier frase vale: la lista cerrada aquí no entra
            return self._write_down(audio) or self._recognize_audio(audio)
        local = self._local
        if local is None or not local.ready:
            return self._recognize_audio(audio)
        guess = local.recognize(audio)
        if guess.order or local.is_conversation(guess):
            return 'local', guess.text
        engine, text = self._recognize_audio(audio)
        if text and not self._can_be_done_now(text):
            better = local.better(text, guess)
            if better:
                return engine + '+local', better
        return engine, text or guess.text

    # Reconocer en el equipo (ver local_commands.py). Lo que está en uso; None: Google
    _local = None       # LocalCommands, para las órdenes
    _writer = None      # OpenModel, para dictar
    _model = None       # el OpenModel cargado, que comparten
    _wanted = {}        # lo último que se pidió, {uso: motor}
    _exits = None       # Vocabulary de lo que se dice dictando
    _google_down_until = 0
    _starting_engine = threading.Lock()     # de uno en uno
    _choosing_engine = threading.Lock()

    def _use_engine(self, engine, use=local_commands.COMMANDS, chosen=False):
        """Cambia de reconocedor sin dejar de escuchar: mientras el nuevo arranca, vale el de antes.
        `chosen`: lo pidió la persona, y si se puede queda para la próxima vez."""
        with self._choosing_engine:
            self._wanted = {**self._wanted, use: engine}
            old = self._put_engine(use, None) if engine == 'google' else None
        what = "Dictado" if use == local_commands.DICTATION else "Órdenes"
        if engine == 'google':
            if use == local_commands.COMMANDS and old is not None:
                old.stop()
            if chosen:
                local_commands.choose_engine(engine, use)
                self.notify(f"{what}: reconocimiento de Google")
            if use == local_commands.DICTATION:
                self._natural = None        # son 130 MB
            if 'local' not in self._wanted.values():
                self._model = None
            return

        def start():
            with self._starting_engine:
                if self._wanted.get(use) != engine or not self.running:
                    return
                new = self._start_engine(engine, use)
                if new is None:
                    self.notify("Ese reconocimiento no está instalado: sigue el de antes", failed='failed' if chosen else None)
                    return
                with self._choosing_engine:
                    still = self._wanted.get(use) == engine and self.running    # ¿o mientras arrancaba se pidió otro?
                    old = self._put_engine(use, new) if still else new
                if use == local_commands.COMMANDS and old is not None:
                    old.stop()
                if not still:
                    return
            if chosen:
                local_commands.choose_engine(engine, use)
            self.notify(f"{what}: reconocimiento en este equipo")
        threading.Thread(target=start, daemon=True).start()

    def _put_engine(self, use, new):
        """Pone el nuevo y devuelve el que había."""
        name = '_writer' if use == local_commands.DICTATION else '_local'
        old = getattr(self, name)
        setattr(self, name, new)
        return old

    def _start_engine(self, engine, use):
        """El motor listo para usar, o None si no está instalado."""
        rules = {key: rule for key, rule in self.commands.items() if key in self._command_handlers}
        if engine == 'local' and self._model is None:
            model = local_commands.OpenModel(self.language)
            try:
                model.start()
                self._model = model
            except Exception as exc:
                print("Reconocimiento local: sin modelo:", exc)
                return None
        if use == local_commands.DICTATION:
            self._exits = Vocabulary({key: rules[key] for key in self._ALSO_BY_SOUND if key in rules}, self.language)
            return self._model
        new = local_commands.LocalCommands(Vocabulary(rules, self.language), self.language, self._can_be_done_now, engine,
                                           self._model if engine == 'local' else None)
        new.start()
        return new if new.ready else None

    def _start_dictating(self):
        self.dictation_mode = True
        threading.Thread(target=self._warm_up_dictation, daemon=True).start()
        self._update_tray_icon()
        self.notify("Modo dictado activado")
        self._say('dictation_on')
        return True

    def _change_engine(self, engine, use=local_commands.COMMANDS):
        self._use_engine(engine, use, chosen=True)
        return True

    # Dictando, lo que suena casi a "sair do ditado" se pregunta también a Google: quien no consigue salir se queda
    # escribiendo órdenes, y salir sin querer pierde lo dictado.
    MAYBE_AN_EXIT, SURELY_AN_EXIT = 0.2, 0.13

    _natural = None         # (modelo, idioma, NaturalPunctuation o None)
    _one_natural = threading.Lock()     # se prepara al entrar en el dictado, y puede llegar antes la primera frase
    _punctuated = {}        # texto reconocido -> natural_punctuation.Heard, hasta que se escriba

    def _natural_punctuation(self, writer):
        """El que pone los puntos y las comas que no se dicen; None si falta con qué."""
        if SileroVoiceActivityDetector is None or not hasattr(writer, 'folder'):
            return None
        with self._one_natural:
            if self._natural is None or self._natural[:2] != (writer, self.language):
                natural = None
                try:
                    from natural_punctuation import NaturalPunctuation, TextModel    # necesita numpy, que viene con el modelo
                    natural = NaturalPunctuation(TextModel(os.path.join(writer.folder, "puntuacion")), SileroVoiceActivityDetector(), self.language)
                    natural.warm_up()
                except Exception as exc:
                    print("Dictado local: los signos hay que decirlos:", type(exc).__name__, exc)
                self._natural = writer, self.language, natural
            return self._natural[2]

    def _warm_up_dictation(self):
        writer = self._writer
        try:
            if writer is not None and (self._natural is None or self._natural[0] is not writer):
                self._natural_punctuation(writer)
                writer.text(bytes(2 * 5 * local_commands.RATE))     # también la primera escucha tarda más
        except Exception as exc:
            print("Dictado local:", type(exc).__name__, exc)

    # (lo que se oyó, palabras en las que puede acabar ahora) de la frase que se dejó para ir a corregir. El signo que la separa
    # de la siguiente aún no está escrito: si se vuelve al final a seguir dictando, le toca
    _set_aside = None

    def _heard_just_now(self):
        last = (getattr(self, 'last_phrases', None) or [None])[-1]
        return last.get('heard') if isinstance(last, dict) else None

    def _last_heard(self):
        return self._heard_just_now() or (self._set_aside[0] if self._set_aside else None)

    def _cursor_moved(self):
        """"Borrar última frase" retrocede tantas letras como tenía: con el cursor en otro sitio borraría otro texto."""
        heard, last = self._last_heard(), self.last_phrases[-1]['text'] if self.last_phrases else ""
        known = self._set_aside[1] if self._set_aside and not self._heard_just_now() else ()
        self._set_aside = (heard, (*known, self._ending(last))) if heard else None
        self.last_phrases, self._dictated = [], None

    @staticmethod
    def _ending(text):
        return (re.findall(r"\w+\W*\Z", text) or [""])[0].rstrip().lower()

    def _nothing_after_cursor(self):
        sides = None if in_google_docs() else _in_time(lambda: Document().sides(), 0.4)
        return sides is not None and not sides[2].strip()

    NAMES_SECONDS = 2.0     # lo que se espera por un nombre o una sigla; después se queda lo que se entendió aquí
    _names = ThreadPoolExecutor(3)

    def _google_hears(self, words, audio, data, result):
        """Lo que entiende Google alrededor de esas palabras: de cada trozo, a la vez. Del resto de la frase no se le manda nada."""
        if time.time() < self._google_down_until:
            return
        parts = []
        if result is not None:
            from natural_punctuation import pieces, words_of
            parts = pieces(words_of(result), words, len(data) / 2 / local_commands.RATE)
        sounds = [sr.AudioData(data[2 * int(start * local_commands.RATE):2 * int(end * local_commands.RATE)], local_commands.RATE, 2) for start, end in parts]
        limit = time.monotonic() + (self.NAMES_SECONDS if sounds else self.GOOGLE_TIMEOUT)
        for answer in [self._names.submit(self._recognize_audio, sound) for sound in sounds or [audio]]:
            try:
                engine, text = answer.result(timeout=max(0, limit - time.monotonic()))
            except Exception as exc:
                print("Dictado local: un nombre quedó sin consultar:", type(exc).__name__)
                continue
            if engine == 'google' and text:
                yield text

    def _write_down(self, audio):
        """Lo dictado, reconocido en el equipo; None si aquí no se puede o no se entendió nada."""
        writer = self._writer
        if writer is None:
            return None
        try:
            data, natural, result = local_commands.to_16k(audio), self._natural_punctuation(writer), None
            if natural is None:
                heard = writer.text(data)
            else:
                result = writer.hear(data)
                heard = result.text.strip()
        except Exception as exc:
            print("Dictado local:", type(exc).__name__, exc)
            return None
        if not heard:
            return None

        def is_order(text):
            return self._order_while_dictating(text) is not None
        if is_order(heard):
            return 'local', heard
        far, exit_phrase = self._exits.nearest(heard)
        if far <= self.MAYBE_AN_EXIT:
            engine, text = self._recognize_audio(audio)
            if text and is_order(text):
                return engine, text
            if far <= self.SURELY_AN_EXIT and (not text or self._exits.nearest(text)[0] <= 2 * self.MAYBE_AN_EXIT):
                return 'local', exit_phrase
        rules, literal = self.dictation_replacements or [], getattr(self, 'literal_word', None) or 'literal'
        marked = None
        if result is not None and not local_dictation.says_the_signs(heard, rules, literal):
            try:
                with self._one_natural:
                    marked = natural.mark(result, data, self._last_heard())
            except Exception as exc:
                print("Dictado local: sin puntuación:", type(exc).__name__, exc)
            if marked is not None:
                heard = marked.text + (marked.end if marked.end in ("?", "!") else "")
        text = local_dictation.as_dictated(heard, rules, self.language, literal)
        text, unknown = spelling.corrected(text, self.language)
        asked = spelling.doubtful(text, unknown, self.language)     # casi siempre un nombre extranjero o una sigla
        for other in self._google_hears(asked, audio, data, result) if asked else ():
            text = spelling.patched(text, unknown, other, self.language, asked)
        text = spelling.with_acronyms(text, self.language)
        if marked is not None and local_dictation.says_the_signs(text, rules, literal):
            # se oyó "ponto de ixclamação" y ya está corregido: el signo lo dijo la persona, y manda
            marked, text = None, local_dictation.as_dictated(text, rules, self.language, literal)
        if marked is not None:
            self._punctuated = {**dict(list(self._punctuated.items())[-5:]), text: marked}
        return 'local', text

    def _may_go_on(self, result):
        """¿Lo dicho puede ser el comienzo de otra orden? "Apagar"... "palavra"; "vinte"... "e três"; "clicar em salvar"... "como"."""
        local, text = self._local, (self._strip_command_prefix(result[1]) if result else '') or ''
        if local is None:
            return True
        text = text.strip(" .,;:!?¡¿…")
        number = number_from_words(text) or 0
        return (number >= 20 and number % 10 == 0) or local.vocabulary.may_go_on(text) or (
            self._get_recognized_command(text) in self._TAKES_NAME)

    def _phrase_is_complete(self, result):
        """¿Lo reconocido ya es un comando entero (o un número, con números en pantalla)? Entonces no se espera más."""
        text = (self._strip_command_prefix(result[1]) if result else '').strip()
        if not text:
            return False
        if self.active and self.button_mode and (spoken_number(text) is not None or self._BUTTONS_CANCEL.fullmatch(text)):
            return True
        if self.active and self.grid.visible:
            number = self._GRID_NUMBER.fullmatch(text)
            if self._GRID_CANCEL.fullmatch(text) or (number and number_from_words(number.group("number"))):
                return True
        return self._get_recognized_command(text) is not None

    def _can_be_done_now(self, text):
        """Para elegir entre las versiones de Google de una misma frase. Dictando solo cuenta la salida: lo demás
        es texto y vale la mejor."""
        if self._ia_confirm and time.time() < self._ia_confirm[3]:
            return False    # contestando a la IA no se busca otra versión: de "sim" también manda "fim", que es una tecla
        if self.active and self._compose:
            return False
        if self.active and self.dictation_mode:
            return next(self._whole_commands(text, ('dictation_off',)), None) is not None
        if not self.active:
            return self._get_recognized_command(text) == 'activate'
        return self._phrase_is_complete(('google', text))

    MIN_VOICE_TO_TELL = 0.3    # s: lo más corto que no se entiende suele ser un ruido, no alguien hablando

    def _process_phrase(self, phrase):
        """Pasa al hilo de comandos una frase ya reconocida, con el instante en que se dijo."""
        result = phrase.result()
        if result is None:
            return
        engine, text = result
        self._phrase_heard(engine, bool(text), phrase.voice, time.time() - phrase.ended)
        if not text:
            # sin esto la frase se perdía en silencio y solo quedaba repetirla sin saber por qué
            if self.active and phrase.voice >= self.MIN_VOICE_TO_TELL:
                self._panel_last = (time.time(), '', 'refused')
            return
        # desactivado, solo se atiende "activar"
        if not self.active and self._get_recognized_command(text) != 'activate':
            return
        self._show_recognition_system_message(engine, text)
        self.command_queue.put((text, phrase.ended))

    def _phrase_heard(self, engine, understood, voice, delay):
        """Diario de la escucha: cuánto se tardó y si se perdió, nunca qué se dijo."""
        print(f"Escucha: {'entendida' if understood else 'SIN TEXTO'} ({engine}), {voice:.1f} s de voz, {delay:.2f} s de espera")

    def _recognize_audio(self, audio):
        engine = getattr(self, 'recognition_engine', 'auto')
        engine = (engine or 'auto').strip().lower()

        def recognize_vosk():
            try:
                from vosk import KaldiRecognizer
                import json
                rec = KaldiRecognizer(self.vosk_model, 16000)
                data = audio.get_wav_data(convert_rate=16000, convert_width=2)
                if rec.AcceptWaveform(data):
                    res = rec.Result()
                else:
                    res = rec.FinalResult()
                j = json.loads(res)
                return j.get('text', '')
            except Exception as e:
                print('Vosk recognition error:', e)
                return ''

        vosk_ready = getattr(self, 'vosk_available', False) and self.vosk_model is not None

        def recognize_google():
            """Google; si no hay red (o no responde a tiempo), Vosk, que es local."""
            if not (vosk_ready and time.time() < self._google_down_until):
                try:
                    text = self._google.recognize(audio, self.language, self._can_be_done_now)
                    self._google_answered(True, vosk_ready)
                    return ('google', text)
                except sr.UnknownValueError:
                    self._google_answered(True, vosk_ready)   # respondió: no entendió la frase
                    return ('google', '')
                except Exception as e:
                    print('Google recognition error:', type(e).__name__, e)
                    self._google_answered(False, vosk_ready)
            return ('vosk', recognize_vosk()) if vosk_ready else ('google', '')

        if engine == 'vosk':
            if vosk_ready:
                text = recognize_vosk()
                if text:
                    return ('vosk', text)
                print('Vosk no devolvió texto. Intentando fallback a Google.')
            else:
                print('Vosk no está disponible; intentando Google.')
            engine = 'google'

        if engine == 'google':
            return recognize_google()

        # auto behavior: prefer Vosk if available, then Google.
        if vosk_ready:
            text = recognize_vosk()
            if text:
                return ('vosk', text)
        return recognize_google()

    def _google_answered(self, ok, vosk_ready):
        """Anota si hay conexión con Google y avisa solo cuando cambia."""
        if ok:
            if self._google_down_until:
                self._google_down_until = 0
                self.notify("Conexión recuperada: reconocimiento con Google")
            return
        first = not self._google_down_until
        self._google_down_until = time.time() + self.GOOGLE_RETRY_SECONDS
        if first:
            self.notify("Sin conexión con Google: " + ("sigue el reconocimiento de este equipo" if self._local or self._writer else "se usa el reconocimiento local (Vosk)" if vosk_ready
                                                       else "no se puede reconocer la voz"))

    _spelling_from_dictation = False
    _dictated = None         # ((ventana, título), final de lo escrito), para donde no se puede leer el texto
    _compose = None          # Composer: el mensaje que se está contando (ver message_composer.py)
    _compose_kept = None     # el último, por si no llegó a su sitio
    _compose_heard = 0
    _ia_confirm = None       # (comando, valor, ventana, hasta) a la espera de un «sí»
    help_sheet = None        # la tarjeta «¿Qué puedo decir?»; la crea __init__
    _HELP_CANCEL = re.compile(r"\s*(?:cancelar|cerrar|fechar)\W*", re.I)

    def _handle_command(self, text: str):
        """Hace lo que se dijo. Con la ayuda abierta, "cancelar" cierra solo la ayuda; se va también con la orden
        siguiente, pero no con lo que no se entendió: quien la abrió todavía la está leyendo."""
        shown = self.help_sheet.shown if self.help_sheet is not None else 0
        if not shown:
            return self._obey(text)
        started = time.time()
        # si la IA espera un «sí», "cancelar" le contesta a ella
        if not (self._ia_confirm and started < self._ia_confirm[3]) and self._HELP_CANCEL.fullmatch(self._strip_command_prefix(text) or ""):
            self._panel_last = (started, text, 'done')
            self.help_sheet.hide()
            return None
        self._obey(text)
        # None: sin veredicto, porque la IA lo está pensando; la tarjeta sigue a la vista hasta que conteste
        refused = self._panel_last and self._panel_last[0] >= started and self._panel_last[2] in (*FAILURES, None)
        if self.help_sheet.shown == shown and not refused:
            self.help_sheet.hide()

    def _obey(self, text: str):
        # Remove leading 'comando' if present so matching ignores it
        stripped = self._strip_command_prefix(text)
        normalized = (stripped or "").lower()
        # If assistant is deactivated, still listen but only accept the 'activate' command.
        if not getattr(self, 'active', True):
            try:
                cmd = self._get_recognized_command(text)
                if cmd == 'activate':
                    handler = self._command_handlers.get('activate')
                    if handler:
                        try:
                            handler(None, stripped, normalized)
                        except Exception as e:
                            print(f"Error handling activate while inactive: {e}")
                            traceback.print_exc()
                # ignore any other commands while inactive
            except Exception:
                pass
            return
        if getattr(self, '_correction_window', None) is not None and self._handle_correction_command(stripped, normalized):
            return
        if self._compose and self._compose_hear(text, stripped):
            return
        if self._compose_kept and ia.sin_acentos(stripped) in message_composer.RECOVER:
            self._start_composing(self._compose_kept)
            return
        # La IA preguntó y espera un «sí»; cualquier otra frase cancela la pregunta y sigue su camino
        if getattr(self, '_ia_confirm', None) and self._handle_ia_answer(stripped):
            return
        # Con la rejilla abierta: "cancelar", un número (casilla o posición) o cualquier otro comando
        if self.grid.visible and not self.dictation_mode and self._handle_grid_mode(text, stripped):
            self._panel_last = (time.time(), stripped, 'done')
            return
        # Con el modo botones activo, un número hablado hace clic en ese elemento; "cancelar" sale; otro
        # comando reconocido sale del modo y se ejecuta (la frase sigue su camino normal).
        if getattr(self, 'button_mode', False):
            self._panel_last = (time.time(), stripped, 'done')   # _handle_buttons_mode lo corrige si no se pudo
            if self._handle_buttons_mode(text, stripped):
                return
        # Dictando solo valen estos comandos, y diciendo solo eso: en medio de una frase son texto
        if getattr(self, 'dictation_mode', False):
            self._outcome = None
            self._obey_dictating(text, stripped, normalized)
            if self._outcome:
                self._panel_last = (time.time(), '', self._outcome)     # nunca lo dictado: solo que no se pudo
            return
        spelling = getattr(self, 'spell_mode', False)
        keys = self._spell_keys() if spelling else None
        commands = self._whole_commands(text, keys)
        first = next(commands, None)
        if first is None:
            for key, match, phrase in self._command_sequence(text, keys):
                if not self._run_command(key, match, phrase, text):
                    break
                first = key
            if first is not None:
                return
        else:
            for key, match, phrase in itertools.chain((first,), commands):
                if self._run_command(key, match, phrase, text) is not False:
                    return
        if spelling:
            self._panel_last = (time.time(), text, 'refused')
            self.notify('Comando no reconocido en modo deletrear')
            return
        if self._handle_generic_mouse_commands(normalized):
            return
        if self._ia_mode() != 'no':
            self._panel_last = (time.time(), stripped, None)   # sin veredicto: el modelo lo está pensando
            self.ia.preguntar(stripped, self._ia_epoch, self._foreground_window())
            return
        self._command_not_recognized(normalized)

    def _command_not_recognized(self, heard):
        self._panel_last = (time.time(), heard, 'refused')
        self.notify("Comando no reconocido")

    # --- Habla natural (ver ia.py) ---
    def _ia_mode(self):
        assistant = getattr(self, 'ia', None)
        return assistant.modo if assistant else 'no'

    def _is_private(self):
        """Lo que no va nunca al diario: dictar, deletrear, corregir y lo que se dice con el asistente desactivado."""
        return bool(not getattr(self, 'active', False) or getattr(self, 'dictation_mode', False) or getattr(self, 'spell_mode', False)
                    or getattr(self, '_correction_window', None) or self._compose)

    def _ia_say(self, key):
        self.notify(self.ia.texto(key))

    @staticmethod
    def _foreground_window():
        try:
            return ctypes.windll.user32.GetForegroundWindow()
        except Exception:
            return None

    def _handle_ia_decision(self, decision):
        """Lo que contestó el modelo. Corre en el hilo de comandos, como cualquier otro comando."""
        mode = self._ia_mode()
        if decision.error:
            self._panel_last = (time.time(), decision.texto, 'failed')
            self._ia_say('sin_respuesta')
            return
        # desde que se dijo la frase cambió algo: la decisión ya no corresponde a lo que la persona ve
        stale = (mode == 'no' or not self.active or self.dictation_mode or self.spell_mode or self._compose or decision.epoca != self._ia_epoch
                 or time.time() - decision.momento > ia.CADUCA or self._correction_window is not None)
        if stale:
            print("IA: decisión descartada")
            return
        key, task = decision.comando, decision.comando in self.ia.tareas
        value = decision.valor if task or self.ia.comandos.get(key, {}).get('valor') else ''
        if key == ia.NINGUNO or not (ia.tareas.completa(key, value, decision.texto) if task else self._ia_match(key, value)):
            self.ia.anotar(decision.texto if len(decision.texto.split()) <= ia.FRASE_LARGA else '(frase larga)', sugerencia=None)
            self._command_not_recognized(decision.texto)
            return
        self.ia.anotar(decision.texto, sugerencia=key, valor=value)
        if self._is_message(key):
            self._offer_message(key, value, decision)
            return
        action = self.ia.accion(key, value)
        if key in ia.tareas.EDICION:
            where = self._editor.find(value['texto'])
            if not where:
                self._panel_last = (time.time(), decision.texto, 'failed')
                self.notify(self.ia.texto('no_se_lee' if where is None else 'no_esta', texto=value['texto']))
                return
            action, value = self.ia.texto('donde', accion=action, trozo=where), {**value, 'trozo': where}
        risky = not task and self.ia.de_riesgo(key, value)
        if mode == 'sugerir' or risky or task:
            until = time.time() + ia.ESPERA_CONFIRMAR
            self._ia_confirm = (key, value, decision.ventana, until)
            self._ia_notice = ((self.ia.texto('sugerencia' if mode == 'sugerir' else 'entendi', accion=action),
                                self.ia.texto('confirmar')), until)
            self.notify('. '.join(self._ia_notice[0]), toast=self.status_panel is None)
            if risky:       # las sugerencias corrientes solo se ven: salen también de conversaciones
                self._say('ia_confirm')
        else:
            self._ia_run(key, value, decision.texto)

    # --- mensajes (ver message_composer.py) ---
    @staticmethod
    def _is_message(key):
        return key in ('redactar_whatsapp', 'redactar_correo')

    def _message_title(self, key, who):
        name = ia.tareas.contacto(who, ia.tareas.leer_contactos())[0] if who else None
        return self.ia.texto('canal_' + key, para=name or who or self.ia.texto('alguien'))

    def _show_message(self, seconds, *lines):
        """En la tarjeta, no en un aviso: hay que poder leerlo con calma, y lo que se escribe a alguien no va a la consola."""
        self._ia_notice = (tuple(line for line in lines if line), time.time() + seconds)
        if self.status_panel is None:
            self.notify(lines[0])

    def _write_message(self, composer, asked, change):
        said, text = composer.said(), composer.text if change else ''

        def work():
            result = self.ia.redactar(composer.key, composer.who, said, text, change)
            if result['error']:
                print("IA: no pudo escribir el mensaje:", result['error'])
            self.command_queue.put((lambda: composer.written(asked, result, change) and self._message_written(composer), time.time()))
        threading.Thread(target=work, daemon=True).start()

    def _message_written(self, composer):
        if composer is self._compose:
            self._show_composer()

    def _offer_message(self, key, value, decision):
        """Lo que se entendió. Con el mensaje ya dicho, la IA lo escribe antes de preguntar; si falta, se invita a contarlo."""
        title = self._message_title(key, value['para'])
        if not value['texto']:
            until = time.time() + ia.ESPERA_MENSAJE
            self._ia_confirm = (key, value, decision.ventana, until)
            self._show_message(ia.ESPERA_MENSAJE, title, self.ia.texto('empezar'))
            return
        self._show_message(60, title, self.ia.texto('escribiendo'))
        epoch = self._ia_epoch

        def work():
            result = self.ia.redactar(key, value['para'], decision.texto)
            self.command_queue.put((lambda: offer(result), time.time()))

        def offer(result):
            if epoch != self._ia_epoch or not self.active or self._compose or self.dictation_mode:
                self._ia_notice = None if epoch == self._ia_epoch else self._ia_notice
                return
            ready = {**value, 'asunto': result['asunto'], 'texto': result['texto'] or value['texto']}
            self._ia_confirm = (key, ready, decision.ventana, time.time() + ia.ESPERA_MENSAJE)
            # si pasa el tiempo o se pide otra cosa, sigue ahí para recuperarlo
            self._compose_kept = message_composer.Composer(key, value['para'], self._write_message, [value['texto']], ready['texto'], ready['asunto'])
            self._show_message(ia.ESPERA_MENSAJE, title, ready['asunto'], ready['texto'], self.ia.texto('ofrecer'))
        threading.Thread(target=work, daemon=True).start()

    def _answer_message(self, key, value, spoken, until):
        """True si la frase era para el mensaje que se ofrece. No se mira la ventana: se escribe en la página que se abre después."""
        answer = ia.respuesta(spoken)
        if time.time() > until:
            return False
        if answer is False:
            self._ia_say('cancelado')
        elif answer and ia.dijo_si(spoken):
            if value['texto']:
                self.ia.anotar('', mensaje='puesto', a=key)
                self._ia_run(key, value, spoken)
                return True
            self._start_composing(message_composer.Composer(key, value['para'], self._write_message))
        elif next(self._whole_commands(spoken), None) is not None:
            return False
        elif not value['texto']:
            self._start_composing(message_composer.Composer(key, value['para'], self._write_message, [spoken.strip()]))
        elif message_composer.asks_for_a_change(spoken):
            self._compose_kept.hear(spoken)
            self._start_composing(self._compose_kept)
        else:       # alguien habla al lado: el mensaje sigue ofrecido
            self._ia_confirm = (key, value, None, until)
            self._show_message(until - time.time(), self._message_title(key, value['para']), value['asunto'], value['texto'], self.ia.texto('ofrecer'))
        self._panel_last = (time.time(), '', 'done')
        return True

    def _start_composing(self, composer):
        self._compose, self._compose_kept, self._compose_heard = composer, composer, time.time()
        self.ia.anotar('', mensaje='contando', a=composer.key)
        self._show_composer()
        self._panel_last = (time.time(), '', 'done')

    def _show_composer(self):
        c, say = self._compose, self.ia.texto
        title = self._message_title(c.key, c.who)
        if c.state == message_composer.HEARING:
            said = c.said()
            lines = title, ("…" + said[-600:] if len(said) > 600 else said) or say('oigo'), say('oigo_como')
        elif c.state == message_composer.WRITING:
            lines = title, say('escribiendo')
        else:
            lines = title, c.subject, c.text, c.trouble and say(c.trouble), say('revisar')
        self._show_message(message_composer.FORGET, *lines)

    def _compose_hear(self, text, stripped):
        """Contando un mensaje, todo lo que se dice es para él, menos «desactivar»: al volver a activar sigue donde estaba."""
        if time.time() - self._compose_heard > message_composer.FORGET:
            self._compose = self._ia_notice = None
            return False
        if self._get_recognized_command(text) == 'deactivate':
            return False
        self._punctuated.pop(text, None)
        self._compose_heard = time.time()
        composer = self._compose
        end = composer.hear(stripped or text)
        self._panel_last = (time.time(), '', 'done')
        if end is None:
            self._show_composer()
            return True
        self._compose = self._ia_notice = None
        self.ia.anotar('', mensaje='puesto' if end == 'place' else 'guardado', a=composer.key, partes=len(composer.notes), versiones=len(composer.versions))
        if end == 'place':
            self._ia_run(composer.key, {'para': composer.who, 'texto': composer.text, 'asunto': composer.subject}, '')
        else:
            self._ia_say('guardado')
        return True

    def _write_draft(self, key, value, heard):
        """Busca a la persona en la página y le deja escrito el mensaje, en otro hilo: mientras tanto se puede hablar."""
        self._stop_draft()
        stop = self._draft_stop = threading.Event()
        who, text = value['para'], ia.tareas._frase(value['texto'])

        def say(notice, **data):
            message = self.ia.texto(notice, **data)
            self._ia_notice = ((message,), time.time() + 10)
            self.notify(message, toast=self.status_panel is None)

        def work():
            page = web_drafts.Page(pyautogui, self._paste_text, lambda: stop.is_set() or not self.active or self.dictation_mode)
            try:
                notice = (web_drafts.whatsapp(page, who, text, say) if key == 'redactar_whatsapp' else
                          web_drafts.gmail(page, who, ia.tareas.asunto(value), text, say))
            except Exception as exc:
                print(f"Borrador: {type(exc).__name__}: {exc}")
                notice = 'interrumpido'
            if self._draft_stop is stop:       # si no, ya se pidió otro
                say(notice)
                self.ia.anotar('', borrador=notice, a=key)
                self._panel_last = (time.time(), heard, 'done' if notice in ('borrador_abierto', 'conversacion_abierta', 'elige_correo') else 'failed')
        say('buscando', para=who)
        threading.Thread(target=work, daemon=True).start()

    def _stop_draft(self):
        if getattr(self, '_draft_stop', None):
            self._draft_stop.set()

    def _handle_ia_answer(self, spoken):
        """True si la frase respondió a la pregunta de la IA."""
        key, value, window, until = self._ia_confirm
        self._ia_confirm = self._ia_notice = None
        if self._is_message(key):
            return self._answer_message(key, value, spoken, until)
        answer = ia.respuesta(spoken)
        if answer and self._ia_mode() != 'ejecutar' and not ia.dijo_si(spoken):
            answer = None
        self.ia.anotar(spoken if answer is not None else '', respuesta={True: 'si', False: 'no', None: 'otra cosa'}[answer], a=key,
                       tarde=time.time() > until, otra_ventana=self._foreground_window() != window)
        if answer is None or time.time() > until:
            return False
        if not answer:
            self._ia_say('cancelado')
        elif self._foreground_window() != window:
            self._ia_say('cambio')
        else:
            self._ia_run(key, value, spoken)
            return True
        self._panel_last = (time.time(), spoken, 'done')
        return True

    def _ia_match(self, key, value):
        """(match, frase) de ese comando con su propia frase, o None (por ejemplo, un número que no existe)."""
        return next(((match, phrase) for _, match, phrase in self._whole_commands(self.ia.frase(key, value), (key,))), None)

    def _ia_run(self, key, value, heard):
        """Ejecuta el comando elegido por el modelo igual que si se hubiera dicho su frase."""
        print(f"IA: -> {key}")
        if key in ia.tareas.EDICION:
            self._end_selection()
            done = self._editor.phrase(ia.tareas.EDICION[key], value['texto'], value.get('por', ''), self._paste_text, value['trozo'])
            self.last_phrases, self._dictated = [], None   # lo que se recordaba haber dictado ya no es lo que hay
            self.notify(self.ia.texto('cambiado' if done else 'no_se_lee' if done is None else 'no_cambio'))
            self._panel_last = (time.time(), heard, 'done' if done else 'failed')
            return
        if key in self.ia.tareas and ia.tareas.hay_que_buscar(key, value):
            self._panel_last = (time.time(), heard, 'done')
            self._write_draft(key, value, heard)
            return
        if key in self.ia.tareas:
            notice = ia.tareas.abrir(key, value)
            self._ia_say(notice or 'no_abrio')
            self._panel_last = (time.time(), heard, 'done' if notice else 'failed')
            return
        epoch = self._ia_epoch
        match, phrase = self._ia_match(key, value)
        if self._run_command(key, match, phrase, heard) is False:
            self._panel_last = (time.time(), heard, 'failed')
        self._ia_epoch = epoch   # dos peticiones seguidas: la segunda sigue valiendo
        if self.help_sheet is not None and key != 'help':
            self.help_sheet.hide()

    def _obey_dictating(self, text, stripped, normalized):
        marked = self._punctuated.pop(text, None)
        order = self._order_while_dictating(text)
        if order:
            key, match, phrase = order
            if key in ('dictation_off', 'deactivate'):
                self._close_the_text()
            if key == 'deactivate':
                self._command_handlers['dictation_off'](match, phrase, phrase.lower())
            if key == 'edit_by_voice':
                self._edit_by_voice(match, phrase)
                return
            self._words.remember(None if key in ('dictation_off', 'deactivate', 'modo_deletrear') else phrase)
            self._words.forget()
            done = self._command_handlers[key](match, phrase, phrase.lower())
            if done == 'failed':
                self._words.nothing_done()
            if key in self._MOVES_THE_CURSOR and done != 'failed':
                self._cursor_moved()
            if key in ('borrarlinea', 'borrar_varios') and done != 'failed':
                self._words.obeyed(phrase)
            return
        leave = self._leaves_dictation(stripped)
        if marked is not None and leave is not None:
            marked.end = ""     # lo que sonó al final fue la orden de salir
        self._marked = marked
        self._dictate_text(stripped if leave is None else re.sub(r",\s*$", "", stripped[:leave]))
        if leave is not None:
            self._command_handlers['dictation_off'](None, stripped, normalized)

    # Se dicen dictando; cualquier otra cosa se escribe. Las primeras valen también si solo suenan casi igual (ver _write_down)
    _ALSO_BY_SOUND = ('dictation_off', 'correct_last', 'correct_word', 'borrarpalabra', 'borrarlinea', 'modo_deletrear',
                      'hide_help', 'help', 'deactivate')
    _WHILE_DICTATING = _ALSO_BY_SOUND + ('home', 'end', 'first_page', 'last_page', 'borrar_varios', 'seleccionar_palabra', 'dictation_on')
    _MOVES_THE_CURSOR = ('borrarpalabra', 'borrarlinea', 'borrar_varios', 'seleccionar_palabra', 'home', 'end', 'first_page', 'last_page')

    def _order_while_dictating(self, text):
        """(clave, match, frase) si lo dicho, entero, es una de esas órdenes; None si hay que escribirlo."""
        said = self._strip_command_prefix(text)
        order = voice_editing.answer(said, self.language, self._words.marks)
        if order:
            return 'edit_by_voice', order, said
        for key, match, phrase in self._whole_commands(text, self._WHILE_DICTATING):
            if key == 'deactivate' and not re.search("dorm", phrase, re.I):
                continue    # "desactivar" a secas, dictando, es una palabra
            if key == 'dictation_on' and not re.match(r"m[oó]d", phrase, re.I):
                continue    # "ditado" a secas se escribe; "modo ditado", de quien no sabe si ya está, no
            if key in ('first_page', 'last_page') and not re.match(r"ir\s", phrase, re.I):
                continue    # "primera página" se escribe; "ir al principio" lleva allí
            return key, match, phrase
        order = voice_editing.understand(said, self.language)
        return ('edit_by_voice', order, said) if order else None

    # --- Corregir lo escrito diciendo la palabra (voice_editing.py) ---
    def _edit_by_voice(self, order, phrase):
        """Hace la orden; si no se pudo, el panel dice por qué y "era texto" escribe la frase."""
        words = self._words
        if words.held is not None and order.kind in ('confirm', 'was_text'):
            held = words.held
            if order.kind == 'was_text':    # se quería escribir, y no encima de todo
                words.let_go()
            self._dictate_text(held, sure=order.kind == 'confirm')
            return
        if order.kind == 'was_text':
            said = words.do(order)
            if said == 'failed':
                self._outcome = 'failed'
                return
            self._cursor_moved()
            self._write_after_all(said)
            return
        words.remember(phrase)
        self._end_selection()
        try:
            done = self._EDITS[order.kind](self, order) if order.kind in self._EDITS else words.do(order)
            if done == 'keys':
                done = self._select_with_keys(order.target)
                if done != 'failed':
                    words.marked_with_keys(whole=order.target == 'all')
        except Exception as exc:
            print("Error al corregir por voz:", exc)
            traceback.print_exc()
            done = 'failed'
        if done is None:
            self._write_after_all(phrase)
        elif done == 'failed':
            words.nothing_done()
            self.notify('No se pudo hacer esa corrección', failed='failed')     # el panel dice por qué
            self._outcome = 'failed'
        elif order.kind not in ('where', 'accept'):
            self._cursor_moved()

    def _press_while_dictating(self, order):
        """Una tecla o un atajo de siempre, las veces que se diga."""
        self._words.forget()
        for _ in range(order.count):
            if self._command_handlers[order.target](None, order.target, order.target) == 'failed':
                return 'failed'
        return True

    def _delete_while_dictating(self, order):
        self._words.forget()
        done = self._delete_text(order.unit, order.count, order.ahead)
        if done is True and order.unit != "words":
            self._words.obeyed(self._words.last_phrase)
        return done

    _EDITS = {'key': _press_while_dictating, 'unit': _delete_while_dictating}

    def _select_with_keys(self, what):
        """Donde no se puede leer el texto."""
        if what == 'all':
            return self._send_shortcut('seleccionar_todo')
        if what == 'word':
            pyautogui.hotkey('ctrl', 'shift', 'left')
            return True
        if what == 'line':
            return self._handle_seleccionar_linea(None, '', '') or 'failed'
        self.notify("Aquí no puedo saber dónde acaba el párrafo: no seleccioné nada")
        return 'failed'

    def _write_after_all(self, phrase):
        """Parecía una orden y era texto."""
        if self._writer is not None:
            phrase = local_dictation.as_dictated(phrase, self.dictation_replacements or [], self.language, getattr(self, 'literal_word', None) or 'literal')
            phrase = spelling.corrected(phrase, self.language)[0]
        self._dictate_text(phrase)

    def _instead_of(self, word):
        """Lo que puede ir en lugar de una palabra: lo que propone el corrector y, si existe, las que suenan igual."""
        fixes = [] if spelling.exists(word, self.language) else spelling.suggestions(word, self.language)
        return fixes + spelling.alike(word, self.language)

    def _sign_called(self, name):
        """El signo que se escribe diciendo eso: "vírgula" -> ","; "" si no es ninguno."""
        pieces = dictation.compose(name, self.dictation_replacements or [], "a", getattr(self, 'literal_word', None) or 'literal')
        sign = "".join(pieces).strip()
        return sign if sign and not re.search(r"[\w\s]", sign) and dictation.INTRO not in pieces else ""

    def _leaves_dictation(self, phrase):
        """"...y nada más, salir del dictado": dónde empieza la orden de salir, si la frase TERMINA en ella."""
        rule = self.commands.get('dictation_off')
        for match in rule.finditer(phrase) if rule else ():
            if not phrase[match.end():].strip(" .,;:!?…"):
                literal = getattr(self, 'literal_word', None) or 'literal'
                escaped = re.search(rf"(?:^|\s){re.escape(literal)}\s*\Z", phrase[:match.start()], re.I)
                return None if escaped else match.start()
        return None

    _KEEP_THE_SELECTION = ('copiar', 'dictation_on', 'help', 'hide_help')

    def _run_command(self, key, match, phrase, heard):
        """True si se ejecutó, False si su acción dijo que no era para ella, None si falló (ya avisado)."""
        print(f"Comando reconocido: key='{key}' text='{heard}'")
        self._panel_last, self._outcome = (time.time(), heard, None), None
        if key == 'enter' and self._dictated:
            self._dictated = (self._dictated[0], self._dictated[1] + "\n")
        if key not in self._SWITCH_APPS:
            self._apps_path = ()
        try:
            handled = self._dispatch_command_handler(key, self._command_handlers[key], match, phrase, phrase.lower())
        except Exception as exc:
            self._panel_last = (time.time(), heard, 'failed')
            print(f"Error handling command '{key}': {exc}")
            traceback.print_exc()
            return None
        if not handled:
            return False
        self._panel_last = (time.time(), heard, self._outcome or ('failed' if handled == 'failed' else 'done'))
        if key == 'seleccionar_todo':       # si ahora empieza a dictar, la primera frase borraría el texto
            self._words.remember(None)
            self._words.marked_with_keys(whole=True)
        elif key not in self._KEEP_THE_SELECTION:
            self._words.forget()
        # "una mayúscula" vale para lo siguiente que se haga
        if getattr(self, '_single_shift', False) and key != 'una_mayuscula' and not getattr(self, 'spell_mode', False):
            try:
                pyautogui.keyUp('shift')
                self._single_shift = self._shift_locked = False
                self.notify('Mayúscula (única) desactivada')
            except Exception:
                pass
        return True

    BEFORE_CURSOR = 300     # caracteres que se miran: el final de la frase anterior y las comillas abiertas

    @staticmethod
    def _place():
        """La ventana activa, con su título: en un navegador es lo que distingue un documento de otro."""
        window = ctypes.windll.user32.GetForegroundWindow()
        return window, window_title(window)

    def _read_before_cursor(self):
        return None if in_google_docs() else _in_time(lambda: Document().before(self.BEFORE_CURSOR), 0.4)

    def _text_before_cursor(self, place):
        """Lo que hay escrito antes del cursor; donde no se puede leer, lo último que se dictó allí; si no, None."""
        text = self._read_before_cursor()
        if (text is None or place in self._blind) and self._dictated and self._dictated[0] == place:
            text = self._dictated[1]
        return text

    _NO_SIGN_YET = re.compile(r"[^\W_]\Z|[%º\"'’”)]\Z")

    def _follows_the_last(self, before):
        """¿Lo que hay justo antes del cursor es lo último que se dictó?"""
        if before is None or not self._last_heard():
            return False
        if not self._heard_just_now():      # se fue a corregir otra cosa y ha vuelto
            endings = (*self._set_aside[1], *(self._ending(last['text']) for last in self.last_phrases[-1:]))
            return self._ending(before) in filter(None, endings) and self._nothing_after_cursor()
        text, before = dictation.readable(self.last_phrases[-1]['text']), dictation.readable(before)
        size = min(len(text), len(before), 20)
        return size > 0 and text[-size:] == before[-size:]

    def _ends_as_heard(self, before):
        """¿Lo último que hay escrito, a la vista, es un "?" o un "!" que se puso por cómo se dijo?"""
        end = self._heard_just_now().end if self._heard_just_now() and self._follows_the_last(before) else ""
        return end in ("?", "!") and before.endswith(end) and (self._read_before_cursor() or "").endswith(end)

    def _final_stop(self, before):
        """El punto final, si toca: solo en un texto que ya tiene más de una oración. Una búsqueda o un nombre no lo llevan."""
        if not self._follows_the_last(before) or self._last_heard().end != ".":
            return ""
        paragraph = dictation.readable(before).rpartition("\n")[2]
        return "." if re.search(r"[.?!]\s+\S", paragraph) and self._NO_SIGN_YET.search(paragraph) else ""

    def _close_the_text(self):
        """Al salir del dictado, el punto de la última oración, que se queda esperando a la siguiente."""
        if not self._last_heard():
            return
        place = self._place()
        before = self._text_before_cursor(place)
        stop = self._final_stop(before)
        if stop and self._paste_text(stop, settle=0.12):
            if self.last_phrases:
                self.last_phrases[-1]['text'] += stop
            self._dictated = (place, (before + stop)[-self.BEFORE_CURSOR:])

    _marked = None          # lo que se oyó de la puntuación de la frase que se va a escribir

    def _may_write(self, phrase):
        """False si lo dictado borraría mucho texto marcado: queda esperando a "confirmar". Quien sigue dictando no quería
        borrarlo: se suelta y se escribe todo, sin perder ninguna frase."""
        words = self._words
        waiting = words.held
        if waiting is not None:
            if voice_editing.likeness(voice_editing.fold(waiting), voice_editing.fold(phrase)) > 0.8:
                return True     # lo repitió
            words.let_go()
            self._dictate_text(waiting)
        size = words.too_much()
        if not size:
            return True
        words.hold(phrase, size)
        self.notify('Hay mucho texto marcado: no lo escribí', failed='failed')
        self._outcome = 'failed'
        return False

    def _dictate_text(self, phrase, sure=False):
        """Escribe lo dictado en la ventana activa, pegándolo (el portapapeles queda como estaba). El signo que la separa de
        la frase anterior se escribe ahora, delante."""
        marked, self._marked = self._marked, None
        if not (phrase or '').strip():
            return
        sign = self._sign_called(phrase) if self._words.marks else ""
        if sign and sign in voice_editing.CLOSING and self._words.sign_after(sign):
            self._cursor_moved()
            return
        if not sure and not self._may_write(phrase):
            return
        if self._words.before_writing():        # va encima de lo marcado: es un trozo de una oración, no una frase nueva
            if marked is not None and marked.end in ("?", "!") and phrase.endswith(marked.end):
                phrase = phrase[:-1]
            marked = None
        place = self._place()
        before = self._text_before_cursor(place)
        literal = getattr(self, 'literal_word', 'literal') or 'literal'
        rules, joint, wrong = self.dictation_replacements or [], "", False
        if marked is not None and marked.joint is not None and marked.previous is self._last_heard() and self._follows_the_last(before):
            # lo que sigue desmiente la pregunta: "¿vienes?" (pausa) "mañana a cenar". Solo si se ve que está ahí
            wrong = marked.joint != marked.previous.end and self._ends_as_heard(before)
            before = before[:-1] if wrong else before
            joint = marked.joint if self._NO_SIGN_YET.search(before) else ""
        elif marked is None and self._ends_as_heard(before) and dictation.compose(phrase, rules, before, literal)[0][0] in ".,;:?!":
            wrong, before = True, before[:-1]       # "ponto final" tras un "?" que se puso solo: vale lo que se dice
        pieces = dictation.compose(phrase, rules, before + joint if joint else before, literal)
        if pieces[:1] == [dictation.INTRO] and not joint:
            joint = self._final_stop(before)
        if joint:
            pieces[:1] = [joint, dictation.INTRO] if pieces[0] == dictation.INTRO else [joint + pieces[0]]
        self._end_selection()
        if wrong:
            pyautogui.press('backspace')
            self.last_phrases[-1]['text'] = self.last_phrases[-1]['text'][:-1]
        for piece in pieces:
            if piece == dictation.INTRO:
                pyautogui.press('enter')
            elif not self._paste_text(piece, settle=0.12):
                self.notify('No se pudo escribir lo dictado', failed='failed')
                return
        written = "".join("\n" if piece == dictation.INTRO else piece for piece in pieces)
        self._dictated = (place, ((before or "") + written)[-self.BEFORE_CURSOR:])
        self.last_phrases.append({'text': written, 'hwnd': place[0], 'before': before, 'heard': marked})
        if marked is not None:
            self._set_aside = None
            marked.previous = None      # ya no hace falta, y con ella vendrían todas las de antes
        self.notify("Dictado escrito", toast=False)
        if before == "" and written.strip() and place not in self._blind and self._read_before_cursor() == "":
            self._blind.add(place)   # se acaba de escribir ahí y sigue diciendo que está vacío

    def _paste_text(self, text: str, settle: float = 0.03) -> bool:
        """Copy `text` to the clipboard and paste it (restoring clipboard)."""
        try:
            old_clip = None
            try:
                old_clip = pyperclip.paste()
            except Exception:
                old_clip = None
            try:
                pyperclip.copy(text)
                time.sleep(0.03)
                pyautogui.hotkey('ctrl', 'v')
                time.sleep(settle)
            finally:
                if old_clip is not None:
                    try:
                        pyperclip.copy(old_clip)
                        time.sleep(0.02)
                    except Exception:
                        pass
            return True
        except Exception as e:
            print("Error en _paste_text:", e)
            traceback.print_exc()
            return False

    def _send_text(self, ch: str) -> bool:
        """Send text to the active window. Use clipboard-paste when in spell_mode, otherwise typewrite."""
        try:
            if getattr(self, 'spell_mode', False):
                return self._paste_text(ch)
            else:
                try:
                    pyautogui.typewrite(ch)
                    return True
                except Exception:
                    # Fallback to paste if typewrite fails
                    return self._paste_text(ch)
        except Exception as e:
            print("Error en _send_text:", e)
            traceback.print_exc()
            return False

    def _apply_accent(self, ch: str, accent: str) -> str:
        """Return the character `ch` modified by the given accent type if applicable.

        `accent` is one of: 'acento' (acute), 'grave', 'circunflejo', 'dieresis', 'tilde'.
        If no accented variant exists, returns the original `ch`.
        """
        if not ch or len(ch) != 1:
            return ch
        lower = ch.lower()
        mapping = {
            'acento': {'a':'á','e':'é','i':'í','o':'ó','u':'ú','ñ':'ñ'},
            'grave': {'a':'à','e':'è','i':'ì','o':'ò','u':'ù'},
            'circunflejo': {'a':'â','e':'ê','i':'î','o':'ô','u':'û'},
            'dieresis': {'a':'ä','e':'ë','i':'ï','o':'ö','u':'ü'},
            'tilde': {'a':'ã','o':'õ','n':'ñ'},
        }
        table = mapping.get(accent, {})
        accented = table.get(lower)
        if not accented:
            return ch
        # preserve case
        if ch.isupper():
            return accented.upper()
        return accented

    def _handle_letter(self, ch: str) -> bool:
        """Handle sending a letter/character, applying pending accent if present."""
        try:
            if self._single_shift and ch.strip():    # con Shift pulsado, pegar una vocal con acento sería otro atajo
                pyautogui.keyUp('shift')
                self._single_shift = self._shift_locked = False
                ch = ch.upper()
            pa = getattr(self, 'pending_accent', None)
            if pa and ch and ch.strip():
                # only apply accents to vowels (and ü/u cases)
                target = ch
                accented = self._apply_accent(target, pa)
                # Use clipboard paste for accented and special characters to ensure delivery
                if any(ord(c) > 127 for c in accented):
                    self._paste_text(accented)
                else:
                    try:
                        pyautogui.typewrite(accented)
                    except Exception:
                        self._paste_text(accented)
                self.notify(f'Tecla {accented} enviada')
                self.pending_accent = None
                self._update_tray_icon()
                return True

            # no pending accent: send normal key press for single-letter keys or a paste for spaces
            if ch == ' ':
                pyautogui.press('space')
                self.notify('Tecla espacio enviada')
            else:
                if any(ord(c) > 127 for c in ch):
                    self._paste_text(ch)
                    self.notify(f'Tecla {ch} enviada')
                else:
                    try:
                        pyautogui.press(ch)
                        self.notify(f'Tecla {ch} enviada')
                    except Exception:
                        # fallback to typing
                        self._send_text(ch)
                        self.notify(f'Tecla {ch} enviada')
            return True
        except Exception as e:
            print('Error en _handle_letter:', e)
            traceback.print_exc()
            return False

    def _correct_last_phrase(self):
        # Only allowed in dictation mode
        if not getattr(self, 'dictation_mode', False):
            self.notify('El comando solo funciona en modo dictado', failed='failed')
            return
        if not self.last_phrases:
            self.notify("No hay frase para corregir", failed='failed')
            return
        # peek the last phrase (do not remove yet) and open correction UI
        try:
            last = self.last_phrases[-1]
            # support dict entries and plain strings
            if isinstance(last, dict):
                phrase_text = last.get('text', '')
            else:
                phrase_text = str(last)
        except Exception:
            phrase_text = str(self.last_phrases[-1])
        # schedule the correction window on the Tk GUI thread
        try:
            if getattr(self, '_tk_root', None) is not None and getattr(self, '_correction_window', None) is None:
                self._tk_queue.put((self._open_correction_window, (phrase_text,), {}))
        except Exception as e:
            print('Error al abrir ventana de corrección:', e)
            traceback.print_exc()
            self.notify('No se pudo abrir la ventana de corrección')

    def _handle_correct_last(self, match, text, normalized):
        """"Riscar isso", o "riscar isso três vezes": las que haya, si se piden más."""
        said = match.groupdict().get('count') if match else None
        count = number_from_words(said) or 1 if said else 1
        for _ in range(max(1, min(count, len(self.last_phrases)))):
            if not self._delete_last_phrase():
                break
        return True

    def _delete_last_phrase(self):
        if not self.last_phrases:
            self.notify('No hay frase dictada para borrar', failed='failed')
            return False
        try:
            last = self.last_phrases[-1]
            phrase_text = last.get('text', '') if isinstance(last, dict) else str(last)
            hwnd = last.get('hwnd') if isinstance(last, dict) else None
            if hwnd:
                user32 = ctypes.windll.user32
                if user32.GetForegroundWindow() != hwnd:
                    user32.SetForegroundWindow(hwnd)
                    time.sleep(0.05)
                # Windows puede negar el cambio de ventana: borrar entonces destruiría texto de OTRA ventana
                if user32.GetForegroundWindow() != hwnd:
                    self.notify('No se borró: la ventana donde se dictó no está delante', failed='failed')
                    return False
            self.last_phrases.pop()
            pyautogui.press('backspace', presses=len(phrase_text), interval=0.01)
            before = last.get('before') if isinstance(last, dict) else None
            self._dictated = None if before is None else (self._place(), before)
            self.notify('Última frase borrada')
            return True
        except Exception as exc:
            print('Error al borrar última frase:', exc)
            self.notify('No se pudo borrar la última frase', failed='failed')
            return False

    def _select_previous_word(self, match, text, normalized):
        try:
            token = None
            if match:
                try:
                    token = match.group(1)
                except Exception:
                    token = None
            if not token:
                # attempt to extract a spoken or numeric token from normalized text
                try:
                    m = re.search(r"(\d{1,2}|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|catorce|quince|dieciseis|diecis[ée]is|dieciséis|diecisiete|dieciocho|diecinueve|veinte|veintiuno|veintidos|veintid[óo]s|veintitr[ée]s|veintitrés|veinticuatro|veinticinco|veintiseis|veintis[eé]is|veintiséis|veintisiete|veintiocho|veintinueve|treinta)\b", normalized, re.I)
                except Exception:
                    m = None
                if m:
                    token = m.group(1)
            if not token:
                return False
            word_number = self._parse_spoken_number(token)
            if not 1 <= word_number <= 30:
                return False
            for _ in range(word_number):
                pyautogui.hotkey('ctrl', 'left')
            pyautogui.hotkey('ctrl', 'shift', 'right')
            self.notify(f'Palabra {word_number} seleccionada')
            return True
        except Exception as exc:
            print('Error al seleccionar palabra:', exc)
            return False

    @staticmethod
    def _parse_spoken_number(token: str) -> int:
        numbers = {
            'uno': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5,
            'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10,
            'once': 11, 'doce': 12, 'trece': 13, 'catorce': 14, 'quince': 15,
            'dieciseis': 16, 'dieciséis': 16, 'diecisiete': 17, 'dieciocho': 18,
            'diecinueve': 19, 'veinte': 20, 'veintiuno': 21, 'veintidos': 22,
            'veintidós': 22, 'veintitres': 23, 'veintitrés': 23, 'veinticuatro': 24,
            'veinticinco': 25, 'veintiseis': 26, 'veintiséis': 26,
            'veintisiete': 27, 'veintiocho': 28, 'veintinueve': 29, 'treinta': 30,
        }
        numbers.update(NUMEROS_PT)
        normalized_token = (token or '').strip().lower()
        if normalized_token.isdigit():
            return int(normalized_token)
        return numbers.get(normalized_token, 0)

    def _start_tk_thread(self):
        self._tk_thread = threading.Thread(target=self._tk_thread_main, daemon=True)
        self._tk_thread.start()
        try:
            print('Tk thread started:', self._tk_thread.name)
        except Exception:
            pass

    def _tk_thread_main(self):
        try:
            self._tk_root = tk.Tk()
            self._tk_root.withdraw()
            self._tk_root.after(50, self._process_tk_queue)
            self._tk_root.mainloop()
        except Exception as e:
            print('Error en hilo Tk:', e)
            traceback.print_exc()
        finally:
            self._tk_root = None

    def _process_tk_queue(self):
        try:
            while True:
                func, args, kwargs = self._tk_queue.get_nowait()
                try:
                    func(*args, **kwargs)
                except Exception as e:
                    print('Error procesando cola Tk:', e)
                    traceback.print_exc()
        except Empty:
            pass
        except Exception as e:
            print('Error en _process_tk_queue:', e)
            traceback.print_exc()
        finally:
            if self._tk_root is not None:
                try:
                    self._tk_root.after(50, self._process_tk_queue)
                except Exception:
                    pass

    # --- Rejilla: casilla -> posición 1-9 dentro de ella (ver GridOverlay) ---
    _GRID_CANCEL = re.compile(r"\s*(cancelar|volver|voltar)\s*", re.I)
    _GRID_NUMBER = re.compile(r"\s*(?:(?P<cell>casilla|celda|c[ée]lula)|(?P<fine>posici[oó]n|posi[cç][aã]o)|n[úu]mero)?\s*(?P<number>.+?)\s*", re.I)
    _CLOSES_GRID = {"dictation_on", "modo_deletrear", "buttons_show", "deactivate", "pause"}

    def _grid_legend(self):
        if (self.language or "").lower().startswith("pt"):
            return ("Grade: diga «célula N» (1 a 300) para mover o cursor · «posição 1-9» ajusta dentro da célula · "
                    "«cancelar» sai")
        return ("Rejilla: di «casilla N» (1 a 300) para mover el cursor · «posición 1-9» afina dentro de la casilla · "
                "«cancelar» sale")

    def _handle_grid_show(self, match, text, normalized):
        self.grid.show(self._grid_legend())
        self.notify("Rejilla mostrada")
        return True

    def _click_grid_cell(self, cell_number):
        """Mueve el cursor al centro de la casilla y, con la rejilla abierta, la resalta con su subrejilla 1-9.
        Solo MUEVE el cursor: el clic es otro comando."""
        total = self.grid.rows * self.grid.cols
        if not 1 <= cell_number <= total:
            self.notify(f"No existe la casilla {cell_number} (1 a {total})")
            return False
        self.mouse_direction = None
        x, y = self.grid.cell_center(cell_number)
        try:
            pyautogui.moveTo(x, y, duration=0.2)
            if self.grid.visible:
                self.grid.select(cell_number)
                self.notify(f"Cursor en la casilla {cell_number}: di «posición 1-9» para afinar", toast=False)
            else:
                self.notify(f"Cursor en la casilla {cell_number}", toast=False)
            return True
        except Exception as e:
            print(f"Error al situar cursor en casilla {cell_number}: {e}")
            traceback.print_exc()
            return False

    def _handle_grid_fine(self, match, text, normalized):
        """"posición 7": afina dentro de la casilla elegida y cierra la rejilla."""
        return self._move_to_grid_position(int(match.group(1)))

    def _move_to_grid_position(self, position):
        if not 1 <= position <= 9:
            self.notify("La posición va de 1 a 9", failed='failed')
            return True
        cell = self.grid.selected
        if not (self.grid.visible and cell):
            self.notify("Primero di «casilla N»", failed='failed')
            return True
        x, y = self.grid.sub_center(cell, position)
        try:
            pyautogui.moveTo(x, y, duration=0.15)
        finally:
            self.grid.hide()
        self.notify(f"Cursor en la posición {position} de la casilla {cell}", toast=False)
        return True

    def _handle_grid_mode(self, text, stripped):
        """Con la rejilla abierta: "cancelar" la cierra; un número solo elige casilla (1-300) o, si ya hay una
        elegida, posición (1-9). True si la frase quedó consumida; False para que siga su camino normal."""
        if self._GRID_CANCEL.fullmatch(stripped or ""):
            self.grid.hide()
            self.notify("Rejilla cerrada")
            return True
        match = self._GRID_NUMBER.fullmatch(stripped or "")
        number = number_from_words(match.group("number")) if match else None
        if not number:
            return False
        if match.group("fine") or (self.grid.selected and number <= 9 and not match.group("cell")):
            return self._move_to_grid_position(number)
        return self._click_grid_cell(number)

    def _set_mouse_speed(self, level: int):
        try:
            lvl = max(1, min(6, int(level)))
            self.mouse_speed_idx = lvl
            self.notify(f'Velocidad ratón establecida {lvl}', toast=False)
        except Exception:
            pass

    def _increase_mouse_speed(self):
        if self.mouse_speed_idx < 6:
            self.mouse_speed_idx += 1
            self.notify(f'Velocidad ratón {self.mouse_speed_idx}', toast=False)

    def _decrease_mouse_speed(self):
        if self.mouse_speed_idx > 1:
            self.mouse_speed_idx -= 1
            self.notify(f'Velocidad ratón {self.mouse_speed_idx}', toast=False)

    def _mouse_center(self):
        try:
            w, h = pyautogui.size()
            pyautogui.moveTo(int(w / 2), int(h / 2), duration=0.15)
            self.mouse_direction = None
            self.notify('Ratón al centro', toast=False)
        except Exception as e:
            print('Error en _mouse_center:', e)

    def _set_mouse_visibility(self, visible: bool) -> bool:
        """Show or hide the Windows cursor without disturbing its visibility count."""
        try:
            class CursorInfo(ctypes.Structure):
                _fields_ = [
                    ('cbSize', ctypes.c_uint),
                    ('flags', ctypes.c_uint),
                    ('hCursor', ctypes.c_void_p),
                    ('ptScreenPos', wintypes.POINT),
                ]

            cursor_info = CursorInfo()
            cursor_info.cbSize = ctypes.sizeof(CursorInfo)
            if not ctypes.windll.user32.GetCursorInfo(ctypes.byref(cursor_info)):
                raise ctypes.WinError()

            is_visible = bool(cursor_info.flags & 0x00000001)
            user32 = ctypes.windll.user32
            user32.ShowCursor.argtypes = [wintypes.BOOL]
            user32.ShowCursor.restype = ctypes.c_int
            user32.SetCursor.argtypes = [ctypes.c_void_p]
            user32.SetCursor.restype = ctypes.c_void_p

            if not visible:
                if not getattr(self, '_cursor_hidden', False):
                    self._cursor_handle = cursor_info.hCursor
                if is_visible or not getattr(self, '_cursor_hidden', False):
                    for _ in range(32):
                        if user32.ShowCursor(False) < 0:
                            break
                # Some Windows configurations keep drawing the cursor despite
                # a negative ShowCursor count; a null cursor is the fallback.
                user32.SetCursor(None)
                self._cursor_hidden = True
            else:
                if getattr(self, '_cursor_hidden', False):
                    for _ in range(32):
                        if user32.ShowCursor(True) >= 0:
                            break
                    if getattr(self, '_cursor_handle', None):
                        user32.SetCursor(self._cursor_handle)
                self._cursor_hidden = False
            self.notify('Ratón mostrado' if visible else 'Ratón oculto', toast=False)
            return True
        except Exception as exc:
            print('Error al cambiar la visibilidad del ratón:', exc)
            return False

    # --- Correction UI and handlers ---
    def _open_correction_window(self, phrase_text: str):
        # create a top-level window listing words in separate Entry widgets
        if getattr(self, '_correction_window', None) is not None:
            return
        words = [w for w in (phrase_text or '').split()]
        root_parent = getattr(self, '_tk_root', None)
        if root_parent is None:
            root_parent = tk.Tk()
            root_parent.withdraw()
        root = tk.Toplevel(root_parent)
        root.title('Corregir última frase')
        root.attributes('-topmost', True)
        root.resizable(False, False)
        root.transient(root_parent)
        root.protocol('WM_DELETE_WINDOW', self._close_correction_window)
        try:
            root.grab_set()
            root.focus_force()
            root.lift()
        except Exception:
            pass

        frame = tk.Frame(root)
        frame.pack(padx=8, pady=8)

        entries = []
        for i, w in enumerate(words):
            e = tk.Entry(frame, width=max(4, len(w)+2))
            e.insert(0, w)
            e.grid(row=0, column=i, padx=2)
            entries.append(e)
            lbl = tk.Label(frame, text=str(i+1))
            lbl.grid(row=1, column=i)

        btn_frame = tk.Frame(root)
        btn_frame.pack(pady=6)
        ok_btn = tk.Button(btn_frame, text='Corregir', command=lambda: self._apply_correction(root))
        ok_btn.pack(side='left', padx=6)
        cancel_btn = tk.Button(btn_frame, text='Cancelar', command=lambda: self._close_correction_window())
        cancel_btn.pack(side='left', padx=6)

        # Save state
        self._correction_window = root
        self._correction_entries = entries
        self._correction_active_index = 0
        self._correction_target = None

        # focus first entry and keep dialog on top
        try:
            if entries:
                entries[0].focus_set()
            root.focus_force()
            root.lift()
        except Exception:
            pass

        # Bind a small set of keyboard helpers to navigate
        def on_key(event):
            try:
                if event.keysym == 'Right':
                    self._advance_correction(1)
                    return 'break'
                if event.keysym == 'Left':
                    self._advance_correction(-1)
                    return 'break'
                if event.keysym == 'Delete':
                    self._delete_correction_word()
                    return 'break'
            except Exception:
                pass

        root.bind('<Key>', on_key)
        try:
            root.deiconify()
        except Exception:
            pass

    def _close_correction_window(self):
        try:
            if self._correction_window:
                try:
                    self._correction_window.unbind_all('<Key>')
                except Exception:
                    pass
                try:
                    self._correction_window.destroy()
                except Exception:
                    pass
            self._correction_window = None
            self._correction_entries = []
            self._correction_active_index = 0
            self._correction_target = None
        except Exception:
            pass

    def _advance_correction(self, delta: int):
        try:
            if not self._correction_entries:
                return
            self._correction_active_index = max(0, min(len(self._correction_entries)-1, self._correction_active_index + delta))
            try:
                self._correction_entries[self._correction_active_index].focus_set()
            except Exception:
                pass
        except Exception:
            pass

    def _delete_correction_word(self):
        try:
            idx = self._correction_active_index
            if 0 <= idx < len(self._correction_entries):
                self._correction_entries[idx].delete(0, 'end')
        except Exception:
            pass

    def _apply_correction(self, root=None):
        try:
            if not self._correction_entries:
                self._close_correction_window()
                return
            new_words = [e.get() for e in self._correction_entries]
            # Build new phrase
            new_phrase = ' '.join([w for w in new_words if w])
            # Replace last phrase in the active application: first erase old, then paste new
            if not self.last_phrases:
                self.notify('No hay frase para reemplazar')
                self._close_correction_window()
                return
            last = self.last_phrases.pop()
            try:
                old_text = last.get('text') if isinstance(last, dict) else str(last)
            except Exception:
                old_text = str(last)
            # Erase in target window: attempt to restore focus to recorded hwnd
            try:
                hwnd = last.get('hwnd') if isinstance(last, dict) else None
                if hwnd:
                    # try to set foreground
                    try:
                        ctypes.windll.user32.SetForegroundWindow(hwnd)
                        time.sleep(0.05)
                    except Exception:
                        pass
                to_erase = len(old_text)
                try:
                    pyautogui.press('backspace', presses=to_erase, interval=0.01)
                except Exception:
                    for _ in range(to_erase):
                        pyautogui.press('backspace')
                # los espacios de los extremos no salen en la ventana de corrección
                inside = old_text.strip()
                start = old_text.index(inside) if inside else 0
                new_phrase = old_text[:start] + new_phrase + old_text[start + len(inside):]
                self._paste_text(new_phrase)
                self._dictated = (self._place(), new_phrase)
                # store corrected phrase as last_phrases entry
                try:
                    self.last_phrases.append({'text': new_phrase, 'hwnd': hwnd, 'before': last.get('before') if isinstance(last, dict) else None})
                except Exception:
                    self.last_phrases.append({'text': new_phrase, 'hwnd': None, 'title': None})
                self.notify('Frase corregida')
            except Exception as e:
                print('Error aplicando corrección:', e)
                traceback.print_exc()
                self.notify('Error al aplicar corrección')
            finally:
                self._close_correction_window()
        except Exception as e:
            print('Error en _apply_correction:', e)
            traceback.print_exc()
            try:
                self._close_correction_window()
            except Exception:
                pass

    def _handle_correction_command(self, stripped: str, normalized: str) -> bool:
        # Commands recognized only inside correction window
        if getattr(self, '_correction_window', None) is None:
            return False
        s = (stripped or '').strip()
        if not s:
            return False
        # 'cancelar' -> close
        if re.search(r"\bcancelar\b", s, re.I):
            self._close_correction_window()
            self.notify('Corrección cancelada')
            return True
        # 'corregir' -> apply
        if re.search(r"\bcorregir\b", s, re.I):
            self._apply_correction()
            return True
        # 'borrar palabra' -> delete current
        if re.search(r"\bborrar palabra\b", s, re.I):
            self._delete_correction_word()
            return True
        # 'palabra <n>' -> focus nth word
        m = re.search(r"\bpalabra\s+(\d+)\b", s, re.I)
        if m:
            try:
                n = int(m.group(1)) - 1
                if 0 <= n < len(self._correction_entries):
                    self._correction_active_index = n
                    try:
                        self._correction_entries[n].focus_set()
                    except Exception:
                        pass
                    return True
            except Exception:
                pass
        # 'palabra <locución>' -> replace active word with locución (text after keyword 'palabra')
        m2 = re.search(r"\bpalabra\s+(.+)$", s, re.I)
        if m2:
            loc = m2.group(1).strip()
            if loc:
                try:
                    idx = self._correction_active_index
                    if 0 <= idx < len(self._correction_entries):
                        self._correction_entries[idx].delete(0, 'end')
                        self._correction_entries[idx].insert(0, loc)
                        try:
                            self._correction_entries[idx].focus_set()
                        except Exception:
                            pass
                        return True
                except Exception:
                    pass
        return False

    def _mouse_quadrant(self, q: int):
        try:
            w, h = pyautogui.size()
            half_w = int(w / 2)
            half_h = int(h / 2)
            # centers of quadrants: 1=top-right,2=top-left,3=bottom-left,4=bottom-right
            if q == 1:
                x = int((half_w + w) / 2)
                y = int(half_h / 2)
            elif q == 2:
                x = int(half_w / 2)
                y = int(half_h / 2)
            elif q == 3:
                x = int(half_w / 2)
                y = int((half_h + h) / 2)
            else:
                x = int((half_w + w) / 2)
                y = int((half_h + h) / 2)
            pyautogui.moveTo(x, y, duration=0.18)
            self.mouse_direction = None
            self.notify(f'Ratón al cuadrante {q}', toast=False)
        except Exception as e:
            print('Error en _mouse_quadrant:', e)

    def _mouse_double_click(self):
        try:
            # Ensure an explicit left-button double click
            pyautogui.doubleClick(button='left')
            self.mouse_direction = None
            self.notify('Doble clic izquierdo', toast=False)
        except Exception as e:
            print('Error en _mouse_double_click:', e)

    def _mouse_click_right(self):
        try:
            pyautogui.click(button='right')
            self.notify('Clic derecho', toast=False)
        except Exception as e:
            print('Error en _mouse_click_right:', e)

    def _mouse_click_left(self):
        try:
            pyautogui.click(button='left')
            self.notify('Clic izquierdo', toast=False)
        except Exception as e:
            print('Error en _mouse_click_left:', e)

    def _mouse_click_middle(self):
        try:
            # Some systems support middle click via button='middle'
            pyautogui.click(button='middle')
            self.notify('Clic central', toast=False)
        except Exception as e:
            print('Error en _mouse_click_middle:', e)

    def _mouse_hold(self):
        try:
            # press and hold left button
            pyautogui.mouseDown(button='left')
            self._mouse_held = True
            # do not clear mouse_direction; allow movement while held
            self.notify('Manteniendo pulsación', toast=False)
        except Exception as e:
            print('Error en _mouse_hold:', e)

    def _mouse_release_all_and_stop(self):
        self._mouse_held = False
        try:
            # release common buttons
            try:
                pyautogui.mouseUp(button='left')
            except Exception:
                pass
            try:
                pyautogui.mouseUp(button='right')
            except Exception:
                pass
            try:
                pyautogui.mouseUp(button='middle')
            except Exception:
                pass
            # stop directional movement
            self.mouse_direction = None
            self._scroller.stop()
            self.notify('Ratón detenido y botones liberados', toast=False)
        except Exception as e:
            print('Error en _mouse_release_all_and_stop:', e)

    def _mouse_release_left(self):
        self._mouse_held = False
        try:
            pyautogui.mouseUp(button='left')
            self.notify('Botón izquierdo soltado', toast=False)
        except Exception as e:
            print('Error en _mouse_release_left:', e)

    # Modifier and caps handling
    def _enable_shift_lock(self):
        try:
            # Toggle Caps Lock ON using Win API if not already on
            VK_CAPITAL = 0x14
            state = ctypes.windll.user32.GetKeyState(VK_CAPITAL) & 1
            if state == 0:
                # send key press to toggle CapsLock
                ctypes.windll.user32.keybd_event(VK_CAPITAL, 0, 0, 0)
                time.sleep(0.03)
                ctypes.windll.user32.keybd_event(VK_CAPITAL, 0, 2, 0)
                self._shift_locked = True
                self._single_shift = False
                self.notify('Bloq Mayúsculas activado')
            else:
                self._shift_locked = True
                self.notify('Bloq Mayúsculas ya estaba activado')
            return True
        except Exception as e:
            print('Error en _enable_shift_lock:', e)
            traceback.print_exc()
            return False

    def _disable_shift_lock(self):
        try:
            # Toggle Caps Lock OFF using Win API if currently on
            VK_CAPITAL = 0x14
            state = ctypes.windll.user32.GetKeyState(VK_CAPITAL) & 1
            if state == 1:
                ctypes.windll.user32.keybd_event(VK_CAPITAL, 0, 0, 0)
                time.sleep(0.03)
                ctypes.windll.user32.keybd_event(VK_CAPITAL, 0, 2, 0)
                self._shift_locked = False
                self._single_shift = False
                self.notify('Bloq Mayúsculas desactivado')
            else:
                self._shift_locked = False
                self.notify('Bloq Mayúsculas ya estaba desactivado')
            return True
        except Exception as e:
            print('Error en _disable_shift_lock:', e)
            traceback.print_exc()
            return False

    def _single_shift_once(self):
        try:
            # Hold shift until the next handled command completes
            pyautogui.keyDown('shift')
            self._single_shift = True
            self._shift_locked = True
            self.notify('Mayúscula (única) activada')
            return True
        except Exception as e:
            print('Error en _single_shift_once:', e)
            traceback.print_exc()
            return False

    def _press_control(self):
        try:
            if not getattr(self, '_ctrl_down', False):
                pyautogui.keyDown('ctrl')
                self._ctrl_down = True
                self.notify('Control pulsado')
            else:
                self.notify('Control ya estaba pulsado')
            return True
        except Exception as e:
            print('Error en _press_control:', e)
            traceback.print_exc()
            return False

    def _release_control(self):
        try:
            if getattr(self, '_ctrl_down', False):
                pyautogui.keyUp('ctrl')
                self._ctrl_down = False
                self.notify('Control levantado')
            else:
                self.notify('Control no estaba pulsado')
            return True
        except Exception as e:
            print('Error en _release_control:', e)
            traceback.print_exc()
            return False

    def _press_alt(self):
        try:
            if not getattr(self, '_alt_down', False):
                pyautogui.keyDown('alt')
                self._alt_down = True
                self.notify('Alt pulsado')
            else:
                self.notify('Alt ya estaba pulsado')
            return True
        except Exception as e:
            print('Error en _press_alt:', e)
            traceback.print_exc()
            return False

    def _release_alt(self):
        try:
            if getattr(self, '_alt_down', False):
                pyautogui.keyUp('alt')
                self._alt_down = False
                self.notify('Alt levantado')
            else:
                self.notify('Alt no estaba pulsado')
            return True
        except Exception as e:
            print('Error en _release_alt:', e)
            traceback.print_exc()
            return False

    def _press_altgr(self):
        try:
            if getattr(self, '_altgr_down', False):
                self.notify('AltGr ya estaba pulsado')
                return True
            # Try pyautogui keyDown variants
            try:
                pyautogui.keyDown('altgr')
                self._altgr_down = True
                self._altgr_via_ctypes = False
                self.notify('AltGr pulsado')
                return True
            except Exception:
                pass
            try:
                pyautogui.keyDown('altright')
                self._altgr_down = True
                self._altgr_via_ctypes = False
                self.notify('AltGr (altright) pulsado')
                return True
            except Exception:
                pass
            # Fallback: use keybd_event for VK_RMENU
            try:
                VK_RMENU = 0xA5
                ctypes.windll.user32.keybd_event(VK_RMENU, 0, 0, 0)
                self._altgr_down = True
                self._altgr_via_ctypes = True
                self.notify('AltGr pulsado (fallback)')
                return True
            except Exception as e:
                print('Error en _press_altgr fallback:', e)
                traceback.print_exc()
                return False
        except Exception as e:
            print('Error en _press_altgr (outer):', e)
            traceback.print_exc()
            return False

    def _release_altgr(self):
        try:
            if not getattr(self, '_altgr_down', False):
                self.notify('AltGr no estaba pulsado')
                return True
            # release depending on how it was pressed
            if getattr(self, '_altgr_via_ctypes', False):
                try:
                    VK_RMENU = 0xA5
                    KEYEVENTF_KEYUP = 0x0002
                    ctypes.windll.user32.keybd_event(VK_RMENU, 0, KEYEVENTF_KEYUP, 0)
                    self._altgr_down = False
                    self._altgr_via_ctypes = False
                    self.notify('AltGr levantado (fallback)')
                    return True
                except Exception as e:
                    print('Error liberando AltGr via ctypes:', e)
                    traceback.print_exc()
            # try pyautogui releases
            try:
                pyautogui.keyUp('altgr')
                self._altgr_down = False
                self._altgr_via_ctypes = False
                self.notify('AltGr levantado')
                return True
            except Exception:
                pass
            try:
                pyautogui.keyUp('altright')
                self._altgr_down = False
                self._altgr_via_ctypes = False
                self.notify('AltGr (altright) levantado')
                return True
            except Exception:
                pass
            # final fallback: try releasing VK_RMENU via ctypes keybd_event keyup
            try:
                VK_RMENU = 0xA5
                KEYEVENTF_KEYUP = 0x0002
                ctypes.windll.user32.keybd_event(VK_RMENU, 0, KEYEVENTF_KEYUP, 0)
                self._altgr_down = False
                self._altgr_via_ctypes = False
                self.notify('AltGr levantado (final fallback)')
                return True
            except Exception as e:
                print('Error final liberando AltGr:', e)
                traceback.print_exc()
                return False
        except Exception as e:
            print('Error en _release_altgr (outer):', e)
            traceback.print_exc()
            return False
        
    def _press_shift(self):
        try:
            if not getattr(self, '_shift_down', False):
                pyautogui.keyDown('shift')
                self._shift_down = True
                # cancel any single-shift pending
                self._single_shift = False
                self.notify('Shift pulsado (selección)')
            else:
                self.notify('Shift ya estaba pulsado')
            return True
        except Exception as e:
            print('Error en _press_shift:', e)
            traceback.print_exc()
            return False

    def _release_shift(self):
        try:
            if getattr(self, '_shift_down', False):
                pyautogui.keyUp('shift')
                self._shift_down = False
                self.notify('Shift levantado (selección)')
            else:
                self.notify('Shift no estaba pulsado')
            return True
        except Exception as e:
            print('Error en _release_shift:', e)
            traceback.print_exc()
            return False

    def _open_start_menu(self, match, text, normalized):
        try:
            # Try common pyautogui options first
            tried = []
            for keyname in ('winleft', 'win'):
                try:
                    pyautogui.press(keyname)
                    self.notify('Menú Inicio abierto')
                    return True
                except Exception:
                    tried.append(keyname)
            # try hotkey variants
            try:
                pyautogui.hotkey('winleft')
                self.notify('Menú Inicio abierto')
                return True
            except Exception:
                pass

            try:
                pyautogui.hotkey('win')
                self.notify('Menú Inicio abierto')
                return True
            except Exception:
                pass

            # Fallback: use Windows API keybd_event to press/release Left Win
            try:
                VK_LWIN = 0x5B
                KEYEVENTF_KEYUP = 0x0002
                ctypes.windll.user32.keybd_event(VK_LWIN, 0, 0, 0)
                time.sleep(0.05)
                ctypes.windll.user32.keybd_event(VK_LWIN, 0, KEYEVENTF_KEYUP, 0)
                self.notify('Menú Inicio abierto (fallback)')
                return True
            except Exception as e:
                print('Fallback keybd_event failed in _open_start_menu:', e)
                traceback.print_exc()
                return False
        except Exception as e:
            print('Error en _open_start_menu (outer):', e)
            traceback.print_exc()
            return False

    def _show_desktop(self, match, text, normalized):
        try:
            # Toggle show desktop (Win+D). We mark the state as shown.
            pyautogui.hotkey('winleft', 'd')
            self._desktop_shown = True
            self.notify('Escritorio mostrado')
            return True
        except Exception as e:
            print('Error en _show_desktop:', e)
            traceback.print_exc()
            return False

    def _restore_desktop(self, match, text, normalized):
        try:
            if not self._desktop_shown:
                self.notify('El escritorio no está mostrado')
                return True
            # Toggle again to restore windows
            pyautogui.hotkey('winleft', 'd')
            self._desktop_shown = False
            self.notify('Ventanas restauradas')
            return True
        except Exception as e:
            print('Error en _restore_desktop:', e)
            traceback.print_exc()
            return False

    def _parse_slot_token(self, token: str) -> int:
        """Parse a slot token like 'uno' or '3' and return slot index 0..9. Returns 0 if None or invalid."""
        if not token:
            return 0
        t = token.strip().lower()
        word_map = {
            'uno': 1, 'um': 1, 'dos': 2, 'dois': 2, 'tres': 3, 'três': 3,
            'cuatro': 4, 'quatro': 4, 'cinco': 5, 'seis': 6,
            'siete': 7, 'sete': 7, 'ocho': 8, 'oito': 8, 'nueve': 9,
            'nove': 9, 'diez': 10, 'dez': 10
        }
        if t.isdigit():
            try:
                v = int(t)
                if 1 <= v <= 10:
                    return v - 1
            except Exception:
                return 0
        if t in word_map:
            return word_map[t] - 1
        return 0

    def _handle_copy(self, match, text, normalized):
        try:
            self._end_selection()
            slot_token = match.groupdict().get('slot') if match else None
            # If no slot specified, use normal clipboard (Ctrl+C) and do not store in slots
            if not slot_token:
                try:
                    pyautogui.hotkey('ctrl', 'c')
                    time.sleep(0.06)
                except Exception:
                    pass
                self.notify('Copiado al portapapeles', toast=False)
                return True

            idx = self._parse_slot_token(slot_token)
            # copy selection to clipboard and store in slot
            try:
                pyautogui.hotkey('ctrl', 'c')
                time.sleep(0.06)
                data = pyperclip.paste()
            except Exception:
                data = None
            if data is None:
                self.notify('Nada copiado', failed='failed')
                return True
            self.clipboard_slots[idx] = data
            self.notify(f'Copiado en ranura {idx+1}', toast=False)
            return True
        except Exception as e:
            print('Error en _handle_copy:', e)
            traceback.print_exc()
            return True

    def _handle_cut(self, match, text, normalized):
        try:
            self._end_selection()
            slot_token = match.groupdict().get('slot') if match else None
            # If no slot specified, perform normal cut (Ctrl+X) and do not store in slots
            if not slot_token:
                try:
                    pyautogui.hotkey('ctrl', 'x')
                    time.sleep(0.06)
                except Exception:
                    pass
                self.notify('Cortado al portapapeles', toast=False)
                return True

            idx = self._parse_slot_token(slot_token)
            # cut selection to clipboard (Ctrl+X) and store in slot
            try:
                pyautogui.hotkey('ctrl', 'x')
                time.sleep(0.06)
                data = pyperclip.paste()
            except Exception:
                data = None
            if data is None:
                self.notify('Nada cortado', failed='failed')
                return True
            self.clipboard_slots[idx] = data
            self.notify(f'Cortado en ranura {idx+1}', toast=False)
            return True
        except Exception as e:
            print('Error en _handle_cut:', e)
            traceback.print_exc()
            return True

    def _handle_paste(self, match, text, normalized):
        try:
            self._end_selection()
            slot_token = match.groupdict().get('slot') if match else None
            # If no slot specified, perform normal paste from system clipboard
            if not slot_token:
                try:
                    pyautogui.hotkey('ctrl', 'v')
                except Exception:
                    pass
                self.notify('Pegado desde portapapeles', toast=False)
                return True

            idx = self._parse_slot_token(slot_token)
            data = self.clipboard_slots[idx]
            if data is None:
                self.notify(f'Ranura {idx+1} vacía', failed='failed')
                return True
            # Save current clipboard and replace with slot content
            try:
                old = pyperclip.paste()
            except Exception:
                old = None
            try:
                pyperclip.copy(data)
                time.sleep(0.06)
                pyautogui.hotkey('ctrl', 'v')
                time.sleep(0.08)
            finally:
                if old is not None:
                    try:
                        pyperclip.copy(old)
                    except Exception:
                        pass
            self.notify(f'Pegado ranura {idx+1}', toast=False)
            return True
        except Exception as e:
            print('Error en _handle_paste:', e)
            traceback.print_exc()
            return True

    # --- Modo botones numerados (ver numbered_buttons.py) ---
    # Adaptado del modo botones de la versión 1.5. Diferencias con el modo anterior de XULIA2:
    #   - el número HACE CLIC (antes solo movía el ratón);
    #   - el modo es CONTINUO: tras el clic se renumera, porque la pantalla acaba de cambiar;
    #   - "cancelar" sale, y cualquier otro comando reconocido sale del modo y se ejecuta.
    _BUTTONS_CANCEL = re.compile(r"\s*(cancelar|volver|voltar)\s*", re.I)

    def _handle_buttons_show(self, match, text, normalized):
        """"mostrar botones": numera los elementos clicables de la ventana activa y entra en el modo."""
        try:
            count = self.numbered_buttons.show()
            self.button_mode = count > 0
            if count:
                self.notify("Di el número para hacer clic (por ejemplo «doce» o «número doce»)  ·  los números vuelven para el siguiente  ·  «cancelar» sale")
            else:
                self.notify("No encontré botones: " + (self.numbered_buttons.reason or "sin motivo"), failed='no_buttons')
                self._say('no_buttons')
            return True
        except Exception as exc:
            print("Error mostrando botones:", exc)
            traceback.print_exc()
            self.button_mode = False
            return False

    def _buttons_exit(self):
        self.button_mode = False
        self.numbered_buttons.hide()

    def _on_buttons_auto_hide(self):
        """La ventana de números se apagó sola (45 s): se sale del modo, o el usuario seguiría
        diciendo números que no hacen nada."""
        self.button_mode = False
        self.notify("Los números se ocultaron por inactividad")

    def _on_buttons_page_loaded(self, came):
        """La página que aún cargaba al renumerar llegó (los números ya están puestos) o no llegó."""
        if not came:
            self.notify("La página no cargó: di «botones» para numerar otra vez")

    def _handle_buttons_mode(self, text, stripped):
        """Procesa una frase con el modo botones activo.

        True si la frase quedó consumida. False si el modo termina y la frase debe seguir su camino
        normal como cualquier otro comando.
        """
        # decir "mostrar botones" otra vez renumera (la pantalla pudo cambiar)
        # (incluye la palabra suelta "botones"/"botões", el gatillo de la 1.5: antes caía en el comando
        # click_button y SACABA del modo)
        show_pattern = self.commands.get("buttons_show")
        if show_pattern and show_pattern.fullmatch(stripped):
            self._handle_buttons_show(None, stripped, stripped.lower())
            return True
        if self._BUTTONS_CANCEL.fullmatch(stripped):
            self._buttons_exit()
            self.notify("Botones cerrados")
            return True
        # consultar la ayuda no cuesta el modo: quien la abre la necesita justo aquí
        for key in ("help", "hide_help"):
            pattern, handler = self.commands.get(key), self._command_handlers.get(key)
            if pattern and handler and pattern.fullmatch(stripped):
                handler(None, stripped, stripped.lower())
                return True
        number = spoken_number(stripped)
        if number is None:
            # con texto libre un ruido mal oído no puede apagar los números: solo un comando
            # reconocido sale del modo
            key = self._get_recognized_command(text)
            if key and self._command_handlers.get(key):
                self._buttons_exit()
                return False
            self._panel_last = (time.time(), stripped, 'refused')
            self.notify("Di un número o «cancelar»", toast=False)
            return True
        if self.numbered_buttons.click(number, self._heard_at):
            self._buttons_renumber(self.numbered_buttons.renew_after_click)
        elif self.numbered_buttons.window_changed:
            self.notify(self.numbered_buttons.reason)
            self._buttons_renumber(self.numbered_buttons.show)
        else:
            self._panel_last = (time.time(), stripped, 'refused')
            self.notify(self.numbered_buttons.reason or f"No pude hacer clic en {number}")
        return True

    def _buttons_renumber(self, number_again):
        """La pantalla cambió: se vuelve a numerar y se sigue esperando el siguiente número. Lo que llegue más
        tarde (una página o un chat que se completa) lo añade NumberedButtons solo."""
        count = number_again()
        print(f"Botones: renumerado, n={count}" + ("" if count else f", motivo={self.numbered_buttons.reason}"))
        if count:
            self.button_mode = True   # por si el apagado automático llegó a la vez que el número
            if self.numbered_buttons.page_loading:
                self.notify("La página todavía está cargando: los números vienen enseguida", toast=False)
            return
        # la ventana cambió y ya no hay nada clicable: no dejar al usuario preso en el modo
        self._buttons_exit()
        self.notify("Sin botones en esta pantalla: volví al modo comando")
        self._say('no_buttons')

    def _handle_cell_click(self, match, text, normalized):
        try:
            cell = int(match.group(1))
            self._click_grid_cell(cell)
            return True
        except Exception:
            return False

    def _handle_ribbon(self, match, text, normalized):
        # If office_tab pattern also present, delegate to opening office tab
        try:
            office_pat = self.commands.get("office_tab")
            if office_pat and office_pat.search(normalized):
                self._open_office_tab(normalized)
                return True
            # fallback: still try to open office tab by name
            self._open_office_tab(normalized)
            return True
        except Exception:
            return False

    # --- Clic por nombre: "botón guardar", "clicar em salvar", "opción menú archivo" ---
    # Busca en la ventana activa un elemento clicable con ese nombre (sin mayúsculas ni acentos) y hace
    # clic SOLO si hay uno. Antes estos comandos solo movían el ratón hasta el botón.
    _CLICK_WORDS = re.compile(r"^(?:bot[oó]n(?:es)?|bot[oõ]es|bot[aã]o|clicar|clic|clique|pulsar|press|sobre|hacer|fazer|"
                              r"opci[oó]n|op[cç][aã]o|men[uú]|en|em|no|na|el|la|o|a|do|da|de)\s+(?=\S)", re.I)

    def _name_to_click(self, phrase):
        """Quita las palabras de mando del principio: "clicar em salvar" -> "salvar". La última palabra se queda
        siempre: en "botón menú" el nombre es "menú"."""
        words = (phrase or "").strip()
        while self._CLICK_WORDS.match(words):
            words = self._CLICK_WORDS.sub("", words, count=1)
        return words

    def _click_by_name(self, name):
        name = self._name_to_click(name)
        if re.fullmatch(r"(?:clicar|clic|clique)?", name, re.I):   # sin nombre: donde está el puntero, como en la 1.5
            if name:
                pyautogui.click()
            else:
                self.notify("No se detectó nombre de botón", failed='failed')
            return True
        status, detail = click_by_name(name)
        if status == "clicked":
            self.notify(f"Clic en «{name}»", toast=False)
        elif status == "none":
            self.notify(f"No encontré «{name}» en esta ventana", failed='not_found')
        elif status == "ambiguous":
            self.notify(f"Hay {detail} elementos llamados «{name}»: di «botones» y elige por número", failed='several')
        elif status == "incomplete":
            self.notify(f"La ventana es muy grande para buscar «{name}» con seguridad: di «botones» y elige por número", failed='not_found')
        else:
            self.notify(f"No pude hacer clic en «{name}»: {detail}", failed='failed')
        return True

    def _handle_named_button(self, match, text, normalized):
        try:
            return self._click_by_name(match.group(1))
        except Exception as exc:
            print("Error en el clic por nombre:", exc)
            traceback.print_exc()
            return False

    def _handle_named_menu(self, match, text, normalized):
        return self._handle_named_button(match, text, normalized)

    def _handle_click_button(self, match, text, normalized):
        try:
            return self._click_by_name(normalized)
        except Exception as exc:
            print("Error en el clic por nombre:", exc)
            traceback.print_exc()
            return False

    # --- Órdenes de todos los días (everyday.py y text_editing.py) ---
    def _end_selection(self):
        """Suelta el Shift de "pulsar selección": con él pulsado, Ctrl+C sería Ctrl+Shift+C. Lo seleccionado se queda."""
        if getattr(self, '_shift_down', False):
            self._release_shift()

    def _delete_text(self, unit, count=1, ahead=False):
        """Borra palabras, líneas o párrafos: `unit` es el método de TextEditor."""
        if isinstance(count, str):
            count = int(count) if count.isdigit() else number_from_words(count)
            if not count:
                return False
        self._end_selection()
        done = getattr(self._editor, unit)(count, ahead)
        if done is None:
            self.notify("Aquí no puedo saber dónde acaba el párrafo: no borré nada")
            return 'failed'
        self._dictated = None   # lo que se recordaba haber dictado ya no es lo que hay
        self.notify("Borrado" if done else "No había nada que borrar", toast=False)
        return True

    def _send_shortcut(self, order):
        program = everyday.foreground_program()
        keys = everyday.shortcut_for(order, program, everyday.word_language() if program == "winword.exe" else "")
        if keys is None:
            self.notify("Ese atajo aquí haría otra cosa: no lo envié")
            return 'failed'
        self._end_selection()
        for _ in range(everyday.REPEATED.get(order, 1)):
            pyautogui.hotkey(*keys)
        return True

    def _scroll(self, direction):
        self._scroller.start(direction)
        self.notify("La página anda sola: di «cancelar» para pararla", toast=False)
        return True

    def _copy_screen(self):
        everyday.copy_screen()
        self.notify("Pantalla copiada", toast=False)
        return True

    def _snap_window(self, side):
        return True if self._snapper.snap(side) else 'failed'

    def _cancel(self):
        """"cancelar" fuera de los modos que ya lo atienden: para y suelta todo lo que siga en marcha.
        Escape (eso se pide con "escape") solo lo pulsa con un menú abierto o con algo a medio arrastrar: soltarlo lo dejaría caer."""
        self._stop_draft()
        dragging = getattr(self, '_mouse_held', False)
        if dragging:
            pyautogui.press('esc')
        self._release_inputs()
        self._pending_repeat = self.pending_accent = None
        self.spell_mode = self._spelling_from_dictation = False
        self._update_tray_icon()
        closed = not dragging and open_menu.close(pyautogui.press)
        self.notify("Menú cerrado" if closed else "Cancelado", toast=False)
        return True

    def _leave(self):
        """"salir de xulia": sin esto, cerrar el programa exigía un clic."""
        self.notify("Cerrando XULIA2")
        self._say('closing')
        self.speaker.finish()
        self.stop()

    def _handle_borrar_anterior_palabra(self, match, text, normalized):
        try:
            # Select the previous word and delete it.
            pyautogui.hotkey("ctrl", "left")
            time.sleep(0.03)
            pyautogui.hotkey("ctrl", "shift", "left")
            time.sleep(0.03)
            pyautogui.press("delete")
            self.notify("Palabra anterior borrada")
            return True
        except Exception:
            return False

    def _handle_seleccionar_palabra(self, match, text, normalized):
        if self.dictation_mode:
            return self._select_dictated_word()
        try:
            pyautogui.hotkey("ctrl", "left")
            time.sleep(0.03)
            pyautogui.hotkey("ctrl", "shift", "right")
            self.notify("Palabra seleccionada")
            return True
        except Exception as exc:
            print('Error al seleccionar palabra:', exc)
            return False

    def _select_dictated_word(self):
        """La última palabra: lo que se dicte después la sustituye."""
        self._end_selection()
        done = self._words.do(voice_editing.Order('region', 'word'))
        if done == 'failed':
            self._outcome = 'failed'
        elif done == 'keys':
            self._select_with_keys('word')
            self._words.marked_with_keys()
        return done

    def _handle_seleccionar_linea(self, match, text, normalized):
        try:
            pyautogui.press("home")
            time.sleep(0.03)
            pyautogui.hotkey("shift", "end")
            self.notify("Línea seleccionada")
            return True
        except Exception as exc:
            print('Error al seleccionar línea:', exc)
            return False

    # --- Window and app helpers ---
    def _parse_number_token(self, token: str) -> int:
        if not token:
            return 0
        t = token.strip().lower()
        word_map = {
            'uno': 1, 'um': 1, 'dos': 2, 'dois': 2, 'tres': 3, 'três': 3,
            'cuatro': 4, 'quatro': 4, 'cinco': 5, 'seis': 6,
            'siete': 7, 'sete': 7, 'ocho': 8, 'oito': 8, 'nueve': 9,
            'nove': 9, 'diez': 10, 'dez': 10,
            'once': 11, 'doce': 12, 'trece': 13, 'catorce': 14, 'quince': 15,
            'dieciseis': 16, 'dieciséis': 16, 'diecisiete': 17, 'dieciocho': 18, 'diecinueve': 19,
            'veinte': 20
        }
        word_map.update(NUMEROS_PT)
        if t.isdigit():
            try:
                v = int(t)
                if 1 <= v <= 20:
                    return v
            except Exception:
                return 0
        return word_map.get(t, 0)

    def _handle_tecla_numero(self, match, text, normalized):
        """Handle 'tecla N' commands where N is 0..30 (words or digits).

        Sends the digit characters of N to the active window (e.g. '12' -> presses '1' then '2').
        """
        try:
            token = None
            if match:
                try:
                    token = match.group(1)
                except Exception:
                    token = None
            if not token:
                m = re.search(r"\b(\d{1,2})\b", normalized)
                token = m.group(1) if m else None

            if not token:
                return False

            t = token.strip().lower()
            words = {
                'cero': 0, 'zero': 0, 'uno': 1, 'um': 1, 'dos': 2, 'dois': 2,
                'tres': 3, 'três': 3, 'cuatro': 4, 'quatro': 4, 'cinco': 5,
                'seis': 6, 'siete': 7, 'sete': 7, 'ocho': 8, 'oito': 8,
                'nueve': 9, 'nove': 9, 'diez': 10, 'dez': 10, 'once': 11, 'onze': 11,
                'doce': 12, 'trece': 13, 'treze': 13, 'catorce': 14, 'catorze': 14, 'quatorze': 14,
                'quince': 15, 'quinze': 15, 'dieciseis': 16, 'dieciséis': 16,
                'dezesseis': 16, 'dezasseis': 16, 'diecisiete': 17, 'dezessete': 17,
                'dezassete': 17, 'dieciocho': 18, 'dezoito': 18, 'diecinueve': 19,
                'dezenove': 19, 'veinte': 20, 'vinte': 20,
                'vinte e um': 21, 'vinte e dois': 22, 'vinte e três': 23,
                'vinte e tres': 23, 'vinte e quatro': 24, 'vinte e cinco': 25,
                'vinte e seis': 26, 'vinte e sete': 27, 'vinte e oito': 28,
                'vinte e nove': 29, 'veintiuno': 21,
                'veintidos': 22, 'veintidós': 22, 'veintitrés': 23, 'veintitres': 23,
                'veinticuatro': 24, 'veinticinco': 25, 'veintiseis': 26, 'veintiséis': 26,
                'veintisiete': 27, 'veintiocho': 28, 'veintinueve': 29, 'trinta': 30
            }

            if t.isdigit():
                try:
                    n = int(t)
                except Exception:
                    return False
            else:
                n = words.get(t, None)
                if n is None:
                    # try to strip accents and retry
                    t2 = re.sub(r'[áéíóúÁÉÍÓÚ]', lambda m: {'á':'a','é':'e','í':'i','ó':'o','ú':'u'}[m.group(0).lower()], t)
                    n = words.get(t2, None)
            if n is None:
                return False
            if not (0 <= n <= 30):
                return False

            s = str(n)
            for ch in s:
                pyautogui.press(ch)
                time.sleep(0.02)
            self.notify(f'Tecla(s) {s} enviada(s)')
            return True
        except Exception as e:
            print('Error en _handle_tecla_numero:', e)
            traceback.print_exc()
            return False

    def _handle_solapa_numero(self, match, text, normalized):
        """Handle 'solapa N' commands sending Ctrl+N for tabs."""
        try:
            token = None
            if match:
                try:
                    token = match.group(1)
                except Exception:
                    token = None
            if not token:
                m = re.search(r"\b(\d{1,2})\b", normalized)
                token = m.group(1) if m else None
            if not token:
                return False

            t = token.strip().lower()
            words = {
                'cero': 0, 'uno': 1, 'dos': 2, 'tres': 3, 'cuatro': 4, 'cinco': 5,
                'seis': 6, 'siete': 7, 'ocho': 8, 'nueve': 9, 'diez': 10,
                'once': 11, 'doce': 12, 'trece': 13, 'catorce': 14, 'quince': 15,
                'dieciseis': 16, 'dieciséis': 16, 'diecisiete': 17, 'dieciocho': 18, 'diecinueve': 19,
                'veinte': 20, 'veintiuno': 21, 'veintidos': 22, 'veintidós': 22, 'veintitrés': 23, 'veintitres': 23,
                'veinticuatro': 24, 'veinticinco': 25, 'veintiseis': 26, 'veintiséis': 26,
                'veintisiete': 27, 'veintiocho': 28, 'veintinueve': 29, 'treinta': 30
            }
            words.update(NUMEROS_PT)
            if t.isdigit():
                try:
                    n = int(t)
                except Exception:
                    return False
            else:
                n = words.get(t, None)
                if n is None:
                    t2 = re.sub(r'[áéíóúÁÉÍÓÚ]', lambda m: {'á':'a','é':'e','í':'i','ó':'o','ú':'u'}[m.group(0).lower()], t)
                    n = words.get(t2, None)
            if n is None or not (1 <= n <= 9):
                return False

            pyautogui.hotkey('ctrl', str(n))
            self.notify(f'Solapa {n} activada (Ctrl+{n})')
            return True
        except Exception as e:
            print('Error en _handle_solapa_numero:', e)
            traceback.print_exc()
            return False

    def _activate_window_by_token(self, token: str):
        try:
            if not token:
                return False
            n = self._parse_number_token(token)
            if n <= 0:
                return False
            # For taskbar shortcuts, Windows supports Win+1..Win+9 and Win+0 for 10
            if 1 <= n <= 10:
                key = '0' if n == 10 else str(n)
                try:
                    pyautogui.hotkey('winleft', key)
                    self.notify(f'Activando ventana {n}')
                    return True
                except Exception:
                    pass
            # Fallback: try to activate the N-th top-level window using pywinauto
            try:
                desktop = Desktop(backend='uia')
                wins = desktop.windows()
                if len(wins) >= n:
                    w = wins[n-1]
                    try:
                        w.set_focus()
                    except Exception:
                        try:
                            w.wrapper_object().set_focus()
                        except Exception:
                            pass
                    self.notify(f'Activando ventana {n} (fallback)')
                    return True
            except Exception:
                pass
            self.notify(f'No se pudo activar ventana {n}')
            return False
        except Exception as e:
            print('Error en _activate_window_by_token:', e)
            traceback.print_exc()
            return False

    _SWITCH_APPS = ('siguiente_aplicacion', 'anterior_aplicacion')
    SWITCHING_SECONDS = 10      # pasado este tiempo, "siguiente aplicación" vuelve a ser ir a la última y volver
    _apps_path, _apps_until = (), 0

    def _switch_app(self, way):
        """La primera vez, Alt+Tab; dicho otra vez enseguida, sin otra orden en medio, una ventana más allá (`way`: 1 o -1)."""
        again = self._apps_path and time.monotonic() < self._apps_until
        path, target = app_switch.step(self._apps_path, way) if again else ([], None)
        self._apps_path = path or [app_switch.foreground()]
        if target is None:
            pyautogui.hotkey('alt', 'tab') if way > 0 else pyautogui.hotkey('alt', 'shift', 'tab')
        elif not app_switch.bring_to_front(target):
            pyautogui.keyDown('alt')
            try:
                pyautogui.press('tab', presses=app_switch.open_windows().index(target))
            finally:
                pyautogui.keyUp('alt')
        self._apps_until = time.monotonic() + self.SWITCHING_SECONDS
        return True

    def _maximize_window(self):
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                SW_MAXIMIZE = 3
                ctypes.windll.user32.ShowWindow(hwnd, SW_MAXIMIZE)
                self.notify('Ventana maximizada')
                return True
        except Exception as e:
            print('Error en _maximize_window:', e)
        return False

    def _minimize_window(self):
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                SW_MINIMIZE = 6
                ctypes.windll.user32.ShowWindow(hwnd, SW_MINIMIZE)
                self.notify('Ventana minimizada')
                return True
        except Exception as e:
            print('Error en _minimize_window:', e)
        return False

    def _restore_window(self):
        try:
            if self._snapper.restore():
                self.notify('Ventana en su sitio', toast=False)
                return True
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                SW_RESTORE = 9
                ctypes.windll.user32.ShowWindow(hwnd, SW_RESTORE)
                self.notify('Ventana restaurada')
                return True
        except Exception as e:
            print('Error en _restore_window:', e)
        return False

    def _close_window(self):
        try:
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            if hwnd:
                WM_CLOSE = 0x0010
                ctypes.windll.user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
                self.notify('Cerrando ventana')
                return True
        except Exception as e:
            print('Error en _close_window:', e)
        return False

    def _close_application(self):
        # Try graceful close first, fallback to Alt+F4
        try:
            if self._close_window():
                time.sleep(0.08)
                return True
            pyautogui.hotkey('alt', 'f4')
            self.notify('Cerrando aplicación')
            return True
        except Exception as e:
            print('Error en _close_application:', e)
            return False

    # --- Quick exec helpers ---
    def _exec_word(self):
        try:
            subprocess.Popen(['winword'])
            self.notify('Abriendo Word')
            return True
        except Exception:
            try:
                subprocess.Popen(['start', 'winword'], shell=True)
                self.notify('Abriendo Word (fallback)')
                return True
            except Exception as e:
                print('Error abriendo Word:', e)
                return False

    def _exec_browser(self):
        try:
            webbrowser.open('about:blank')
            self.notify('Abriendo navegador')
            return True
        except Exception as e:
            print('Error abriendo navegador:', e)
            return False

    def _exec_calc(self):
        try:
            subprocess.Popen(['calc'])
            self.notify('Abriendo calculadora')
            return True
        except Exception as e:
            print('Error abriendo calculadora:', e)
            return False

    def _exec_control_panel(self):
        try:
            subprocess.Popen(['control.exe'])
            self.notify('Abriendo Panel de control')
            return True
        except Exception as e:
            print('Error abriendo Panel de control:', e)
            return False

    def _exec_notepad(self):
        try:
            subprocess.Popen(['notepad'])
            self.notify('Abriendo Bloc de notas')
            return True
        except Exception as e:
            print('Error abriendo notepad:', e)
            return False

    def _exec_taskmgr(self):
        try:
            # Try to launch Task Manager through the Shell (Explorer) process so
            # it runs non-elevated even if this Python process is elevated.
            try:
                import win32com.client
                shell = win32com.client.Dispatch("Shell.Application")
                shell.ShellExecute('taskmgr.exe', '', '', 'open', 1)
                self.notify('Abriendo monitor de tareas')
                return True
            except Exception:
                # Fallback to a normal subprocess spawn if pywin32 is not available
                subprocess.Popen(['taskmgr'])
                self.notify('Abriendo monitor de tareas')
                return True
        except Exception as e:
            print('Error abriendo taskmgr:', e)
            return False

    def _exec_skype(self):
        try:
            subprocess.Popen(['skype'])
            self.notify('Abriendo Skype')
            return True
        except Exception as e:
            print('Error abriendo Skype:', e)
            # fallback: try browser skype web
            try:
                webbrowser.open('https://web.skype.com')
                return True
            except Exception:
                return False

    def _exec_gmail(self):
        try:
            webbrowser.open('https://mail.google.com')
            self.notify('Abriendo Gmail')
            return True
        except Exception as e:
            print('Error abriendo Gmail:', e)
            return False

    def _exec_whatsapp(self):
        try:
            webbrowser.open('https://web.whatsapp.com')
            self.notify('Abriendo WhatsApp Web')
            return True
        except Exception as e:
            print('Error abriendo WhatsApp:', e)
            return False

    def _exec_facebook(self):
        try:
            webbrowser.open('https://www.facebook.com')
            self.notify('Abriendo Facebook')
            return True
        except Exception as e:
            print('Error abriendo Facebook:', e)
            return False

    def _exec_explorer(self):
        try:
            subprocess.Popen(['explorer'])
            self.notify('Abriendo Explorador de archivos')
            return True
        except Exception as e:
            print('Error abriendo explorador:', e)
            return False

    def _click_named_button(self, normalized):
        words = re.sub(r"\b(bot[oó]n|bot[oó]es|clicar|pulsar|press|sobre)\b", "", normalized)
        words = words.strip()
        if not words:
            self.notify("No se detectó nombre de botón")
            return
        try:
            desktop = Desktop(backend="uia")
            try:
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                active = desktop.window(handle=hwnd)
            except Exception:
                try:
                    wins = desktop.windows()
                    active = wins[0] if wins else None
                except Exception:
                        active = None
                return
            # try child button first
            control = active.child_window(title_re=f".*{re.escape(words)}.*", control_type="Button")
            if control.exists(timeout=2):
                try:
                    rect = control.rectangle()
                    x = int((rect.left + rect.right) / 2)
                    y = int((rect.top + rect.bottom) / 2)
                    pyautogui.moveTo(x, y, duration=0.12)
                    self.notify(f"Ratón colocado sobre botón '{words}'")
                    return
                except Exception:
                    pass

            # fallback: search any descendant with matching title text
            try:
                descendants = active.descendants(control_type="Button")
                for d in descendants:
                    try:
                        title = d.window_text()
                        if title and re.search(re.escape(words), title, re.I):
                            rect = d.rectangle()
                            x = int((rect.left + rect.right) / 2)
                            y = int((rect.top + rect.bottom) / 2)
                            pyautogui.moveTo(x, y, duration=0.12)
                            self.notify(f"Ratón colocado sobre botón '{title}'")
                            return
                    except Exception as e:
                        print(f"Excepción iterando descendant: {e}")
                        traceback.print_exc()
                        continue
            except Exception as e:
                msg = f"Excepción al listar descendants: {e}"
                print(msg)
                traceback.print_exc()
                try:
                    self.notify(msg)
                except Exception:
                    pass
        except Exception as e:
            msg = f"Excepción al listar descendants: {e}"
            print(msg)
            traceback.print_exc()
            pass
        self.notify(f"No se encontró botón '{words}'")

    def _move_to_named_menu(self, name: str):
        # Move mouse over a menu item with the given visible text in the active window
        words = name.strip()
        if not words:
            self.notify("No se detectó nombre de menú")
            return
        try:
            desktop = Desktop(backend="uia")
            try:
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                active = desktop.window(handle=hwnd)
            except Exception:
                try:
                    wins = desktop.windows()
                    active = wins[0] if wins else None
                except Exception:
                    active = None
            if active is None:
                self.notify("No hay ventana activa")
                return

            # Search for menu items in the window descendants
            try:
                items = active.descendants(control_type="MenuItem")
            except Exception:
                items = []

            # Normalize search
            target = words.lower()
            tokens = [t for t in re.split(r"\s+", target) if t]

            # 1) Exact match (title equals target)
            for it in items:
                try:
                    title = (it.window_text() or "").strip()
                    if title and title.lower() == target:
                        rect = it.rectangle()
                        x = int((rect.left + rect.right) / 2)
                        y = int((rect.top + rect.bottom) / 2)
                        pyautogui.moveTo(x, y, duration=0.12)
                        self.notify(f"Ratón colocado sobre menú '{title}' (coincidencia exacta)")
                        return
                except Exception as e:
                    print(f"Excepción iterando menu item (exact): {e}")
                    traceback.print_exc()
                    continue

            # 2) Containing all tokens (looser match)
            if tokens:
                for it in items:
                    try:
                        title = (it.window_text() or "").strip().lower()
                        if not title:
                            continue
                        if all(tok in title for tok in tokens):
                            rect = it.rectangle()
                            x = int((rect.left + rect.right) / 2)
                            y = int((rect.top + rect.bottom) / 2)
                            pyautogui.moveTo(x, y, duration=0.12)
                            self.notify(f"Ratón colocado sobre menú '{it.window_text()}' (contiene tokens)")
                            return
                    except Exception as e:
                        print(f"Excepción iterando menu item (tokens): {e}")
                        traceback.print_exc()
                        continue

            # 3) Looser fallback: search any descendant for exact then tokens
            try:
                descendants = active.descendants()
            except Exception:
                descendants = []

            for d in descendants:
                try:
                    title_raw = d.window_text() or ""
                    title = title_raw.strip()
                    if not title:
                        continue
                    if title.lower() == target:
                        rect = d.rectangle()
                        x = int((rect.left + rect.right) / 2)
                        y = int((rect.top + rect.bottom) / 2)
                        pyautogui.moveTo(x, y, duration=0.12)
                        self.notify(f"Ratón colocado sobre elemento de menú '{title}' (coincidencia exacta)")
                        return
                except Exception:
                    continue

            if tokens:
                for d in descendants:
                    try:
                        title_raw = d.window_text() or ""
                        title = title_raw.strip().lower()
                        if not title:
                            continue
                        if all(tok in title for tok in tokens):
                            rect = d.rectangle()
                            x = int((rect.left + rect.right) / 2)
                            y = int((rect.top + rect.bottom) / 2)
                            pyautogui.moveTo(x, y, duration=0.12)
                            self.notify(f"Ratón colocado sobre elemento de menú '{d.window_text()}' (contiene tokens)")
                            return
                    except Exception:
                        continue
        except Exception as e:
            msg = f"Excepción al obtener ventana activa para menú: {e}"
            print(msg)
            traceback.print_exc()
            try:
                self.notify(msg)
            except Exception:
                pass

        self.notify(f"No se encontró menú '{words}'")

    def _open_office_tab(self, normalized):
        words = normalized
        # Quick keyboard shortcuts for common Office apps: Alt+H typically opens 'Inicio' (Home)
        try:
            desktop = Desktop(backend="uia")
            try:
                hwnd = ctypes.windll.user32.GetForegroundWindow()
                active = desktop.window(handle=hwnd)
            except Exception:
                try:
                    wins = desktop.windows()
                    active = wins[0] if wins else None
                except Exception:
                    active = None
            title = "" if active is None else active.window_text().lower()
        except Exception:
            title = ""

        # If user asked for 'inicio', prefer sending Alt+H which selects Home in Word/Excel/PowerPoint
        if re.search(r"inicio", words, re.I):
            try:
                pyautogui.hotkey("alt", "h")
                self.notify("Pestaña Inicio seleccionada (Alt+H)")
                return
            except Exception:
                # fallback to UI automation
                pass

        # Fallback: try to click a control with the tab name
        labels = [
            ("insertar", "Insertar"),
            ("dise[oñ]o|diseñar|disen[ãa]o", "Diseño"),
            ("presentaci[oó]n|apresenta[cç][ãa]o", "Presentación"),
            ("revisar|revis[ãa]o", "Revisar"),
            ("vista|visualizar|exibir", "Vista"),
            ("archivo|arquivo", "Archivo"),
            ("datos|dados", "Datos"),
            ("inicio", "Inicio"),
        ]
        for pattern, name in labels:
            if re.search(pattern, words, re.I):
                self._click_named_button(name)
                return
        self.notify("No se encontró la pestaña de cinta solicitada")

    def _handle_generic_mouse_commands(self, normalized):
        # también con la frase entera: "voy a duplicar el documento" no es un doble clic
        coords = re.findall(r"\d{2,4}", normalized) if re.match(r"(?:mover (?:rat[oó]n|mouse)|ir a)\b", normalized) else []
        if len(coords) == 2:
            self.mouse_direction = None
            pyautogui.moveTo(int(coords[0]), int(coords[1]), duration=0.2)
            self.notify("Ratón movido a {},{}".format(*coords))
            return True
        for phrase, action, done in ((r"clic(?:ar)? izquierdo", lambda: pyautogui.click(button="left"), "Clic izquierdo realizado"),
                                     (r"clic(?:ar)? derecho", lambda: pyautogui.click(button="right"), "Clic derecho realizado"),
                                     (r"duplicar|doble clic", pyautogui.doubleClick, "Doble clic realizado")):
            if re.fullmatch(rf"(?:hacer )?(?:{phrase})", normalized.strip()):
                self.mouse_direction = None
                action()
                self.notify(done)
                return True
        return False

    def show_help(self):
        """"¿Qué puedo decir?": lo que vale en el modo en que se está (help_sheet.py)."""
        if self.help_sheet is None or not self.help_sheet.show(self._panel_state().mode, self.language):
            self.notify('No se pudo mostrar la ayuda')
            return 'failed'
        return True

    def hide_help(self):
        if self.help_sheet is not None:
            self.help_sheet.hide()
        return True


def main():
    import argparse
    parser = argparse.ArgumentParser(description="XULIA2 - control por voz")
    parser.add_argument("--idioma", help="es-ES o pt-BR; solo para pruebas (si no, config.ini del usuario o idioma de Windows)")
    args = parser.parse_args()
    assistant = VoiceControlAssistant(idioma=args.idioma)
    assistant.start()


if __name__ == "__main__":
    main()
