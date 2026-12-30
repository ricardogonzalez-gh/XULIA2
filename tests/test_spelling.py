"""Palabras que el modelo de dictado inventa: las que se arreglan solas y las que se toman de otro reconocedor."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import spelling  # noqa: E402

WORDS = set("aliais também saiu errado você viu a mensagem no whatsapp está cheia partiu e casa na de".split())


class Corrected(unittest.TestCase):
    def setUp(self):
        for name, value in (("exists", lambda word, language: word.lower() in WORDS), ("_first_suggestion", lambda word, language: "")):
            patch = mock.patch.object(spelling, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_what_sounds_the_same(self):
        for heard, written in (("você vio a mensagem", "você viu a mensagem"), ("está xeia", "está cheia"), ("partio e saiu", "partiu e saiu"),
                               ("aliais também saiu errado", "aliás também saiu errado"), ("Aláis, você viu?", "Aliás, você viu?")):
            self.assertEqual(spelling.corrected(heard, "pt-BR"), (written, []))

    def test_names_are_told_not_changed(self):
        self.assertEqual(spelling.corrected("mensagem no Vinafzepp, na Xeia", "pt-BR"), ("mensagem no Vinafzepp, na Xeia", ["Vinafzepp", "Xeia"]))

    def test_the_right_capitals(self):
        with mock.patch.object(spelling, "_first_suggestion", lambda word, language: word.capitalize()):
            self.assertEqual(spelling.corrected("mensagem no excel", "pt-BR"), ("mensagem no Excel", []))
        with mock.patch.object(spelling, "_first_suggestion", lambda word, language: "outra"):
            self.assertEqual(spelling.corrected("mensagem no zzz", "pt-BR"), ("mensagem no zzz", ["zzz"]), "una sugerencia que no suena igual no vale")

    def test_other_languages_are_left_alone(self):
        self.assertEqual(spelling.corrected("aliais", "es-ES"), ("aliais", []))


class Patched(unittest.TestCase):
    def test_only_the_unknown_word_is_taken(self):
        for mine, unknown, other, result in (
                ("a reunião pelo Vinafzepp, amanhã", ["Vinafzepp"], "a região pelo WhatsApp amanhã", "a reunião pelo WhatsApp, amanhã"),
                ("mandei pelo Vinafzepp?", ["Vinafzepp"], "mandei pelo WhatsApp", "mandei pelo WhatsApp?"),
                ("no Google Doctor ve.", ["Doctor"], "no Google Drive", "no Google Drive."),
                ("mandei pelo Vinafzepp", ["Vinafzepp"], "nada que ver com isso aqui", "mandei pelo Vinafzepp"),
                ("mandei pelo Vinafzepp", ["Vinafzepp"], "mandei pelo", "mandei pelo Vinafzepp")):
            self.assertEqual(spelling.patched(mine, unknown, other), result)


class WindowsChecker(unittest.TestCase):
    def test_the_real_one(self):
        if spelling._checker("pt-BR") is None:
            self.skipTest("este Windows no trae el corrector de portugués")
        self.assertEqual([spelling.exists(word, "pt-BR") for word in ("viu", "enviá-lo", "vio", "aláis")], [True, True, False, False])

    def test_without_a_checker_nothing_changes(self):
        with mock.patch.object(spelling, "_checker", lambda language: None):
            self.assertEqual(spelling.corrected("você vio no Vinafzepp", "pt-BR"), ("você vio no Vinafzepp", []))


if __name__ == "__main__":
    unittest.main()
