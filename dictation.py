"""Del texto reconocido a lo que se escribe: puntuación hablada, espacios y mayúsculas.

Las reglas están en patterns.<idioma>.txt, `lo que se dice => lo que se escribe`. Adaptado del dictado de la 1.5:
  - la coma va pegada a la palabra de antes aunque se diga después de una pausa, y no se deja un espacio de más;
  - tras un punto, o al empezar el texto, la palabra siguiente lleva mayúscula: se mira lo que hay escrito antes del cursor;
  - "nova linha" y "novo parágrafo" valen también en medio de la frase; "confirmar", solo si no se dijo otra cosa: en
    un chat enviaría el mensaje a medias;
  - "literal vírgula" escribe la palabra.

En la regla, {intro} es la tecla, {solo} exige que la frase sean solo órdenes, y {mayúscula} afecta a la palabra siguiente.
"""
import re

INTRO, _SOLO, _CAPITAL = "{intro}", "{solo}", "{mayúscula}"
_AFTER_NOTHING = "([{¿¡«“@/\\_-–'’#$+=*<>|&^"    # tras estos no va espacio
_BEFORE_NOTHING = ".,;:!?)]}%…»”ºª@/\\_-–'’#$+=*<>|&^€ç"   # delante de estos tampoco
_SENTENCE_END = re.compile(r"(?:^|\n|[.!?])[\s\"'“”«»()\[\]¿¡]*\Z")


def _pieces(phrase, rules, literal, only_orders):
    """[(texto, None) | (lo dicho, reemplazo)], de izquierda a derecha y una sola vez: lo escrito por una regla no
    vuelve a pasar por las demás."""
    pieces, position = [], 0
    while position < len(phrase):
        found = None
        for pattern, output in rules:
            match = pattern.search(phrase, position)
            if match and match.group().strip() and (only_orders or _SOLO not in output):
                if found is None or (match.start(), -match.end()) < (found[0].start(), -found[0].end()):
                    found = match, output
        if found is None:
            break
        match, output = found
        before = phrase[position:match.start()]
        escaped = re.search(rf"(?:^|\s){re.escape(literal)}\s*\Z", before, re.I)
        if escaped:
            pieces.append((before[:escaped.start()] + " " + match.group(), None))
        else:
            pieces += [(before, None), (match.group(), output)]
        position = match.end()
    pieces.append((phrase[position:], None))
    return [(text, output) for text, output in pieces if output is not None or text.strip()]


def readable(text):
    """Cada programa separa los párrafos a su manera, y las páginas web meten espacios duros y caracteres invisibles."""
    return re.sub("[\u200b\u2060\ufeff]", "", text).replace("\r\n", "\n").translate({13: "\n", 11: "\n", 0x2029: "\n", 0xA0: " "})


class _Page:
    """Lo que se va escribiendo a continuación de `before` (None: no se sabe qué hay antes del cursor)."""
    def __init__(self, before):
        self.before = None if before is None else readable(before)
        self.written, self.capital = "", False

    @property
    def _tail(self):
        return self.before + self.written if self.before is not None else self.written or None

    def _open_quote(self):
        return self._tail is not None and self._tail.rpartition("\n")[2].count('"') % 2 == 1

    def _glued(self):
        """¿Lo siguiente va pegado a lo que ya hay?"""
        tail = self._tail
        return not tail or tail[-1].isspace() or tail[-1] in _AFTER_NOTHING or (tail[-1] == '"' and self._open_quote())

    def words(self, text):
        text = " ".join(text.split())
        sentence_start = self._tail is not None and _SENTENCE_END.search(self._tail) and not self._tail.rstrip(" ").endswith("...")
        if self.capital or sentence_start:
            text = re.sub(r"[^\W\d_]", lambda letter: letter.group().upper(), text, count=1) if not text[:1].isdigit() else text
        self.capital = False
        self.written += ("" if self._glued() else " ") + text

    def symbol(self, symbol):
        if symbol[0] in _BEFORE_NOTHING or symbol.isspace() or (symbol == '"' and self._open_quote()) or self._glued():
            self.written += symbol
        else:
            self.written += " " + symbol


def has_orders(phrase, rules, literal="literal"):
    """¿Se dijo algún signo o alguna tecla, y no solo palabras?"""
    pieces = _pieces(phrase, rules, literal, True)
    if any(output is None for _, output in pieces):
        pieces = _pieces(phrase, rules, literal, False)
    return any(output is not None for _, output in pieces) or bool(re.search(rf"\b{re.escape(literal)}\b", phrase, re.I))


def compose(phrase, rules, before=None, literal="literal"):
    """Lo que hay que escribir: una lista de textos y, donde toque pulsar la tecla, INTRO.

    `before` es lo que hay escrito antes del cursor, None si no se sabe."""
    phrase = phrase.strip()
    said_literal = re.match(rf"{re.escape(literal)}(?:\s+|\Z)", phrase, re.I)
    page = _Page(before)
    if said_literal:   # "literal ...": todo tal cual; sola, o dicha dos veces, la propia palabra
        rest = phrase[said_literal.end():]
        page.words(rest or phrase)
        return [page.written]
    pieces = _pieces(phrase, rules, literal, True)
    if any(output is None for _, output in pieces):
        pieces = _pieces(phrase, rules, literal, False)
    for text, output in pieces:
        if output is None:
            page.words(text)
            continue
        output = output.replace(_SOLO, "")
        if output.startswith("." + INTRO) and (page._tail or "").rstrip(" ").endswith((".", "!", "?", ":", "\n")):
            output = output[1:]   # la frase ya estaba terminada: "parágrafo novo" no le pone otro punto
        for part in re.split(r"(\{[^{}]+\})", output):
            if part == INTRO:
                page.written += "\n"
            elif part == _CAPITAL:
                page.capital = True
            elif part:
                page.symbol(part)
    if page.capital and not page.written:   # "maiúscula" sin nada detrás es una palabra
        page.capital = False
        page.words(phrase)
    return [INTRO if part == "\n" else part for part in re.split(r"(\n)", page.written) if part]
