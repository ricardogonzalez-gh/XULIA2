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
        unknown.append(word)
        return word
    return _WORD.sub(fix, text), unknown


def patched(text, unknown, other):
    """`text` con las palabras de `unknown` como las escribió otro reconocedor, si alrededor los dos dicen lo mismo."""
    mine, theirs = list(re.finditer(r"\S+", text)), other.split()

    def plain(word):
        return re.sub(r"[^\w]", "", word.lower())
    blocks = difflib.SequenceMatcher(None, [plain(m.group()) for m in mine], [plain(w) for w in theirs], False).get_opcodes()
    for kind, start, end, other_start, other_end in reversed(blocks):
        words = [plain(m.group()) for m in mine[start:end]]
        if kind != "replace" or end - start > 2 or other_end - other_start > 3 or not any(plain(w) in words for w in unknown):
            continue
        tail = re.search(r"[.,?!]*$", mine[end - 1].group()).group()
        text = text[:mine[start].start()] + " ".join(theirs[other_start:other_end]).rstrip(".,?!") + tail + text[mine[end - 1].end():]
    return text
