"""Borrar palabras, líneas y párrafos en campos de texto de Windows de verdad (Edit y RichEdit), que nunca se muestran.

    python -m unittest tests.test_text_editing      (desde la raíz del repositorio)

Las teclas van solo a esos campos, con el Control y el Shift de su propio hilo: no tocan el teclado del usuario.
"""
import contextlib
import ctypes
import io
import os
import sys
import threading
import time
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import win32api  # noqa: E402
import win32con  # noqa: E402
import win32gui  # noqa: E402

import numbered_buttons as nb  # noqa: E402
import text_editing as te  # noqa: E402

VK = {"left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28, "home": 0x24, "end": 0x23, "backspace": 8, "delete": 0x2E,
      "ctrl": 0x11, "shift": 0x10}
_WM_KEYS, _EM_SETSEL, _EM_GETSEL = win32con.WM_APP + 1, 0xB1, 0xB0


class Field:
    """Un campo de varias líneas en una ventana oculta con su propio hilo."""
    delay = 0

    def __init__(self, class_name):
        self.name, self._ready, self._todo = class_name, threading.Event(), []
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        self._ready.wait(5)
        _, uia = nb.load_uia()
        self.element = uia.ElementFromHandle(self.hwnd)

    def _run(self):
        ctypes.WinDLL("msftedit.dll")
        window = win32gui.WNDCLASS()
        window.lpfnWndProc, window.lpszClassName = {_WM_KEYS: self._press}, "XuliaTexto" + self.name
        win32gui.RegisterClass(window)
        self.parent = win32gui.CreateWindow(window.lpszClassName, "", win32con.WS_POPUP, 0, 0, 900, 500, 0, 0, 0, None)
        self.hwnd = win32gui.CreateWindow(self.name, "", win32con.WS_CHILD | win32con.WS_VISIBLE | win32con.ES_MULTILINE |
                                          win32con.ES_AUTOVSCROLL | win32con.ES_WANTRETURN, 0, 0, 900, 500, self.parent, 0, 0, None)
        self._ready.set()
        win32gui.PumpMessages()

    def _press(self, hwnd, message, wparam, lparam):
        time.sleep(self.delay)
        key, modifiers = self._todo.pop(0)
        user32, state = ctypes.windll.user32, (ctypes.c_ubyte * 256)()
        for modifier in modifiers:
            state[VK[modifier]] = 0x80
        user32.SetKeyboardState(state)
        extended = 0 if key == "backspace" else 1 << 24
        win32gui.SendMessage(self.hwnd, win32con.WM_KEYDOWN, VK[key], 1 | extended)
        if key == "backspace":
            win32gui.SendMessage(self.hwnd, win32con.WM_CHAR, 8, 1)
        win32gui.SendMessage(self.hwnd, win32con.WM_KEYUP, VK[key], 0xC0000001 - (1 << 32) | extended)
        user32.SetKeyboardState((ctypes.c_ubyte * 256)())
        return 0

    # lo que TextEditor usa de pyautogui; como allí, no espera a que el programa procese la tecla
    def press(self, key, presses=1):
        for _ in range(presses):
            self.hotkey(key)

    def hotkey(self, *keys):
        self._todo.append((keys[-1], keys[:-1]))
        win32gui.PostMessage(self.parent, _WM_KEYS, 0, 0)

    def write(self, text):
        """'|' es el cursor; '[' y ']' una selección. Edit devuelve el texto viejo si el nuevo mide lo mismo."""
        start, end = (text.index("|"),) * 2 if "|" in text else (text.index("["), text.index("]") - 1)
        plain = text.translate({ord(c): None for c in "|[]"})
        per_break = 2 if self.name == "Edit" else 1
        win32gui.SendMessage(self.hwnd, win32con.WM_SETTEXT, 0, plain.replace("\n", "\r\n"))
        win32gui.SendMessage(self.hwnd, _EM_SETSEL, *(p + (per_break - 1) * plain[:p].count("\n") for p in (start, end)))

    def read(self):
        self.idle()
        before, selected, after = te.Document(self.element).sides()
        return before + (f"[{selected}]" if selected else "|") + after

    def idle(self):
        while self._todo:
            threading.Event().wait(0.005)
        win32gui.SendMessage(self.hwnd, win32con.WM_NULL, 0, 0)


FIELDS = {}


def setUpModule():
    for name in ("Edit", "RICHEDIT50W"):
        FIELDS[name] = Field(name)


class RealFields(unittest.TestCase):
    def check(self, order, count, ahead, cases, only=None):
        for name, field in FIELDS.items():
            if only and name != only:
                continue
            editor = te.TextEditor(field, document=lambda: te.Document(field.element), google_docs=lambda: False)
            for text, expected in cases:
                with self.subTest(field=name, text=text), contextlib.redirect_stdout(io.StringIO()):
                    field.write(text)
                    getattr(editor, order)(count, ahead)
                    self.assertEqual(field.read(), expected)

    def test_words(self):
        self.check("words", 1, False, [("uno dos tres|", "uno dos |"), ("uno dos, |tres", "uno |tres"), ("|uno", "|uno"),
                                       ("uno\n|dos", "|dos")])
        self.check("words", 3, False, [("cero uno dos tres|", "cero |")])
        self.check("words", 1, True, [("uno |dos tres", "uno |tres"), ("uno| dos tres", "uno| tres"), ("uno|", "uno|")])
        self.check("words", 2, True, [("uno |dos tres cuatro", "uno |cuatro")])

    def test_line_goes_away_with_its_break(self):
        self.check("lines", 1, False, [("uno\nd|os\ntres", "uno|\ntres"), ("uno|\ndos", "|dos"), ("uno\n|dos", "uno|"), ("un|o", "|")])
        self.check("lines", 2, False, [("uno\ndos\ntr|es\ncuatro", "uno|\ncuatro")])

    def test_empty_line_takes_only_itself(self):
        self.check("lines", 1, False, [("uno\n\n|\ndos", "uno\n|\ndos"), ("|\nuno", "|uno"), ("|", "|")])

    def test_a_wrapped_paragraph_keeps_the_rest(self):
        """La pantalla partió el párrafo: no hay salto que quitar y no se come ninguna letra."""
        words = " ".join(f"palabra{i}" for i in range(60))
        for field in FIELDS.values():
            editor = te.TextEditor(field, document=lambda: te.Document(field.element), google_docs=lambda: False)
            field.write("antes\n" + words[:300] + "|" + words[300:] + "\ndespués")
            editor.lines(1)
            before, _, after = field.read().partition("|")
            start, end = before[len("antes\n"):], after[:-len("\ndespués")]
            self.assertTrue(before.startswith("antes\npalabra0 ") and after.endswith("palabra59\ndespués"), field.name)
            removed = words[len(start):len(words) - len(end)]
            self.assertEqual(start + removed + end, words)
            self.assertRegex(removed, r"^palabra\d+ .*palabra\d+ $")   # una línea justa de la pantalla

    def test_a_slow_program(self):
        """Las teclas llegan tarde: se espera a ver el resultado antes de decidir si queda un salto."""
        for field in FIELDS.values():
            field.delay = 0.04
        try:
            self.check("lines", 2, False, [("uno\ndos\ntr|es\ncuatro", "uno|\ncuatro")])
            self.check("paragraphs", 2, False, [("uno\ndos\ntre|s", "uno|")], only="Edit")
        finally:
            for field in FIELDS.values():
                field.delay = 0

    def change(self, action, phrase, cases, new="", seen=None, answer=True):
        for field in FIELDS.values():
            editor = te.TextEditor(field, document=lambda: te.Document(field.element), google_docs=lambda: False)
            paste = lambda text: win32gui.SendMessage(field.hwnd, 0xC2, True, text)   # EM_REPLACESEL
            for text, expected in cases:
                with self.subTest(field=field.name, text=text), contextlib.redirect_stdout(io.StringIO()):
                    field.write(text)
                    field.idle()
                    self.assertEqual(editor.phrase(action, phrase, new, paste, seen), answer)
                    self.assertEqual(field.read(), expected)

    def test_a_word_by_its_name(self):
        self.change("delete", "casa", [("a minha casa é azul|", "a minha é azul|"), ("ontem fui para casa.|", "ontem fui para.|"),
                                       ("|a minha casa é azul", "|a minha é azul"), ("casa azul|", "azul|"), ("uma\ncasa\ndos|", "uma\n\ndos|"),
                                       ("uno\ndos\na casa é\ntres|", "uno\ndos\na é\ntres|")])
        self.change("delete", "amanha", [("até Amanhã, João|", "até, João|")])
        self.change("delete", "bom dia", [("oi, bom dia Ana|", "oi, Ana|")])

    def test_the_nearest_one_and_only_whole_words(self):
        self.change("delete", "casa", [("casa um casa dois casa tres| quatro casa", "casa um casa dois tres| quatro casa"),
                                       ("casa casaco casa|co", "casaco casa|co"), ("casa\ncasa\n\n\n|x casa", "casa\ncasa\n\n\n|x")])

    def test_select_and_replace(self):
        self.change("select", "casa", [("a casa é casa minha|", "a casa é [casa] minha")])
        self.change("replace", "casa", [("a casa é azul|", "a carro é azul|"), ("Casa azul|", "Carro azul|"), ("|a casa", "|a carro")], "carro")

    def test_nothing_is_touched_when_it_is_not_what_was_seen(self):
        self.change("delete", "casa", [("a rua é azul|", "a rua é azul|"), ("um casaco|", "um casaco|")], answer="")
        self.change("delete", "casa", [("a casa é azul|", "a casa é azul|")], seen="outra [casa]", answer=False)

        class Deaf(te.Document):
            def select(self, *place):
                return True      # dice que sí y no selecciona nada
        for field in FIELDS.values():
            field.write("a casa é azul|")
            field.idle()
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertIs(te.TextEditor(field, lambda: Deaf(field.element), lambda: False).phrase("delete", "casa"), False)
            self.assertEqual(field.read(), "a casa é azul|")

    def test_a_slow_program_by_name(self):
        for field in FIELDS.values():
            field.delay = 0.04
        try:
            self.change("delete", "casa", [("a minha casa é azul|", "a minha é azul|")])
        finally:
            for field in FIELDS.values():
                field.delay = 0

    def test_the_piece_that_is_shown(self):
        text = "linha um\n" + "x" * 40 + " casa azul\nfim"
        start = text.index("casa")
        self.assertEqual(te.snippet(text, start, start + 4), "…" + "x" * 24 + " [casa] azul")

    def test_what_is_before_the_cursor(self):
        for field in FIELDS.values():
            for text, count, expected in (("uno. |dos", 300, "uno. "), ("|uno", 300, ""), ("uno\n|", 300, "uno\n"), ("uno\n|\ndos", 300, "uno\n"),
                                          ("uno [dos] tres", 300, "uno "), ("uno dos|", 3, "dos")):
                with self.subTest(field=field.name, text=text):
                    field.write(text)
                    field.idle()
                    self.assertEqual(te.Document(field.element).before(count), expected)

    def test_lines_ahead(self):
        self.check("lines", 1, True, [("u|no\ndos\ntres", "uno|\ntres"), ("uno|", "uno|")])
        self.check("lines", 2, True, [("uno|\ndos\ntres\ncuatro", "uno|\ncuatro")])

    def test_paragraphs(self):
        self.check("paragraphs", 1, False, [("uno\nd|os\ntres", "uno\n|tres"), ("uno\ndo|s", "uno|"), ("un|o", "|"),
                                            ("uno\nd|os\n\ntres", "uno\n|\ntres")])
        self.check("paragraphs", 2, False, [("uno\nd|os\ntres\ncuatro", "uno\n|cuatro")])

    def test_paragraphs_ahead(self):
        self.check("paragraphs", 1, True, [("u|no\ndos\ntres", "uno|\ntres"), ("uno|\ndos", "uno|"), ("un|o", "un|o")])
        self.check("paragraphs", 2, True, [("u|no\ndos\ntres\ncuatro", "uno|\ncuatro")])

    def test_a_selection_is_what_goes(self):
        self.check("words", 1, False, [("uno [dos] tres", "uno | tres")])
        self.check("words", 1, True, [("uno [dos] tres", "uno | tres")])


class LateProgram:
    """Un campo que sigue enseñando el texto viejo durante unas cuantas lecturas después de cada tecla."""
    def __init__(self, text):
        self.text, self.shown, self.late = text, text, 0

    def press(self, key, presses=1):
        assert key == "backspace"
        self.text, self.late = self.text[:-presses], 4

    def sides(self):
        self.late -= 1
        if self.late <= 0:
            self.shown = self.text
        return self.shown, "", ""


class OrdersInARow(unittest.TestCase):
    def test_the_second_one_reads_what_the_first_one_left(self):
        program = LateProgram("uno cuatro tres")
        editor = te.TextEditor(program, document=lambda: program, google_docs=lambda: False, sleep=lambda seconds: None)
        editor.words(1)
        editor.words(1)
        self.assertEqual(program.text, "uno ")


class Unreadable(unittest.TestCase):
    """Donde no se puede leer: teclas del programa, y los párrafos ni se tocan."""
    def setUp(self):
        self.pressed = []
        self.press = lambda key, presses=1: self.pressed.extend([key] * presses)
        self.hotkey = lambda *keys: self.pressed.append("+".join(keys))

    def editor(self, google_docs=False):
        class Blind:
            sides = staticmethod(lambda: None)
            select_paragraph = staticmethod(lambda next_one=False: None)
        return te.TextEditor(self, document=Blind, google_docs=lambda: google_docs, sleep=lambda s: None)

    def test_words_and_lines(self):
        self.editor().words(2)
        self.assertEqual(self.pressed, ["ctrl+shift+left"] * 2 + ["backspace"])
        self.pressed.clear()
        self.editor().lines(1)
        self.assertEqual(self.pressed, ["home", "shift+end", "backspace"])   # sin saber si hay salto, no se quita

    def test_paragraphs_are_not_touched(self):
        self.assertIsNone(self.editor().paragraphs(1))
        self.assertIsNone(self.editor(google_docs=True).paragraphs(1, ahead=True))
        self.assertEqual(self.pressed, [])
        self.assertEqual(self.editor(google_docs=True).paragraphs(1), 1)
        self.assertEqual(self.pressed, ["ctrl+down", "ctrl+up", "ctrl+shift+down", "backspace"])

    def test_a_browser_answers_with_the_old_text_for_a_while(self):
        old, selected = ("uno\nd", "", "os\ntres"), ("uno\n", "dos", "\ntres")
        for line_on_screen, last_key in ((selected, ["backspace"] * 2), (("uno\n", "do", "s\ntres"), ["backspace"])):
            seen = iter([old, old, old, line_on_screen, line_on_screen])

            class Late:
                sides = staticmethod(lambda: next(seen, line_on_screen))
            self.pressed.clear()
            te.TextEditor(self, document=Late, google_docs=lambda: False, sleep=lambda s: None).lines(1)
            self.assertEqual(self.pressed, ["home", "shift+end"] + last_key)

    def test_a_paragraph_that_could_not_be_selected_is_not_touched(self):
        class Deaf:
            sides = staticmethod(lambda: ("uno\nd", "", "os"))
            select_paragraph = staticmethod(lambda next_one=False: "dos")
        with mock.patch.object(te, "SETTLE_SECONDS", 0.05):
            self.assertIsNone(te.TextEditor(self, document=Deaf, google_docs=lambda: False).paragraphs(1))
        self.assertEqual(self.pressed, [])

    def test_a_huge_number_is_limited(self):
        self.editor().lines(99)
        self.assertEqual(self.pressed.count("backspace"), te.MAX_LINES)


if __name__ == "__main__":
    unittest.main()
