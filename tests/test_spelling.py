"""Palabras que el modelo de dictado inventa: las que se arreglan solas y las que se toman de otro reconocedor."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import spelling  # noqa: E402

WORDS = set("hiper ligações blog interligações do cep e rg para o cadastro imagens outras em busca motor que rastreou os saia cedo bom dia esteja preciso seu tv kg "
            "aliais também saiu errado você viu a mensagem no whatsapp está cheia partiu e casa na de".split())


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
            self.assertEqual(spelling.patched(mine, unknown, other, "pt-BR"), result)


    def setUp(self):
        patch = mock.patch.object(spelling, "exists", lambda word, language: word.lower() in WORDS)
        patch.start()
        self.addCleanup(patch.stop)

    def test_if_the_other_does_not_know_it_either_it_stays(self):
        for mine, unknown, other, result in (
                ("o motor de busca de blogs Etnoratt rastreou", ["Etnoratt"], "busca de blog esteja noraci rastreou", "o motor de busca de blogs Etnoratt rastreou"),
                ("imagens e hiperligações para outras", ["hiperligações"], "imagens e hiper ligações para outras", "imagens e hiperligações para outras"),
                ("o motor Piralebes rastreou", ["Piralebes"], "motor Pira Lebes rastreou", "o motor Pira Lebes rastreou")):
            self.assertEqual(spelling.patched(mine, unknown, other, "pt-BR"), result)

    def test_a_piece_is_looked_for_where_the_word_is(self):
        """El primer "de" de la frase no es el del trozo."""
        self.assertEqual(spelling.patched("de manhã ela sempre saía cedo pelo Agatel de", ["Agatel"], "pelo html de", "pt-BR"), "de manhã ela sempre saía cedo pelo html de")

    def test_a_word_that_exists_only_gives_way_to_an_acronym(self):
        mine = "preciso do seu Cep e do RG para o cadastro"
        for other, result in (("do seu CPF e do RG", mine.replace("Cep", "CPF")), ("do seu cpf e do RG", mine.replace("Cep", "cpf")), ("do seu tempo e do RG", mine)):
            self.assertEqual(spelling.patched(mine, [], other, "pt-BR", ["Cep"]), result)
        self.assertEqual(spelling.patched(mine, [], "do seu CPF e do RG", "pt-BR"), mine)


class Acronyms(unittest.TestCase):
    """El modelo del equipo no conoce las siglas dichas letra a letra."""

    def setUp(self):
        for name, value in (("exists", lambda word, language: word.lower() in WORDS), ("suggestions", lambda word, language: {"ibge": ["ibagé", "IBGE"]}.get(word.lower(), ["outra"]))):
            patch = mock.patch.object(spelling, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_what_is_worth_asking(self):
        for text, words in (("preciso do seu Cep e do RG", ["Cep"]), ("ele saiu pelo N cedo", ["N"]), ("o Gp do rg", ["Gp"]), ("em html", ["html"]),
                            ("São Paulo e o Rio, Que dia. Não, Um bom dia Ana", []), ("a TV, o RG, o CPF e a CNN", []), ("kkk, hmm, psst, rs, dr Silva, 5 kg, 60 hz", [])):
            self.assertEqual(spelling.doubtful(text, [], "pt-BR"), words, text)

    def test_in_capitals(self):
        for heard, written in (("em html, e cpf.", "em HTML, e CPF."), ("do ibge", "do IBGE"), ("o Gp", "o GP"), ("kkk, hmm, 60 hz, dr Silva, tv, seu kg", "kkk, hmm, 60 hz, dr Silva, tv, seu kg"),
                               ("a Xeia em zorba", "a Xeia em zorba")):
            self.assertEqual(spelling.with_acronyms(heard, "pt-BR"), written)

    def test_a_prefix_and_a_word_is_a_word(self):
        self.assertEqual(spelling.corrected("hiperligações, um microblog, minissaia, superxeia e Vinafzepp", "pt-BR")[1], ["superxeia", "Vinafzepp"])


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
