"""Pruebas de "menú de contexto": el menú del botón derecho por teclado, sin tocar el puntero.

    python -m unittest tests.test_menu_contexto      (desde la raíz del repositorio)
"""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import xulia2  # noqa: E402


def assistant(language):
    """El asistente sin arrancar: solo las reglas y las acciones."""
    result = object.__new__(xulia2.VoiceControlAssistant)
    result.language = language
    result.notify = mock.Mock(return_value=None)
    result.commands = result._build_command_patterns()
    result._init_command_handlers()
    return result


def command(who, phrase):
    """La primera regla que casa y tiene acción, como hace el programa."""
    return next((key for key, pattern in who.commands.items() if key in who._command_handlers and pattern.search(phrase)), None)


class ContextMenu(unittest.TestCase):
    LANGUAGES = {"es-ES": ("menú de contexto", "menu de contexto", "menú contextual", "abrir el menú de contexto"),
                 "pt-BR": ("menu de contexto", "Menu de contexto", "menu contextual", "abrir o menu de contexto")}

    def setUp(self):
        self.who = {language: assistant(language) for language in self.LANGUAGES
                    if language == "es-ES" or os.path.exists(os.path.join(ROOT, f"patterns.{language}.txt"))}

    def test_the_phrase_opens_it(self):
        for language, who in self.who.items():
            for phrase in self.LANGUAGES[language]:
                self.assertEqual(command(who, phrase), "menu_contexto", (language, phrase))

    def test_a_sentence_that_mentions_it_does_not(self):
        for language, who in self.who.items():
            for phrase in ("el menú de contexto del proyecto", "o menu de contexto não abriu", "menu de contexto do arquivo", "contexto"):
                self.assertNotEqual(command(who, phrase), "menu_contexto", (language, phrase))

    def test_without_patterns_txt_it_is_not_a_menu_name(self):
        rules = [key for key, pattern in xulia2.DEFAULT_PATTERNS.items() if xulia2.re.search(pattern, "menú de contexto", xulia2.re.I)]
        self.assertEqual(rules[0], "menu_contexto")

    def test_it_presses_shift_f10_and_shows_no_windows_notice(self):
        for language, who in self.who.items():
            with mock.patch.object(xulia2, "pyautogui") as keyboard:
                keyboard.hotkey.return_value = None
                self.assertTrue(who._command_handlers["menu_contexto"](None, "", ""))
            keyboard.hotkey.assert_called_once_with("shift", "f10")
            keyboard.click.assert_not_called()
            self.assertIs(who.notify.call_args.kwargs.get("toast"), False)


if __name__ == "__main__":
    unittest.main()
