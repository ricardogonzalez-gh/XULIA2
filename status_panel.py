"""Panel de estado de XULIA2: dónde está el usuario, qué se oyó y qué puede decir.

Quien controla el PC solo por voz necesita saber DÓNDE ESTÁ y QUÉ PUEDE DECIR sin mirar la consola.
Adaptado del panel y de la barra de dicas de la versión 1.5 de XULIA, cuyo diseño nació de pruebas con
usuarios reales (tamaños y contrastes pensados para leerse de un vistazo):

  PANEL (392 x 44 px)  micrófono, con un anillo que se mueve con la voz · lo último que se oyó entre comillas
                       (amarillo; blanco si no se entendió) · MODO · estado (escuchando / te escucho /
                       entendiendo / hecho / no entendí) · fichas (AA, SEL, ×3, acento…). Va en el hueco libre
                       de la barra de tareas (taskbar.py); el dibujo está en panel_art.py
  TARJETA DE CORREGIR  en lugar de la dica, con algo marcado al dictar o un aviso de lo que pasó (edit_card.py)
  BARRA DE DICA        tarjeta de 2-3 líneas encima del panel: cómo actuar y cómo salir. Fija si hay que saber
                       cómo volver (desactivada, en pausa…); en los demás modos sale unos segundos al entrar.

Los dos: no roban el foco, no salen en Alt+Tab y dejan pasar el clic (WS_EX_NOACTIVATE | TOOLWINDOW |
TRANSPARENT), así que nunca estorban lo que se está haciendo. Se consulta el estado del asistente cada
150 ms (no depende de que cada cambio avise). En el dictado nunca se muestra lo dictado.

Se apaga con `[general] panel = no` en %APPDATA%\\Xulia2\\config.ini.
"""
import configparser
import ctypes
import os
import time
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes

import edit_card
import panel_art
from panel_art import ALTO, AMARILLO, ANCHO, ANCHO_MINIMO, BLANCO, BORDE, CLAVE, ESCUCHANDO, FONDO, RECHAZO
from taskbar import GAP, Taskbar

# --- colores y medidas: los del panel están en panel_art ---------------------------------------
DICA_FONDO, DICA_BORDE = "#1D212B", "#3A4152"
DICA_T1, DICA_T2 = "#F2F4F8", "#9FB4D4"
MARGEN = 14                # de la esquina inferior izquierda del área de trabajo
DICA_PAD_X, DICA_PAD_Y, DICA_RADIO = 22, 12, 14

PERSISTENT_HINTS = {'inactive', 'paused', 'accent', 'no_mic'}
HINT_SECONDS = 8           # segundos de la dica al entrar en un modo; se va antes si ya se dijo algo
HINT_SECONDS_BY_MODE = {'buttons': 3, 'grid': 0}   # tapan números; la rejilla lleva su propia leyenda
LAST_SECONDS = 4         # cuánto se queda "lo último que se oyó" antes de volver al texto de reposo
POLL_MS = 150
LEVELS = 4               # tamaños del anillo de la voz: sin escalones se redibujaría en cada vuelta

# modo -> (nombre, cómo actuar, cómo salir, reposo)
TEXTS = {
    'es': {
        'command': ("COMANDO", "«mostrar comandos»: todo lo que puedes decir", "«modo dictado» para escribir · «mostrar botones» o «mostrar rejilla» para hacer clic", "puedes hablar"),
        'dictation': ("DICTADO", "Lo que digas se escribe en la ventana activa",
                      "«salir del modo dictado» para volver a los comandos", "dictando…"),
        'message': ("MENSAJE", "Lo que digas es para el mensaje", "«cancelar» para salir", "habla con calma"),
        'spell': ("DELETREAR", "Di una letra: «alicante» a, «bilbao» b, «roma» r…",
                  "«listo» para terminar · «mostrar comandos»: todas las letras", "di una letra"),
        'accent': ("ACENTO", "Di la vocal como al deletrear: «alicante» para á", "", "di la vocal"),
        'grid': ("REJILLA", "Di «casilla N» (1 a 300) para mover el cursor; «posición 1-9» afina",
                 "«cancelar» para cerrarla", "di «casilla N»"),
        'buttons': ("BOTONES", "Di el número para hacer clic (por ejemplo «doce» o «número doce»)",
                    "los números vuelven para el siguiente · «cancelar» sale", "di el número"),
        'scroll': ("DESPLAZANDO", "La página se desplaza sola", "«parar desplazamiento» para pararla", "di «parar desplazamiento»"),
        'no_mic': ("SIN MICRÓFONO", "No te oigo: el micrófono no responde", "Lo intento de nuevo sin que hagas nada", "no te oigo"),
        'inactive': ("DORMIDA", "No ejecuto comandos", "Di «xulia despertar» para volver", "di «xulia despertar»"),
        'paused': ("EN PAUSA", "Silencio temporal", "Después quedará dormida: di «xulia despertar»", "en pausa"),
        'listening': "escuchando", 'done': "hecho", 'refused': "no entendí", 'repeat': "no entendí: repite", 'failed': "no se pudo", 'dictating': "dictando", 'mouse': "RATÓN",
        'not_found': "no lo encuentro", 'several': "hay varios: di «mostrar botones»", 'no_buttons': "nada que numerar", 'offline': "sin internet",
        'not_written': "no se hizo: repite",
        'hearing': "te escucho", 'thinking': "entendiendo", 'wait': "un momento…",
        'inactive_state': "no obedezco", 'no_mic_state': "reintentando", 'paused_state': "en pausa",
    },
    'pt': {
        'command': ("COMANDO", "«mostrar comandos»: tudo o que você pode dizer", "«modo ditado» para escrever · «mostrar botões» ou «grade» para clicar", "pode falar"),
        'dictation': ("DITADO", "O que você disser é escrito na janela ativa",
                      "«sair do ditado» para voltar aos comandos", "ditando…"),
        'message': ("MENSAGEM", "O que você disser é para a mensagem", "«cancelar» para sair", "fale com calma"),
        'spell': ("SOLETRAR", "Diga uma letra: «alfa» a, «bravo» b, «romeu» r…",
                  "«pronto» para terminar · «mostrar comandos»: todas as letras", "diga uma letra"),
        'accent': ("ACENTO", "Diga a vogal como ao soletrar: «alfa» para á", "", "diga a vogal"),
        'grid': ("GRADE", "Diga «célula N» (1 a 300) para mover o cursor; «posição 1-9» ajusta",
                 "«cancelar» para fechá-la", "diga «célula N»"),
        'buttons': ("BOTÕES", "Diga o número para clicar (por exemplo «doze» ou «número doze»)",
                    "os números voltam para o próximo · «cancelar» sai", "diga o número"),
        'scroll': ("ROLANDO", "A página está rolando sozinha", "«parar rolagem» para parar", "diga «parar rolagem»"),
        'no_mic': ("SEM MICROFONE", "Não ouço você: o microfone não responde", "Tento de novo sem você fazer nada", "não ouço você"),
        'inactive': ("DORMINDO", "Não executo comandos", "Diga «xulia acordar» para voltar", "diga «xulia acordar»"),
        'paused': ("EM PAUSA", "Silêncio temporário", "Depois fica dormindo: diga «xulia acordar»", "em pausa"),
        'listening': "ouvindo", 'done': "feito", 'refused': "não entendi", 'repeat': "não entendi: repita", 'failed': "não consegui", 'dictating': "ditando", 'mouse': "MOUSE",
        'not_found': "não achei", 'several': "há vários: diga «mostrar botões»", 'no_buttons': "nada para numerar", 'offline': "sem internet",
        'not_written': "não foi feito: repita",
        'hearing': "ouvindo você", 'thinking': "entendendo", 'wait': "um instante…",
        'inactive_state': "não obedeço", 'no_mic_state': "tentando de novo", 'paused_state': "em pausa",
    },
}
MODES = ('command', 'message', 'dictation', 'spell', 'accent', 'grid', 'buttons', 'scroll', 'inactive', 'paused', 'no_mic')
DEAF = ('inactive', 'paused', 'no_mic')      # el micrófono sale tachado
FAILURES = ('refused', 'failed', 'not_found', 'several', 'no_buttons')

_GWL_EXSTYLE = -20
_WS_EX_LAYERED, _WS_EX_TRANSPARENT, _WS_EX_TOOLWINDOW, _WS_EX_NOACTIVATE = 0x00080000, 0x00000020, 0x00000080, 0x08000000
_GA_ROOT, _HWND_TOPMOST, _SWP_NOSIZE_NOMOVE_NOACTIVATE = 2, -1, 0x0001 | 0x0002 | 0x0010
NO_FOCUS_STYLE = _WS_EX_LAYERED | _WS_EX_TRANSPARENT | _WS_EX_TOOLWINDOW | _WS_EX_NOACTIVATE


# --- lógica pura (probada sin ventanas) -------------------------------------------------------

def panel_enabled():
    """True salvo que %APPDATA%\\Xulia2\\config.ini diga `[general] panel = no`."""
    try:
        cfg = configparser.ConfigParser()
        cfg.read(os.path.join(os.environ.get('APPDATA') or os.path.expanduser('~'), 'Xulia2', 'config.ini'),
                 encoding='utf-8')
        return cfg.get('general', 'panel', fallback='si').strip().lower() not in ('no', 'off', '0', 'false')
    except Exception:
        return True


def mode_from_state(active, paused, grid, buttons, dictation, spell, accent, scroll=False, no_mic=False, message=False):
    """Modo que debe mostrar el panel; la prioridad es de arriba abajo."""
    if no_mic:
        return 'no_mic'
    if not active:
        return 'paused' if paused else 'inactive'
    if message:
        return 'message'
    if grid:
        return 'grid'
    if buttons:
        return 'buttons'
    if dictation:
        return 'dictation'
    if spell:
        return 'spell'
    if accent:
        return 'accent'
    if scroll:
        return 'scroll'
    return 'command'


def texts_for(language):
    """Textos del idioma ('pt-BR' -> pt); cualquier otro usa español."""
    return TEXTS['pt'] if (language or '').lower().startswith('pt') else TEXTS['es']


def signal_for(mode, verdict):
    """Señal del panel: 'listening' (verde), 'alert' (amarillo) o 'error' (rojo)."""
    if mode in ('inactive', 'no_mic') or verdict in FAILURES:
        return 'error'
    if mode in ('paused', 'accent'):
        return 'alert'
    return 'listening'


def signal_color(signal):
    return {'listening': ESCUCHANDO, 'alert': AMARILLO, 'error': RECHAZO}[signal]


def hint_visible(mode, seconds_in_mode, spoke_since):
    """¿Se muestra la dica? Fija en los modos que la piden; en los demás, unos segundos o hasta el primer comando."""
    if mode in PERSISTENT_HINTS:
        return True
    return seconds_in_mode < HINT_SECONDS_BY_MODE.get(mode, HINT_SECONDS) and not spoke_since


def main_line(heard, rest, dictating):
    """(texto, entre_comillas) de la línea de arriba: lo oído (amarillo, entre comillas) o el texto de
    reposo (blanco). Dictando nunca se muestra lo dictado: se muestra el reposo."""
    if heard and not dictating:
        return heard, True
    return rest, False


def accent_glyph(kind):
    return {'acento': '´', 'grave': '`', 'circunflejo': '^', 'dieresis': '¨', 'tilde': '~'}.get(kind, '´')


def _apply_no_focus_style(window):
    """Quita el foco, el Alt+Tab y el clic a la ventana. Devuelve el identificador de la ventana."""
    user32 = ctypes.windll.user32
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindowLongW.restype = ctypes.c_long
    user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowLongW.restype = ctypes.c_long
    user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]
    hwnd = user32.GetAncestor(window.winfo_id(), _GA_ROOT) or window.winfo_id()
    style = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE)
    user32.SetWindowLongW(hwnd, _GWL_EXSTYLE, style | NO_FOCUS_STYLE)
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    return hwnd


def _work_area():
    """(izquierda, arriba, derecha, abajo) del área sin la barra de tareas, en el monitor principal."""
    rect = wintypes.RECT()
    if ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0):  # SPI_GETWORKAREA
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)


def _family():
    """Montserrat (la fuente de la 1.5) si está instalada, o una de respaldo."""
    installed = {name.lower(): name for name in tkfont.families()}
    for candidate in ("Montserrat", "Poppins", "Segoe UI Semibold", "Segoe UI"):
        if candidate.lower() in installed:
            return installed[candidate.lower()]
    return "Segoe UI"


def _round_rect(canvas, x0, y0, x1, y1, r, **kw):
    pts = [x0 + r, y0, x1 - r, y0, x1, y0, x1, y0 + r, x1, y1 - r, x1, y1, x1 - r, y1, x0 + r, y1, x0, y1,
           x0, y1 - r, x0, y0 + r, x0, y0]
    return canvas.create_polygon(pts, smooth=True, **kw)


def card_place(size, spot, panel_x, panel_y, area, gap):
    """(x, y) de la tarjeta: encima del panel, sin salirse y sin tapar `spot`, lo que está marcado."""
    left, top, right, _ = area
    x, y = max(left + gap, min(panel_x, right - size[0] - gap)), max(top, panel_y - size[1] - gap)
    if spot and spot[0] < x + size[0] and x < spot[0] + spot[2] and spot[1] < y + size[1] + gap and y - gap < spot[1] + spot[3]:
        y = top + gap
        if spot[1] < y + size[1] + gap and y - gap < spot[1] + spot[3]:    # ventana baja: a un lado
            x = right - size[0] - gap if spot[0] + spot[2] / 2 < (left + right) / 2 else left + gap
    return x, y


class PanelState:
    """Lo que el panel muestra; lo arma XULIA2 (`_panel_state`)."""

    def __init__(self, mode='command', language='es', heard='', heard_time=0.0, verdict=None, chips=None,
                 listening=(None, 0.0), offline=False, notice=(), card=None):
        self.mode, self.language, self.heard, self.heard_time, self.verdict = mode, language, heard, heard_time, verdict
        self.notice = tuple(notice)   # líneas que ocupan la barra de dica mientras duren (la IA pregunta o sugiere)
        self.card = card        # edit_card.Card: lo marcado al dictar, o qué pasó con la última orden
        self.chips = chips or []   # [(texto, relleno, color)] por orden de importancia
        # (None | 'hearing' | 'thinking', nivel de la voz 0-1): que se vea que la voz llegó, para no repetir
        self.voice, level = listening if mode not in DEAF else (None, 0.0)
        self.offline = offline
        self.level = round(level * LEVELS) / LEVELS if self.voice == 'hearing' else 0.0

    def fresh(self, now):
        """¿Aún se muestra lo último? Sin texto, solo si hay que decir que algo salió mal."""
        return (bool(self.heard) or self.verdict in FAILURES) and (now - self.heard_time) < LAST_SECONDS

    def key(self, now):
        fresh = self.fresh(now)
        return (self.mode, texts_for(self.language) is TEXTS['pt'], self.heard if fresh else '',
                self.verdict if fresh else None, tuple(self.chips), self.voice, self.level, self.offline, self.notice, self.card)


class _Card:
    """Una ventana-tarjeta sin foco ni clic (el panel y la barra de dica)."""

    def __init__(self, root):
        self.win = tk.Toplevel(root)
        self.win.withdraw()
        self.win.overrideredirect(True)
        self.win.attributes('-topmost', True)
        self.win.configure(background=CLAVE)
        self.win.attributes('-transparentcolor', CLAVE)
        self.canvas = tk.Canvas(self.win, bg=CLAVE, highlightthickness=0)
        self.canvas.pack(fill='both', expand=True)
        self.win.update_idletasks()
        self.hwnd = _apply_no_focus_style(self.win)

    def place(self, x, y, width, height):
        self.win.geometry(f"{width}x{height}+{x}+{y}")
        self.canvas.configure(width=width, height=height)
        self.win.deiconify()

    def hide(self):
        self.win.withdraw()

    def raise_on_top(self):
        if self.hwnd and self.win.state() != 'withdrawn':
            ctypes.windll.user32.SetWindowPos(self.hwnd, wintypes.HWND(_HWND_TOPMOST), 0, 0, 0, 0,
                                              _SWP_NOSIZE_NOMOVE_NOACTIVATE)

    def destroy(self):
        try:
            self.win.destroy()
        except Exception:
            pass


class StatusPanel:
    """Panel + barra de dica. `start()` se ejecuta en el hilo de Tk (por la cola `_tk_queue`).

    state_getter() -> PanelState
    """

    def __init__(self, root_getter, state_getter):
        self._root_getter = root_getter
        self._state_getter = state_getter
        self.window = None          # el panel
        self.hwnd = None
        self._panel = self._hint = None
        self._taskbar = Taskbar()
        self._picture = self._card_picture = None        # Tk no guarda la imagen: sin esta referencia desaparece
        self._shown = None
        self._mode_since = 0.0
        self._last_mode = None
        self._family = "Segoe UI"
        self._fonts = {}
        self._scale = 1.0           # escala de Windows (1,25 = 125 %): todo se dibuja en px de 96 ppp y se amplía

    # --- ciclo de vida ---
    def start(self):
        root = self._root_getter()
        if root is None or self._panel is not None:
            return
        panel_art.load_font()
        self._family = _family()
        self._scale = max(1.0, root.winfo_fpixels('1i') / 96.0)
        self._panel, self._hint = _Card(root), _Card(root)
        self.window, self.hwnd = self._panel.win, self._panel.hwnd
        self._tick()

    def stop(self):
        for card in (self._panel, self._hint):
            if card is not None:
                card.destroy()
        self._panel = self._hint = self.window = None

    def _font(self, px, bold):
        key = (px, bold)
        if key not in self._fonts:
            self._fonts[key] = tkfont.Font(family=self._family, size=-round(px * self._scale), weight='bold' if bold else 'normal')
        return self._fonts[key]

    def _measure(self, font):
        """Ancho de un texto en px de 96 ppp."""
        return lambda text: font.measure(text) / self._scale

    def _px(self, value):
        return round(value * self._scale)

    # --- bucle de consulta ---
    def _tick(self):
        if self._panel is None:
            return
        try:
            state = self._state_getter()
            now = time.time()
            if state.mode != self._last_mode:
                self._last_mode, self._mode_since = state.mode, now
            show_hint = hint_visible(state.mode, now - self._mode_since, state.heard_time > self._mode_since + 0.5)
            spot = self._place()
            key = state.key(now) + (show_hint, spot, _work_area())
            if key != self._shown:
                self._render(state, now, show_hint, spot)
                self._shown = key   # después: si el dibujo falla, se repite en la vuelta siguiente
            self._panel.raise_on_top()
            self._hint.raise_on_top()
        except Exception as exc:
            print('Error en el panel de estado:', exc)
        finally:
            if self._panel is not None:
                self._panel.win.after(POLL_MS, self._tick)

    def _place(self):
        """(x, y, ancho) en píxeles de pantalla: en la barra de tareas o, si no cabe, flotando encima."""
        spot = self._taskbar.place(self._px(ANCHO), self._px(ANCHO_MINIMO), self._px(ALTO), self._px(GAP))
        if spot:
            return spot
        left, _, _, bottom = _work_area()
        return left + self._px(MARGEN), bottom - self._px(ALTO + 10), self._px(ANCHO)

    # --- dibujo ---
    def _render(self, state, now, show_hint, spot):
        t = texts_for(state.language)
        name, how, leave, rest = t[state.mode]
        fresh = state.fresh(now)
        heard = state.heard if fresh else ''
        verdict = state.verdict if fresh else None
        if fresh and not heard:
            # también dictando: ahí perder una frase es perder texto
            rest = t['repeat'] if verdict == 'refused' else t['not_written']
        x, y, width = spot
        image = self._draw_panel(t, state, name, rest, heard, verdict, width)
        self._picture = tk.PhotoImage(master=self._panel.win, data=panel_art.for_window(image))
        self._panel.canvas.delete('all')
        self._panel.canvas.create_image(0, 0, image=self._picture, anchor='nw')
        self._panel.place(x, y, width, self._px(ALTO))
        lines = list(state.notice) or ([s for s in (how, leave) if s] if show_hint else [])
        if state.card and not state.notice:
            self._draw_card(state.card, x, y)
        elif lines:
            left, _, right, bottom = _work_area()
            self._draw_hint(lines, x, min(y, bottom), right - left)
        else:
            self._hint.hide()

    def _draw_panel(self, t, state, name, rest, heard, verdict, width):
        signal, asleep = signal_for(state.mode, verdict), state.mode in DEAF
        thinking = state.voice == 'thinking'
        text, quoted = main_line('' if thinking else heard, t['wait'] if thinking else rest, state.mode == 'dictation')
        if asleep:
            status = t[state.mode + '_state']
        elif state.voice:
            status = t[state.voice]
        elif verdict:
            status = t[verdict]
        elif state.offline:
            status = t['offline']
        else:
            status = t['dictating' if state.mode == 'dictation' else 'listening']
        color = RECHAZO if asleep else ESCUCHANDO if state.voice else signal_color(signal)
        return panel_art.draw(name, "“" + text + "”" if quoted else text, status, color,
                              AMARILLO if quoted and verdict not in FAILURES else BLANCO,
                              dot=AMARILLO if thinking or status == t['offline'] else None, chips=state.chips, level=state.level, asleep=asleep,
                              alert=asleep or signal == 'alert', width=width / self._scale, scale=self._scale)

    def _draw_card(self, card, panel_x, panel_y):
        """Encima del panel o, si taparía la palabra marcada, arriba del todo."""
        left, top, right, bottom = _work_area()
        image = edit_card.draw(card, (right - left) / self._scale - 2 * MARGEN, self._scale)
        self._card_picture = tk.PhotoImage(master=self._hint.win, data=panel_art.for_window(image))
        self._hint.canvas.delete('all')
        self._hint.canvas.create_image(0, 0, image=self._card_picture, anchor='nw')
        self._hint.place(*card_place(image.size, card.spot, panel_x, min(panel_y, bottom), (left, top, right, bottom), self._px(8)), *image.size)

    def _draw_hint(self, lines, panel_x, panel_y, screen_width):
        card = self._hint
        c = card.canvas
        fonts = self._font(18, True), self._font(15, False)   # 13,5 pt y 11,5 pt de la 1.5, en píxeles
        pad_x, pad_y, gap = self._px(DICA_PAD_X), self._px(DICA_PAD_Y), self._px(4)
        left, top, _, _ = _work_area()
        room = panel_y - top - self._px(8)
        # si no cabe en un tercio de la pantalla sigue en otro renglón: el final suele decir cómo salir. Un correo largo
        # ocupa lo que haga falta: hay que poder leerlo entero antes de decir que sí
        for part in (3, 2, 1):
            c.delete('all')
            max_text = max(self._px(280), screen_width // part - self._px(2 * MARGEN) - 2 * pad_x)
            y, width = pad_y, 0
            for i, line in enumerate(lines):
                item = c.create_text(pad_x, y, text=line, width=max_text, fill=DICA_T1 if i == 0 or i < len(lines) - 1 else DICA_T2,
                                     font=fonts[min(i, 1)], anchor='nw')
                _, _, right, bottom = c.bbox(item)
                y, width = bottom + gap, max(width, right + pad_x)
            height = y - gap + pad_y
            if height <= room:
                break
        c.tag_lower(_round_rect(c, 0, 0, width - 1, height - 1, self._px(DICA_RADIO), fill=DICA_FONDO, outline=DICA_BORDE))
        card.place(max(left, min(panel_x, left + screen_width - width - self._px(MARGEN))), panel_y - height - self._px(8), width, height)
