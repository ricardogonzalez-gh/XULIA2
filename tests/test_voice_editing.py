"""Corregir lo dictado diciendo la palabra: qué frase es una orden, qué se encuentra y cómo queda el texto.

    python -m unittest tests.test_voice_editing      (desde la raíz del repositorio)

El campo de texto está en memoria: no se lee ni se toca ninguna ventana.
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import voice_editing as ve  # noqa: E402
import xulia2  # noqa: E402
from natural_punctuation import Heard  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402


class Page:
    """Un campo de texto con cursor, selección y Ctrl+Z."""

    def __init__(self, text, cursor=None):
        self.text, self.past = text, []
        self.start = self.end = len(text) if cursor is None else cursor

    def read(self):
        return self.text, self.start, self.end

    def select(self, text, start, end):
        assert text == self.text and 0 <= start <= end <= len(text)
        self.start, self.end = start, end
        return True

    def select_between(self, text, first, last):
        return self.select(text, first[0] if first else self.start, last[1] if last else len(text))

    def _until_break(self):
        end = self.text.find("\n", self.start)
        self.start, self.end = self.text.rfind("\n", 0, self.start) + 1, end if end >= 0 else len(self.text)
        return self.text[self.start:self.end]

    select_line = select_paragraph = _until_break

    def put_cursor(self, text, place):
        return self.select(text, place, place)

    def write(self, text):
        self.past.append((self.text, self.start, self.end))
        self.text = self.text[:self.start] + text + self.text[self.end:]
        self.start = self.end = self.start + len(text)

    def press(self, key, presses=1, interval=0):
        if key == "right":
            self.start = self.end
            return
        assert key == "backspace", key
        for _ in range(presses):
            if self.start == self.end:
                self.start -= 1
            self.write("")

    def undo(self):
        if self.past:
            self.text, self.start, self.end = self.past.pop()

    @property
    def shown(self):
        """El texto con lo seleccionado entre corchetes, o el cursor como "|"."""
        chosen = f"[{self.text[self.start:self.end]}]" if self.start < self.end else "|"
        return self.text[:self.start] + chosen + self.text[self.end:]


def dictating(text, language="pt-BR", cursor=None, suggestions=()):
    who, page = assistant(language), Page(text, cursor)
    who.dictation_mode, who.page, who.window = True, page, 7
    with contextlib.redirect_stdout(io.StringIO()):
        who.dictation_replacements = who._load_replacements_from_file(os.path.join(ROOT, "patterns.pt-BR.txt" if language == "pt-BR" else "patterns.txt"))
    who._words = ve.WordEditor(page.press, page.write, page.undo, lambda: who.window, lambda: language, lambda word: list(suggestions),
                               who._sign_called, field=lambda: page, docs=lambda: False)
    who._place, who.last_phrases = lambda: (None, "Documento"), []
    who._read_before_cursor = lambda: page.text[:page.start][-300:]
    who._paste_text = lambda text, settle=0: page.write(text) or True
    return who


def say(who, *phrases):
    """Las teclas van al campo de memoria: ninguna sale de aquí."""
    keys = mock.Mock(press=who.page.press, hotkey=getattr(who, "hotkey", mock.Mock()))
    with contextlib.redirect_stdout(io.StringIO()), mock.patch.object(xulia2, "pyautogui", keys):
        for phrase in phrases:
            who._handle_command(phrase)


def order(phrase, language="pt-BR"):
    return ve.understand(phrase, language)


class WhatIsAnOrder(unittest.TestCase):
    ORDERS = {
        "pt-BR": {
            "selecionar casa": ("select", "casa"), "Selecione casa.": ("select", "casa"), "seleciona a casa": ("select", "a casa"),
            "selecionar a palavra casa": ("select", "casa"), "selecionar tudo": ("region", "all"),
            "selecionar a linha": ("region", "line"), "selecionar parágrafo": ("region", "paragraph"), "selecionar a palavra": ("region", "word"),
            "apagar casa": ("delete", "casa"), "excluir a palavra casa": ("delete", "casa"), "delete casa": ("delete", "casa"),
            "suprimir casa": ("delete", "casa"), "ir para depois de casa": ("go", "casa"), "cursor antes da casa": ("go", "casa"),
            "selecionar de casa até rua": ("range", "casa"), "selecionar casa até o fim": ("range", "casa"), "selecionar entre casa e rua": ("range", "casa"),
            "selecionar daqui até rua": ("range", ""), "selecionar até o fim": ("range", ""), "selecionar a partir de casa": ("range", "casa"),
            "juntar": ("join", ""), "junta isso": ("join", ""), "aplicar negrito": ("format", "negrita"), "em itálico": ("format", "cursiva"),
            "desfazer": ("key", "deshacer"), "seta para baixo": ("key", "cursor_down"), "campo seguinte": ("key", "siguiente_campo"),
            "seta direita três vezes": ("key", "cursor_right"), "confirmar duas vezes": ("key", "enter"), "apagar": ("key", "backspace"),
        },
        "es-ES": {
            "seleccionar casa": ("select", "casa"), "selecciona la palabra casa": ("select", "casa"), "seleccionar todo": ("region", "all"),
            "seleccionar línea": ("region", "line"), "borrar casa": ("delete", "casa"), "eliminar la palabra casa": ("delete", "casa"),
            "ir después de casa": ("go", "casa"), "ir antes del parque": ("go", "parque"), "seleccionar desde casa hasta calle": ("range", "casa"),
            "seleccionar entre casa y calle": ("range", "casa"), "seleccionar desde aquí hasta el final": ("range", ""),
            "todo junto": ("join", ""), "aplicar cursiva": ("format", "cursiva"), "deshacer": ("key", "deshacer"),
            "flecha derecha tres veces": ("key", "cursor_right"),
        },
    }
    UNITS = {
        "pt-BR": {"apagar a última linha": (1, "lines", False), "suprimir palavra": (1, "words", True), "suprimir duas palavras": (2, "words", True),
                  "apagar as duas últimas palavras": (2, "words", False), "apagar parágrafo": (1, "paragraphs", False),
                  "apagar palavra três vezes": (3, "words", False), "suprimir palavra 2 vezes": (2, "words", True),
                  "apagar próxima palavra": (1, "words", True), "apagar palavra anterior": (1, "words", False)},
        "es-ES": {"borrar la última línea": (1, "lines", False), "suprimir palabra": (1, "words", True), "borrar párrafo": (1, "paragraphs", False),
                  "borrar palabra siguiente": (1, "words", True)},
    }
    WORDS = {
        "pt-BR": ("selecionar as melhores fotos da viagem", "apagar a luz da sala toda", "apagar tudo", "apagar isso", "selecionar isso", "selecionar duas linhas",
                  "apagar tudo bem", "ele vai selecionar casa", "o apagar das luzes", "depois de amanhã", "antes de dormir", "ir para casa", "ir para depois da reunião de sexta feira",
                  "linha reta", "seta", "a seta para baixo", "três vezes", "duas vezes por semana", "selecionar", "apagar parágrafo por parágrafo", "literal selecionar casa",
                  "até o fim", "de casa até rua", "número dois", "próxima", "pronto", "cancelar", "primeira", "ocorrência dois", "confirmar"),
        "es-ES": ("seleccionar las mejores fotos del viaje", "borrar todo", "borrar eso", "después de comer", "ir a casa", "flecha", "seleccionar",
                  "número dos", "siguiente", "listo", "cancelar", "literal seleccionar casa"),
    }

    def test_orders(self):
        for language, orders in self.ORDERS.items():
            for phrase, expected in orders.items():
                with self.subTest(phrase):
                    self.assertEqual(tuple(order(phrase, language) or ())[:2], expected)

    def test_quantities(self):
        for language, orders in self.UNITS.items():
            for phrase, expected in orders.items():
                with self.subTest(phrase):
                    found = order(phrase, language)
                    self.assertEqual((found.kind, found.count, found.unit, found.ahead), ("unit", *expected))
        self.assertEqual([order(phrase).count for phrase in ("seta direita três vezes", "seta direita", "confirmar 5 vezes")], [3, 1, 5])
        self.assertEqual([order(phrase).ahead for phrase in ("ir para depois de casa", "ir para antes de casa")], [True, False])

    def test_the_rest_is_written(self):
        for language, phrases in self.WORDS.items():
            who = dictating("", language)
            for phrase in phrases:
                with self.subTest(phrase):
                    self.assertIsNone(ve.understand(phrase, language))
                    self.assertIsNone(who._order_while_dictating(phrase))

    def test_the_target_keeps_its_accents(self):
        self.assertEqual(order("Selecionar São João").target, "São João")
        self.assertEqual(order("selecionar de Itaú até Três Corações"), ve.Order("range", "Itaú", "Três Corações"))


class WhereItIs(unittest.TestCase):
    def found(self, text, target, sign=""):
        return [text[start:end] for start, end, _ in ve.find(text, target, sign)]

    def test_words(self):
        for text, target, expected in (
                ("O João foi à casa", "joao", ["João"]), ("casa, Casa e casas", "casa", ["casa", "Casa"]), ("fui ao mercadu", "mercado", ["mercadu"]),
                ("nada parecido", "elefante", []), ("um gato preto", "gelo", []), ("o computador e a computadora", "computador", ["computador"]), ("o anti gravity caiu", "antigravity", ["anti gravity"]), ("um guarda-chuva azul", "guarda chuva", ["guarda-chuva"]),
                ("em São Paulo e em Sao Paulo", "são paulo", ["São Paulo", "Sao Paulo"]), ("em São\nPaulo", "são paulo", []),
                ("bom dia a todos", "bom dia para", ["bom dia a"]), ("disse Josefina e Jozefa", "josefa", ["Jozefa"]), ("", "casa", [])):
            with self.subTest(text=text, target=target):
                self.assertEqual(self.found(text, target), expected)

    def test_signs(self):
        self.assertEqual(self.found("um, dois, três", "vírgula", ","), [",", ","])
        self.assertEqual(self.found("a vírgula, sim", "vírgula", ","), ["vírgula"])
        self.assertEqual(self.found("um, dois", ","), [","])

    def test_the_most_alike_and_then_the_nearest(self):
        text = "casa aqui, casa ali e casa lá"
        places = ve.find(text, "casa")
        self.assertEqual([ve.nearest(places, cursor, len(text)) for cursor in (0, 14, len(text))], [0, 1, 2])

    def test_what_is_around(self):
        text = "Antes\nFui ontem de manhã cedo à casa dela, que fica muito longe daqui\nDepois"
        start = text.index("casa")
        self.assertEqual(ve.around(text, start, start + 4), "…ontem de manhã cedo à «casa» dela, que fica muito…")
        self.assertEqual(ve.around("uma casa azul", 4, 8), "uma «casa» azul")

    def test_one_space_is_left(self):
        for text, word, left in (("uma casa azul", "casa", "uma azul"), ("casa azul", "casa", "azul"), ("uma casa", "casa", "uma"), ("uma casa, sim", "casa", "uma, sim"),
                                 ("a\ncasa azul", "casa", "a\nazul"), ("(casa)", "casa", "()")):
            start = text.index(word)
            a, b = ve.with_its_space(text, start, start + len(word))
            self.assertEqual(text[:a] + text[b:], left)

    def test_a_long_text_does_not_wait(self):
        import time
        text = " ".join(f"palavra{i} de um texto muito comprido" for i in range(1200))
        begin = time.perf_counter()
        ve.find(text, "uma frase inexistente")
        ve.find(text, "inexistente")
        self.assertLess(time.perf_counter() - begin, 1.5)


class HowItEnds(unittest.TestCase):
    """(idioma, texto, frases dichas, cómo queda)."""
    def check(self, *cases):
        for language, text, phrases, shown in cases:
            with self.subTest(phrases=phrases):
                who = dictating(text, language)
                say(who, *phrases)
                self.assertEqual(who.page.shown, shown)

    def test_the_chosen_word(self):
        self.check(
            ("pt-BR", "Eu moro em uma casa azul", ["selecionar casa"], "Eu moro em uma [casa] azul"),
            ("pt-BR", "Eu moro em uma casa azul", ["selecionar casa", "rua"], "Eu moro em uma rua| azul"),
            ("pt-BR", "Eu moro em uma casa azul", ["apagar casa"], "Eu moro em uma |azul"),
            ("pt-BR", "Eu moro em uma casa azul", ["selecionar casa", "excluir palavra"], "Eu moro em uma |azul"),
            ("pt-BR", "Eu moro em uma casa azul", ["selecionar casa", "pronto"], "Eu moro em uma casa| azul"),
            ("pt-BR", "Eu moro em uma casa azul", ["selecionar casa", "cancelar"], "Eu moro em uma casa azul|"),
            ("pt-BR", "Bom dia. Casa azul", ["selecionar casa", "rua"], "Bom dia. Rua| azul"),
            ("pt-BR", "Bom dia, amigo", ["selecionar palavra", "colega"], "Bom dia, colega|"),
            ("es-ES", "Vivo en una casa azul", ["seleccionar casa", "calle"], "Vivo en una calle| azul"),
            ("es-ES", "Vivo en una casa azul", ["borrar casa"], "Vivo en una |azul"))

    def test_when_it_is_repeated(self):
        text = "casa um, casa dois, casa três"
        self.check(
            ("pt-BR", text, ["selecionar casa"], "casa um, casa dois, [casa] três"),
            ("pt-BR", text, ["selecionar casa", "anterior"], "casa um, [casa] dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "próxima"], "[casa] um, casa dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "selecionar casa"], "[casa] um, casa dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "ocorrência dois"], "casa um, [casa] dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "a primeira"], "[casa] um, casa dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "penúltima"], "casa um, [casa] dois, casa três"),
            ("pt-BR", text, ["selecionar casa", "número dois", "rua"], "casa um, rua| dois, casa três"),
            ("pt-BR", text, ["apagar casa"], "casa um, casa dois, [casa] três"),
            ("pt-BR", text, ["apagar casa", "ocorrência dois"], "casa um, |dois, casa três"),
            ("pt-BR", text, ["apagar casa", "anterior", "excluir palavra"], "casa um, |dois, casa três"),
            ("pt-BR", text, ["apagar casa", "cancelar"], text + "|"), ("pt-BR", text, ["selecionar casa", "anterior", "cancelar"], text + "|"),
            ("pt-BR", text, ["apagar casa", "e quatro"], text + " e quatro|"),
            ("pt-BR", text, ["selecionar casa", "ocorrência nove"], "casa um, casa dois, [casa] três"),
            ("es-ES", text, ["borrar casa", "la segunda"], "casa um, |dois, casa três"))

    def test_something_alike_is_not_deleted_without_asking(self):
        who = dictating("fui ao mercadu ontem")
        say(who, "apagar mercado")
        self.assertEqual(who.page.shown, "fui ao [mercadu] ontem")
        self.assertIn("mercadu", who._words.lines[0])
        say(who, "excluir palavra")
        self.assertEqual(who.page.text, "fui ao ontem")

    def test_pieces(self):
        text = "Hoje fui à casa dela na rua nova.\nDepois voltei"
        self.check(
            ("pt-BR", text, ["selecionar de casa até rua"], "Hoje fui à [casa dela na rua] nova.\nDepois voltei"),
            ("pt-BR", text, ["selecionar entre rua e casa"], "Hoje fui à [casa dela na rua] nova.\nDepois voltei"),
            ("pt-BR", text, ["selecionar casa até o fim"], "Hoje fui à [casa dela na rua nova.\nDepois voltei]"),
            ("pt-BR", text, ["selecionar de casa até rua", "excluir seleção"], "Hoje fui à |nova.\nDepois voltei"),
            ("pt-BR", text, ["selecionar linha"], "Hoje fui à casa dela na rua nova.\n[Depois voltei]"),
            ("pt-BR", text, ["selecionar daqui até o fim"], text + "|"),
            ("pt-BR", text, ["ir para antes de casa", "selecionar daqui até rua"], "Hoje fui à [casa dela na rua] nova.\nDepois voltei"),
            ("pt-BR", "a b a c", ["selecionar de a até c"], "a b [a c]"), ("pt-BR", "a b c d c", ["selecionar de a até c"], "[a b c] d c"))

    def test_the_cursor(self):
        self.check(
            ("pt-BR", "uma casa azul", ["ir para depois de casa"], "uma casa| azul"), ("pt-BR", "uma casa azul", ["ir para antes de casa"], "uma |casa azul"),
            ("pt-BR", "uma casa azul", ["ir para depois de casa", "bem"], "uma casa bem| azul"), ("pt-BR", "um, dois e três", ["ir para depois da vírgula"], "um,| dois e três"))

    def test_case_and_spaces(self):
        self.check(
            ("pt-BR", "uma casa azul", ["selecionar casa", "trocar caixa"], "uma [Casa] azul"),
            ("pt-BR", "uma casa azul", ["selecionar casa", "trocar caixa", "trocar caixa"], "uma [CASA] azul"),
            ("pt-BR", "uma casa azul", ["selecionar casa"] + ["trocar caixa"] * 3, "uma [casa] azul"),
            ("pt-BR", "uma casa azul", ["selecionar casa", "trocar caixa", "cancelar"], "uma casa azul|"),
            ("pt-BR", "o anti gravity", ["juntar"], "o antigravity|"), ("pt-BR", "o anti gravity caiu", ["selecionar antigravity", "juntar"], "o antigravity| caiu"),
            ("pt-BR", "uma\ncasa", ["juntar"], "uma\ncasa|"), ("es-ES", "una casa", ["seleccionar casa", "cambiar mayúsculas"], "una [Casa]"))
        self.assertEqual([ve.next_case(text) for text in ("são paulo", "São paulo", "São Paulo", "SÃO PAULO", "sÃO")],
                         ["São paulo", "São Paulo", "SÃO PAULO", "são paulo", "são"])

    def test_suggestions(self):
        who = dictating("Eu vi a Caza dele", suggestions=["casa", "Caza", "caça"])
        say(who, "selecionar caza")
        self.assertIn("número 1: casa", who._words.lines[1])
        say(who, "número um")
        self.assertEqual(who.page.shown, "Eu vi a Casa| dele")

    def test_it_was_text(self):
        self.check(
            ("pt-BR", "Vou agora", ["apagar luz", "era texto"], "Vou agora apagar luz|"),
            ("pt-BR", "Vou apagar luz agora", ["apagar luz"], "Vou apagar |agora"),
            ("pt-BR", "A luz", ["selecionar luz", "forte", "era texto"], "A forte|"),
            ("pt-BR", "A luz", ["acesa", "selecionar luz", "era texto"], "A luz acesa selecionar luz|"),
            ("pt-BR", "A luz acesa", ["apagar luz", "era texto"], "A luz acesa apagar luz|"),
            ("pt-BR", "A luz acesa", ["selecionar luz", "isso era texto"], "A luz acesa selecionar luz|"),
            ("pt-BR", "A luz acesa", ["selecionar luz", "excluir palavra", "era texto"], "A excluir palavra| acesa"),
            ("es-ES", "La luz", ["borrar luz", "era texto"], "La luz borrar luz|"))

    def test_what_is_not_there_is_said(self):
        for phrase in ("selecionar elefante", "apagar elefante", "ir para depois de elefante", "selecionar de casa até elefante", "onde aparece", "era texto", "juntar"):
            with self.subTest(phrase):
                who = dictating("casa")
                say(who, phrase)
                self.assertEqual((who.page.shown, who._outcome), ("casa|", "failed"))
                self.assertTrue(who._words.lines)
        self.check(("pt-BR", "Quero", ["selecionar palavra certa"], "Quero selecionar palavra certa|"))

    def test_afterwards_nothing_is_deleted_by_letters(self):
        who = dictating("")
        say(who, "bom dia casa", "selecionar casa", "rua", "risca isso")
        self.assertEqual(who.page.shown, "Bom dia |")
        say(who, "risca isso")
        self.assertEqual(who.page.shown, "Bom dia |")


class TheSignOfThePhraseBefore(unittest.TestCase):
    """El punto de una frase se escribe con la siguiente: ir a corregir otra cosa y volver no lo pierde."""

    def dictated(self, *phrases):
        """Cada frase como la oye el dictado local: (texto, signo con que acaba, signo que la separa de la anterior), o una orden."""
        who = dictating("")
        who._nothing_after_cursor = lambda: not who.page.text[who.page.end:].strip()
        who.hotkey = lambda *keys: who.page.put_cursor(who.page.text, len(who.page.text))
        who._editor.words.side_effect = lambda count, ahead: who.page.press("backspace", 5)
        for phrase in phrases:
            if isinstance(phrase, tuple):
                text, end, joint = phrase
                who._punctuated = {text: Heard(text, end, joint, who._last_heard())}
                phrase = text
            say(who, phrase)
        return who.page.shown

    def test_back_at_the_end(self):
        first, then = ("eu moro em uma casa azul", ".", None), ("agora gosto", ".", ".")
        for phrases, shown in (
                ((first, "selecionar casa", ("rua", ".", "."), "ir para o fim", then), "Eu moro em uma rua azul. Agora gosto|"),
                ((first, "selecionar casa", "cancelar", then), "Eu moro em uma casa azul. Agora gosto|"),
                ((first, "selecionar azul", ("verde", ".", "."), then), "Eu moro em uma casa verde. Agora gosto|"),
                ((first, "selecionar casa", ("rua?", "?", "."), ("bem", ".", ".")), "Eu moro em uma rua bem| azul"),
                ((first, "apagar palavra", ("verde", ".", ".")), "Eu moro em uma casa verde|"),
                ((first, "apagar azul", ("verde", ".", ".")), "Eu moro em uma casa verde|"),
                ((first, "selecionar casa", ("rua", ".", "."), "ir para o fim", then, ("e fim", ".", "")), "Eu moro em uma rua azul. Agora gosto e fim|")):
            with self.subTest(phrases=phrases[1:]):
                self.assertEqual(self.dictated(*phrases), shown)


class WhileItIsMarked(unittest.TestCase):
    def test_the_words_that_only_count_then(self):
        for language, text, phrase, others in (
                ("pt-BR", "uma casa", "selecionar casa", ("pronto", "cancelar", "próxima", "anterior", "confirmar", "trocar caixa", "excluir seleção")),
                ("es-ES", "una casa", "seleccionar casa", ("listo", "cancelar", "siguiente", "anterior", "confirmar", "cambiar mayúsculas", "borrar selección"))):
            for other in others:
                with self.subTest(other):
                    who = dictating(text, language)
                    self.assertIsNone(who._order_while_dictating(other))
                    say(who, phrase)
                    self.assertEqual(who._order_while_dictating(other)[0], "edit_by_voice")

    def test_it_ends(self):
        def leave(who):
            who.window = 8

        def wait(who):
            who._words._until = 0
        for change in (leave, wait, lambda who: say(who, "apagar linha"), lambda who: say(who, "sair do ditado")):
            who = dictating("uma casa")
            say(who, "selecionar casa")
            self.assertTrue(who._words.lines)
            change(who)
            self.assertFalse(change is leave and who._words.lines)
            self.assertIsNone(who._words.marks)
            self.assertFalse(who._words.lines)

    def test_what_changed_meanwhile_is_not_deleted(self):
        who = dictating("uma casa azul")
        say(who, "selecionar casa")
        who.page.text = "uma rua muito azul"
        say(who, "excluir palavra")
        self.assertEqual((who.page.text, who._outcome), ("uma rua muito azul", "failed"))

    def test_the_panel_numbers_them(self):
        who = dictating("casa um\ncasa dois")
        say(who, "selecionar casa")
        lines = who._words.lines
        self.assertIn("2", lines[0])
        self.assertEqual([line.strip() for line in lines[1:3]], ["1   «casa» um", "► 2   «casa» dois"])

    def test_where_nothing_can_be_read(self):
        who = dictating("uma casa")
        who._words._docs = lambda: True
        who.hotkey = mock.Mock()
        say(who, "selecionar casa", "apagar casa")
        self.assertEqual((who._outcome, who.hotkey.call_count), ("failed", 0))
        say(who, "selecionar palavra", "selecionar tudo")
        self.assertEqual([call.args for call in who.hotkey.call_args_list], [("ctrl", "shift", "left"), ("ctrl", "a")])

    def test_what_was_marked_with_keys_is_not_written_over(self):
        """"Selecionar tudo" y "cancelar": escribir "cancelar" encima borraría el texto entero."""
        for docs in (True, False):
            for phrase, text in (("cancelar", "uma casa"), ("pronto", "uma casa"), ("próxima", "uma casa"), ("trocar caixa", "uma casa"), ("excluir seleção", ""), ("um carro", "Um carro")):
                with self.subTest(phrase=phrase, docs=docs):
                    who = dictating("uma casa")
                    who._words._docs = lambda: docs
                    who.hotkey = lambda *keys: who.page.select(who.page.text, 0, len(who.page.text))
                    say(who, "selecionar tudo")
                    self.assertTrue(who._words.lines)
                    say(who, phrase)
                    self.assertEqual(who.page.text, text)
                    if phrase in ("cancelar", "pronto"):
                        self.assertEqual(who.page.shown, "uma casa|")
                        say(who, "azul")
                        self.assertEqual(who.page.text, "uma casa azul")

    def test_every_key_exists(self):
        for language, name in (("pt-BR", "pt"), ("es-ES", "es")):
            handlers = assistant(language)._command_handlers
            for _, command in ve._SAID[name]["keys"] + ve._SAID[name]["only_times"]:
                self.assertTrue(command in handlers or command.removesuffix("_ahead") in ("words", "lines"), command)


if __name__ == "__main__":
    unittest.main()
