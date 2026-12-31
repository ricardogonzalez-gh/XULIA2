"""Corregir lo escrito sin salir del dictado, diciendo la palabra: "seleccionar casa", "borrar casa", "ir después de casa"...

Adaptado de la versión 1.5, con sus frases:
  - la orden es la frase ENTERA y lo que se busca tiene tres palabras como mucho: "apagar a luz da sala" se escribe;
  - se busca por parecido y sin mirar acentos, porque lo que se oye no siempre se escribe igual. Si se repite, vale la más
    cercana al cursor, y el panel las numera;
  - borrar solo es inmediato si la palabra está una vez y es esa. Si no, primero se pregunta;
  - nada falla callado: la frase ya no se escribió, así que se dice qué pasó, y "era texto" la escribe.

`answer` y `understand` dicen qué orden es; `WordEditor` la hace, leyendo y seleccionando por UI Automation.
"""
import re
import time
import unicodedata
from collections import namedtuple

import numbered_buttons as nb
from last_word import last_word
from text_editing import _CHARACTER, _END, _LINE, _START, Document, in_google_docs

MAX_WORDS = 3           # de lo que se busca
NEAR = 20000            # caracteres que se miran a cada lado del cursor
SHOWN = 8               # apariciones que se enseñan: leer más no ayuda a elegir
SAME, LIKE, LIKE_PHRASE = 0.9, 0.6, 0.7     # parecido: es la misma; vale si no hay otra; lo mismo, con varias palabras
ALIVE_SECONDS, NOTICE_SECONDS = 120, 9
_UIA_SECONDS = 2.0
_BREAKS = "\r\n\v\f\u2028\u2029"
_AS_NEWLINES = {ord(mark): "\n" for mark in _BREAKS}
_TEXT_PATTERN, _FOCUSED, _HAS_TEXT, _KIND, _DESCENDANTS = 10014, 30008, 30040, 30003, 4
_EDIT, _DOCUMENT = 50004, 50030

Order = namedtuple("Order", "kind target other count unit ahead", defaults=("", "", 1, "", False))


def fold(text):
    """Sin acentos y en minúsculas, con los mismos caracteres: una posición vale en los dos."""
    return "".join((unicodedata.normalize("NFD", letter)[0].lower() or letter)[0] for letter in text)


# --- qué se dijo ---------------------------------------------------------------------------------

_NUMBERS = {word: number for words in (
    "um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove vinte",
    "uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciseis diecisiete dieciocho diecinueve veinte",
    "uma duas", "una") for number, word in enumerate(words.split(), 1)}
_ORDINALS = {word: number for words in (
    "primeira segunda terceira quarta quinta sexta setima oitava nona decima",
    "primera segunda tercera cuarta quinta sexta septima octava novena decima") for number, word in enumerate(words.split(), 1)}
_ORDINAL = r"(?P<ordinal>" + "|".join(sorted(_ORDINALS, key=len, reverse=True)) + r"|(?:pen)?ultima)"

# Sobre la frase sin acentos. Las de `marked` solo valen con algo marcado; si no, son palabras
_SAID = {
    "pt": {
        "was_text": r"(?:isso |isto )?era (?:so )?texto|(?:isso )?nao era (?:um )?comando|escrev[ae] isso",
        "where": r"onde (?:el[ae]s? )?aparecem?|(?:mostrar|mostre|ver|quais)(?: as)? ocorrencias",
        "marked": (
            ("pick", r"(?:(?:ir|vai|va) para )?(?:[ao] |na )?" + _ORDINAL + r"(?: vez| ocorrencia| delas| palavra)?"),
            ("pick", r"(?:(?:ir|vai|va) para )?(?:a |na )?o?correncias? ?(?:numero )?(?P<number>\w+)"),
            ("suggestion", r"(?:(?:a )?opcao(?: numero)?|numero|escolh(?:er|a)|correcao numero) (?P<number>\w+)"),
            ("accept", r"pronto|aceit(?:ar|o)(?: palavra)?|confirmar|manter(?: palavra| assim)?|desmarcar(?: selecao)?"
                       r"|(?:cancelar?|soltar|tirar)(?: a)? selecao"),
            ("cancel", r"cancelar?(?: correcao)?|fechar(?: o)? painel"),
            ("delete_marked", r"(?:exclu(?:ir|a|i)|apag(?:ar|ue|a)|deletar) (?:(?:a )?palavra(?: (?:selecion|marc)ada)?|(?:a )?selecao"
                              r"|(?:a )?(?:selecion|marc)ada|isso|ess[ae])"),
            ("case", r"(?:trocar|mudar|alternar)(?: a)? caixa"),
            ("next", r"(?:a )?proxim[ao](?: palavra| ocorrencia)?|palavra seguinte"),
            ("previous", r"(?:a )?(?:(?:palavra|ocorrencia) )?anterior"),
        ),
        "join": r"junt(?:ar|a|e)(?: (?:isso|(?:as )?palavras))?|tudo junto|sem espacos?",
        "format": r"(?:(?:aplicar|por em|em) )?(?:(?P<negrita>negrito)|(?P<cursiva>italico)|(?P<subrayar>sublinhado))",
        "delete": r"(?:apag(?:ar|ue|a)|exclu(?:ir|a|i)|delet(?:ar|e)|(?P<ahead>suprim(?:ir|a|e))) (?P<target>.+)",
        "go": r"(?:(?:ir|va|vai)(?: para)?|cursor) (?:(?P<after>depois)|antes) d[aeo]s? (?P<target>.+)",
        "select": r"[sc]el[ei]c?cion(?:ar|e|a) (?P<target>.+)",
        "decorations": r"(?:(?:as?|os?|ess[ae]s?|est[ae]s?|ultim[ao]s?|minhas?|meus?) )*",
        "units": {"palavra": "words", "linha": "lines", "paragrafo": "paragraphs"},
        "named": r"(?:a )?palavra (?P<target>\S+)",
        "beside": (r"(?:a )?palavra anterior", r"(?:a )?(?:palavra seguinte|proxima palavra)"),
        "regions": {"a palavra": "word", "a ultima palavra": "word", "tudo": "all", "linha": "line", "a linha": "line", "paragrafo": "paragraph", "o paragrafo": "paragraph"},
        "reserved": {"tudo", "isso", "isto", "selecao", "a selecao", "selecionada", "marcada", "letra"},
        "from_here": r"daqui (?:ate )?(?P<other>.+)|ate (?P<other2>o (?:fim|final))",
        "from": r"(?:a parti[rd]a?(?: d[aeo])?|desde|d[aeo]) ", "from_only": r"a parti[rd]a?(?: d[aeo])? ", "between": r"entre (?P<target>.+?) e (?P<other>.+)",
        "until": r" ate ", "the_end": r"(?:o )?(?:fim|final)",
        "times": r"(?P<what>.+?) (?P<count>\w+) vez(?:es)?",
        "keys": (
            (r"(?:seta|celta) (?:para )?a?cima", "cursor_up"), (r"(?:seta|celta) (?:para )?a?baixo", "cursor_down"),
            (r"(?:seta|celta) (?:para )?(?:[ao] )?esquerd[ao]", "cursor_left"), (r"(?:seta|celta) (?:para )?(?:[ao] )?direit[ao]", "cursor_right"),
            (r"pagina (?:seguinte|abaixo)|proxima pagina|descer (?:a )?(?:pagina|tela)", "page_next"),
            (r"pagina (?:anterior|acima)|subir (?:a )?(?:pagina|tela)", "page_prev"),
            (r"palavra seguinte|proxima palavra", "next_word"), (r"palavra anterior", "prev_word"),
            (r"campo seguinte|proximo campo", "siguiente_campo"), (r"campo anterior", "anterior_campo"),
            (r"(?:aba|guia) seguinte|proxima (?:aba|guia)", "next_tab"), (r"(?:aba|guia) anterior", "prev_tab"),
            (r"apagar(?: letra)?", "backspace"), (r"suprimir(?: letra)?", "delete"), (r"escape", "escape"),
            (r"desfazer", "deshacer"), (r"refazer", "rehacer"),
        ),
        "only_times": ((r"confirmar|enter", "enter"), (r"apagar palavra", "words"), (r"suprimir palavra", "words_ahead"), (r"apagar linha", "lines")),
    },
    "es": {
        "was_text": r"(?:eso |esto )?era (?:solo )?texto|(?:eso )?no era (?:una )?orden|escrib[ea] eso",
        "where": r"donde aparecen?|(?:mostrar|muestra|ver|que)(?: las)? apariciones",
        "marked": (
            ("pick", r"(?:(?:ir|ve) a )?(?:la )?" + _ORDINAL + r"(?: vez| aparicion| de ellas| palabra)?"),
            ("pick", r"(?:(?:ir|ve) a )?(?:la )?(?:aparicion|ocurrencia) ?(?:numero )?(?P<number>\w+)"),
            ("suggestion", r"(?:(?:la )?opcion(?: numero)?|numero|elegir|elige) (?P<number>\w+)"),
            ("accept", r"listo|aceptar(?: palabra)?|acepto|confirmar|dejar asi|desmarcar|(?:cancelar?|soltar|quitar)(?: la)? seleccion"),
            ("cancel", r"cancelar?(?: correccion)?|cerrar(?: el)? panel"),
            ("delete_marked", r"(?:eliminar?|borrar?|suprimir) (?:(?:la )?palabra(?: (?:seleccion|marc)ada)?|(?:la )?seleccion"
                              r"|(?:la )?(?:seleccion|marc)ada|eso|esa)"),
            ("case", r"(?:cambiar|alternar)(?: las?)? mayusculas?"),
            ("next", r"(?:la )?siguiente(?: palabra| aparicion)?|palabra siguiente"),
            ("previous", r"(?:la )?(?:(?:palabra|aparicion) )?anterior"),
        ),
        "join": r"junta(?:r)?(?: (?:eso|(?:las )?palabras))?|todo junto|sin espacios?",
        "format": r"(?:(?:aplicar|poner en|en) )?(?:(?P<negrita>negrita)|(?P<cursiva>cursiva)|(?P<subrayar>subrayado))",
        "delete": r"(?:borrar?|eliminar?|(?P<ahead>suprimir?)) (?P<target>.+)",
        "go": r"(?:(?:ir|ve)(?: a)?|cursor) (?:(?P<after>despues)|antes) (?:de(?: la| los| las)?|del) (?P<target>.+)",
        "select": r"selecc?iona(?:r)? (?P<target>.+)",
        "decorations": r"(?:(?:las?|los?|el|es[ae]s?|est[ae]s?|ultim[ao]s?|mis?) )*",
        "units": {"palabra": "words", "linea": "lines", "parrafo": "paragraphs"},
        "named": r"(?:la )?palabra (?P<target>\S+)",
        "beside": (r"(?:la )?(?:palabra anterior|anterior palabra)", r"(?:la )?(?:palabra siguiente|siguiente palabra)"),
        "regions": {"la palabra": "word", "la ultima palabra": "word", "todo": "all", "linea": "line", "la linea": "line", "parrafo": "paragraph", "el parrafo": "paragraph"},
        "reserved": {"todo", "eso", "esto", "seleccion", "la seleccion", "seleccionada", "marcada", "letra"},
        "from_here": r"(?:de(?:sde)? )?aqui (?:hasta )?(?P<other>.+)|hasta (?P<other2>el (?:fin|final))",
        "from": r"(?:a partir (?:de(?: la)?|del)|desde|de|del) ", "from_only": r"a partir (?:de(?: la)?|del) ", "between": r"entre (?P<target>.+?) y (?P<other>.+)",
        "until": r" hasta ", "the_end": r"(?:el )?(?:fin|final)",
        "times": r"(?P<what>.+?) (?P<count>\w+) ve(?:z|ces)",
        "keys": (
            (r"flecha (?:hacia )?arriba", "cursor_up"), (r"flecha (?:hacia )?abajo", "cursor_down"),
            (r"flecha (?:a la |hacia la )?izquierda", "cursor_left"), (r"flecha (?:a la |hacia la )?derecha", "cursor_right"),
            (r"pagina siguiente|siguiente pagina|bajar (?:la )?(?:pagina|pantalla)", "page_next"),
            (r"pagina anterior|anterior pagina|subir (?:la )?(?:pagina|pantalla)", "page_prev"),
            (r"palabra siguiente|siguiente palabra", "next_word"), (r"palabra anterior|anterior palabra", "prev_word"),
            (r"campo siguiente|siguiente campo", "siguiente_campo"), (r"campo anterior|anterior campo", "anterior_campo"),
            (r"(?:pestana|solapa) siguiente|siguiente (?:pestana|solapa)", "next_tab"), (r"(?:pestana|solapa) anterior|anterior (?:pestana|solapa)", "prev_tab"),
            (r"borrar(?: letra)?", "backspace"), (r"suprimir(?: letra)?", "delete"), (r"escape", "escape"),
            (r"deshacer", "deshacer"), (r"rehacer", "rehacer"),
        ),
        "only_times": ((r"confirmar|intro", "enter"), (r"borrar palabra", "words"), (r"suprimir palabra", "words_ahead"), (r"borrar linea", "lines")),
    },
}


def _words_for(language):
    return _SAID["pt" if (language or "").lower().startswith("pt") else "es"]


def _said(phrase):
    said = re.sub(r"[,;:.]+(?= )", "", (phrase or "").strip(" .,;:!?¡¿…\"'“”«»"))
    return said, fold(said)


def _number(word):
    number = int(word) if word.isdigit() else _NUMBERS.get(word, 0)
    return number if 1 <= number <= 20 else 0


def _unit(plain, words):
    """(cuántas, 'words' | 'lines' | 'paragraphs') de "as duas últimas linhas"; None si no es eso."""
    rest = re.sub("^" + words["decorations"], "", plain)
    first, _, others = rest.partition(" ")
    count = _number(first) if others else 0
    rest = re.sub("^" + words["decorations"], "", others) if count else rest
    for name, unit in words["units"].items():
        if rest in (name, name + "s"):
            return count or 1, unit
    return None


def _starts_with_unit(plain, words):
    """"parágrafo está funcionando": nadie busca eso en el texto. Es lo que se está dictando."""
    first, _, rest = plain.partition(" ")
    return bool(rest) and (first in words["reserved"] or any(first in (name, name + "s") for name in words["units"]))


def _range(said, plain, words):
    """"de casa até rua", "entre casa e rua", "daqui até o fim"... None si no es un trozo. Sin `target`, desde el cursor;
    sin `other`, hasta el final."""
    def ends(start, middle, end):
        target, other = said[start:middle].strip(), said[end:].strip()
        if re.fullmatch(words["the_end"], fold(other)):
            other = ""
        short = all(len(part.split()) <= MAX_WORDS for part in (target, other))
        return Order("range", target, other) if short and target else None

    here = re.fullmatch(words["from_here"], plain)
    if here:
        group = "other" if here["other"] else "other2"
        other = said[here.start(group):here.end(group)]
        if re.fullmatch(words["the_end"], fold(other)):
            other = ""
        return Order("range", "", other) if len(other.split()) <= MAX_WORDS else None
    between = re.fullmatch(words["between"], plain)
    if between:
        if re.search(r" [ey] ", between["other"]):
            return None     # "entre pão e leite e café": no se sabe cuál separa
        return ends(between.start("target"), between.end("target"), between.start("other"))
    prefix = re.match(words["from"], plain)
    start = prefix.end() if prefix else 0
    until = re.search(words["until"], plain[start:])
    if until:
        return ends(start, start + until.start(), start + until.end())
    only = re.match(words["from_only"], plain)      # "de casa" a secas puede ser lo que hay escrito
    return ends(only.end(), len(said), len(said)) if only else None


def answer(phrase, language, marks=None):
    """La orden que se refiere a lo que se acaba de marcar o de hacer; None si no es una de ellas."""
    said, plain = _said(phrase)
    words = _words_for(language)
    for kind in ("was_text", "where"):
        if re.fullmatch(words[kind], plain):
            return Order(kind)
    for kind, rule in words["marked"] if marks else ():
        match = re.fullmatch(rule, plain)
        if not match:
            continue
        said_number = match.groupdict()
        if said_number.get("ordinal"):
            last = {"ultima": len(marks.places), "penultima": len(marks.places) - 1}
            number = _ORDINALS.get(match["ordinal"]) or last[match["ordinal"]]
            if len(marks.places) > 1 and number >= 1:
                return Order(kind, count=number)
        elif said_number.get("number"):
            number = _number(match["number"])
            if kind == "suggestion" and not marks.suggestions:
                kind = "pick" if len(marks.places) > 1 else ""
            if number and kind:
                return Order(kind, count=number)
        else:
            return Order(kind)
    return None


def understand(phrase, language):
    """La orden de corregir que es esta frase, entera; None si hay que escribirla."""
    said, plain = _said(phrase)
    words = _words_for(language)
    if re.fullmatch(words["join"], plain):
        return Order("join")
    style = re.fullmatch(words["format"], plain)
    if style:
        return Order("format", style.lastgroup)
    for rule, command in words["keys"]:
        if re.fullmatch(rule, plain):
            return Order("key", command)
    times = re.fullmatch(words["times"], plain)
    if times and _number(times["count"]):
        for rule, command in words["keys"] + words["only_times"]:
            if re.fullmatch(rule, times["what"]):
                count, unit = _number(times["count"]), command.removesuffix("_ahead")
                if unit in ("words", "lines"):
                    return Order("unit", count=count, unit=unit, ahead=unit != command)
                return Order("key", command, count=count)
    go = re.fullmatch(words["go"], plain)
    if go:
        target = said[go.start("target"):]
        return Order("go", target, ahead=bool(go["after"])) if _searchable(target, words) else None
    delete = re.fullmatch(words["delete"], plain)
    if delete:
        target, ahead = said[delete.start("target"):], bool(delete["ahead"])
        for after, rule in enumerate(words["beside"]):
            if re.fullmatch(rule, fold(target)):
                return Order("unit", unit="words", ahead=bool(after))
        unit = _unit(fold(target), words)
        if unit:
            return Order("unit", count=unit[0], unit=unit[1], ahead=ahead)
        named = re.fullmatch(words["named"], fold(target))
        if named and _number(named["target"]) == 0:
            return Order("delete", target[named.start("target"):], unit="named")
        return Order("delete", target) if _searchable(target, words) else None
    select = re.fullmatch(words["select"], plain)
    if select:
        target = said[select.start("target"):]
        plain = fold(target)
        if plain in words["regions"]:
            return Order("region", words["regions"][plain])
        named = re.fullmatch(words["named"], plain)
        if named and _number(named["target"]) == 0:
            return Order("select", target[named.start("target"):], unit="named")
        if _unit(plain, words):
            return None
        return _range(target, plain, words) or (Order("select", target) if _searchable(target, words) else None)
    return None


def _searchable(target, words):
    plain = fold(target)
    return 0 < len(target.split()) <= MAX_WORDS and plain not in words["reserved"] and not _starts_with_unit(plain, words)


# --- dónde está ----------------------------------------------------------------------------------

def _distance(a, b):
    row = list(range(len(b) + 1))
    for i, letter in enumerate(a, 1):
        previous, row[0] = row[0], i
        for j, other in enumerate(b, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (letter != other))
    return row[-1]


def likeness(a, b, least=0.0):
    """De 0 a 1; 0 si con esos tamaños no puede llegar a `least`."""
    longest = max(len(a), len(b), 1)
    if a == b:
        return 1.0
    return 0.0 if 1 - abs(len(a) - len(b)) / longest < least else 1 - _distance(a, b) / longest


def find(text, target, sign=""):
    """[(inicio, fin, parecido)] de lo buscado, en el orden del texto. `sign`: lo que "vírgula" quiere decir, si es un signo."""
    wanted = re.findall(r"[^\W_]+", fold(target))
    plain = fold(text)
    tokens = [(match.start(), match.end()) for match in re.finditer(r"[^\W_]+", plain)]
    size, found, known = len(wanted), [], {}
    if not wanted:
        sign = sign or target.strip()
    wanted = " ".join(wanted)

    def like(said, least):
        if said not in known:
            known[said] = likeness(wanted, said, least)
        return known[said]

    def together(i, count):
        """El trozo de `count` palabras desde la i, si no pasa de línea."""
        if i + count > len(tokens):
            return None
        start, end = tokens[i][0], tokens[i + count - 1][1]
        return None if any(letter in _BREAKS for letter in text[start:end]) else (start, end)

    pieces = (together(i, size) for i in range(len(tokens))) if size else ()
    exact = [(*place, 1.0) for place in pieces if place and re.sub(r"[\W_]+", " ", plain[place[0]:place[1]]) == wanted]
    if exact:
        return exact
    if size == 1:
        found = [(start, end, like(plain[start:end], LIKE)) for start, end in tokens]
        found = [place for place in found if place[2] >= LIKE]
        if not any(place[2] >= SAME for place in found):    # "antigravity", escrito "anti gravity"
            for i in range(len(tokens)):
                place = together(i, 2)
                if place and likeness(wanted, plain[tokens[i][0]:tokens[i][1]] + plain[tokens[i + 1][0]:tokens[i + 1][1]], 0.85) >= 0.85:
                    found.append((*place, 0.95))
    elif size:
        words = [word for word in wanted.split() if len(word) > 2] or wanted.split()
        likely = {token: any(likeness(word, token, LIKE) >= LIKE for word in words) for token in {plain[a:b] for a, b in tokens}}
        for count in range(max(1, size - 1), size + 2):
            for i in range(len(tokens)):
                place = together(i, count) if any(likely[plain[a:b]] for a, b in tokens[i:i + count]) else None
                if place:
                    alike = like(" ".join(plain[a:b] for a, b in tokens[i:i + count]), LIKE_PHRASE)
                    if alike >= LIKE_PHRASE:
                        found.append((*place, alike))
    best = max((place[2] for place in found), default=0)
    if sign and best < SAME:
        signs = [(match.start(), match.end(), 1.0) for match in re.finditer(re.escape(sign), text)]
        if signs or not size:
            return signs
    chosen = []
    for place in sorted(found, key=lambda place: -place[2]):    # de dos trozos que se pisan, el que más se parece
        if place[2] >= (SAME if best >= SAME else best - 0.05) and all(place[1] <= other[0] or other[1] <= place[0] for other in chosen):
            chosen.append(place)
    return sorted(chosen)


def nearest(places, cursor, size):
    """Cuál se marca: la que más se parece; entre iguales, la más cercana al cursor."""
    return max(range(len(places)), key=lambda i: places[i][2] - 0.3 * abs(places[i][0] - cursor) / max(size, 1))


def with_its_space(text, start, end):
    """Al borrar una palabra, uno de los dos espacios que la rodeaban sobra."""
    before, after = text[start - 1:start], text[end:end + 1]
    if after == " " and (not before or before == " " or before in _BREAKS):
        return start, end + 1
    if before == " " and (not after or after in _BREAKS or after in ".,;:!?)]}…"):
        return start - 1, end
    return start, end


def around(text, start, end, size=24):
    """Lo que hay alrededor, en su línea y con palabras enteras, para reconocerla."""
    first = max(text.rfind(mark, 0, start) for mark in _BREAKS) + 1
    last = min((place for place in (text.find(mark, end) for mark in _BREAKS) if place >= 0), default=len(text))
    before, after = text[first:start], text[end:last]
    if len(before) > size:
        before = "…" + before[-size:].partition(" ")[2]
    if len(after) > size:
        after = after[:size].rpartition(" ")[0] + "…"
    return f"{before}«{text[start:end]}»{after}"


def next_case(text):
    """casa -> Casa -> CASA -> casa; con varias palabras, también Todas Con Inicial."""
    turns = list(dict.fromkeys((text.lower(), text[:1].upper() + text[1:].lower(), text.title() if " " in text.strip() else text.lower(), text.upper())))
    return turns[(turns.index(text) + 1) % len(turns)] if text in turns else turns[0]


class Field(Document):
    """El campo con el foco: su texto tal cual, y seleccionar un trozo por su sitio."""

    def __init__(self, element=None):
        super().__init__(element)
        if self._element.GetCurrentPattern(_TEXT_PATTERN):
            return
        # WhatsApp: el foco lo tiene un marco vacío, y el campo está dentro
        uia = nb.load_uia()[1]
        for name in (_FOCUSED, _HAS_TEXT):
            inside = self._element.FindFirst(_DESCENDANTS, uia.CreatePropertyCondition(name, True))
            if inside and inside.CurrentControlType in (_EDIT, _DOCUMENT) and inside.GetCurrentPattern(_TEXT_PATTERN):
                self._element = inside
                return

    def read(self):
        """(texto, dónde empieza lo seleccionado, dónde acaba); None si no se puede."""
        pattern = self._pattern()
        selection = self._selection(pattern) if pattern else None
        if selection is None:
            return None
        text, chosen = pattern.DocumentRange.GetText(-1) or "", selection.GetText(-1) or ""
        before = pattern.DocumentRange.Clone()
        before.MoveEndpointByRange(_END, selection, _START)
        start = len(before.GetText(-1) or "")
        if chosen and text[start:start + len(chosen)] != chosen:    # un editor web cuenta de otra manera los saltos de línea
            places = [match.start() for match in re.finditer(re.escape(chosen), text)]
            near = min(places, key=lambda place: abs(place - start), default=start)
            if abs(near - start) <= 2 + sum(text.count(mark, 0, start) for mark in _BREAKS):
                start = near
        return text, start, start + len(chosen)

    def _range_at(self, text, start, end):
        """Se busca por su texto: contar caracteres falla, porque un salto de línea vale uno o dos según el programa."""
        whole = self._pattern().DocumentRange
        line = max(text.rfind(mark, 0, start) for mark in _BREAKS) + 1
        line_end = min((place for place in (text.find(mark, end) for mark in _BREAKS) if place >= 0), default=len(text))
        for extra in (20, 0):       # con lo que tiene al lado casi nunca se repite
            first, last = max(line, start - extra), min(line_end, end + extra)
            piece, before, place = text[first:last], 0, text.find(text[first:last])
            while 0 <= place < first:
                before, place = before + 1, text.find(piece, place + len(piece))
            if place != first or before > 200:
                continue
            scope, found = whole.Clone(), None
            for _ in range(before + 1):
                found = scope.FindText(piece, False, False)
                if not found:
                    break
                scope.MoveEndpointByRange(_START, found, _END)
            if found:
                found.MoveEndpointByUnit(_START, _CHARACTER, start - first)
                found.MoveEndpointByUnit(_END, _CHARACTER, end - last)
                if found.GetText(-1) == text[start:end]:
                    return found
        found = whole.Clone()
        found.MoveEndpointByRange(_END, whole, _START)
        found.Move(_CHARACTER, len(text[:start].replace("\r\n", "\n")))
        found.MoveEndpointByUnit(_END, _CHARACTER, end - start)
        return found if found.GetText(-1) == text[start:end] else None

    def _show(self, place):
        place.Select()
        try:
            place.ScrollIntoView(True)
        except Exception:
            pass

    def _settle(self, place, start, end):
        """Selecciona ese trozo. Si no queda seleccionado justo eso, vuelve a lo que había: lo que se dictara caería encima."""
        previous = self._selection(self._pattern())
        previous = previous.Clone() if previous else None
        self._show(place)
        limit = time.monotonic() + 0.5
        while time.monotonic() < limit:
            read = self.read()
            if read and read[1:] == (start, end):
                return True
            time.sleep(0.03)
        if previous:
            previous.Select()
        return False

    def select(self, text, start, end):
        """True si quedó seleccionado eso, y nada más."""
        place = self._range_at(text, start, end)
        return bool(place) and self._settle(place, start, end)

    def select_between(self, text, first, last):
        """De un trozo a otro; None: desde el cursor, o hasta el final."""
        pattern = self._pattern()
        begin = self._range_at(text, *first) if first else self._selection(pattern)
        end = self._range_at(text, *last) if last else pattern.DocumentRange
        if not begin or not end:
            return False
        place = begin.Clone()
        place.MoveEndpointByRange(_END, end, _END)
        self._show(place)
        return True

    def select_line(self):
        """La línea que se ve en la pantalla, sin su salto. Su texto; None si no se puede."""
        pattern = self._pattern()
        place = self._selection(pattern) if pattern else None
        if place is None:
            return None
        place = place.Clone()
        place.ExpandToEnclosingUnit(_LINE)
        text = place.GetText(-1) or ""
        for _ in range(2):      # el salto vale uno o dos caracteres, según el programa
            if (place.GetText(-1) or "")[-1:] in tuple(_BREAKS):
                place.MoveEndpointByUnit(_END, _CHARACTER, -1)
        self._show(place)
        return text.rstrip(_BREAKS)

    def put_cursor(self, text, place):
        """El cursor en ese sitio del texto. True si está allí."""
        for start, end, side in ((place - 1, place, _END), (place, place + 1, _START)):
            if 0 <= start and end <= len(text) and text[start] not in _BREAKS:
                spot = self._range_at(text, start, end)
                if spot:
                    spot.MoveEndpointByRange(_START if side == _END else _END, spot, side)
                    return self._settle(spot, place, place)
        spot = self._pattern().DocumentRange.Clone()
        spot.MoveEndpointByRange(_END, spot, _START)
        spot.Move(_CHARACTER, len(text[:place].replace("\r\n", "\n")))
        return self._settle(spot, place, place)


# --- hacerlo --------------------------------------------------------------------------------------

_TEXTS = {
    "pt": {
        "marked": "«{0}» marcada. Diga a certa e eu troco", "marked_of": "«{0}» marcada, {1} de {2}. Diga a certa e eu troco",
        "option": "número {0}: {1}", "do": "excluir palavra · trocar caixa · cancelar",
        "do_many": "ocorrência 2 · próxima · anterior · excluir palavra · cancelar",
        "which": "Apagar qual «{0}»?", "ask": "ocorrência 2 = apago essa · excluir palavra = a marcada · cancelar",
        "not_same": "Não achei «{0}». Apago «{1}»?", "ask_one": "excluir palavra = apago · cancelar = não apago",
        "deleted": "Apaguei «{0}»", "back": "desfazer · era texto = escrevo a frase",
        "none": "Não achei «{0}» no texto", "none_two": "Não achei «{0}» nem «{1}» no texto", "was_text": "era texto = escrevo a frase",
        "blind": "Marcado. Diga o texto novo e eu troco", "piece": "Marquei {0} letras. Diga o texto novo e eu troco", "piece_do": "excluir seleção · aplicar negrito · cancelar",
        "inverted": "Marquei de «{0}» até «{1}»: é a ordem do texto", "nothing": "Nada marcado. Diga «selecionar» e a palavra",
        "where": "Onde aparece «{0}»", "only": "Só aparece {0} vezes", "no_join": "Não há espaço para tirar aqui",
        "cannot": "Aqui não consigo ler o texto: não mexi em nada", "docs": "No Google Docs ainda não sei fazer isso: não mexi em nada",
        "nothing_back": "Não há o que desfazer: a última fala foi escrita", "no_word": "Não há palavra antes do cursor",
        "none_after": "Não achei «{0}» depois do cursor", "end": "Não há texto depois do cursor",
    },
    "es": {
        "marked": "«{0}» marcada. Di la correcta y la cambio", "marked_of": "«{0}» marcada, {1} de {2}. Di la correcta y la cambio",
        "option": "número {0}: {1}", "do": "eliminar palabra · cambiar mayúsculas · cancelar",
        "do_many": "aparición 2 · siguiente · anterior · eliminar palabra · cancelar",
        "which": "¿Qué «{0}» borro?", "ask": "aparición 2 = borro esa · eliminar palabra = la marcada · cancelar",
        "not_same": "No encontré «{0}». ¿Borro «{1}»?", "ask_one": "eliminar palabra = la borro · cancelar = no",
        "deleted": "Borré «{0}»", "back": "deshacer · era texto = escribo la frase",
        "none": "No encontré «{0}» en el texto", "none_two": "No encontré «{0}» ni «{1}» en el texto", "was_text": "era texto = escribo la frase",
        "blind": "Marcado. Di el texto nuevo y lo cambio", "piece": "Marqué {0} letras. Di el texto nuevo y lo cambio", "piece_do": "eliminar selección · aplicar negrita · cancelar",
        "inverted": "Marqué de «{0}» a «{1}»: es el orden del texto", "nothing": "No hay nada marcado. Di «seleccionar» y la palabra",
        "where": "Dónde aparece «{0}»", "only": "Solo aparece {0} veces", "no_join": "Aquí no hay ningún espacio que quitar",
        "cannot": "Aquí no puedo leer el texto: no toqué nada", "docs": "En Google Docs aún no sé hacer eso: no toqué nada",
        "nothing_back": "No hay nada que deshacer: lo último se escribió", "no_word": "No hay ninguna palabra delante del cursor",
        "none_after": "No encontré «{0}» después del cursor", "end": "No hay texto después del cursor",
    },
}


class Marks:
    """Lo que está marcado y se puede cambiar, borrar o recorrer. `word` es None si se marcó con teclas, sin poder leerlo."""

    def __init__(self, target, places, index, text, window, cursor):
        self.target, self.places, self.index, self.window = target, places, index, window
        self.cursor = cursor                # dónde se estaba escribiendo: "cancelar" vuelve allí
        self.word = self.original = text
        self.asking, self.suggestions, self.contexts = False, [], []


class WordEditor:
    """`press(tecla)` y `write(texto)` van a la ventana activa; `undo()` es su Ctrl+Z. `do(orden)` devuelve True; 'failed';
    'keys', si aquí no se puede leer y hay que hacerlo con teclas; o None si al final no era una orden: hay que escribirla."""

    def __init__(self, press, write, undo, window, language, suggestions=lambda word: [], sign=lambda target: "", field=Field, docs=in_google_docs):
        self._press, self._write, self._undo, self._window, self._language = press, write, undo, window, language
        self._suggestions, self._sign, self._field, self._docs = suggestions, sign, field, docs
        self._notice, self._marks, self._until = ((), 0, None), None, 0
        self._last = None       # lo último que se obedeció, por si era texto: [frase, (texto, cursor...) de antes, ventana, ¿se hizo?]

    # --- lo que el resto pregunta ---
    @property
    def marks(self):
        """Lo marcado, si sigue siendo de esta ventana y es reciente."""
        if self._marks and (time.time() > self._until or self._window() != self._marks.window):
            self.forget()
        return self._marks

    @property
    def lines(self):
        """Lo que hay que enseñar ahora."""
        lines, until, window = self._notice
        return lines if time.time() < until and self._window() == window else ()

    def forget(self):
        self._marks, self._notice = None, ((), 0, None)

    def before_writing(self):
        """Se va a dictar texto. True si va encima de lo marcado."""
        marks = self.marks
        self.forget()
        self._last = None
        if marks and marks.asking:      # no contestó a "¿cuál borro?": sigue donde estaba, y no encima de esa palabra
            self._go_back(marks)
            return False
        return bool(marks)

    def remember(self, phrase):
        """Antes de obedecer: cómo está todo, para "era texto"."""
        self._last = [phrase, self._in_field(lambda field: field.read(), 0.6), self._window(), True] if phrase else None

    def nothing_done(self):
        """Lo último no se pudo hacer: "era texto" no tiene nada que deshacer."""
        if self._last:
            self._last[3] = False

    def do(self, order):
        return getattr(self, "_" + order.kind)(order)

    # --- piezas ---
    def _t(self, name, *values):
        return _TEXTS["pt" if self._language().lower().startswith("pt") else "es"][name].format(*values)

    def _tell(self, *lines, seconds=NOTICE_SECONDS):
        self._notice = tuple(line for line in lines if line), time.time() + seconds, self._window()

    def _in_field(self, work, seconds=_UIA_SECONDS):
        """work(campo) en otro hilo y con límite: un programa colgado no puede parar la voz. None si no se puede leer."""
        return None if self._docs() else nb._in_time(lambda: work(self._field()), seconds)

    def _cannot(self):
        self._tell(self._t("docs" if self._docs() else "cannot"), self._t("was_text"))
        return "failed"

    def _none(self, *targets):
        self.forget()
        self._tell(self._t("none_two" if len(targets) > 1 else "none", *targets), self._t("was_text"))
        return "failed"

    def _search(self, target, step=0, pick=None, asking=False):
        """Marca lo buscado. (texto, inicio, fin, parecido) de lo marcado; [] si no está; None si aquí no se puede."""
        marks = self.marks

        def work(field):
            read = field.read()
            if read is None:
                return None
            text, start, end = read
            first = max(0, start - NEAR)
            places = [(first + a, first + b, alike) for a, b, alike in find(text[first:end + NEAR], target, self._sign(target))]
            if not places:
                return []
            again = step or (1 if marks and pick is None and fold(marks.target) == fold(target) and end > start else 0)
            if pick is not None:
                index = pick
                if index >= len(places):
                    return []
            elif again > 0:
                index = next((i for i, place in enumerate(places) if place[0] >= end), 0)
            elif again < 0:
                index = next((i for i in reversed(range(len(places))) if places[i][0] < start), len(places) - 1)
            else:
                index = nearest(places, start, len(text))
            if not field.select(text, *places[index][:2]):
                return None
            return text, start, places, index

        found = self._in_field(work)
        if not found:
            return found
        text, start, places, index = found
        chosen = places[index]
        new = Marks(target, places, index, text[chosen[0]:chosen[1]], self._window(), marks.cursor if marks else start)
        new.asking = asking
        new.contexts = [around(text, a, b) for a, b, _ in places]
        self._marks, self._until = new, time.time() + ALIVE_SECONDS
        return (text, *chosen)

    def _list(self):
        """Las apariciones numeradas; siempre se ve la marcada."""
        marks = self._marks
        first = max(0, min(marks.index - SHOWN // 2, len(marks.contexts) - SHOWN))
        return [f"{'►' if i == marks.index else '   '} {i + 1}   {marks.contexts[i]}" for i in range(first, min(first + SHOWN, len(marks.contexts)))]

    def _show_marked(self):
        marks = self._marks
        if not marks.target:
            self._tell(self._t("blind") if marks.word is None else self._t("piece", len(marks.word)), self._t("piece_do"), seconds=ALIVE_SECONDS)
            return True
        many = len(marks.places) > 1
        options = "   ".join(self._t("option", i, word) for i, word in enumerate(marks.suggestions, 1))
        self._tell(self._t("marked_of", marks.word, marks.index + 1, len(marks.places)) if many else self._t("marked", marks.word),
                   options, *(self._list() if many else ()), self._t("do_many" if many else "do"), seconds=ALIVE_SECONDS)
        return True

    def _show_question(self):
        marks = self._marks
        if len(marks.places) > 1:
            self._tell(self._t("which", marks.word), *self._list(), self._t("ask"), seconds=ALIVE_SECONDS)
        else:
            self._tell(self._t("not_same", marks.target, marks.word), self._t("ask_one"), seconds=ALIVE_SECONDS)
        return True

    def _delete_marked_word(self):
        """Borra lo que está marcado, si sigue siendo lo que se marcó."""
        marks = self._marks
        if marks.word is None:
            self._press("backspace")
            self.forget()
            return True

        def work(field):
            text, start, end = field.read()
            if text[start:end] != marks.word:
                return False
            wide = with_its_space(text, start, end)
            return wide == (start, end) or field.select(text, *wide) or field.select(text, start, end)

        if not self._in_field(work):
            self.forget()
            return self._cannot()
        self._press("backspace")
        self.forget()
        self._tell(self._t("deleted", marks.word if len(marks.word) < 40 else marks.word[:38] + "…"), self._t("back"))
        return True

    def _go_back(self, marks):
        """El cursor vuelve a donde se estaba escribiendo."""
        if marks.cursor is None or not self._in_field(lambda field: field.put_cursor(field.read()[0], marks.cursor)):
            self._press("right")        # suelta la selección: si no, lo siguiente que se dictara la borraría

    def marked_with_keys(self):
        """Se marcó con teclas: también vale "cancelar", y no puede escribirse encima."""
        before = self._last and self._last[1]
        self._marks = Marks("", [(0, 0, 1.0)], 0, None, self._window(), before[1] if before else None)
        self._until = time.time() + ALIVE_SECONDS
        self._tell(self._t("blind"), self._t("piece_do"), seconds=ALIVE_SECONDS)

    # --- cada orden ---
    def _select(self, order):
        found = self._search(order.target)
        if not found:
            if order.unit == "named" and found == []:
                return None     # "selecionar palavra certa": no está escrita, así que se estaba dictando
            return self._cannot() if found is None else self._none(order.target)
        return self._offer()

    def _offer(self):
        """Enseña lo marcado, con lo que el corrector pondría en su lugar."""
        self._marks.suggestions = [word for word in self._suggestions(self._marks.word) if fold(word) != fold(self._marks.word)][:4]
        return self._show_marked()

    def _delete(self, order):
        found = self._search(order.target, asking=True)
        if not found:
            if order.unit == "named" and found == []:
                return None
            return self._cannot() if found is None else self._none(order.target)
        if len(self._marks.places) > 1 or found[3] < SAME:
            return self._show_question()
        return self._delete_marked_word()

    def _go(self, order):
        def work(field):
            read = field.read()
            if read is None:
                return None
            text, start, end = read
            first = max(0, start - NEAR)
            places = find(text[first:end + NEAR], order.target, self._sign(order.target))
            if not places:
                return []
            place = places[nearest(places, start - first, len(text))]
            return field.put_cursor(text, first + place[1 if order.ahead else 0]) or None

        self.forget()
        found = self._in_field(work)
        return True if found else self._cannot() if found is None else self._none(order.target)

    def _range(self, order):
        def work(field):
            read = field.read()
            if read is None:
                return None
            text, start, end = read
            first = max(0, start - NEAR)
            near = text[first:end + NEAR]
            ends = [[(first + a, first + b) for a, b, _ in find(near, target, self._sign(target))] if target else [None] for target in (order.target, order.other)]
            missing = [target for target, places in zip((order.target, order.other), ends) if not places]
            if missing:
                return "missing", missing
            cursor = start
            pairs = [(a, b) for a in ends[0] for b in ends[1] if (b[1] if b else len(text)) > (a[0] if a else cursor) and (a is None or a != b)]
            inverted = not pairs and all((order.target, order.other))
            if inverted:
                pairs = [(b, a) for a in ends[0] for b in ends[1] if a != b]
            if not pairs:
                return ("missing", [order.other]) if order.target else ("after", order.other)
            # el trozo más corto y, si empatan, el más cercano: si no era ese, es el que menos estropea
            a, b = min(pairs, key=lambda pair: ((pair[1][1] if pair[1] else len(text)) - (pair[0][0] if pair[0] else cursor),
                                                abs((pair[0][0] if pair[0] else cursor) - cursor)))
            if not field.select_between(text, a, b):
                return None
            time.sleep(0.05)
            _, start, end = field.read()
            return "inverted" if inverted else "marked", text[start:end], start, cursor

        self.forget()
        found = self._in_field(work)
        if not found or (found[0] != "missing" and not found[1]):
            return self._cannot()
        if found[0] == "missing":
            return self._none(*found[1])
        if found[0] == "after":
            self._tell(self._t("none_after", found[1]) if found[1] else self._t("end"), self._t("was_text"))
            return "failed"
        kind, piece, start, cursor = found
        self._mark_piece(piece, start, cursor)
        self._tell(self._t("inverted", order.other, order.target) if kind == "inverted" else self._t("piece", len(piece)), self._t("piece_do"), seconds=ALIVE_SECONDS)
        return True

    def _mark_piece(self, piece, start, cursor):
        self._marks = Marks("", [(start, start + len(piece), 1.0)], 0, piece, self._window(), cursor)
        self._until = time.time() + ALIVE_SECONDS

    def _region(self, order):
        """"seleccionar palabra" (la última), "línea" o "párrafo"."""
        def work(field):
            read = field.read()
            if read is None:
                return None
            text, cursor, _ = read
            if order.target == "word":
                word = last_word(text[:cursor].translate(_AS_NEWLINES))
                if not word:
                    return "", cursor, cursor
                return (word, cursor - len(word), cursor) if field.select(text, cursor - len(word), cursor) else None
            if (field.select_line() if order.target == "line" else field.select_paragraph()) is None:
                return None
            time.sleep(0.05)
            text, start, end = field.read()
            return text[start:end], start, cursor

        self.forget()
        found = self._in_field(work) if order.target != "all" else None
        if found is None:
            return "keys"
        if not found[0]:
            self._tell(self._t("no_word" if order.target == "word" else "end"), self._t("was_text"))
            return "failed"
        self._mark_piece(*found)
        if order.target == "word":
            self._marks.target = re.match(r"\w+", found[0]).group()
        return self._offer() if self._marks.target else self._show_marked()

    def _pick(self, order):
        marks = self._marks
        if order.count > len(marks.places):
            self._tell(self._t("only", len(marks.places)), *self._list(), seconds=ALIVE_SECONDS)
            return "failed"
        return self._again(pick=order.count - 1)

    def _again(self, **where):
        """Otra aparición de lo mismo: marcarla o, si se preguntó cuál y se dijo cuál, borrarla."""
        asking, before = self._marks.asking, len(self._marks.places)
        if not self._marks.target:
            return self._show_marked()
        if not self._search(self._marks.target, asking=asking, **where):
            self.forget()
            return self._cannot()
        if asking:
            # el texto cambió desde que se leyeron los números: se pregunta otra vez
            return self._delete_marked_word() if "pick" in where and len(self._marks.places) == before else self._show_question()
        return self._offer()

    def _next(self, order):
        return self._again(step=1)

    def _previous(self, order):
        return self._again(step=-1)

    def _suggestion(self, order):
        marks = self._marks
        if order.count > len(marks.suggestions):
            return self._show_marked() and "failed"
        word = marks.suggestions[order.count - 1]
        self._write(word[:1].upper() + word[1:] if marks.word[:1].isupper() else word)
        self.forget()
        return True

    def _case(self, order):
        marks = self._marks
        if marks.word is None:
            return self._cannot()
        word = next_case(marks.word)
        self._write(word)

        def work(field):
            limit = time.monotonic() + 0.8
            start = marks.places[marks.index][0]
            while time.monotonic() < limit:
                text = field.read()[0]
                if text[start:start + len(word)] == word:
                    return field.select(text, start, start + len(word))
                time.sleep(0.03)

        if not self._in_field(work):
            self.forget()       # se cambió, pero ya no está marcada
            return True
        marks.word, marks.suggestions = word, []
        return self._show_marked()

    def _delete_marked(self, order):
        return self._delete_marked_word()

    def _accept(self, order):
        """Se queda así, con el cursor detrás."""
        def work(field):
            text, _, end = field.read()
            return field.put_cursor(text, end)

        if not self._in_field(work):
            self._press("right")
        self.forget()
        return True

    def _cancel(self, order):
        """Como estaba: la palabra sin cambiar y el cursor donde se escribía."""
        marks = self._marks
        if marks.word != marks.original:
            self._write(marks.original)
            time.sleep(0.1)
        self.forget()
        self._go_back(marks)
        return True

    def _where(self, order):
        marks = self.marks
        if not marks or not marks.target:
            self._tell(self._t("nothing"))
            return "failed"
        self._tell(self._t("where", marks.word), *self._list(), self._t("ask" if marks.asking else "do_many"), seconds=ALIVE_SECONDS)
        return True

    def _join(self, order):
        """Quita los espacios de lo marcado o, sin nada marcado, el que separa las dos últimas palabras."""
        def work(field):
            read = field.read()
            if read is None:
                return None
            text, start, end = read
            if start == end:
                word = re.search(r"\S+\Z", text[:start])
                if not word or text[word.start() - 1:word.start()] != " ":
                    return False
                spaces = re.search(r" +\Z", text[:word.start()])
                return field.select(text, spaces.start(), start) and word.group()
            piece = text[start:end].rstrip(_BREAKS)
            if " " not in piece.strip() or any(mark in piece for mark in _BREAKS):
                return False
            return field.select(text, start, start + len(piece)) and re.sub(r"(?<=\S) +(?=\S)", "", piece)

        self.forget()
        joined = self._in_field(work)
        if not joined:
            if joined is None:
                return self._cannot()
            self._tell(self._t("no_join"), self._t("was_text"))
            return "failed"
        self._write(joined)
        return True

    def _was_text(self, order):
        """Deshace lo que se obedeció y deja el cursor donde estaba. La frase que hay que escribir; 'failed' si no hay."""
        last, self._last = self._last, None
        self.forget()
        if not last or last[2] != self._window():
            self._tell(self._t("nothing_back"))
            return "failed"
        phrase, before, _, done = last
        if before is None:
            if done:
                self._undo()
            return phrase
        previous = None
        for _ in range(12 if done else 0):      # cada programa agrupa a su manera: se deshace mirando, y ni una vez de más
            now = self._in_field(lambda field: field.read())
            if now is None or now[0] == before[0] or (previous is not None and (now[0] == previous or len(now[0]) >= len(before[0]))):
                break
            previous = now[0]
            self._undo()
            self._in_field(lambda field: _changed(field, previous))
        # con algo marcado, el texto habría ido encima
        self._in_field(lambda field: field.select(field.read()[0], *before[1:]) if before[1] < before[2] else field.put_cursor(field.read()[0], before[1]))
        return phrase


def _changed(field, text, seconds=0.6):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        if field.read()[0] != text:
            return True
        time.sleep(0.03)
    return False
