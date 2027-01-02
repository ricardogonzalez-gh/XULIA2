"""Borrar palabras, líneas y párrafos: "borrar tres palabras", "borrar línea", "suprimir párrafo".

Adaptado de la versión 1.5. Quien dicta no ve venir un borrado de más, así que primero se LEE el texto que rodea el
cursor (UI Automation) y se pulsa el número exacto de teclas:
  - contando en el texto, entre dos palabras siempre queda un espacio y no se cruza un salto de línea sin querer;
  - el salto de una línea solo se quita si la línea quedó vacía de verdad. En un párrafo que la pantalla partió en
    varias líneas no hay salto que quitar, y otra tecla más se comería una letra de la línea de arriba;
  - "borrar" va hacia atrás y "suprimir" hacia delante.
"apaga a palavra casa": la palabra se busca en el texto leído (la más cercana al cursor), se selecciona y solo se toca si lo
que quedó seleccionado es justo eso.
Donde no se puede leer se usan las teclas de palabra y línea del propio programa; los párrafos no se tocan.
"""
import ctypes
import re
import time
import unicodedata
from ctypes import wintypes

import numbered_buttons as nb

MAX_WORDS, MAX_LINES, MAX_PARAGRAPHS = 20, 10, 3   # lo que se borra con una sola frase
SETTLE_SECONDS = 0.6                               # el programa recibe las teclas más tarde
_TEXT_PATTERN, _CHARACTER, _LINE, _PARAGRAPH = 10014, 0, 3, 4
_START, _END = 0, 1
_NEAR = 4000                     # caracteres que se miran a cada lado del cursor


# --- cuentas sobre el texto (sin tocar nada) ---------------------------------------------------

def _word_presses(text, count, rules):
    total = 0
    for _ in range(count):
        found = next(filter(None, (rule(text) for rule in rules)), None)
        if not found:
            break
        total += len(found[0])
        text = text[:found.start()] + text[found.end():]
    return total


def chars_back(before, count):
    """Teclas de borrar hacia atrás para `count` palabras, con la puntuación y los espacios que llevan detrás.
    Solo pasa a la línea de arriba si el cursor está al principio de la suya."""
    rules = (r"\w+[^\w\n]*\Z", r"[^\w\n]+\Z", r"\w+\W*\Z", r"\W\Z")
    return _word_presses(before[-_NEAR:], count, [re.compile(rule).search for rule in rules])


def chars_ahead(before, after, count):
    """Lo mismo hacia delante. El espacio de detrás se queda si delante hay una letra: "uno| dos tres" es "uno tres"."""
    space = "" if re.search(r"\w\Z", before[-1:]) else r"[^\w\n]*"
    rules = (r"[^\w\n]*\w+" + space, r"[^\w\n]+(?=\n|\Z)", r"\W*\w+" + space, r"\W")
    return _word_presses(after[:_NEAR], count, [re.compile(rule).match for rule in rules])


def current_line(before, after):
    """(lo que hay antes de la línea del cursor, la línea, lo que hay después), con los saltos en los extremos."""
    start = before.rfind("\n") + 1
    end = after.find("\n") if "\n" in after else len(after)
    return before[:start], before[start:] + after[:end], after[end:]


def _fold(text):
    """Sin mayúsculas ni acentos, letra por letra: las posiciones son las mismas."""
    return "".join((unicodedata.normalize("NFD", c)[0].lower() or c)[0] for c in text)


def nearest(text, cursor, phrase):
    """(principio, fin) de la palabra o frase dicha, entera, más cercana al cursor; None si no está."""
    words = [re.escape(word) for word in re.findall(r"\w+(?:[-'’.]\w+)*", _fold(phrase))]
    if not words:
        return None
    found = [match.span() for match in re.finditer(r"(?<!\w)" + r"[^\w\n]+".join(words) + r"(?!\w)", _fold(text))]
    # a la misma distancia, la de antes: suele ser lo que se acaba de dictar
    return min(found, key=lambda span: (max(cursor - span[1], span[0] - cursor, 0), span[0] >= cursor), default=None)


def snippet(text, start, end, around=25):
    """«…na minha [casa] tem…»: lo que hay a los lados, para ver cuál es."""
    left, right = text[:start].rpartition("\n")[2], text[end:].partition("\n")[0]
    return (("…" + left[-around:] if len(left) > around else left) + "[" + text[start:end] + "]" +
            (right[:around] + "…" if len(right) > around else right))


# --- lo que hay alrededor del cursor ------------------------------------------------------------

def in_google_docs():
    """Google Docs dibuja el documento: lo que se lee allí es un campo oculto, siempre vacío."""
    user32 = ctypes.windll.user32
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(wintypes.HWND(user32.GetForegroundWindow()), title, 512)
    return bool(re.search(r"google docs|documentos (?:de )?google", title.value, re.I))


class Document:
    """El campo de texto con el foco."""
    def __init__(self, element=None):
        self._uc, uia = nb.load_uia()
        self._element = element or uia.GetFocusedElement()

    def _pattern(self):
        pattern = self._element.GetCurrentPattern(_TEXT_PATTERN)
        return pattern.QueryInterface(self._uc.IUIAutomationTextPattern) if pattern else None

    def _selection(self, pattern):
        ranges = pattern.GetSelection()
        return ranges.GetElement(0) if ranges and ranges.Length else None

    @staticmethod
    def _text(text_range):
        return (text_range.GetText(-1) or "").replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n")

    def sides(self):
        """(antes del cursor, seleccionado, después) o None si aquí no se puede leer."""
        try:
            pattern = self._pattern()
            selection = self._selection(pattern) if pattern else None
            if selection is None:
                return None
            before, after = pattern.DocumentRange.Clone(), pattern.DocumentRange.Clone()
            before.MoveEndpointByRange(_END, selection, _START)
            after.MoveEndpointByRange(_START, selection, _END)
            return self._text(before), self._text(selection), self._text(after)
        except Exception as exc:
            print(f"Texto: no pude leer alrededor del cursor ({type(exc).__name__})")
            return None

    def chosen(self, most):
        """Lo seleccionado, hasta `most` letras (-1, todo); None si aquí no se puede leer."""
        pattern = self._pattern()
        selection = self._selection(pattern) if pattern else None
        return None if selection is None else selection.GetText(most) or ""

    def before(self, count):
        """Los últimos `count` caracteres antes del cursor (o de lo seleccionado); None si aquí no se puede leer."""
        pattern = self._pattern()
        selection = self._selection(pattern) if pattern else None
        if selection is None:
            return None
        text_range = selection.Clone()
        text_range.MoveEndpointByRange(_END, selection, _START)
        text_range.MoveEndpointByUnit(_START, _CHARACTER, -count)
        start = pattern.DocumentRange
        if text_range.CompareEndpoints(_START, start, _START) < 0:   # en una página se sale del campo hacia arriba
            text_range.MoveEndpointByRange(_START, start, _START)
        text = self._text(text_range)
        if text and not text.endswith("\n"):   # en un editor web, el salto de una línea aún vacía cuenta como posterior al cursor
            line = selection.Clone()
            line.ExpandToEnclosingUnit(_LINE)
            if line.CompareEndpoints(_START, selection, _START) == 0 and self._text(line).startswith("\n"):
                text += "\n"
        return text

    def select(self, text, start, end):
        """Pide seleccionar text[start:end]; `text` es todo el campo. False si no lo encuentra."""
        try:
            wanted, rest = text[start:end], self._pattern().DocumentRange.Clone()
            position = -1
            while position < start:      # la misma palabra puede salir antes: se llega a ella contando
                position = text.find(wanted, 0 if position < 0 else position + len(wanted))
                found = rest.FindText(wanted, False, False)
                if position < 0 or not found:
                    return False
                rest.MoveEndpointByRange(_START, found, _END)
            if position != start:
                return False
            found.Select()
            return True
        except Exception as exc:
            print(f"Texto: no pude seleccionar ({type(exc).__name__})")
            return False

    def put_cursor(self, before=None, after=None):
        """El cursor justo detrás de `before` o justo delante de `after`; si no cuadra, se queda donde está."""
        try:
            place = self._pattern().DocumentRange.Clone()
            edge, other, text = (_END, _START, before) if after is None else (_START, _END, after)
            place.MoveEndpointByRange(edge, place, other)
            if text:
                place.MoveEndpointByUnit(edge, _CHARACTER, len(text) if after is None else -len(text))
            if self._text(place) != text:
                return False
            place.MoveEndpointByRange(other, place, edge)
            place.Select()
            return True
        except Exception as exc:
            print(f"Texto: no pude devolver el cursor ({type(exc).__name__})")
            return False

    def select_paragraph(self, next_one=False):
        """Pide seleccionar el párrafo del cursor (o el siguiente). Su texto; "" si no hay; None si no se puede."""
        try:
            pattern = self._pattern()
            paragraph = self._selection(pattern) if pattern else None
            if paragraph is None:
                return None
            paragraph = paragraph.Clone()
            paragraph.ExpandToEnclosingUnit(_PARAGRAPH)
            if next_one and not paragraph.Move(_PARAGRAPH, 1):
                return ""
            field = pattern.DocumentRange   # el último párrafo de un campo web se extiende por el resto de la página
            if paragraph.CompareEndpoints(_START, field, _END) >= 0 and next_one:
                return ""
            if paragraph.CompareEndpoints(_END, field, _END) > 0:
                paragraph.MoveEndpointByRange(_END, field, _END)
            text = self._text(paragraph)
            if not text:
                return ""
            paragraph.Select()
            return text
        except Exception as exc:
            print(f"Texto: no pude seleccionar el párrafo ({type(exc).__name__})")
            return None


class TextEditor:
    """`keys` es pyautogui (press, hotkey). Cada orden devuelve cuántas unidades borró; None = aquí no se puede."""
    def __init__(self, keys, document=Document, google_docs=in_google_docs, sleep=time.sleep):
        self._keys, self._document, self._google_docs, self._sleep = keys, document, google_docs, sleep

    def _open(self):
        if self._google_docs():
            return None
        try:
            return self._document()
        except Exception as exc:
            print(f"Texto: sin campo de texto ({type(exc).__name__})")
            return None

    def _wait(self, document, done):
        """(antes, seleccionado, después) cuando el programa ya procesó las teclas; None si no llega."""
        limit = time.monotonic() + SETTLE_SECONDS
        last = None
        while time.monotonic() < limit:
            self._sleep(0.03)
            sides = document.sides()
            if sides is None:
                return None
            if sides == last and done(sides):
                return sides
            last = sides
        return None

    def _settled(self, document, previous):
        return self._wait(document, lambda sides: sides != previous and not sides[1])

    def _selected(self, document):
        return self._wait(document, lambda sides: sides[1]) or ("", "", "")

    def _join_empty_line(self, above, below):
        """La línea quedó vacía: quita su salto, el de arriba o, en la primera línea, el de abajo."""
        if above or below:
            self._keys.press("backspace" if above else "delete")

    def find(self, phrase):
        """El trozo donde está, sin tocar nada; "" si no está; None si aquí no se puede leer."""
        document = self._open()
        sides = document.sides() if document else None
        if not sides or not any(sides):
            return None
        text = "".join(sides)
        span = nearest(text, len(sides[0] + sides[1]), phrase)
        return snippet(text, *span) if span else ""

    def phrase(self, action, phrase, new="", paste=None, seen=None):
        """'delete', 'select' o 'replace' la palabra o frase dicha. `seen` es el trozo que vio la persona: si ya no es ese,
        no se toca. True; False si no se pudo; "" si no está; None si aquí no se puede leer."""
        document = self._open()
        sides = document.sides() if document else None
        if not sides or not any(sides):
            return None
        text, cursor = "".join(sides), len(sides[0] + sides[1])
        span = nearest(text, cursor, phrase)
        if not span:
            return ""
        start, end = span
        if seen is not None and snippet(text, start, end) != seen:
            return False
        target = (text[:start], text[start:end], text[end:])
        if not document.select(text, start, end) or not self._wait(document, lambda now: now == target):
            return False
        if action == "select":
            return True
        if action == "replace":
            if text[start].isupper():
                new = new[:1].upper() + new[1:]
            paste(new)
        else:
            self._keys.press("backspace")
        now = self._settled(document, target)
        if now and action == "delete":       # el espacio que sobra; Word a veces ya lo quitó
            before, _, after = now
            extra = ("backspace" if before.endswith(" ") and re.match(r"[\s.,;:!?)]|\Z", after) else
                     "delete" if after.startswith(" ") and before[-1:] in ("", "\n") else None)
            if extra:
                self._keys.press(extra)
                now = self._settled(document, now)
        if now:                              # quien dicta sigue escribiendo donde estaba
            if end <= cursor:
                document.put_cursor(after=text[cursor:])
            elif start >= cursor:
                document.put_cursor(before=text[:cursor])
        return bool(now)

    def words(self, count, ahead=False):
        count = min(count, MAX_WORDS)
        document = self._open()
        sides = document.sides() if document else None
        if sides and sides[1]:
            self._keys.press("backspace")   # hay algo seleccionado: es eso lo que se quiere borrar
            self._settled(document, sides)
            return 1
        if sides:
            presses = chars_ahead(sides[0], sides[2], count) if ahead else chars_back(sides[0], count)
            if presses:
                self._keys.press("delete" if ahead else "backspace", presses=presses)
                self._settled(document, sides)   # la orden siguiente ha de leer el texto ya cambiado
            return count if presses else 0
        for _ in range(count):
            self._keys.hotkey("ctrl", "shift", "right" if ahead else "left")
        self._keys.press("delete" if ahead else "backspace")
        return count

    def lines(self, count, ahead=False):
        count = min(count, MAX_LINES)
        if ahead:
            for _ in range(count):
                # en la última línea no queda nada seleccionado ni nada delante: Suprimir no hace nada
                self._keys.press("end")
                self._keys.hotkey("shift", "down")
                self._keys.hotkey("shift", "end")
                self._keys.press("delete")
            return count
        document = self._open()
        for done in range(count):
            sides = document.sides() if document else None
            if sides:
                above, line, below = current_line(sides[0], sides[1] + sides[2])
                if not line:
                    if not above and not below:
                        return done
                    self._join_empty_line(above, below)
                    self._settled(document, sides)
                    continue
            self._keys.press("home")
            self._keys.hotkey("shift", "end")
            selected = self._selected(document)[1] if sides else ""
            self._keys.press("backspace")   # nunca Suprimir: sin nada seleccionado subiría la línea de abajo
            if selected.endswith("\n"):
                if above:                   # RichEdit también selecciona el salto: se vuelve a la línea de arriba
                    self._keys.press("left")
            elif selected and selected == line:
                self._join_empty_line(above, below)
            if sides:
                self._settled(document, sides)
        return count

    def paragraphs(self, count, ahead=False):
        count = min(count, MAX_PARAGRAPHS)
        if self._google_docs():
            if ahead:
                return None
            for _ in range(count):
                self._keys.hotkey("ctrl", "down")   # al siguiente y de vuelta: así vale desde cualquier punto del párrafo
                self._keys.hotkey("ctrl", "up")
                self._keys.hotkey("ctrl", "shift", "down")
                self._keys.press("backspace")
            return count
        document = self._open()
        done = 0
        while document and done < count:
            text = document.select_paragraph(next_one=ahead)
            if text is None:
                return done or None
            if not text:
                break
            before, selected, after = self._selected(document)
            if not selected:
                return done or None
            self._keys.press("backspace")
            done += 1
            if not text.endswith("\n"):       # el último párrafo: su salto es el de arriba
                self._join_empty_line(before, after)
            elif ahead:
                self._keys.press("left")      # de vuelta al final del párrafo donde se estaba
            self._settled(document, (before, selected, after))
        return done if document else None
