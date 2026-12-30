"""Pruebas del reconocimiento de órdenes en el equipo: qué se acepta, qué se deja a otro y cómo se cambia de motor.

Sin micrófono, sin Internet y sin los motores: aquí se fingen. `python -m unittest tests.test_local_commands`
"""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True
import speech_recognition as sr  # noqa: E402

import local_commands  # noqa: E402
import xulia2  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402
from vocabulary import COSTLY, Vocabulary, distance, sound  # noqa: E402

AUDIO = sr.AudioData(bytes(3200), 16000, 2)
_made = {}


def someone(language="pt-BR"):
    """(asistente, vocabulario), una vez por idioma."""
    if language not in _made:
        who = assistant(language)
        _made[language] = who, Vocabulary({key: rule for key, rule in who.commands.items() if key in who._command_handlers}, language)
    who, vocabulary = _made[language]
    who.active, who.dictation_mode, who.button_mode, who._local = True, False, False, None
    return who, vocabulary


class Engine:
    def __init__(self, answer):
        self.answer, self.asked, self.stopped = answer, 0, False

    def start(self):
        if isinstance(self.answer, Exception):
            raise self.answer

    def stop(self):
        self.stopped = True

    def text(self, data):
        self.asked += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer
    best = text


def local(closed=(None, 0.0), opened=None, language="pt-BR"):
    who, vocabulary = someone(language)
    return who, local_commands.LocalCommands(vocabulary, language, who._can_be_done_now, "local" if opened is not None else "sapi",
                                             Engine(closed), Engine(opened) if opened is not None else None)


class Phrases(unittest.TestCase):
    def test_every_phrase_is_the_order_it_says(self):
        for language in ("pt-BR", "es-ES"):
            who, vocabulary = someone(language)
            self.assertGreater(len(vocabulary.key), 1000)
            keys = {key.replace("ñ", "n") for key in vocabulary.key.values()}
            for phrase, key in vocabulary.key.items():
                self.assertEqual(who._get_recognized_command(phrase).replace("ñ", "n"), key.replace("ñ", "n"), phrase)
            missing = {key.replace("ñ", "n") for key in who.commands if key in who._command_handlers} - keys
            self.assertEqual(missing, {"button", "menu", "cell_click", "grid_fine"}, "estas llevan un nombre o un número cualquiera")

    def test_the_closed_list_has_no_repeated_sounds(self):
        _, vocabulary = someone()
        self.assertIn("mostrar botões", vocabulary.key)
        self.assertNotIn("mostrar botoes", vocabulary.key, "sin la tilde se pronuncia otra cosa")
        self.assertIn("nova aba", vocabulary.distinct)
        self.assertIn("mostrar botões", vocabulary.distinct)
        heard = [(vocabulary.key[phrase], sound(phrase).replace(" ", "")) for phrase in vocabulary.distinct]
        self.assertEqual(len(heard), len(set(heard)))
        self.assertFalse([phrase for phrase in vocabulary.distinct if any(c.isdigit() for c in phrase)])

    def test_the_beginning_of_a_longer_order(self):
        _, vocabulary = someone()
        for phrase in ("apagar", "minimizar", "ditado"):
            self.assertTrue(vocabulary.may_go_on(phrase), phrase)
        for phrase in ("página abaixo", "nova aba", "enter", "selecionar tudo"):
            self.assertFalse(vocabulary.may_go_on(phrase), phrase)

    def test_same_sound(self):
        for one, other in (("seleção", "selessão"), ("click", "clik"), ("xulia", "chulia"), ("mostrar", "mostrar")):
            self.assertEqual(distance(sound(one), sound(other)), 0, (one, other))
        self.assertGreater(distance(sound("copiar"), sound("janela direita")), 0.6)

    def test_what_sounds_almost_like_an_order(self):
        _, vocabulary = someone()
        for heard, order in (("fechar grátis", "grid_hide"), ("menu de conte", "menu_contexto")):
            self.assertEqual(vocabulary.key.get(vocabulary.closest(heard)), order, heard)
        for heard in ("funciona", "silêncio", "vamos embora", "sim", "a porta", "o final do filme", "fechar janelas", "apaga linha"):
            self.assertIsNone(vocabulary.closest(heard), heard)

    def test_costly_orders(self):
        """Las que cierran, borran o apagan. Si una clave cambia de nombre, aquí se nota."""
        for language in ("pt-BR", "es-ES"):
            who, vocabulary = someone(language)
            costly = {key for key in who._command_handlers if COSTLY.fullmatch(key)}
            for key in ("cerrar_ventana", "cerrar_aplicacion", "cerrar_solapa", "salir_xulia", "deactivate", "pause", "cortar", "backspace",
                        "delete", "borrarlinea", "borrar_varios", "suprimir_varios", "silenciar_sonido", "dictation_on", "correct_last"):
                self.assertIn(key, costly)
            self.assertFalse(costly & {"copiar", "pegar", "enter", "page_next", "buttons_show", "deshacer", "nueva_solapa"})

    def test_numbers(self):
        for language in ("pt-BR", "es-ES"):
            self.assertEqual([xulia2.number_from_words(number) for number in local_commands.numbers(language)], list(range(1, 301)))
        self.assertEqual(local_commands.numbers("fr-FR"), [])

    def test_ordinary_phrases_are_not_orders(self):
        for language in ("pt-BR", "es-ES"):
            who, _ = someone(language)
            self.assertGreater(len(local_commands.ordinary(language)), 100)
            self.assertEqual([phrase for phrase in local_commands.ordinary(language) if who._get_recognized_command(phrase)], [])


class WhatIsAccepted(unittest.TestCase):
    def test_free_text_that_is_an_order_needs_nobody_else(self):
        _, engine = local(closed=("copiar", 0.9), opened="Nova aba.")
        guess = engine.recognize(AUDIO)
        self.assertEqual((guess.text, guess.order, engine._closed.asked), ("Nova aba.", True, 0))

    def test_the_closed_list_decides_only_when_sure(self):
        for confidence, order in ((0.9, True), (0.7, True), (0.69, False), (0.3, False)):
            _, engine = local(closed=("nova aba", confidence))
            self.assertEqual(engine.recognize(AUDIO).order, order, confidence)

    def test_the_closed_list_never_decides_a_costly_order(self):
        for phrase in ("fechar janela", "apagar linha", "desativar", "sair da xulia", "modo ditado"):
            who, engine = local(closed=(phrase, 0.95))
            self.assertIsNotNone(who._get_recognized_command(phrase), phrase)
            guess = engine.recognize(AUDIO)
            self.assertFalse(guess.order, phrase)
            self.assertIsNone(engine.better("frase diferente", guess))

    def test_numbers_only_with_numbers_on_screen_and_very_sure(self):
        who, engine = local(closed=("sessenta", 0.95))
        self.assertFalse(engine.recognize(AUDIO).order, "sin números en pantalla no es nada")
        who.button_mode = True
        self.assertTrue(engine.recognize(AUDIO).order)
        engine._closed.answer = ("sessenta", 0.7)
        self.assertFalse(engine.recognize(AUDIO).order, "podría ser setenta")

    def test_a_doubt_needs_another_that_heard_almost_the_same(self):
        _, engine = local(closed=("mostrar botões", 0.4))
        guess = engine.recognize(AUDIO)
        self.assertFalse(guess.order)
        self.assertEqual(engine.better("mostrar botão", guess), "mostrar botões")
        self.assertIsNone(engine.better("vamos ao cinema", guess))
        self.assertIsNone(engine.better("", guess))
        guess.confidence = 0.2
        guess.phrase = "página abaixo"
        self.assertIsNone(engine.better("na página baixa", guess), "con tan poca confianza no cuenta")

    def test_conversation_is_not_asked_twice(self):
        _, engine = local(closed=("janela para baixo", 0.45), opened="A janela da sala está suja.")
        guess = engine.recognize(AUDIO)
        self.assertFalse(guess.order)
        self.assertTrue(engine.is_conversation(guess))
        engine._opened.answer = "Não sei."
        self.assertFalse(engine.is_conversation(engine.recognize(AUDIO)))

    def test_a_broken_engine_is_nothing_clear(self):
        for closed, opened in ((OSError("murió"), None), (("nova aba", 0.9), OSError("murió"))):
            _, engine = local(closed=closed, opened=opened)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertFalse(engine.recognize(AUDIO).order)

    def test_without_an_engine_the_other_goes_on(self):
        _, engine = local(closed=RuntimeError("no está"), opened="Nova aba")
        self.assertEqual(engine.start(), {"closed": "no está"})
        self.assertTrue(engine.ready)
        self.assertTrue(engine.recognize(AUDIO).order)
        _, engine = local(closed=RuntimeError("no está"))
        engine.start()
        self.assertFalse(engine.ready)


class InTheAssistant(unittest.TestCase):
    def setUp(self):
        self.who, _ = someone()
        self.who.speaker.without_own_voice = lambda audio, end: audio
        self.who._recognize_audio = mock.Mock(return_value=("google", "mostrar botão"))
        self.addCleanup(self.who.__dict__.pop, "_recognize_audio")

    def hear(self, mode=None, **engines):
        _, self.who._local = local(**engines)
        self.who.dictation_mode, self.who.active = mode == "dictating", mode != "asleep"
        self.who._recognize_audio.reset_mock()
        return self.who._recognize_phrase(AUDIO, 0), self.who._recognize_audio.called

    def test_by_default_nothing_changes(self):
        with mock.patch.dict(os.environ, {"XULIA2_MOTOR": ""}), mock.patch.object(local_commands, "_CONFIG", "no existe"):
            self.assertEqual(local_commands.chosen_engine(), "google")
        self.assertEqual(self.who._recognize_phrase(AUDIO, 0), ("google", "mostrar botão"))
        self.assertTrue(self.who._may_go_on(("google", "nova aba")), "y se espera lo mismo que antes")

    def test_a_clear_order_does_not_go_to_the_internet(self):
        self.assertEqual(self.hear(closed=("nova aba", 0.8)), (("local", "nova aba"), False))

    def test_conversation_does_not_go_to_the_internet(self):
        self.assertEqual(self.hear(opened="Eu acho que vai chover hoje."), (("local", "Eu acho que vai chover hoje."), False))

    def test_a_doubt_goes_and_is_settled_by_both(self):
        self.assertEqual(self.hear(closed=("mostrar botões", 0.45)), (("google+local", "mostrar botões"), True))
        self.who._recognize_audio.return_value = ("google", "vamos lá")
        self.assertEqual(self.hear(closed=("copiar", 0.45)), (("google", "vamos lá"), True))

    def test_dictating_the_local_engines_stay_out(self):
        result, asked = self.hear("dictating", closed=("nova aba", 0.95), opened="nova aba")
        self.assertEqual((result, asked), (("google", "mostrar botão"), True))
        self.assertEqual(self.who._local._closed.asked + self.who._local._opened.asked, 0)

    def test_asleep_only_waking_up_counts(self):
        self.assertTrue(self.hear("asleep", closed=("nova aba", 0.95))[1])
        self.assertTrue(self.hear("asleep", closed=("ativar", 0.95))[1], "despertar por error es caro: lo confirma otro")
        self.assertEqual(self.hear("asleep", opened="Ativar"), (("local", "Ativar"), False))

    def test_what_can_go_on_waits(self):
        _, self.who._local = local()
        for text, longer in (("apagar", True), ("Vinte.", True), ("clicar em salvar", True), ("doze", False), ("Página abaixo.", False)):
            self.assertEqual(self.who._may_go_on(("local", text)), longer, text)

    def wait_for(self, condition):
        limit = time.time() + 5
        while not condition() and time.time() < limit:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_changing_the_engine_by_voice(self):
        """Mientras arranca el nuevo sigue el de antes; si no está instalado, también."""
        self.who.running, self.who._engine = True, "google"
        made, saved = [], []

        def make(vocabulary, language, is_order, engine):
            made.append(mock.Mock(engine=engine, ready=engine == "sapi", **{"start.return_value": {}}))
            return made[-1]

        with mock.patch.object(local_commands, "LocalCommands", make), mock.patch.object(local_commands, "choose_engine", saved.append):
            self.who._handle_command("reconhecimento Microsoft")
            self.wait_for(lambda: self.who._local is not None and saved)
            self.assertEqual((self.who._local.engine, saved), ("sapi", ["sapi"]))
            self.who._handle_command("reconhecimento local")
            self.wait_for(lambda: len(made) == 2 and made[1].start.called)
            time.sleep(0.05)
            self.assertEqual((self.who._local.engine, saved), ("sapi", ["sapi"]), "no estaba instalado")
            self.who._handle_command("reconhecimento Google")
            self.assertEqual((self.who._local, saved), (None, ["sapi", "google"]))
            self.assertTrue(made[0].stop.called)


class TheChoice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "Xulia2", "config.ini")
        for patch in (mock.patch.object(local_commands, "_CONFIG", self.path), mock.patch.dict(os.environ, {"XULIA2_MOTOR": ""})):
            patch.start()
            self.addCleanup(patch.stop)

    def test_it_is_remembered_and_the_rest_of_the_file_stays(self):
        local_commands.choose_engine("sapi")
        self.assertEqual(local_commands.chosen_engine(), "sapi")
        for before in ("; mío\n[general]\nidioma = pt-BR\n\n[otra]\nx = 1\n", "[otra]\nx = 1\n", ""):
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(before)
            for engine in ("local", "google"):
                local_commands.choose_engine(engine)
                self.assertEqual(local_commands.chosen_engine(), engine)
            with open(self.path, encoding="utf-8") as file:
                after = file.read()
            self.assertEqual(after.count("motor_comandos"), 1)
            for line in before.split("\n"):
                self.assertIn(line, after)

    def test_nonsense_is_google(self):
        local_commands.choose_engine("otro")
        self.assertEqual(local_commands.chosen_engine(), "google")


HELPER = textwrap.dedent("""
    import struct, sys, time
    sys.stdout.reconfigure(encoding="utf-8")
    print("listo", flush=True)
    while True:
        size = sys.stdin.buffer.read(4)
        if not size: break
        data = sys.stdin.buffer.read(struct.unpack("<i", size)[0])
        if data[:1] == b"c": time.sleep(60)
        if data[:1] == b"m": sys.exit(1)
        print({b"o": "0.812\\tnova aba", b"b": "0.700\\tbom dia"}.get(data[:1], "0\\t"), flush=True)
""")


class TheProcess(unittest.TestCase):
    """El trato con closed_list.exe, con un programa de mentira que habla igual."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        real = subprocess.Popen
        run = lambda command, **options: real([sys.executable, "-c", HELPER], **options)
        for patch in (mock.patch.object(local_commands, "_FOLDER", folder.name), mock.patch.object(subprocess, "Popen", run),
                      mock.patch.object(local_commands.ClosedList, "program", staticmethod(lambda: "x")),
                      mock.patch.object(local_commands.ClosedList, "ANSWER_IN", 1.0)):
            patch.start()
            self.addCleanup(patch.stop)
        self.list = local_commands.ClosedList(["nova aba"], "pt-BR")
        self.list.start()
        self.addCleanup(self.list.stop)

    def test_answers(self):
        self.assertEqual(self.list.best(b"o" * 50000), ("nova aba", 0.812))
        self.assertEqual(self.list.best(b"b" * 100), (None, 0.7), "ganó una frase corriente")
        self.assertEqual(self.list.best(b"n" * 100), (None, 0.0))

    def test_if_it_hangs_or_dies_another_starts_without_waiting(self):
        for kind in (b"c", b"m"):
            with contextlib.redirect_stdout(io.StringIO()):
                started = time.time()
                self.assertEqual(self.list.best(kind * 100), (None, 0.0))
                self.assertLess(time.time() - started, 3)
                limit = time.time() + 8
                while self.list.best(b"o" * 100)[0] is None and time.time() < limit:
                    time.sleep(0.05)
            self.assertEqual(self.list.best(b"o" * 100), ("nova aba", 0.812))

    def test_it_ends_when_the_assistant_is_gone(self):
        process = self.list._process
        process.stdin.close()
        self.assertEqual(process.wait(timeout=5), 0)
        process.stdout.close()
        self.list._process = None


if __name__ == "__main__":
    unittest.main()
