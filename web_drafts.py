"""Deja escrito un mensaje de WhatsApp Web o un correo de Gmail a una persona dicha por su nombre. NUNCA lo envía.

Lee la página por UI Automation: busca a la persona, abre su conversación SOLO si hay una que responda a ese nombre, comprueba que
es la suya y pega el texto. Aquí no se pulsa Intro en ningún momento: en un chat enviaría.
Si hay varias personas con ese nombre deja la lista a la vista, y cuando la persona elige una, sigue.
"""
import collections
import difflib
import re
import time
import webbrowser
from urllib.parse import urlencode

import numbered_buttons as nb
from comun import sin_acentos

OPENING, RESULTS, CHOOSING = 25, 6, 60      # s: abrir la página, salir los resultados, elegir a la persona
_EDIT, _COMBO = 50004, 50003
_SEARCH = re.compile(r"pesquisar|buscar|search", re.I)
_MESSAGE = re.compile(r"^(?:digite|escrib|type)", re.I)
_TO = re.compile(r"destinat|recipients", re.I)
_WHEN = re.compile(r"\s+(?:\d{1,2}:\d{2}(?:\s*[ap]\.?\s?m\.?)?|\d{1,2}/\d{1,2}/\d{2,4}|ontem|ayer|yesterday|hoje|hoy|today|"
                   r"(?:segunda|ter[çc]a|quarta|quinta|sexta)-feira|s[áa]bado|domingo|lunes|martes|mi[ée]rcoles|jueves|viernes)\s*$", re.I)
_UNREAD = re.compile(r"^\s*\d+\s+(?:mensage\w+|mensaje\w*|unread)\s+(?:n[ãa]o\s+lidas?|no\s+le[íi]dos?|messages?)\s+", re.I)

Item = collections.namedtuple("Item", "element type name role rect section")     # rect: izquierda, arriba, ancho, alto


# --- a quién se nombró (sin tocar nada) ---------------------------------------------------------

def person(name):
    """El nombre, sin «2 mensagens não lidas» delante ni la hora detrás."""
    return _WHEN.sub("", _UNREAD.sub("", name or "")).strip()


def answers_to(name, spoken, loose=False):
    """¿Están todas las palabras dichas? `loose`: los apellidos pueden sonar parecido (Sousa, Souza); el nombre de pila no,
    que Paula y Paola son dos personas."""
    words, said = sin_acentos(name).split(), sin_acentos(spoken).split()
    if not said:
        return False
    if not loose:
        return set(said) <= set(words)
    return said[0] in words and all(any(difflib.SequenceMatcher(None, s, w).ratio() >= 0.8 for w in words) for s in said[1:])


def pick(names, spoken):
    """Posiciones de los nombres que responden a lo dicho; con nombre y apellido, el que es justo ese."""
    for loose in (False, True):
        found = [i for i, name in enumerate(names) if answers_to(name, spoken, loose)]
        if found:
            break
    said = sin_acentos(spoken).split()
    same = [i for i in found if sin_acentos(names[i]).split() == said] if len(said) > 1 else []
    return same if len(same) == 1 else found


# --- la página ----------------------------------------------------------------------------------

class Page:
    """La pestaña que se acaba de abrir, mientras siga delante."""
    def __init__(self, keys, paste, stop, opener=webbrowser.open):
        self.keys, self._paste, self.stop, self._opener = keys, paste, stop, opener
        self.window = self._uia = None

    def open(self, address, title):
        self._uia = nb.load_uia()[1]
        if not self._opener(address):
            return False
        limit = time.time() + OPENING
        while time.time() < limit and not self.stop():
            time.sleep(0.3)
            window = nb.user32.GetForegroundWindow()
            if re.search(title, nb.window_title(window), re.I):
                self.window = window
                return True
        return False

    def in_front(self):
        return nb.user32.GetForegroundWindow() == self.window

    def items(self):
        """Lo que hay en la página, por orden. `section`: el último título de lista que se pasó («Contatos»)."""
        walker, found, started = self._uia.ControlViewWalker, [], time.time()

        def walk(element, inside, depth):
            child = walker.GetFirstChildElement(element)
            while child and time.time() - started < 3 and depth < 60:
                try:
                    kind, role, r = child.CurrentControlType, child.CurrentAriaRole or "", child.CurrentBoundingRectangle
                    page = inside or kind == 50030
                    if page:
                        found.append(Item(child, kind, child.CurrentName or "", role, (r.left, r.top, r.right - r.left, r.bottom - r.top), ""))
                    walk(child, page, depth + 1)
                    child = walker.GetNextSiblingElement(child)
                except Exception:
                    return          # la página cambió mientras se leía
        try:
            walk(self._uia.ElementFromHandle(self.window), False, 0)
        except Exception:
            return []
        section, result = "", []
        for item in found:
            if item.role == "heading":
                section = item.name
            result.append(item._replace(section=section))
        return result

    def wait(self, find, seconds):
        """Lo primero que devuelva `find(items)`, o None."""
        limit = time.time() + seconds
        while time.time() < limit and not self.stop():
            if self.in_front():
                found = find(self.items())
                if found:
                    return found
            time.sleep(0.3)
        return None

    def settled(self, read, seconds):
        """`read(items)` cuando da lo mismo dos veces seguidas: los resultados van llegando."""
        limit, last = time.time() + seconds, None
        while time.time() < limit and not self.stop():
            time.sleep(0.4)
            now = read(self.items())
            if now and last and [i.name for i in now] == [i.name for i in last]:
                return now
            last = now
        return last or []

    def text(self, item):
        for pattern, interface in ((10014, "IUIAutomationTextPattern"), (10002, "IUIAutomationValuePattern")):
            try:
                found = item.element.GetCurrentPattern(pattern).QueryInterface(getattr(nb.load_uia()[0], interface))
                return (found.DocumentRange.GetText(-1) if pattern == 10014 else found.CurrentValue) or ""
            except Exception:
                pass
        return None

    def write(self, item, text, clear=False):
        """Pega el texto en ese campo y en ningún otro."""
        try:
            item.element.SetFocus()
            time.sleep(0.2)
            if self.stop() or not self.in_front() or not item.element.CurrentHasKeyboardFocus:
                return False
        except Exception:
            return False
        if clear:
            self.keys.hotkey("ctrl", "a")
            if not text:
                self.keys.press("backspace")
        if text:
            self._paste(text)
        return True

    def click(self, item):
        if self.stop() or not self.in_front():
            return False
        left, top, width, height = item.rect
        nb.physical_click((left + min(width // 2, 120), top + height // 2))
        return True


# --- WhatsApp Web -------------------------------------------------------------------------------

def _search_box(items):
    return next((i for i in items if i.type == _EDIT and i.rect[2] > 1 and _SEARCH.search(i.name)), None)


def _people(items):
    """Una fila por conversación o contacto; fuera quedan los grupos en común y los mensajes que citan el nombre."""
    if not any(i.role == "grid" and re.search("result", i.name, re.I) for i in items):
        return []
    rows, seen = [], set()
    for item in items:
        # dentro de cada fila, la celda del nombre es la que no ocupa toda la fila
        if item.role == "gridcell" and item.name and 1 < item.rect[3] < 40 and re.match(r"(?:conversas?|chats?|contat|contact)", item.section, re.I):
            name = person(item.name)
            if name and name not in seen:
                seen.add(name)
                rows.append(item._replace(name=name))
    return rows


def _chat(items):
    """(campo del mensaje, nombres que se ven en la conversación abierta) o None."""
    box = next((i for i in items if i.type == _EDIT and i.rect[2] > 1 and _MESSAGE.search(i.name)), None)
    if not box:
        return None
    top = next((i.rect[1] for i in items if i.type == 50030), 0)       # el nombre está arriba, encima de los mensajes
    return box, [box.name] + [i.name for i in items if i.name and i.rect[0] >= box.rect[0] - 200 and top <= i.rect[1] < top + 110 and i.rect[2] > 1]


def whatsapp(page, who, text, say):
    """Clave del aviso final. `say(clave, **datos)` avisa por el camino."""
    if not page.open("https://web.whatsapp.com/", "whatsapp") or not page.wait(_search_box, OPENING):
        return "no_cargo"
    chosen, people = [], []
    words = who.split()
    for query in dict.fromkeys((who, words[0])) if words else ():
        box = _search_box(page.items())
        if not box or not page.write(box, query, clear=True):
            return "interrumpido"
        people = page.settled(_people, RESULTS)
        chosen = pick([p.name for p in people], who)
        if chosen:
            break
    if len(chosen) == 1:
        expected = people[chosen[0]].name
        if not page.click(people[chosen[0]]):
            return "interrumpido"
        chat = page.wait(_chat, 10)
        if not chat or not any(answers_to(name, expected) for name in chat[1]):
            print("WhatsApp: no pude comprobar la conversación;", "sin campo de mensaje" if not chat else "no veo el nombre")
            return "no_comprobado"
    else:
        say("elige" if chosen else "no_encontrado", para=who)
        chat = page.wait(lambda items: (lambda c: c if c and (not words or any(_sounds_like(n, words[0]) for n in c[1])) else None)(_chat(items)), CHOOSING)
        if not chat:
            return "interrumpido"
    if not text:
        return "conversacion_abierta"
    before = (page.text(chat[0]) or "").strip()
    if before and before != chat[0].name and not _MESSAGE.search(before):
        return "ya_habia"
    if not page.write(chat[0], text):
        return "interrumpido"
    time.sleep(0.4)
    return "borrador_abierto" if _same(text, page.text(chat[0])) else "revisa"


def _sounds_like(name, word):
    return any(difflib.SequenceMatcher(None, sin_acentos(word), w).ratio() >= 0.7 for w in sin_acentos(name).split())


def _same(text, written):
    return sin_acentos(text) in sin_acentos(written or "")


# --- Gmail --------------------------------------------------------------------------------------

def _to_box(items):
    return next((i for i in items if i.type == _COMBO and _TO.search(i.name)), None)


def _suggestions(items):
    return [i for i in items if i.role == "option" and "@" in i.name and i.rect[2] > 1]


def _named(option):
    return " ".join(word for word in option.split() if "@" not in word)


def gmail(page, who, subject, text, say):
    address = "https://mail.google.com/mail/?" + urlencode({"view": "cm", "fs": 1, "su": subject, "body": text})
    if not page.open(address, r"gmail|mail|escrever|redactar") or not page.wait(_to_box, OPENING):
        return "no_cargo"
    options, chosen = [], []
    for query in dict.fromkeys((who, who.split()[0])):
        box = _to_box(page.items())
        # la primera vez está vacío, y ahí Retroceso saca el cursor del campo
        if not box or not page.write(box, query, clear=query != who):
            return "interrumpido"
        options = page.settled(_suggestions, 4)
        chosen = pick([_named(o.name) for o in options], who)
        if chosen:
            break
    if len(chosen) == 1:
        if not page.click(options[chosen[0]]):
            return "interrumpido"
        time.sleep(0.6)
        return "borrador_abierto" if not _suggestions(page.items()) else "revisa"
    if chosen:
        return "elige_correo"        # la lista queda abierta; el resto del correo ya está escrito
    box = _to_box(page.items())
    if box:
        page.write(box, "", clear=True)     # un nombre suelto no es una dirección
    return "falta_correo"
