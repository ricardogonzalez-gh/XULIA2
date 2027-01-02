"""De lo que escribe el modelo del equipo a lo que se pega: cifras, guiones y de quién es la puntuación. Sin micrófono."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import dictation  # noqa: E402
from dictation import INTRO  # noqa: E402
import local_dictation  # noqa: E402
from local_dictation import as_dictated, with_digits  # noqa: E402
from tests.test_dictation import ES, PT  # noqa: E402


class AsDictated(unittest.TestCase):
    def check(self, cases, rules=PT, language="pt-BR", before=""):
        for heard, written in cases:
            with self.subTest(heard):
                pieces = dictation.compose(as_dictated(heard, rules, language), rules, before)
                self.assertEqual(pieces, written if isinstance(written, list) else [written])

    def test_the_punctuation_that_was_said_is_not_repeated(self):
        self.check((("Bom dia, vírgula, tudo bem com você ponto de interrogação.", "Bom dia, tudo bem com você?"),
                    ("Primeiro item, ponto e vírgula, segundo item, ponto final.", "Primeiro item; segundo item."),
                    ("Ele disse abre aspas, até logo, fecha aspas ponto.", 'Ele disse "até logo".'),
                    ("Segue o orçamento dois pontos, nova linha.", ["Segue o orçamento:", INTRO, INTRO]),
                    ("Vírgula.", ","), ("Ponto.", ".")))
        self.check((("Hola, coma, qué tal.", "Hola, qué tal"),), ES, "es-ES")

    def test_without_it_the_commas_stay_and_the_full_stop_does_not(self):
        """El modelo pone punto en cada pausa: "O relatório ficou pronto." (pausa) "Mas falta revisar."."""
        self.check((("O relatório ficou pronto, mas falta revisar.", "O relatório ficou pronto, mas falta revisar"),
                    ("Chego no dia vinte e cinco, às nove.", "Chego no dia 25, às nove"), ("Que horas são?", "Que horas são?"), ("Falta espaço aqui.", "Falta espaço aqui")))
        self.check((("Mas falta revisar.", " mas falta revisar"),), before="O relatório ficou pronto")
        self.check((("Mas falta revisar.", " Mas falta revisar"),), before="O relatório ficou pronto.")
        self.check((("INS é a sigla.", " INS é a sigla"),), before="O nome")

    def test_the_signs_with_and_without_de(self):
        self.check((("Ficou muito boa, ponto interrogação. Vou enviar, ponto exclamação.", "Ficou muito boa? Vou enviar!"),
                    ("Ficou boa ponto de exclamação.", "Ficou boa!"), ("Ficou boa ponto e exclamação.", "Ficou boa!")))

    def test_literal(self):
        self.check((("Literal, vírgula.", "Vírgula"), ("Litoral vírgula.", "Vírgula"), ("Quero dizer, litoral, vírgula.", "Quero dizer vírgula"),
                    ("Fomos ao litoral, vírgula, mas choveu.", "Fomos ao litoral, mas choveu"), ("Litoral norte.", "Litoral norte")))

    def test_numbers(self):
        for said, written in (
                ("vinte e cinco de março de dois mil e vinte e seis", "25 de março de 2026"), ("mil duzentos e cinquenta reais", "1250 reais"),
                ("mil novecentos e noventa e nove", "1999"), ("apartamento trezentos e dois", "apartamento 302"), ("dia cinco", "dia 5"),
                ("quinze por cento de desconto", "15% de desconto"), ("cinco por cento", "5%"), ("cem por cento", "100%"),
                ("vinte, trinta e quarenta", "20, 30 e 40"), ("vinte milhões", "20 milhões"), ("doze", "12"), ("cento e um", "101"),
                ("trezentos mil e quarenta", "300040"), ("vinte e três e quarenta", "23 e 40"),
                ("dois, um, nove, oito, sete, seis, cinco, quatro, três, dois um", "21987654321"), ("nove nove meia cinco.", "9965.")):
            with self.subTest(said):
                self.assertEqual(with_digits(said, "pt-BR"), written)

    def test_times(self):
        for said, written in (("às quatorze e trinta.", "às 14:30."), ("às quatorze horas e trinta minutos", "às 14:30"), ("às oito e quinze da manhã", "às 8:15 da manhã"),
                              ("das nove e trinta às dez e cinco minutos", "das 9:30 às 10:05"), ("às vinte e duas e quarenta e cinco", "às 22:45"),
                              ("às nove", "às nove"), ("às nove e meia", "às nove e meia"), ("das duas e três pessoas", "das duas e três pessoas"),
                              ("às quatorze horas", "às 14 horas"), ("às quatorze, e trinta pessoas", "às 14, e 30 pessoas")):
            with self.subTest(said):
                self.assertEqual(with_digits(said, "pt-BR"), written)
        self.assertEqual(with_digits("a las catorce y treinta", "es-ES"), "a las 14:30")

    def test_words_that_stay_words(self):
        for text in ("três caixas e duas cadeiras", "um dia um homem veio", "mil desculpas", "cem anos", "meia hora", "um dois três", "por cento",
                     "e depois", "", "...", "entre cinco e seis", "dois milhões", "a segunda e a terça", "no dia um"):
            with self.subTest(text):
                self.assertEqual(with_digits(text, "pt-BR"), text)
        self.assertEqual(with_digits("twenty five", "en-US"), "twenty five")

    def test_numbers_in_spanish(self):
        for said, written in (("veinticinco de marzo de dos mil veintiséis", "25 de marzo de 2026"), ("treinta y cinco por ciento", "35%"),
                              ("tres cajas", "tres cajas"), ("ciento veinte", "120")):
            self.assertEqual(with_digits(said, "es-ES"), written)

    def test_addresses(self):
        for heard, written in (("entre em Novaempresa, ponto com, ponto br.", "entre em novaempresa.com.br."), ("no site fulano Ponto Com", "no site fulano.com"),
                               ("veja fulano ponto org, que é bom", "veja fulano.org, que é bom")):
            self.assertEqual(local_dictation.with_addresses(heard, "pt-BR"), written)
        for text in ("cheguei a um ponto com vista para o mar", "cheguei ao ponto com", "parei nesse ponto com", "parei nesse ponto, com medo", "o ponto com mais gente", "fulano chegou nesse ponto com ele"):
            self.assertEqual(local_dictation.with_addresses(text, "pt-BR"), text)
        self.assertEqual(local_dictation.with_addresses("mira fulano punto com punto ar", "es-ES"), "mira fulano.com.ar")
        self.assertEqual(as_dictated("Entre em Novaempresa, ponto com.", PT, "pt-BR"), "entre em novaempresa.com")

    def test_hyphens(self):
        self.check((("Preciso enviá lo e buscá la na quinta feira.", "Preciso enviá-lo e buscá-la na quinta-feira"),
                    ("Seja bem vindo, mande um e mail.", "Seja bem-vindo, mande um e-mail"),
                    ("Ela fez pós graduação.", "Ela fez pós-graduação"), ("Ele está lá.", "Ele está lá"), ("Você lá e eu cá.", "Você lá e eu cá"),
                    ("Fez a pós ontem e a segunda feira do ano.", "Fez a pós ontem e a segunda-feira do ano")))


if __name__ == "__main__":
    unittest.main()
