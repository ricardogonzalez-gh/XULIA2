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
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True
import speech_recognition as sr  # noqa: E402

import spelling  # noqa: E402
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
    who.active, who.dictation_mode, who.button_mode, who._local, who._writer = True, False, False, None, None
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
                                             Engine(opened) if opened is not None else None, Engine(closed))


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
        with contextlib.redirect_stdout(io.StringIO()):
            engine.start()
        self.assertTrue(engine.ready)
        self.assertTrue(engine.recognize(AUDIO).order)
        _, engine = local(closed=RuntimeError("no está"))
        with contextlib.redirect_stdout(io.StringIO()):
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
        """Mientras arranca el nuevo sigue el de antes; si no está instalado, también. Órdenes y dictado, por separado."""
        who, saved, models = self.who, [], []
        who.running, who._wanted, who._model = True, {}, None
        installed = [False]

        class Model(Engine):
            def __init__(self, language):
                super().__init__("nova aba" if installed[0] else RuntimeError("no hay modelo"))
                models.append(self)

        def make(vocabulary, language, is_order, engine, opened):
            return mock.Mock(engine=engine, opened=opened, ready=True)

        def say(phrase):
            who.dictation_mode = False
            with contextlib.redirect_stdout(io.StringIO()):
                who._handle_command(phrase)
                self.assertEqual(who.dictation_mode, phrase.startswith("ditado"), "«ditado Google» también empieza a dictar")
                for thread in threading.enumerate():
                    if thread is not threading.current_thread() and "(start)" in thread.name:
                        thread.join(5)
            return who._local and who._local.engine, who._writer

        with mock.patch.object(local_commands, "LocalCommands", make), mock.patch.object(local_commands, "OpenModel", Model), \
                mock.patch.object(local_commands, "choose_engine", lambda engine, use=local_commands.COMMANDS: saved.append((use, engine))):
            self.assertEqual(say("reconhecimento Microsoft"), ("sapi", None))
            self.assertEqual(say("reconhecimento local"), ("sapi", None), "no hay modelo: sigue el de antes")
            self.assertEqual(say("ditado local"), ("sapi", None))
            self.assertEqual(saved, [("motor_comandos", "sapi")], "solo se guarda lo que funcionó")
            installed[0] = True
            self.assertEqual(say("ditado local"), ("sapi", models[-1]))
            self.assertGreater(who._exits.nearest("afinal")[0], who.MAYBE_AN_EXIT, "«final» solo vale dicho tal cual")
            sapi = who._local
            self.assertEqual(say("reconhecimento local"), ("local", models[-1]))
            self.assertIs(who._local.opened, who._writer, "un solo modelo en memoria")
            self.assertTrue(sapi.stop.called)
            self.assertEqual(say("reconhecimento Google"), (None, models[-1]))
            self.assertIsNotNone(who._model)
            self.assertEqual(say("ditado Google"), (None, None))
            self.assertIsNone(who._model, "ya no lo usa nadie")
            self.assertEqual(saved[-2:], [("motor_comandos", "google"), ("motor_dictado", "google")])

    def test_what_is_asked_while_another_starts_wins(self):
        who, go = self.who, threading.Event()
        who.running, who._wanted, who._model = True, {}, None

        class Slow(Engine):
            def start(self):
                go.wait(5)

        with mock.patch.object(local_commands, "OpenModel", lambda language: Slow("x")), mock.patch.object(local_commands, "choose_engine"):
            who._use_engine("local", local_commands.DICTATION)
            who._use_engine("google", local_commands.DICTATION)
            go.set()
            for thread in threading.enumerate():
                if "(start)" in thread.name:
                    thread.join(5)
        self.assertIsNone(who._writer)


class Dictating(unittest.TestCase):
    """Con "ditado local" lo escribe el modelo del equipo; Google, solo si no pudo o si parece que se quiere salir."""

    def setUp(self):
        self.who, _ = someone()
        self.who.speaker.without_own_voice = lambda audio, end: audio
        self.who._exits = Vocabulary({key: self.who.commands[key] for key in self.who._ALSO_BY_SOUND}, "pt-BR")
        self.addCleanup(self.who.__dict__.pop, "_recognize_audio", None)

    def hear(self, model, google=""):
        self.who.dictation_mode, self.who._writer = True, Engine(model)
        self.who._recognize_audio = mock.Mock(return_value=("google", google))
        with contextlib.redirect_stdout(io.StringIO()):
            return self.who._recognize_phrase(AUDIO, 0), self.who._recognize_audio.called

    def test_the_voice_does_not_leave_the_computer(self):
        self.assertEqual(self.hear("O relatório ficou pronto."), (("local", "o relatório ficou pronto"), False))
        self.assertEqual(self.hear("Sair do ditado."), (("local", "Sair do ditado."), False))

    def test_if_the_model_fails_google_answers(self):
        for model in ("", OSError("murió")):
            self.assertEqual(self.hear(model, "tudo bem"), (("google", "tudo bem"), True))

    def test_words_that_do_not_exist(self):
        words = set("você viu a mensagem no whatsapp".split())
        with mock.patch.object(spelling, "exists", lambda word, language: word.lower() in words):
            self.assertEqual(self.hear("Você vio a mensagem."), (("local", "você viu a mensagem"), False), "esto se arregla aquí")
            self.assertEqual(self.hear("Você viu a mensagem no Vinafzepp?", "você viu a mensagem no WhatsApp"),
                             (("local", "você viu a mensagem no WhatsApp?"), True))
            self.assertEqual(self.hear("Você viu a mensagem no Vinafzepp?", ""), (("local", "você viu a mensagem no Vinafzepp?"), True), "sin Internet, como estaba")
            self.addCleanup(self.who.__dict__.pop, "_google_down_until", None)
            self.who._google_down_until = time.time() + 60
            self.assertEqual(self.hear("Você viu a mensagem no Vinafzepp?", "no WhatsApp"), (("local", "você viu a mensagem no Vinafzepp?"), False),
                             "se sabe que no hay Internet: no se espera")

    def test_erasing_a_word_while_dictating(self):
        """Dicho solo es la orden; dentro de una frase, o tras "literal", es texto."""
        done, written = [], []
        self.who._delete_text, self.who._dictate_text = lambda unit, *_: done.append(unit) or True, written.append
        for name in ("_delete_text", "_dictate_text"):
            self.addCleanup(self.who.__dict__.pop, name)
        self.who.dictation_mode = True
        with contextlib.redirect_stdout(io.StringIO()):
            for phrase in ("Apagar palavra.", "apagar linha", "eu quero apagar palavra por palavra", "literal apagar palavra"):
                self.who._handle_command(phrase)
        self.assertEqual((done, written), (["words", "lines"], ["eu quero apagar palavra por palavra", "literal apagar palavra"]))
        self.assertTrue(self.who.dictation_mode)

    def test_the_way_out_as_it_was_misheard(self):
        self.assertEqual(self.hear("Saída ditada."), (("local", "Saída ditada."), False))
        with contextlib.redirect_stdout(io.StringIO()):
            self.who._handle_command("Saída ditada.")
        self.assertFalse(self.who.dictation_mode)

    def test_almost_the_way_out(self):
        self.assertEqual(self.hear("Sair do Ditave", "sair do ditado"), (("google", "sair do ditado"), True))
        self.assertEqual(self.hear("Sair do Ditave", "sair do desastre"), (("local", "sair do ditado"), True))
        self.assertEqual(self.hear("Sair do Ditave", ""), (("local", "sair do ditado"), True), "sin Internet también se sale")
        self.assertEqual(self.hear("Sair do estado.", "sair do estado"), (("local", "sair do estado"), True))
        for text in ("sair do trabalho", "fim do mês", "vou dormir", "modo de vida", "ele vai sair do estado amanhã"):
            self.assertEqual(self.hear(text, "sair do ditado"), (("local", text), False))

    def test_leaving_at_the_end_of_a_phrase(self):
        written = []
        self.who._dictate_text = written.append
        self.addCleanup(self.who.__dict__.pop, "_dictate_text")
        (_, text), _ = self.hear("Muito obrigado, sair do ditado.")
        with contextlib.redirect_stdout(io.StringIO()):
            self.who._handle_command(text)
        self.assertEqual((written, self.who.dictation_mode), (["muito obrigado"], False))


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

    def test_commands_and_dictation_are_chosen_apart(self):
        local_commands.choose_engine("sapi")
        local_commands.choose_engine("local", local_commands.DICTATION)
        self.assertEqual((local_commands.chosen_engine(), local_commands.chosen_engine(local_commands.DICTATION)), ("sapi", "local"))
        local_commands.choose_engine("sapi", local_commands.DICTATION)
        self.assertEqual(local_commands.chosen_engine(local_commands.DICTATION), "google", "la lista cerrada no sirve para dictar")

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
