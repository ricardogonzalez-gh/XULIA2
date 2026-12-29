"""«¿Qué puedo decir?»: que todo lo que la tarjeta enseña funcione de verdad en ese modo, y cuándo se va.

    python -m unittest tests.test_help_sheet      (desde la raíz del repositorio)
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import dictation  # noqa: E402
import help_sheet  # noqa: E402
import status_panel  # noqa: E402
import xulia2  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402

LANGUAGES = ("pt-BR", "es-ES")
RULES = {"pt-BR": "patterns.pt-BR.txt", "es-ES": "patterns.txt"}


def phrases(mode, language):
    return [phrase for column in help_sheet.columns(mode, language) for _, entries in column for phrase, _ in entries]


class EveryPhraseWorks(unittest.TestCase):
    def in_mode(self, mode, language):
        who = assistant(language)
        who.spell_mode, who.dictation_mode, who.button_mode = mode == "spell", mode == "dictation", mode == "buttons"
        who.grid = mock.Mock(visible=mode == "grid", selected=1)
        return who

    def test_in_every_mode(self):
        for language in LANGUAGES:
            for mode in ("command", "spell", "grid", "buttons"):
                who = self.in_mode(mode, language)
                for phrase in phrases(mode, language):
                    with self.subTest(language=language, mode=mode, phrase=phrase):
                        self.assertTrue(who._can_be_done_now(phrase))

    def test_dictating_it_is_an_order_or_becomes_something_else(self):
        for language in LANGUAGES:
            who = self.in_mode("dictation", language)
            rules = who._load_replacements_from_file(os.path.join(ROOT, RULES[language]))
            for phrase in phrases("dictation", language):
                with self.subTest(language=language, phrase=phrase):
                    order = next(who._whole_commands(phrase, who._WHILE_DICTATING), None)
                    self.assertTrue(order or dictation.compose(phrase, rules, "Oi") != [" " + phrase])

    def test_both_languages_have_the_same_modes_and_no_repeats(self):
        self.assertEqual(set(help_sheet.SHEETS["pt"]), set(help_sheet.SHEETS["es"]))
        for language in LANGUAGES:
            for mode in help_sheet.SHEETS["pt"]:
                said = phrases(mode, language)
                self.assertEqual(len(said), len(set(said)), (language, mode))


class OpenAndClose(unittest.TestCase):
    def setUp(self):
        self.who = assistant()
        self.posted = []
        self.who.help_sheet = help_sheet.HelpSheet(lambda: "tk", lambda action, *args: self.posted.append((action.__name__, args)))
        for name in ("press", "hotkey"):
            patcher = mock.patch.object(xulia2.pyautogui, name)
            setattr(self, name, patcher.start())
            self.addCleanup(patcher.stop)

    def open(self):
        self.who._handle_command("mostrar comandos")
        self.assertTrue(self.who.help_sheet.shown)

    def test_it_shows_the_current_mode(self):
        self.who.dictation_mode = True
        self.open()
        self.assertEqual(self.posted[-1][1][1:], ("dictation", "pt-BR"))

    def test_the_next_order_closes_it_and_is_done(self):
        self.open()
        self.who._handle_command("enter")
        self.press.assert_called_once_with("enter")
        self.assertFalse(self.who.help_sheet.shown)

    def test_what_was_not_understood_leaves_it_open(self):
        self.open()
        self.who._handle_command("palavras que não são comando")
        self.assertTrue(self.who.help_sheet.shown)

    def test_cancel_closes_only_the_help(self):
        self.who._cancel = mock.Mock()
        self.who._init_command_handlers()
        self.open()
        self.who._handle_command("cancelar")
        self.assertFalse(self.who.help_sheet.shown)
        self.who._cancel.assert_not_called()
        self.who._handle_command("cancelar")
        self.who._cancel.assert_called_once_with()

    def test_dictated_text_closes_it_and_is_written(self):
        self.who.dictation_mode, self.who._dictate_text = True, mock.Mock()
        self.open()
        self.who._handle_command("bom dia")
        self.who._dictate_text.assert_called_once_with("bom dia")
        self.assertFalse(self.who.help_sheet.shown)

    def test_asking_again_keeps_it_open(self):
        self.open()
        self.open()

    def test_hide_help(self):
        self.open()
        self.who._handle_command("ocultar ajuda")
        self.assertFalse(self.who.help_sheet.shown)

    def test_an_old_timer_does_not_close_a_new_one(self):
        self.open()
        first = self.who.help_sheet.shown
        self.open()
        self.who.help_sheet._close(first)
        self.assertTrue(self.who.help_sheet.shown)
        self.who.help_sheet._close(self.who.help_sheet.shown)
        self.assertFalse(self.who.help_sheet.shown)


class Drawing(unittest.TestCase):
    def test_every_sheet_fits_and_never_takes_the_focus(self):
        """Se dibuja de verdad, sin llegar a mostrarse, en una pantalla corriente y en una muy pequeña."""
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        self.addCleanup(root.destroy)
        placed = []
        for area in ((0, 0, 1366, 728), (0, 0, 900, 480)):
            self.check(root, placed, area)

    def check(self, root, placed, area):
        with mock.patch.object(status_panel, "_work_area", lambda: area), \
                mock.patch.object(status_panel._Card, "place", lambda card, *where: placed.append((card.hwnd,) + where)):
            for language in LANGUAGES:
                for mode in help_sheet.SHEETS["pt"]:
                    sheet = help_sheet.HelpSheet(lambda: root, lambda action, *args: action(*args))
                    self.assertTrue(sheet.show(mode, language))
                    hwnd, x, y, width, height = placed[-1]
                    with self.subTest(language=language, mode=mode):
                        self.assertTrue(x >= 0 and y >= 0 and x + width <= area[2] and y + height <= area[3], placed[-1])
                        style = xulia2.ctypes.windll.user32.GetWindowLongW(hwnd, status_panel._GWL_EXSTYLE)
                        self.assertEqual(style & status_panel.NO_FOCUS_STYLE, status_panel.NO_FOCUS_STYLE)
                    sheet.hide()


if __name__ == "__main__":
    unittest.main()
