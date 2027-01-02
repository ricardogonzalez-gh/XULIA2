"""Encuentra en lo dictado las palabras que no existen, con el corrector ortográfico del propio Windows.

El modelo de dictado escribe por sonidos y a veces inventa: "vio" por "viu", "Vinafzepp" por "WhatsApp". Windows trae el
corrector de los idiomas instalados: no usa Internet ni hay que distribuir un diccionario. Si no está, no se corrige nada.
"""
import ctypes
import difflib
import re
import threading

_WORD = re.compile(r"[^\W\d_]+(?:-[^\W\d_]+)*")
# Existen o casi, pero dichas así son siempre la otra: "aliais" es de "aliar", con "vós"
_ALWAYS = {"pt": {"aliais": "aliás", "aláis": "aliás", "alias": "aliás"}}
# Suenan igual; vale la primera que exista
_SAME_SOUND = {"pt": ((r"io$", "iu"), (r"eo$", "eu"), (r"oo$", "ou"), (r"ss", "ç"), (r"ç", "ss"), (r"s(?=[ei])", "c"), (r"c(?=[ei])", "s"),
                      (r"(?<=[aeiou])s(?=[aeiou])", "z"), (r"z", "s"), (r"x", "ch"), (r"ch", "x"), (r"j(?=[ei])", "g"), (r"g(?=[ei])", "j"),
                      (r"u(?=[bcdfgjmnpqstvxz]|$)", "l"), (r"l(?=[bcdfgjmnpqstvxz]|$)", "u"), (r"i", "e"), (r"u", "o"))}
# "hiperligações", "microblog": bien formadas, aunque el corrector no las traiga
_PREFIX = {"pt": r"(?:hiper|super|micro|macro|mini|multi|inter|intra|auto|tele|v[ií]deo|foto|neuro|s[oó]cio|psico|bio|geo|eco|cardio|eletro|agro|aero|ciber|"
                 r"nano|mega|semi|sub|pluri|poli|pseudo|anti|contra|extra|infra|ultra|re|des)(?:-|(?=[^-]))",
           "es": r"(?:hiper|super|micro|macro|mini|multi|inter|intra|auto|tele|v[ií]deo|foto|neuro|socio|psico|bio|geo|eco|cardio|electro|agro|aero|ciber|"
                 r"nano|mega|semi|sub|pluri|poli|pseudo|anti|contra|extra|infra|ultra|re|des)(?:-|(?=[^-]))"}
# El modelo del equipo no conoce las siglas dichas letra a letra. Escribe lo que suena, o un resto: "CPF" -> "Cep", "GPS" -> "Gp", "INSS" -> "N"
_NO_VOWELS = re.compile(r"[b-df-hj-np-tv-xz]+", re.I)
_FOREIGN_END = re.compile(r"\w{0,2}[bcdfgkpqtv]", re.I)     # ninguna palabra corta acaba así: "Cep"
_NO_ACRONYM = re.compile(r"k+|(?:rs)+|h+m*|m+|p?s+t?|b?r+|z+|[sd]rs?|vs|k?hz", re.I)      # risas, ruidos y abreviaturas
_here = threading.local()   # un corrector por hilo


def _interfaces():
    from ctypes import POINTER, c_int, c_ulong, c_void_p, c_wchar_p
    from comtypes import COMMETHOD, GUID, HRESULT, IUnknown

    def gives(name, kind, *takes, prop=False):
        return COMMETHOD(["propget"] if prop else [], HRESULT, name, *takes, (["out", "retval"], POINTER(kind), "result"))

    class Error(IUnknown):
        _iid_ = GUID("{B7C82D61-FBE8-4B47-9B27-6C0D2E0DE0A3}")
        _methods_ = [gives("StartIndex", c_ulong, prop=True), gives("Length", c_ulong, prop=True)]

    class Errors(IUnknown):
        _iid_ = GUID("{803E3BD4-2828-4410-8290-418D1D73C762}")
        _methods_ = [gives("Next", POINTER(Error))]

    class Strings(IUnknown):
        _iid_ = GUID("{00000101-0000-0000-C000-000000000046}")
        _methods_ = [COMMETHOD([], HRESULT, "Next", (["in"], c_ulong, "count"), (["in"], POINTER(c_void_p), "found"), (["in"], POINTER(c_ulong), "got"))]

    class Checker(IUnknown):
        _iid_ = GUID("{B6FD0B71-E2BC-4653-8D05-F197E412770B}")
        _methods_ = [gives("LanguageTag", c_wchar_p, prop=True), gives("Check", POINTER(Errors), (["in"], c_wchar_p, "text")),
                     gives("Suggest", POINTER(Strings), (["in"], c_wchar_p, "word"))]

    class Factory(IUnknown):
        _iid_ = GUID("{8E018A9D-2415-4677-BF08-794EA61F94BB}")
        _methods_ = [gives("SupportedLanguages", POINTER(Strings), prop=True), gives("IsSupported", c_int, (["in"], c_wchar_p, "tag")),
                     gives("CreateSpellChecker", POINTER(Checker), (["in"], c_wchar_p, "tag"))]
    return Factory, GUID("{7AB36653-1796-484B-BDFA-E74F1DB7C1DC}")


def _checker(language):
    known = _here.__dict__.setdefault("checkers", {})
    if language not in known:
        known[language] = None
        try:
            import comtypes
            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except OSError:
                pass    # el hilo ya tenía COM, de otro tipo
            factory, clsid = _interfaces()
            factory = comtypes.CoCreateInstance(clsid, interface=factory)
            if factory.IsSupported(language):
                known[language] = factory.CreateSpellChecker(language)
        except Exception as exc:
            print("Sin corrector ortográfico:", type(exc).__name__, exc)
    return known[language]


def exists(word, language):
    """También True si no hay corrector: sin saberlo, no se toca."""
    checker = _checker(language)
    if checker is None:
        return True
    try:
        return not checker.Check(word).Next()
    except Exception:
        return True


def _compound(word, language):
    """Un prefijo y una palabra que existe; "ss" y "rr" son la "s" y la "r" de siempre: "minissaia"."""
    found = re.match(_PREFIX.get(language[:2], r"(?!)"), word, re.I)
    rest = word[found.end():] if found else ""
    rest = rest[1:] if rest[:2] in ("ss", "rr") else rest
    return len(rest) > 3 and exists(rest, language)


def _suggested(word, language):
    """Lo que el corrector pondría en su lugar, de más a menos probable."""
    strings, got = _checker(language).Suggest(word), ctypes.c_ulong()
    while True:
        found = ctypes.c_void_p()
        strings.Next(1, ctypes.byref(found), ctypes.byref(got))
        if not got.value or not found.value:
            return
        text = ctypes.wstring_at(found.value)
        ctypes.windll.ole32.CoTaskMemFree(found)
        yield text


def suggestions(word, language):
    """Lo mismo, en una lista; vacía si no hay corrector."""
    try:
        return list(_suggested(word, language)) if _checker(language) is not None else []
    except Exception:
        return []


# Existen y suenan igual: el corrector no las ve. Aquí, las que no salen cambiando letras (_ALIKE)
_TOGETHER = {"pt": (("mas", "mais", "más"), ("porque", "por que", "porquê", "por quê"), ("onde", "aonde"), ("senão", "se não"), ("afim", "a fim"),
                    ("tampouco", "tão pouco"), ("demais", "de mais"), ("a", "à", "há"), ("acerca", "a cerca", "há cerca"), ("contudo", "com tudo"),
                    ("sobretudo", "sobre tudo"), ("nenhum", "nem um"), ("agente", "a gente"), ("portanto", "por tanto"), ("enfim", "em fim")),
             "es": (("porque", "por qué", "por que", "porqué"), ("sino", "si no"), ("haber", "a ver"), ("hay", "ahí", "ay"), ("tampoco", "tan poco"),
                    ("también", "tan bien"), ("asimismo", "así mismo"), ("sobretodo", "sobre todo"), ("halla", "haya", "allá"))}
# Letras que se pueden cambiar sin que cambie (casi) el sonido
_ALIKE = {"pt": ((r"ss(?=[ei])", "c"), (r"c(?=[ei])", "ss"), (r"ss", "ç"), (r"ç", "ss"), (r"\bs(?=[ei])", "c"), (r"\bc(?=[ei])", "s"), (r"(?<=[nrl])s(?=[ei])", "c"),
                 (r"(?<=[nrl])c(?=[ei])", "s"), (r"(?<=[aeiou])s(?=[aeiou])", "z"), (r"z", "s"), (r"x", "ch"), (r"ch", "x"), (r"j(?=[ei])", "g"),
                 (r"g(?=[ei])", "j"), (r"u(?=[bcdfgjmnpqstvxz]|$)", "l"), (r"l(?=[bcdfgjmnpqstvxz]|$)", "u"), (r"\be", "i"), (r"\bi", "e"), (r"e(?!$)", "i"),
                 (r"i(?!$)", "e"), (r"o(?!$)", "u"), (r"u(?!$)", "o"), (r"az$", "ás"), (r"ás$", "az"), (r"ez$", "ês"), (r"ês$", "ez"), (r"oz$", "ós"),
                 (r"ós$", "oz"), (r"\bh", ""), (r"\b(?=[aeiou])", "h"), (r"á$", "ar"), (r"ar$", "á"), (r"ê$", "er"), (r"er$", "ê"), (r"am$", "ão"), (r"ão$", "am")),
          "es": ((r"b", "v"), (r"v", "b"), (r"ll", "y"), (r"y", "ll"), (r"s", "z"), (r"z", "s"), (r"s(?=[ei])", "c"), (r"c(?=[ei])", "s"),
                 (r"g(?=[eié])", "j"), (r"j(?=[eié])", "g"), (r"\bh", ""), (r"\b(?=[aeiou])", "h"), (r"x(?=[bcdfgptv])", "s"), (r"s(?=[cptv])", "x"))}
_ACCENTS = {"pt": ("aáâãà", "eéê", "ií", "oóôõ", "uú"), "es": ("aá", "eé", "ií", "oó", "uúü", "nñ")}


def alike(word, language):
    """Palabras que existen y suenan como esta, que también existe: "está" y "esta", "sessão" y "seção", "mas" y "mais"."""
    plain, found = word.lower(), []
    for group in _TOGETHER.get(language[:2], ()):
        if plain in group:
            found += group
    if _checker(language) is None:
        return [other for other in found if other != plain]
    for letters in _ACCENTS.get(language[:2], ()):
        for place in (match.start() for match in re.finditer(f"[{letters}]", plain)):
            found += [plain[:place] + other + plain[place + 1:] for other in letters]
    for pattern, other in _ALIKE.get(language[:2], ()):
        found += [plain[:match.start()] + other + plain[match.end():] for match in re.finditer(pattern, plain)]
    return [other for other in dict.fromkeys(found) if other != plain and all(len(part) > 1 or part in "aeoàéyó" for part in other.split())
            and exists(other, language)]


def _first_suggestion(word, language):
    return next(_suggested(word, language), "")


def _same_sound(word, language):
    for pattern, other in _SAME_SOUND.get(language[:2], ()):
        for match in re.finditer(pattern, word):
            candidate = word[:match.start()] + other + word[match.end():]
            if exists(candidate, language):
                return candidate
    return None


def corrected(text, language):
    """(texto, palabras que siguen sin existir). Las que van con mayúscula son nombres: no se cambian aquí."""
    unknown = []

    def fix(match):
        word = match.group()
        always = _ALWAYS.get(language[:2], {}).get(word.lower())
        if always:
            return always.capitalize() if word[0].isupper() else always
        if len(word) < 3 or exists(word, language):
            return word
        if word.islower():
            better = _same_sound(word, language)
            try:
                better = better or next(s for s in [_first_suggestion(word, language)] if s.lower() == word)     # excel -> Excel
            except Exception:
                pass
            if better:
                return better
        if not _compound(word, language):
            unknown.append(word)
        return word
    return _WORD.sub(fix, text), unknown


def _spelled_out(word, language):
    """"html", "Gp": sin vocales y no es una palabra, ni una risa."""
    return 1 < len(word) < 6 and not word.isupper() and bool(_NO_VOWELS.fullmatch(word)) and not _NO_ACRONYM.fullmatch(word) and not exists(word.lower(), language)


def doubtful(text, unknown, language):
    """Las palabras por las que vale la pena preguntar a otro reconocedor: las que no existen y los restos de una sigla."""
    def rest(word):
        return word[:1].isupper() and (len(word) == 1 or not word.isupper()) and bool(_FOREIGN_END.fullmatch(word) or _NO_VOWELS.fullmatch(word))
    return [word for word in _WORD.findall(text) if word in unknown or _spelled_out(word, language) or rest(word)]


def with_acronyms(text, language):
    """"html" -> "HTML", "ibge" -> "IBGE"."""
    def fix(match):
        word = match.group()
        if word.isupper() or not 1 < len(word) < 7 or exists(word, language):
            return word
        if _spelled_out(word, language):
            return word.upper()
        return next((other for other in suggestions(word, language) if other.isupper() and other.lower() == word.lower()), word)
    return _WORD.sub(fix, text)


def patched(text, unknown, other, language, asked=()):
    """`text` con las palabras de `unknown` como las escribió otro reconocedor, si alrededor los dos dicen lo mismo. `other` puede
    ser solo el trozo donde están. Las demás de `asked` existen: solo se cambian por una sigla."""
    def plain(word):
        return re.sub(r"[^\w]", "", word.lower())
    mine, theirs = list(re.finditer(r"\S+", text)), other.split()
    unknown, asked = {plain(word) for word in unknown}, {plain(word) for word in (*unknown, *asked)}
    words, heard = [plain(m.group()) for m in mine], [plain(word) for word in theirs]
    near = [place for place, word in enumerate(words) if word in asked]
    if not near:
        return text
    if len(heard) < len(words) - 3:     # el trozo se busca alrededor de cada una: "de" o "a" están por toda la frase
        best = max(near, key=lambda place: len(set(words[max(0, place - 4):place + 5]) & set(heard)))
        last = max(place for place in near if place - best <= len(heard))
        first = max(0, best - 4)
        mine, words = mine[first:last + 5], words[first:last + 5]
    for kind, start, end, other_start, other_end in reversed(difflib.SequenceMatcher(None, words, heard, False).get_opcodes()):
        if kind != "replace" or end - start > 2 or other_end - other_start > 3:
            continue
        new = [word.rstrip(".,?!") for word in theirs[other_start:other_end]]
        joined = re.sub(r"\W", "", "".join(new))
        if unknown & set(words[start:end]):
            # "hiperligações" estaba bien: "hiper ligações". Y si el otro tampoco la conoce, se queda como estaba
            if "".join(words[start:end]) == joined or any(
                    word.islower() and not _spelled_out(word, language) and not exists(word, language) for word in new):
                continue
        elif not (asked & set(words[start:end]) and len(joined) > 1 and (joined.isupper() or _NO_VOWELS.fullmatch(joined))):
            continue
        tail = re.search(r"[.,?!]*$", mine[end - 1].group()).group()
        text = text[:mine[start].start()] + " ".join(new) + tail + text[mine[end - 1].end():]
    return text
