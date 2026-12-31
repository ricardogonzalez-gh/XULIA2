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
import xulia2  # noqa: E402
from natural_punctuation import RATE, Heard, NaturalPunctuation, with_commas, words_of  # noqa: E402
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


class Marks(unittest.TestCase):
    """Qué signo se oyó."""

    def listen(self, samples, plain, stretched=None, joined=None, alone=(), previous=None, language="pt-BR"):
        """Cada escucha se reconoce por lo que dura: la de siempre, la alargada, la de las dos frases y la de cada oración."""
        alone, lock = list(alone), threading.Lock()

        def hear(asked):
            if len(asked) == len(samples) and (asked == samples).all():
                return plain
            if previous is not None and previous.tail is not None and len(asked) == len(previous.tail) + min(len(samples), 3 * RATE):
                return joined
            if stretched is not None and len(asked) > len(samples):
                return stretched
            with lock:
                return alone.pop(0)
        natural = NaturalPunctuation(hear, language, Detector())
        return natural.finish(natural.begin(samples.tobytes(), previous))

    def test_words_and_their_signs(self):
        self.assertEqual([str(word) for word in words_of(result("Bom", "dia,", "tudo", "bem?"))], ["Bom", "dia,", "tudo", "bem?"])
        glued = types.SimpleNamespace(tokens=[" rampa", " qu", "Quem", " vai", " Papai", " iPhone"], timestamps=[0, 1, 1.1, 2, 3, 4])
        self.assertEqual([str(word) for word in words_of(glued)], ["rampa", "Quem", "vai", "Papai", "iPhone"])

    def test_the_full_stop_waits_and_the_question_does_not(self):
        for heard, end in (("bem.", "."), ("bem,", "."), ("bem?", "?"), ("bem", ""), ("para.", "")):
            with self.subTest(heard):
                marked = self.listen(sound(1.5), result("Está", "tudo", heard))
                self.assertEqual((marked.text, marked.end, marked.joint), ("Está tudo " + heard.rstrip(".,?"), end, None))

    def test_a_question_by_its_words(self):
        self.assertEqual(self.listen(sound(1.5), result("Qual", "é", "o", "preço.")).end, "?")
        self.assertEqual(self.listen(sound(1.5), result("Cuál", "es", "el", "precio."), language="es-ES").end, "?")
        self.assertEqual(self.listen(sound(1.5), result("Qualquer", "um", "serve.")).end, ".")

    def test_the_question_heard_before_stretching_is_kept(self):
        marked = self.listen(sound(1.4, -0.3, 1.4), result("Você", "vem", "amanhã?"), result("Você", "vem", "amanhã."))
        self.assertEqual((marked.text, marked.end), ("Você vem amanhã", "?"))

    def test_a_long_pause_with_a_comma_is_a_full_stop(self):
        said = ("O", "carro", "chegou,", 0.6, "falta", "pagar", "tudo.")
        for pause, after, expected in ((0.6, said[4:], "O carro chegou. Falta pagar tudo"), (0.2, said[4:], "O carro chegou, falta pagar tudo"),
                                       (0.6, ("mas", "falta", "pagar."), "O carro chegou, mas falta pagar"),
                                       (0.6, ("bem", "cedo."), "O carro chegou, bem cedo")):
            with self.subTest(pause=pause, after=after):
                samples = sound(1.4, -pause, 1.4)
                heard = result(*said[:3], 0.9, *after)
                self.assertEqual(self.listen(samples, heard, heard, alone=[result("chegou."), result("tudo.")]).text, expected)

    def test_each_sentence_is_heard_apart(self):
        heard = result("Você", "já", "almoçou,", 0.9, "vou", "pedir", "pizza.")
        marked = self.listen(sound(1.4, -0.6, 1.4), heard, heard, alone=[result("almoçou?"), result("pizza.")])
        self.assertEqual((marked.text, marked.end), ("Você já almoçou? Vou pedir pizza", "."))

    def test_a_capital_in_the_middle(self):
        for word, expected in (("Já", "O carro novo chegou. Já posso buscar"), ("Marina", "O carro novo chegou Marina posso buscar")):
            samples = sound(3.5)
            marked = self.listen(samples, result("O", "carro", "novo", "chegou", word, "posso", "buscar."),
                                 alone=[result("chegou."), result("buscar.")])
            self.assertEqual(marked.text, expected)

    def test_between_two_phrases(self):
        """Lo decide el modelo oyendo juntos el final de una y el comienzo de la otra."""
        tail = sound(2.0)
        for end, before, after, joint in ((".", "pronto.", ("Falta", "revisar", "tudo"), "."), (".", "pronto,", ("falta", "revisar", "tudo"), "."),
                                          (".", "pronto,", ("mas", "falta", "revisar"), ","), (".", "pronto", ("ontem", "de", "manhã"), ""),
                                          (".", "para.", ("Falta", "revisar", "tudo"), ""), ("?", "pronto.", ("Falta", "revisar", "tudo"), "?")):
            with self.subTest(before=before, after=after):
                marked = self.listen(sound(1.5), result("Falta", "revisar", "tudo."), joined=result("Ficou", "tudo", before, 0.6, *after),
                                     previous=Heard("ficou tudo pronto", end, None, tail))
                self.assertEqual(marked.joint, joint)

    def after_a_pause(self, before, after, silence=1.0, joined="", chain=(), end="."):
        """El signo que se pone entre las dos si el modelo oyó `joined`, y cómo queda la segunda."""
        previous = None
        for text, joint in chain:
            previous = Heard(text, ".", joint, None, previous)
        previous = Heard(before, end, "" if chain else None, sound(2.0), previous, at=time.monotonic() - 1.5 - silence)
        words = [word + (joined if index == len(before.split()) - 1 else "") for index, word in enumerate(before.split())]
        marked = self.listen(sound(1.5), result(*after.split()), joined=result(*words, 0.6, *(after if joined else after[0].lower() + after[1:]).split(), step=2.0 / (len(words) + 0.5)),
                             previous=previous)
        return marked.joint, marked.text

    def test_the_comma_the_words_ask_for_after_a_pause(self):
        for before, after, expected in (("Ele chegou", "mas saiu", ","), ("Ele chegou", "especialmente cansado", ","), ("Ele chegou", "de manhã", ""),
                                        ("Ele disse que", "então vem", ""), ("Quero dizer", "ele chegou", ","), ("Quero dizer", "que chegou", "")):
            with self.subTest(before=before, after=after):
                self.assertEqual(self.after_a_pause(before, after)[0], expected)

    def test_what_always_starts_a_sentence(self):
        for before, after, joined, end, expected in (("Ele chegou", "será que vem", "", ".", "."), ("Ele chegou", "será que vem", ",", ".", "."),
                                                     ("Ele disse que", "será que vem", "", ".", ""), ("Ele chegou", "que bom", ",", ".", "."),
                                                     ("Ele chegou", "que bom dia", ",", ".", ","), ("Que bom", "ele chegou", "", "!", "!"),
                                                     ("Que bom", "que chegou", "", "!", ""), ("Você vem", "você sabe", "", "?", "")):
            with self.subTest(before=before, after=after, joined=joined):
                self.assertEqual(self.after_a_pause(before, after, joined=joined, end=end)[0], expected)

    def test_the_best_or_rather(self):
        self.assertEqual(self.after_a_pause("Fiz um teste", "O melhor, dois testes"), (",", "ou melhor, dois testes"))
        self.assertEqual(self.listen(sound(2.5), result("Fiz", "um", "teste,", "o", "melhor,", "dois.")).text, "Fiz um teste, ou melhor, dois")
        self.assertEqual(self.after_a_pause("Fiz um teste", "O melhor dos testes"), ("", "O melhor dos testes"))
        self.assertEqual(self.after_a_pause("Fiz um teste", "O melhor, na verdade", joined="."), (".", "O melhor, na verdade"))

    def test_a_long_silence_and_another_subject(self):
        long = "O relatório de ontem ficou pronto de tarde"
        for before, after, silence, expected in ((long, "falta o outro", 6, "."), (long, "falta o outro", 2, ""), (long, "de verdade", 6, ""),
                                                 (long, "como seria bom", 6, ""), (long, "na minha opinião", 6, "."), (long, "na minha casa", 6, ""),
                                                 ("O relatório pronto", "falta outro", 6, ""), ("Quando " + long.lower(), "falta outro", 6, ""),
                                                 (long + " para", "ele ver", 6, ""),
                                                 (long, "ele está bom", 1, "."), (long, "ele bom", 1, ""), (long, "hoje está bom", 1, ""),
                                                 ("O relatório pronto", "ele está bom", 1, ""), ("Quando " + long.lower(), "ele está bom", 1, "")):
            with self.subTest(before=before, after=after, silence=silence):
                self.assertEqual(self.after_a_pause(before, after, silence)[0], expected)
        self.assertEqual(self.after_a_pause("ficou pronto", "ele está bom", 6, chain=[("Oi. O relatório de ontem", "."), ("de manhã", "")])[0], ".")
        self.assertEqual(self.after_a_pause("ficou pronto", "ele está bom", 6, chain=[("O relatório de ontem de manhã. Isso", ".")])[0], "")
        self.assertEqual(self.after_a_pause("ficou pronto", "ele está bom", 6, chain=[(long, "."), ("cedo. Isso", "")])[0], "")

    def test_an_exclamation_by_its_words(self):
        for said, end in (("Que bom.", "!"), ("Feliz ano novo para todos.", "!"), ("Que bom que você veio.", "!"), ("Que bom dia para sair.", "."),
                          ("Nossa casa.", "."), ("Parabéns?", "?"),
                          ("Felicidades pelo seu aniversário.", "!"), ("Felicidade é importante.", "."), ("E você, o que acha.", "?")):
            with self.subTest(said):
                self.assertEqual(self.listen(sound(1.5), result(*said.split())).end, end)

    def test_an_alternative_question(self):
        for before, end, after, expected in (("Está quente", "?", "ou está frio", "?"), ("Está quente", ".", "ou está frio", "."), ("Está quente", "?", "o carro parou", ".")):
            with self.subTest(before=before, end=end, after=after):
                marked = self.listen(sound(1.5), result(*after.split()[:-1], after.split()[-1] + "."),
                                     joined=result("Está", "quente.", 1.2, *after.split()), previous=Heard(before, end, None, sound(2.0)))
                self.assertEqual(marked.end, expected)

    def test_after_an_exclamation(self):
        marked = self.listen(sound(1.5), result("Eu", "vou."), joined=result("Que", "bom.", 1.2, "Eu", "vou"), previous=Heard("que bom", "!", None, sound(2.0)))
        self.assertEqual(marked.joint, "!")

    def test_the_audio_that_is_kept_is_short(self):
        self.assertLessEqual(len(self.listen(sound(12.0), result("Muito", "longa.")).tail), natural_punctuation.TAIL * RATE)

    def test_a_slow_computer_does_not_wait(self):
        samples, go = sound(1.4, -0.6, 1.4), threading.Event()
        self.addCleanup(go.set)

        def hear(asked):
            if len(asked) > len(samples):
                go.wait(5)
            return result("Tudo", "bem.")
        natural = NaturalPunctuation(hear, "pt-BR", Detector())
        with mock.patch.object(natural_punctuation, "WAIT", 0.05):
            started = time.time()
            self.assertIsNone(natural.finish(natural.begin(samples.tobytes())))
        self.assertLess(time.time() - started, 1)


class Commas(unittest.TestCase):
    """Las que piden las palabras."""

    def check(self, language, cases):
        for text, expected in cases:
            with self.subTest(text):
                self.assertEqual(with_commas(text, language), expected)

    def test_they_are_added(self):
        self.check("pt-BR", (("chegou cedo mas saiu tarde", "chegou cedo, mas saiu tarde"), ("ficou bom ou seja está pronto", "ficou bom, ou seja, está pronto"),
                             ("quero frutas por exemplo banana", "quero frutas, por exemplo, banana"), ("Além disso preciso de ajuda", "Além disso, preciso de ajuda"),
                             ("Chegou. Além disso ficou", "Chegou. Além disso, ficou"), ("perfeita, ou seja do meu jeito", "perfeita, ou seja, do meu jeito"),
                             ("contratou muita gente este ano principalmente jovens", "contratou muita gente este ano, principalmente jovens")))
        self.check("es-ES", (("llegó pronto pero se fue", "llegó pronto, pero se fue"), ("quedó bien o sea está listo", "quedó bien, o sea, está listo")))

    def test_also_in_what_was_heard(self):
        natural = NaturalPunctuation(lambda samples: result("Chegou", "cedo", "mas", "saiu."), "pt-BR", Detector())
        self.assertEqual(natural.finish(natural.begin(sound(1.5).tobytes())).text, "Chegou cedo, mas saiu")

    def test_they_are_not(self):
        same = ("mas eu não quero", "chegou, mas saiu", "Chegou. Mas saiu", "um mas não resolve", "seja hoje ou seja amanhã", "Ou seja o que for eu vou",
                "está igual ou melhor que antes", "além disso tudo ele veio", "foi feito principalmente para você", "gosto principalmente de uva",
                "isso é por exemplo um erro", "comprei pão, por exemplo", "muitas masmorras escuras")
        self.check("pt-BR", [(text, text) for text in same])
        self.check("fr-FR", [("il vient mas non", "il vient mas non")])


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
            self.who._punctuated = {text: Heard(text, end, joint, numpy.zeros(10), self.who._last_heard())}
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
        self.who._punctuated = {"falta revisar": Heard("falta revisar", ".", ".", None, Heard("otra"))}
        self.assertEqual(self.say("falta revisar", end=None), "O relatório ficou pronto falta revisar")

    def test_a_question_that_was_not_over(self):
        self.say("você vem?", end="?")
        self.assertEqual(self.say("amanhã jantar?", end="?", joint=""), "Você vem amanhã jantar?")
        self.assertEqual(self.say("eu cozinho", joint=","), "Você vem amanhã jantar? Eu cozinho", "una coma no quita la pregunta")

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
        self.assertEqual([phrase["heard"].previous is None for phrase in self.who.last_phrases], [True, True, False, False, False])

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

    def write_down(self, *heard):
        self.who._writer = types.SimpleNamespace(hear=lambda samples: result(*heard))
        patch = mock.patch.object(xulia2, "SileroVoiceActivityDetector", Detector)
        with patch, contextlib.redirect_stdout(io.StringIO()):
            return self.who._write_down(sr.AudioData(sound(1.5).tobytes(), RATE, 2))

    def test_the_question_is_written_and_the_stop_remembered(self):
        self.assertEqual(self.write_down("Está", "tudo", "bem?"), ("local", "está tudo bem?"))
        self.assertEqual(self.write_down("Está", "tudo", "bem."), ("local", "está tudo bem"))
        self.assertEqual(self.who._punctuated["está tudo bem"].end, ".")

    def test_it_is_ready_before_the_first_phrase(self):
        """La primera escucha tarda más: se hace al entrar en el dictado, y solo una vez."""
        heard = []
        self.who._writer = types.SimpleNamespace(hear=lambda samples: heard.append(len(samples)) or result("Um"))
        with mock.patch.object(xulia2, "SileroVoiceActivityDetector", Detector):
            self.who._warm_up_dictation()
            self.assertEqual(len(heard), 3)
            self.who._warm_up_dictation()
        self.assertEqual(len(heard), 3)
        self.assertIsNotNone(self.who._natural)
        self.who._writer = None
        self.who._warm_up_dictation()
        with mock.patch.object(self.who, "_warm_up_dictation") as ready, contextlib.redirect_stdout(io.StringIO()):
            self.who._start_dictating()
            for _ in range(100):
                if ready.called:
                    break
                time.sleep(0.01)
            ready.assert_called_once()

    def test_the_exclamation_is_written(self):
        self.assertEqual(self.write_down("Que", "bom."), ("local", "que bom!"))

    def test_an_order_or_a_said_sign_are_not_punctuated(self):
        self.assertEqual(self.write_down("Sair", "do", "ditado."), ("local", "Sair do ditado."))
        self.assertEqual(self.write_down("Tudo", "bem,", "vírgula,", "obrigado."), ("local", "tudo bem vírgula obrigado"))
        self.assertEqual(self.who._punctuated, {})

    def test_if_it_fails_the_words_stay(self):
        with mock.patch.object(NaturalPunctuation, "finish", side_effect=RuntimeError("murió")):
            self.assertEqual(self.write_down("Está", "tudo", "bem."), ("local", "está tudo bem"))
        self.assertEqual(self.who._punctuated, {})


if __name__ == "__main__":
    unittest.main()
