"""«Siguiente aplicación» dicho varias veces: que pase por todas las ventanas y no alterne entre dos.

    python -m unittest tests.test_app_switch      (desde la raíz del repositorio)
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True
import app_switch  # noqa: E402
import xulia2  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402

WORDS = {"pt-BR": ("aplicação seguinte", "aplicação anterior", "copiar"),
         "es-ES": ("siguiente aplicación", "aplicación anterior", "copiar")}


class Windows:
    """Un Windows de mentira: la primera de la lista es la que está delante, y Alt+Tab la cambia como el de verdad."""
    def __init__(self, names):
        self.order, self.refuses, self.clock, self.held = list(names), False, 100.0, False
        self.keyDown = lambda key: setattr(self, "held", True)
        self.keyUp = lambda key: setattr(self, "held", False)

    def foreground(self):
        return self.order[0]

    def open_windows(self):
        return [window for window in self.order if not window.startswith("(")]

    def go(self, window):
        self.order.remove(window)
        self.order.insert(0, window)
        return True

    def bring_to_front(self, window):
        return not self.refuses and self.go(window)

    def hotkey(self, *keys):
        if "tab" in keys and len(self.order) > 1:
            self.go(self.order[-1 if "shift" in keys else 1])

    def press(self, key, presses=1):
        assert self.held and key == "tab"
        self.go(self.order[presses])


class NextApplication(unittest.TestCase):
    def start(self, names, language="pt-BR"):
        self.windows, self.who = Windows(names), assistant(language)
        for target, name in ((app_switch, "foreground"), (app_switch, "open_windows"), (app_switch, "bring_to_front")):
            patch = mock.patch.object(target, name, getattr(self.windows, name))
            patch.start()
            self.addCleanup(patch.stop)
        for target, name, value in ((xulia2, "pyautogui", self.windows), (xulia2.time, "monotonic", lambda: self.windows.clock)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.next, self.previous, self.other = WORDS[language]

    def say(self, *phrases):
        """Las ventanas que van quedando delante."""
        seen = []
        with contextlib.redirect_stdout(io.StringIO()):
            for phrase in phrases:
                self.who._handle_command(phrase)
                self.assertEqual(self.who._panel_last[2], "done", phrase)
                seen.append(self.windows.foreground())
        return "".join(seen)

    def test_repeated_it_visits_them_all_and_starts_again(self):
        for language in WORDS:
            self.start("ABCD", language)
            self.assertEqual(self.say(*[self.next] * 9), "BCDABCDAB")

    def test_backwards_and_back_and_forth(self):
        self.start("ABCD")
        self.assertEqual(self.say(*[self.previous] * 5), "DCBAD")
        self.start("ABCD")
        self.assertEqual(self.say(self.next, self.next, self.previous, self.previous, self.previous, self.next, self.next), "BCBADAB")

    def test_after_another_order_or_a_while_it_goes_back_to_the_last_one(self):
        self.start("ABCD")
        self.assertEqual(self.say(self.next, self.other, self.next), "BBA", "copiar de una y pegar en la otra")
        self.start("ABCD")
        self.say(self.next)
        self.windows.clock += 11
        self.assertEqual(self.say(self.next), "A")

    def test_windows_that_open_and_close_on_the_way(self):
        self.start("ABCD")
        self.say(self.next)
        self.windows.order.remove("C")
        self.assertEqual(self.say(self.next), "D")
        self.windows.order.append("E")
        self.assertEqual(self.say(self.next, self.next, self.next), "EAB")

    def test_when_windows_refuses_it_holds_alt(self):
        self.start("ABCD")
        self.windows.refuses = True
        self.assertEqual(self.say(*[self.next] * 5), "BCDAB")
        self.assertFalse(self.windows.held)

    def test_one_window_or_none(self):
        for names in ("A", ["(escritorio)"], ["(escritorio)", "A"]):
            self.start(names)
            self.say(self.next, self.next, self.previous)


class RealWindows(unittest.TestCase):
    def test_the_list_can_be_read(self):
        """Solo se mira: qué hay abierto depende del equipo."""
        windows = app_switch.open_windows()
        self.assertEqual(len(windows), len(set(windows)))
        self.assertTrue(all(isinstance(window, int) for window in windows))


if __name__ == "__main__":
    unittest.main()
