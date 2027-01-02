"""Del texto reconocido a lo que se escribe, con las reglas de verdad de los dos idiomas. Sin teclado ni micrófono."""
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import dictation
import xulia2
from tests.test_everyday import nothing_marked  # noqa: E402
from dictation import INTRO

load = xulia2.VoiceControlAssistant._load_replacements_from_file
PT, ES = (load(None, os.path.join(ROOT, name)) for name in ("patterns.pt-BR.txt", "patterns.txt"))


class Compose(unittest.TestCase):
    def check(self, rules, cases):
        for before, spoken, written in cases:
            with self.subTest(before=before, spoken=spoken):
                expected = written if isinstance(written, list) else [written]
                self.assertEqual(dictation.compose(spoken, rules, before), expected)

    def test_punctuation_in_portuguese(self):
        self.check(PT, (
            ("", "bom dia vírgula tudo bem ponto de interrogação", "Bom dia, tudo bem?"),
            ("Oi", "vírgula", ","), ("Oi,", "tudo certo", " tudo certo"), ("Oi", "ponto", "."), ("Oi", "ponto final", "."),
            ("Oi", "ponto e vírgula", ";"), ("Oi", "dois pontos", ":"), ("Oi", "ponto de exclamação", "!"), ("Oi", "reticências", "..."),
            ("Oi", "abrir parênteses teste fechar parênteses", " (teste)"), ("Oi", "espaço", " "),
            ("São", "dez sinal porcentagem", " dez%"), ("a", "sinal contra barra", "\\"),
            ("", "ele disse aspas oi aspas ponto final", 'Ele disse "oi".'), ("Moro no", "maiúscula brasil", " Brasil")))

    def test_punctuation_in_spanish(self):
        self.check(ES, (
            ("", "hola coma qué tal", "Hola, qué tal"), ("Hola", "punto", "."), ("Hola", "punto y coma", ";"), ("Hola", "dos puntos", ":"),
            ("Hola", "puntos suspensivos", "..."), ("Dijo", "comillas", ' "'), ("Vivo en", "mayúscula madrid", " Madrid"),
            ("", "abrir interrogación qué tal cerrar interrogación", "¿Qué tal?")))

        self.check(ES, (("Hola", "hasta luego punto nuevo párrafo", [" hasta luego.", INTRO, INTRO]), ("Hola", "hasta luego punto", " hasta luego.")))

    def test_the_same_words_inside_a_sentence_are_words(self):
        for rules, phrases in (
                (PT, ("esse é o ponto", "do ponto de vista dele", "vou confirmar a consulta", "comprei uma nova linha de ônibus", "cheguei em ponto",
                      "falta espaço aqui", "coloque entre aspas", "escreva um novo parágrafo", "isso está entre parênteses", "tire os parênteses", "vou confirmar", "o sinal estava fechado", "até certo ponto eu concordo", "o ponto de ônibus fica longe")),
                (ES, ("ese es el punto", "desde mi punto de vista", "voy a confirmar la cita", "una nueva línea de metro", "no queda espacio aquí", "escribe un nuevo párrafo", "voy a confirmar",
                      "estaba a punto de salir", "hizo una exclamación de sorpresa", "el guion de la película"))):
            for phrase in phrases:
                with self.subTest(phrase):
                    self.assertEqual(dictation.compose(phrase, rules, "Oi,"), [" " + phrase])

    def test_keys_only_when_nothing_else_was_said(self):
        self.check(PT, (("Oi", "confirmar", [INTRO]), ("Oi", "nova linha", [INTRO, INTRO]), ("Oi", "novo parágrafo", [".", INTRO, INTRO]),
                        ("Oi", "ponto final confirmar", [".", INTRO])))
        self.check(ES, (("Hola", "confirmar", [INTRO]), ("Hola", "nueva línea", [INTRO, INTRO]), ("Hola", "punto y aparte", [".", INTRO, INTRO])))

    def test_a_new_line_in_the_middle_of_the_phrase(self):
        self.check(PT, (("", "bom dia nova linha tudo bem", ["Bom dia", INTRO, INTRO, "Tudo bem"]),
                        ("Oi", "até logo novo parágrafo", [" até logo.", INTRO, INTRO]),
                        ("Oi", "até logo ponto final novo parágrafo obrigado", [" até logo.", INTRO, INTRO, "Obrigado"]),
                        ("Oi", "até logo ponto novo parágrafo", [" até logo.", INTRO, INTRO]), ("Oi", "até logo ponto nova linha", [" até logo.", INTRO, INTRO]),
                        ("Oi", "até logo ponto parágrafo", [" até logo.", INTRO, INTRO]), ("Falta", "um ponto novo parágrafo", [" um ponto.", INTRO, INTRO]),
                        ("Oi", "esse é o ponto novo parágrafo do texto", [" esse é o ponto novo parágrafo do texto"])))
        self.check(ES, (("", "buenos días nueva línea qué tal", ["Buenos días", INTRO, INTRO, "Qué tal"]),
                        ("Hola", "hasta luego punto y aparte gracias", [" hasta luego.", INTRO, INTRO, "Gracias"])))

    def test_other_ways_of_saying_it(self):
        self.check(PT, (("Oi", "tudo certo ponto", " tudo certo."), ("Oi", "abre parênteses teste fecha parênteses", " (teste)"),
                        ("Oi", "teste parênteses um fechar parênteses", " teste (um)"), ("", "ele disse abre aspas oi fecha aspas", 'Ele disse "oi"')))

    def test_a_new_paragraph_does_not_repeat_the_full_stop(self):
        self.check(PT, (("Oi.", "novo parágrafo", [INTRO, INTRO]), ("Tudo bem?", "parágrafo novo", [INTRO, INTRO])))

    def test_capital_letter_and_space_follow_what_is_already_written(self):
        self.check(PT, (("", "tudo certo", "Tudo certo"), ("Oi.", "tudo certo", " Tudo certo"), ("Oi. ", "tudo certo", "Tudo certo"), ("Oi\r", "tudo certo", "Tudo certo"),
                        ("Oi", "tudo certo", " tudo certo"), ("Oi\xa0", "tudo certo", "tudo certo"), ("\ufeff", "tudo certo", "Tudo certo"),
                        ("Pois é...", "tudo certo", " tudo certo"), ("Pois é...\n\n", "tudo certo", "Tudo certo"), ("Oi (", "tudo certo", "tudo certo"), ("(", "tudo certo", "Tudo certo"), (None, "tudo certo", "tudo certo")))

    def test_literal_writes_the_word(self):
        self.check(PT, (("", "no que se refere à vírgula e ao ponto final", "No que se refere à vírgula e ao ponto final"),
                        ("", "falta um ponto de interrogação", "Falta um ponto de interrogação"), ("", "em dois pontos da cidade", "Em dois pontos da cidade"),
                        ("", "comprei pão vírgula leite dois pontos", "Comprei pão, leite:")))
        self.check(PT, (("Oi", "literal vírgula", " vírgula"), ("Oi", "literal confirmar", " confirmar"), ("Oi", "literal", " literal"),
                        ("", "a palavra literal vírgula é curta", "A palavra vírgula é curta")))


class Writing(unittest.TestCase):
    """_dictate_text: qué se pega, qué se pulsa y qué se recuerda."""
    def setUp(self):
        self.who = who = xulia2.VoiceControlAssistant.__new__(xulia2.VoiceControlAssistant)
        self.done, self.document, self.window, self.title = [], None, 7, "Documento"
        who.dictation_replacements, who.literal_word, who.last_phrases, who._dictated, who._blind = PT, "literal", [], None, set()
        who.notify, who._end_selection, who._words = mock.Mock(), mock.Mock(), nothing_marked()
        who._paste_text = lambda text, settle=0: self.done.append(text) or True
        user32 = mock.Mock(GetForegroundWindow=lambda: self.window)
        for target, name, value in ((xulia2.ctypes, "windll", mock.Mock(user32=user32)), (xulia2, "in_google_docs", lambda: False), (xulia2, "window_title", lambda window: self.title),
                                    (xulia2, "Document", lambda: mock.Mock(before=lambda count: self.document)),
                                    (xulia2.pyautogui, "press", lambda key, **more: self.done.append((key, more.get("presses", 1))))):
            patcher = mock.patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_where_the_text_cannot_be_read_it_continues_what_was_dictated(self):
        for phrase in ("tudo certo", "vírgula", "até logo ponto", "obrigado"):
            self.who._dictate_text(phrase)
        self.assertEqual("".join(self.done), "tudo certo, até logo. Obrigado")

    def test_an_editor_that_always_says_it_is_empty(self):
        self.document = ""
        self.who._dictate_text("tudo certo")
        self.who._dictate_text("até logo")
        self.assertEqual("".join(self.done), "Tudo certo até logo")

    def test_another_window_does_not_continue_the_previous_one(self):
        self.who._dictate_text("tudo certo")
        self.title = "Otro documento"
        self.who._dictate_text("obrigado")
        self.assertEqual(self.done, ["tudo certo", "obrigado"])

    def test_an_empty_field_after_sending_starts_again(self):
        """Un chat: se escribe, se envía con un clic y el campo vuelve a estar vacío de verdad."""
        self.document = ""
        self.who._paste_text = lambda text, settle=0: self.done.append(text) or setattr(self, "document", self.document + text) or True
        self.who._dictate_text("tudo certo")
        self.document = ""
        self.who._dictate_text("até logo")
        self.assertEqual(self.done, ["Tudo certo", "Até logo"])

    def test_spelling_in_the_middle_of_a_dictation(self):
        """La palabra deletreada queda separada de las de los lados, y al terminar se sigue dictando."""
        who, who.dictation_mode, who.spell_mode = self.who, True, False
        who._update_tray_icon = mock.Mock()
        who._dictate_text("tudo certo")
        who._enter_spelling()
        self.assertEqual((who.dictation_mode, who.spell_mode), (False, True))
        self.done.append("abc")
        who._leave_spelling()
        self.assertEqual((who.dictation_mode, who.spell_mode), (True, False))
        who._dictate_text("obrigado")
        self.assertEqual("".join(self.done), "tudo certo abc obrigado")
        self.assertIs(who._leave_spelling(), False)

    def test_what_is_on_the_screen_wins_over_what_was_dictated(self):
        self.who._dictate_text("tudo certo")
        self.document = "Outra coisa."
        self.who._dictate_text("obrigado")
        self.assertEqual(self.done[-1], " Obrigado")

    def test_confirmar_presses_the_key(self):
        self.document = "Oi"
        self.who._dictate_text("confirmar")
        self.assertEqual(self.done, [("enter", 1)])

    def test_deleting_the_last_phrase_erases_exactly_what_was_written(self):
        self.document = "Oi."
        self.who._dictate_text("tudo certo")
        self.assertTrue(self.who._delete_last_phrase())
        self.assertEqual(self.done, [" Tudo certo", ("backspace", len(" Tudo certo"))])

    def test_a_failed_paste_is_said_and_not_remembered(self):
        self.who._paste_text = lambda text, settle=0: False
        self.who._dictate_text("tudo certo")
        self.assertEqual((self.who.last_phrases, self.who._dictated), ([], None))
        self.who.notify.assert_called_once_with("No se pudo escribir lo dictado", failed="failed")

    def test_correcting_keeps_the_space_before_the_phrase(self):
        self.document = "Oi,"
        self.who._dictate_text("tudo serto")
        self.who._correction_entries = [mock.Mock(get=lambda: "tudo"), mock.Mock(get=lambda: "certo")]
        self.who._close_correction_window = mock.Mock()
        self.who._apply_correction()
        self.assertEqual(self.done, [" tudo serto", ("backspace", len(" tudo serto")), " tudo certo"])


if __name__ == "__main__":
    unittest.main()
