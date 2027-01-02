"""La puntuación de quien dicta sin decirla: qué signo se oyó, cuándo se escribe y cuándo no. Sin micrófono, modelo ni ventanas."""
import contextlib
import io
import os
import sys
import threading
import time
import types
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import numpy  # noqa: E402
import speech_recognition as sr  # noqa: E402

import natural_punctuation  # noqa: E402
import spelling  # noqa: E402
import xulia2  # noqa: E402
from local_commands import OpenModel  # noqa: E402
from natural_punctuation import RATE, Heard, NaturalPunctuation, TextModel, words_of  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402
from vocabulary import Vocabulary  # noqa: E402

WORD, QUIET = 1000, 0       # en el audio de estas pruebas, cada muestra vale lo que es


def result(*words, step=0.5, start=0.0):
    """Como los de sherpa-onnx: cada palabra en dos trozos, y su signo aparte. Un número entre las palabras es una pausa."""
    tokens, times, at = [], [], start
    for word in words:
        if isinstance(word, (int, float)):
            at += word
            continue
        bare = word.rstrip(".,?!")
        for index, token in enumerate((" " + bare[:1], bare[1:], word[len(bare):])):
            if token:
                tokens.append(token)
                times.append(at + 0.1 * index)
        at += step
    return types.SimpleNamespace(tokens=tokens, timestamps=times, text=" ".join(w for w in words if isinstance(w, str)))


def sound(*pieces):
    """sound(1.0, -0.5, 1.0): un segundo de voz, medio callado, otro de voz."""
    return numpy.concatenate([numpy.full(int(abs(s) * RATE), WORD if s > 0 else QUIET, numpy.int16) for s in pieces])


class Detector:
    def chunk_samples(self):
        return 160

    def reset(self):
        pass

    def process_chunk(self, data):
        return float(abs(numpy.frombuffer(data, numpy.int16)).mean() > WORD / 2)


class Reader:
    """El que lee las palabras: opina lo que diga `thinks`, {palabra: (coma, punto, interrogación)}. Con estos pesos se hace
    lo que él opina, salvo tras una pausa larga (punto) o si el que reconoce la voz oyó una interrogación."""
    between, last = numpy.zeros((14, 4)), numpy.zeros((8, 4))
    for sign in (1, 2, 3):
        between[sign, sign] = last[sign, sign] = 1
    between[6, 2] = between[10, 3] = between[13, 3] = last[7, 3] = 20

    def __init__(self, **thinks):
        self.thinks, self.asked = thinks, []

    def read(self, words):
        self.asked.append(list(words))
        return numpy.array([self.thinks.get(word, (0, 0, 0)) for word in words], float)


COMMA, STOP, QUESTION = (0.9, 0, 0), (0, 0.9, 0), (0, 0, 0.9)


class Marked(unittest.TestCase):
    """Qué signo se pone."""

    def mark(self, heard, previous=None, samples=None, language="pt-BR", **thinks):
        self.reader = Reader(**thinks)
        samples = sound(len(heard.tokens) / 4) if samples is None else samples
        return NaturalPunctuation(self.reader, Detector(), language).mark(heard, samples.tobytes(), previous)

    def test_words_and_their_signs(self):
        self.assertEqual([str(word) for word in words_of(result("Bom", "dia,", "tudo", "bem?"))], ["Bom", "dia,", "tudo", "bem?"])
        glued = types.SimpleNamespace(tokens=[" rampa", " qu", "Quem", " vai", " Papai", " iPhone"], timestamps=[0, 1, 1.1, 2, 3, 4])
        self.assertEqual([str(word) for word in words_of(glued)], ["rampa", "Quem", "vai", "Papai", "iPhone"])
        self.assertIsNone(self.mark(result()))

    def test_inside_a_phrase(self):
        marked = self.mark(result("O", "carro", "chegou.", "falta", "pagar", "tudo."), carro=COMMA, chegou=STOP, tudo=STOP)
        self.assertEqual((marked.text, marked.end, marked.joint), ("O carro, chegou. Falta pagar tudo", ".", None))
        self.assertEqual(self.mark(result("Você", "vem", "eu", "vou"), vem=QUESTION).text, "Você vem? Eu vou")
        self.assertEqual(self.mark(result("O", "carro,", "chegou.", "Cedo")).text, "O carro chegou Cedo", "lo que se oyó no basta")

    def test_the_last_sign(self):
        for thinks, end in ((STOP, "."), (QUESTION, "?"), (COMMA, ""), ((0, 0, 0), ""), ((0, 0.4, 0.45), "."), ((0, 0.2, 0.75), "?")):
            with self.subTest(thinks):
                marked = self.mark(result("Está", "bem"), bem=thinks)
                self.assertEqual((marked.text, marked.end), ("Está bem", end))
        self.assertEqual(self.mark(result("Está", "bem?")).end, "?", "también cuenta lo que se oyó")

    def test_what_was_heard_counts(self):
        for first, second, text in ((0.6, 0.2, "O carro. Chegou cedo"), (0.2, 0.6, "O carro chegou. Cedo"), (0.2, 0.2, "O carro chegou cedo")):
            with self.subTest(first=first, second=second):
                heard = result("O", "carro", first, "chegou", second, "cedo")
                self.assertEqual(self.mark(heard, samples=sound(1.0, -first, 0.5, -second, 0.5)).text, text)
        self.assertEqual(self.mark(result("Você", "vem?", "eu", "vou")).text, "Você vem? Eu vou")

    def test_between_two_phrases(self):
        """Se lee con lo de antes, y lo decide lo que sigue."""
        for thinks, joint in (((0, 0, 0), ""), (COMMA, ","), (STOP, "."), (QUESTION, "?")):
            with self.subTest(joint):
                marked = self.mark(result("Falta", "tudo"), Heard("Ficou pronto", ".", words=["ficou", "pronto"]), pronto=thinks)
                self.assertEqual((marked.joint, marked.text), (joint, "Falta tudo"))
                self.assertEqual(self.reader.asked, [["ficou", "pronto", "falta", "tudo"]])
        marked = self.mark(result("Falta", "tudo"), Heard("Ficou pronto", "?", mark="?", words=["ficou", "pronto"]))
        self.assertEqual(marked.joint, "?", "el que reconoce la voz oyó una pregunta")

    def test_what_is_kept_for_the_next(self):
        many = [f"p{number}" for number in range(natural_punctuation.CONTEXT)]
        before = Heard("", words=many)
        marked = self.mark(result("Falta", "tudo."), before)
        self.assertEqual(marked.words, many[2:] + ["falta", "tudo"])
        self.assertEqual((marked.mark, marked.previous), (".", before))
        self.assertFalse([name for name, value in vars(marked).items() if isinstance(value, (bytes, numpy.ndarray))], "el audio no se guarda")

    def test_an_exclamation_by_its_words(self):
        for said, thinks, end in (("Que bom", STOP, "!"), ("Feliz ano novo para todos", STOP, "!"), ("Que bom que você veio", (0, 0, 0), "!"),
                                  ("Que bom dia para sair", STOP, "."), ("Nossa casa", STOP, "."), ("Que bom", QUESTION, "!"),
                                  ("Felicidades pelo seu aniversário", STOP, "!"), ("Felicidade é importante", STOP, ".")):
            with self.subTest(said):
                self.assertEqual(self.mark(result(*said.split()), **{said.split()[-1].lower(): thinks}).end, end)
        self.assertEqual(self.mark(result("Que", "bom", "eu", "vou"), bom=STOP, vou=STOP).text, "Que bom! Eu vou")
        self.assertEqual(self.mark(result("Qué", "bien"), language="es-ES", bien=STOP).end, "!")
        before = Heard("ele disse", ".", words=["ele", "disse"])
        self.assertEqual(self.mark(result("Que", "bom"), before, bom=STOP).end, ".", "sigue la oración de antes")
        self.assertEqual(self.mark(result("Que", "bom"), before, disse=STOP, bom=STOP).end, "!")

    def test_after_an_exclamation(self):
        for thinks, joint in ((STOP, "!"), (QUESTION, "!"), (COMMA, ","), ((0, 0, 0), "")):
            with self.subTest(joint):
                self.assertEqual(self.mark(result("Eu", "vou"), Heard("que bom", "!", words=["que", "bom"]), bom=thinks).joint, joint)

    def test_the_best_or_rather(self):
        self.assertEqual(self.mark(result("Fiz", "um", "teste", "o", "melhor", "dois"), teste=COMMA, melhor=COMMA).text, "Fiz um teste, ou melhor, dois")
        before = Heard("fiz um teste", ".", words=["teste"])
        for thinks, text in ((COMMA, "ou melhor, dois"), (STOP, "O melhor, dois")):
            self.assertEqual(self.mark(result("O", "melhor", "dois"), before, teste=thinks, melhor=COMMA).text, text)
        self.assertEqual(self.mark(result("O", "melhor", "dois"), before, teste=COMMA).text, "O melhor dois")
        self.assertEqual(self.mark(result("O", "melhor", "dois"), before, language="es-ES", teste=COMMA, melhor=COMMA).text, "O melhor, dois")


FOLDER = os.path.join(OpenModel("pt-BR").folder, "puntuacion")


@unittest.skipUnless(os.path.exists(os.path.join(FOLDER, "model.onnx")), "el modelo de puntuación no está instalado")
class Model(unittest.TestCase):
    """El de verdad, solo con palabras."""

    @classmethod
    def setUpClass(cls):
        cls.natural = NaturalPunctuation(TextModel(FOLDER), Detector(), "pt-BR")

    def dictate(self, *phrases):
        """Las frases tal como quedan escritas, con el signo que las separa."""
        page, before = "", None
        for phrase in phrases:
            heard = self.natural.mark(result(*phrase.split()), sound(1.0).tobytes(), before)
            page, before = page + (heard.joint or "") + " " + heard.text, heard
        return page.strip() + before.end

    def test_sentences(self):
        for said, text in ((("o relatório ficou pronto ontem mas falta a assinatura do diretor",), "o relatório ficou pronto ontem, mas falta a assinatura do diretor."),
                           (("onde você deixou a chave do carro",), "onde você deixou a chave do carro?"),
                           (("amanhã eu preciso levar o carro", "para a oficina do centro"), "amanhã eu preciso levar o carro para a oficina do centro."),
                           (("a reunião terminou muito tarde", "ninguém quis jantar depois"), "a reunião terminou muito tarde. ninguém quis jantar depois.")):
            with self.subTest(said):
                self.assertEqual(self.dictate(*said), text)

    def test_pieces_of_words(self):
        reader = self.natural._model
        names = {number: piece for piece, number in reader._number.items()}
        self.assertEqual("".join(names[number].replace("##", "") for number in reader._pieces("confrontá-lo")), "confrontá-lo")
        self.assertEqual([names[number] for number in reader._pieces("漢字")], ["[UNK]"])
        self.assertEqual(reader.read(["um"] * 200).shape, (200, 3))


class Written(unittest.TestCase):
    """Qué se escribe: `self.page` es lo que hay en la ventana, con el cursor al final."""

    def setUp(self):
        self.who, self.page, self.readable = assistant(), "", True
        self.who.dictation_mode, self.who.last_phrases, self.who.help_sheet = True, [], None
        self.who.dictation_replacements = self.who._load_replacements_from_file(os.path.join(ROOT, "patterns.pt-BR.txt"))
        self.who._exits = Vocabulary({key: self.who.commands[key] for key in self.who._ALSO_BY_SOUND}, "pt-BR")
        self.who._place, self.who._end_selection = lambda: (0, "ventana"), lambda: None
        self.who._read_before_cursor = lambda: self.page[-300:] if self.readable else None
        self.who._paste_text = lambda text, settle=0: self.type(text) or True
        patch = mock.patch.object(xulia2, "pyautogui", mock.Mock(press=self.press))
        patch.start()
        self.addCleanup(patch.stop)

    def type(self, text):
        self.page += text

    def press(self, key, presses=1, interval=0):
        self.page = self.page[:-presses] if key == "backspace" else self.page + "\n" * presses

    def say(self, text, end=".", joint=None):
        """Una frase que se oyó con esos signos; `joint` la separa de la que se dictó antes."""
        if joint is not None or end is not None:
            self.who._punctuated = {text: Heard(text, end, joint, self.who._last_heard())}
        with contextlib.redirect_stdout(io.StringIO()):
            self.who._handle_command(text)
        return self.page

    def test_the_stop_comes_with_the_next_phrase(self):
        self.assertEqual(self.say("o relatório ficou pronto"), "O relatório ficou pronto")
        self.assertEqual(self.say("falta revisar", joint="."), "O relatório ficou pronto. Falta revisar")
        self.assertEqual(self.say("a segunda parte", joint=""), "O relatório ficou pronto. Falta revisar a segunda parte")
        self.assertEqual(self.say("mas é pouco", joint=","), "O relatório ficou pronto. Falta revisar a segunda parte, mas é pouco")

    def test_where_the_text_cannot_be_read(self):
        self.readable = False
        self.say("o relatório ficou pronto")
        self.assertEqual(self.say("falta revisar", joint="."), "o relatório ficou pronto. Falta revisar")

    def test_only_right_after_what_was_dictated(self):
        self.say("o relatório ficou pronto")
        self.page += " e assinado"
        self.assertEqual(self.say("falta revisar", joint="."), "O relatório ficou pronto e assinado falta revisar")

    def test_never_two_signs(self):
        self.say("tudo bem?", end="?")
        self.assertEqual(self.say("eu vou", joint="?"), "Tudo bem? Eu vou")
        self.page += "."
        self.who.last_phrases[-1]["text"] += "."
        self.assertEqual(self.say("depois volto", joint="."), "Tudo bem? Eu vou. Depois volto")

    def test_if_the_other_phrase_was_not_the_one_compared(self):
        self.say("o relatório ficou pronto")
        self.who._punctuated = {"falta revisar": Heard("falta revisar", ".", ".", Heard("otra"))}
        self.assertEqual(self.say("falta revisar", end=None), "O relatório ficou pronto falta revisar")

    def test_a_question_that_was_not_over(self):
        self.say("você vem?", end="?")
        self.assertEqual(self.say("amanhã jantar?", end="?", joint=""), "Você vem amanhã jantar?")
        self.assertEqual(self.say("eu cozinho", joint="?"), "Você vem amanhã jantar? Eu cozinho")

    def test_what_follows_corrects_the_question(self):
        for joint, page in ((",", "Você vem, eu cozinho"), (".", "Você vem. Eu cozinho"), ("", "Você vem eu cozinho"), ("?", "Você vem? Eu cozinho")):
            with self.subTest(joint):
                self.page, self.who.last_phrases, self.who._dictated = "", [], None
                self.say("você vem?", end="?")
                with mock.patch.object(self, "press", wraps=self.press) as pressed, mock.patch.object(xulia2.pyautogui, "press", pressed):
                    self.assertEqual(self.say("eu cozinho", joint=joint), page)
                self.assertEqual(pressed.call_count, 0 if joint == "?" else 1, "lo que ya está bien no se toca")

    def test_a_question_that_is_known_later(self):
        self.say("você vem")
        self.assertEqual(self.say("eu cozinho", joint="?"), "Você vem? Eu cozinho")

    def test_an_exclamation_that_was_not_over(self):
        self.say("que bom!", end="!")
        self.assertEqual(self.say("que você veio", joint=""), "Que bom que você veio")

    def test_the_said_sign_replaces_the_one_that_was_heard(self):
        for heard in ("?", "!"):
            for said, page in (("ponto final", "Você vem."), ("vírgula mas quando", "Você vem, mas quando"), ("ponto de interrogação", "Você vem?"),
                               ("e depois ponto final", f"Você vem{heard} E depois."), ("nova linha", f"Você vem{heard}\n\n")):
                with self.subTest(heard=heard, said=said):
                    self.page, self.who.last_phrases, self.who._dictated = "", [], None
                    self.say("você vem" + heard, end=heard)
                    self.assertEqual(self.say(said, end=None), page)

    def test_a_said_sign_is_not_replaced(self):
        self.say("você vem ponto de interrogação", end=None)
        self.assertEqual(self.say("reticências", end=None), "Você vem?...")

    def test_what_was_dictated_is_not_kept(self):
        for text in ("um", "dois", "três", "quatro", "cinco"):
            self.say(text, joint="")
        self.assertEqual([phrase["heard"].previous for phrase in self.who.last_phrases], [None] * 5)

    def test_dictation_mode_is_not_text(self):
        for said in ("modo ditado", "Modo de talho.", "módulo ditado"):
            self.assertEqual(self.say(said, end=None), "")
            self.assertTrue(self.who.dictation_mode)
        self.assertEqual(self.say("ditado", end=None), "Ditado")

    def test_erasing_after_that_erases_what_there_is(self):
        self.page = "Oi! "
        self.say("você vem?", end="?")
        self.say("amanhã jantar", joint="")
        self.assertEqual(self.page, "Oi! Você vem amanhã jantar")
        with mock.patch.object(xulia2.ctypes, "windll", mock.Mock()):
            self.who._delete_last_phrase()
            self.who._delete_last_phrase()
        self.assertEqual(self.page, "Oi! ")

    def test_it_is_not_erased_blindly(self):
        self.readable = False
        self.say("você vem?", end="?")
        self.assertEqual(self.say("amanhã jantar", joint=""), "você vem? Amanhã jantar")

    def test_erasing_the_last_phrase_takes_its_sign_too(self):
        self.say("o relatório ficou pronto")
        self.say("falta revisar", joint=".")
        with mock.patch.object(xulia2.ctypes, "windll", mock.Mock()):
            self.who._delete_last_phrase()
        self.assertEqual(self.page, "O relatório ficou pronto")
        self.assertEqual(self.say("falta assinar", joint="."), "O relatório ficou pronto. Falta assinar")

    def test_the_last_stop(self):
        """Al salir, o al cambiar de línea, si el texto ya tiene más de una oración: una búsqueda no lo lleva."""
        for leaving, after in (("sair do ditado", ""), ("nova linha", "\n\n")):
            for first, page in (("?", "Tudo bem? Eu vou."), (None, "Eu vou")):
                with self.subTest(leaving, first=first):
                    self.page, self.who.last_phrases, self.who._dictated, self.who.dictation_mode = "", [], None, True
                    if first:
                        self.say("tudo bem?", end="?")
                    self.say("eu vou", joint="?" if first else None)
                    self.assertEqual(self.say(leaving, end=None), page + after)

    def test_not_if_it_was_left_unfinished(self):
        self.say("tudo bem?", end="?")
        self.say("eu vou para", end="", joint="?")
        self.assertEqual(self.say("sair do ditado", end=None), "Tudo bem? Eu vou para")

    def test_said_signs_rule(self):
        """Quien dice la puntuación manda: ni se añade ni se repite."""
        self.say("o relatório ficou pronto")
        self.assertEqual(self.say("vírgula mas falta revisar", end=None), "O relatório ficou pronto, mas falta revisar")
        self.assertEqual(self.say("ponto", end=None), "O relatório ficou pronto, mas falta revisar.")
        self.assertEqual(self.say("sair do ditado", end=None), "O relatório ficou pronto, mas falta revisar.")

    def test_leaving_at_the_end_of_a_phrase(self):
        self.say("tudo bem?", end="?")
        self.assertEqual(self.say("eu vou. Sair do ditado", joint="?"), "Tudo bem? Eu vou.")
        self.assertFalse(self.who.dictation_mode)


class Asked(unittest.TestCase):
    """Lo que se le pide al modelo."""

    def setUp(self):
        self.who = assistant()
        self.who.dictation_mode, self.who.last_phrases = True, []
        self.who.dictation_replacements = self.who._load_replacements_from_file(os.path.join(ROOT, "patterns.pt-BR.txt"))
        self.who._exits = Vocabulary({key: self.who.commands[key] for key in self.who._ALSO_BY_SOUND}, "pt-BR")
        self.who._recognize_audio = mock.Mock(return_value=("google", ""))
        self.reader, self.folders = Reader(bem=STOP, bom=STOP, quando=QUESTION), []
        for patch in (mock.patch.object(xulia2, "SileroVoiceActivityDetector", Detector),
                      mock.patch.object(natural_punctuation, "TextModel", lambda folder: self.folders.append(folder) or self.reader)):
            patch.start()
            self.addCleanup(patch.stop)

    def writer(self, *heard):
        self.listened = []
        hear = lambda data: self.listened.append(len(data)) or result(*heard)
        return types.SimpleNamespace(folder="carpeta", hear=hear, text=lambda data: hear(data).text)

    def write_down(self, *heard):
        self.who._writer = self.writer(*heard)
        with contextlib.redirect_stdout(io.StringIO()):
            return self.who._write_down(sr.AudioData(sound(1.5).tobytes(), RATE, 2))

    def test_the_question_is_written_and_the_stop_remembered(self):
        self.assertEqual(self.write_down("Você", "vem", "quando."), ("local", "você vem quando?"))
        self.assertEqual(self.write_down("Está", "tudo", "bem."), ("local", "está tudo bem"))
        self.assertEqual(self.who._punctuated["está tudo bem"].end, ".")
        self.assertEqual(len(self.listened), 1, "se oye una sola vez")

    def test_the_next_phrase_is_read_with_this_one(self):
        self.write_down("Está", "tudo", "bem.")
        self.who.last_phrases = [{"text": "Está tudo bem", "heard": self.who._punctuated["está tudo bem"]}]
        self.write_down("Eu", "vou.")
        self.assertEqual(self.reader.asked[-1], ["está", "tudo", "bem", "eu", "vou"])
        self.assertEqual(self.who._punctuated["eu vou"].joint, ".")

    def test_it_is_ready_before_the_first_phrase(self):
        """La primera vez tarda más: se hace al entrar en el dictado, y solo una vez."""
        self.who._writer = self.writer("Um")
        for _ in range(2):
            self.who._warm_up_dictation()
            self.assertEqual((len(self.listened), len(self.reader.asked)), (1, 1))
        self.assertEqual(self.folders, [os.path.join("carpeta", "puntuacion")])
        self.who._writer = self.writer("Um")
        self.who._warm_up_dictation()
        self.assertEqual(len(self.folders), 2, "otro modelo, otra puntuación")
        self.who._writer = None
        self.who._warm_up_dictation()
        with mock.patch.object(self.who, "_warm_up_dictation") as ready, contextlib.redirect_stdout(io.StringIO()):
            self.who._start_dictating()
            for _ in range(100):
                if ready.called:
                    break
                time.sleep(0.01)
            ready.assert_called_once()

    def test_two_threads_do_not_load_it_twice(self):
        def slow(folder):
            self.folders.append(folder)
            time.sleep(0.1)
            return self.reader
        writer = self.writer("Um")
        with mock.patch.object(natural_punctuation, "TextModel", slow):
            threads = [threading.Thread(target=self.who._natural_punctuation, args=(writer,)) for _ in range(3)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
        self.assertEqual(len(self.folders), 1)

    LONG = "Ana", "fez", "esse", "site", "Agatel", "para", "mostrar", "como", "fica", "bem", "melhor", "mandar", "pelo", "Vinafzepp."

    def hears(self, *heard, google=lambda seconds: "", unknown=("Agatel", "Vinafzepp"), seconds=7.0):
        """Lo escrito, y cuántos segundos de audio se mandaron cada vez."""
        sent, self.who._writer = [], self.writer(*heard)

        def ask(audio):
            sent.append(round(len(audio.frame_data) / 2 / audio.sample_rate, 1))
            return "google", google(sent[-1])
        with mock.patch.object(spelling, "exists", lambda word, language: word not in (*unknown, "html")), contextlib.redirect_stdout(io.StringIO()):
            self.who._recognize_audio = ask
            return self.who._write_down(sr.AudioData(sound(seconds).tobytes(), RATE, 2))[1], sorted(sent)

    def test_only_what_is_around_a_name_is_sent(self):
        text, sent = self.hears(*self.LONG, google=lambda seconds: "fez esse site html para mostrar como" if seconds > 3 else "melhor mandar pelo WhatsApp")
        self.assertEqual(text, "ana fez esse site HTML para mostrar como fica bem. Melhor mandar pelo WhatsApp")
        self.assertEqual(sent, [2.2, 3.7])

    def test_nothing_is_sent_if_every_word_exists(self):
        self.assertEqual(self.hears(*self.LONG, unknown=())[1], [])

    def test_a_short_phrase_is_sent_whole(self):
        self.assertEqual(self.hears("Feito", "em", "Agatel.", google=lambda seconds: "feito em html", seconds=1.5), ("feito em HTML", [1.5]))

    def test_it_does_not_wait_long_for_a_name(self):
        def slow(seconds):
            time.sleep(2)
            return "fez esse site html para mostrar como"
        self.who.NAMES_SECONDS, start = 0.1, time.monotonic()
        text, _ = self.hears(*self.LONG, google=slow)
        self.assertLess(time.monotonic() - start, 1.5)
        self.assertEqual(text, "ana fez esse site Agatel para mostrar como fica bem. Melhor mandar pelo Vinafzepp")

    def test_without_internet_nobody_is_asked(self):
        self.who._google_down_until = time.time() + 60
        self.addCleanup(self.who.__dict__.pop, "_google_down_until", None)
        self.assertEqual(self.hears(*self.LONG)[1], [])

    def test_without_its_model_the_signs_are_said(self):
        with mock.patch.object(natural_punctuation, "TextModel", side_effect=FileNotFoundError("vocab.txt")) as missing:
            self.assertEqual(self.write_down("Está", "tudo", "bem."), ("local", "está tudo bem"))
            writer = self.who._writer
            for _ in range(2):
                with contextlib.redirect_stdout(io.StringIO()):
                    self.who._write_down(sr.AudioData(sound(1.5).tobytes(), RATE, 2))
            self.assertIs(self.who._writer, writer)
            missing.assert_called_once()
        self.assertEqual(self.who._punctuated, {})

    def test_google_does_not_keep_it_in_memory(self):
        self.who._writer = self.writer("Um")
        self.who._warm_up_dictation()
        self.assertIsNotNone(self.who._natural)
        self.who._wanted, self.who._model = {}, self.who._writer
        with contextlib.redirect_stdout(io.StringIO()):
            self.who._use_engine("google", xulia2.local_commands.DICTATION)
        self.assertEqual((self.who._natural, self.who._writer, self.who._model), (None, None, None))

    def test_the_exclamation_is_written(self):
        self.assertEqual(self.write_down("Que", "bom."), ("local", "que bom!"))

    def test_an_order_or_a_said_sign_are_not_punctuated(self):
        self.assertEqual(self.write_down("Sair", "do", "ditado."), ("local", "Sair do ditado."))
        self.assertEqual(self.write_down("Tudo", "bem,", "vírgula,", "obrigado."), ("local", "tudo bem vírgula obrigado"))
        self.assertEqual(self.who._punctuated, {})

    def test_a_sign_that_was_misspelled_is_still_said(self):
        """"Ponto de ixclamação": al corregirlo ya es una orden, y no puede llevar además el punto de la frase de antes."""
        fixed = lambda text, language: (text.replace("ixclamação", "exclamação"), [])
        with mock.patch.object(xulia2.spelling, "corrected", fixed):
            self.write_down("Está", "tudo", "bem.")
            self.who.last_phrases = [{"text": "Está tudo bem", "heard": self.who._punctuated.pop("está tudo bem")}]
            for heard, text in ((("Ponto", "de", "ixclamação."), "ponto de exclamação"), (("Eu", "vou,", "ponto", "de", "ixclamação."), "eu vou ponto de exclamação")):
                self.assertEqual(self.write_down(*heard), ("local", text))
                self.assertEqual(self.who._punctuated, {})

    def test_if_it_fails_the_words_stay(self):
        with mock.patch.object(NaturalPunctuation, "mark", side_effect=RuntimeError("murió")):
            self.assertEqual(self.write_down("Está", "tudo", "bem."), ("local", "está tudo bem"))
        self.assertEqual(self.who._punctuated, {})


if __name__ == "__main__":
    unittest.main()
