"""Casos que dejaban XULIA2 sorda, atascada o borrando texto ajeno.

Sin micrófono, sin teclas y sin ventanas: todo lo que toca el equipo está sustituido.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import sys
import threading
import time
import unittest
from queue import Queue
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import pyautogui
import speech_recognition as sr

import xulia2


def make_assistant():
    """Asistente sin __init__ (sin bandeja, micrófono ni tkinter) con las reglas y acciones reales."""
    assistant = object.__new__(xulia2.VoiceControlAssistant)
    assistant.language = 'es-ES'
    with contextlib.redirect_stdout(io.StringIO()):
        assistant.commands = assistant._build_command_patterns()
        assistant._init_command_handlers()
    assistant.running = assistant.active = True
    assistant.dictation_mode = assistant.spell_mode = assistant.button_mode = False
    assistant.pending_accent = assistant._pending_repeat = assistant.mouse_direction = assistant.icon = None
    assistant._scroller = mock.Mock(direction=None)
    assistant.silenced_until = assistant._google_down_until = 0
    assistant._mic_failed = assistant._mouse_held = False
    assistant.mic_index = None
    assistant.command_queue, assistant._phrase_queue = Queue(), Queue()
    assistant._google, assistant._listener = mock.Mock(), mock.Mock(beats=0, heard=0, mute=0.0)
    assistant.recognition_engine = 'google'
    assistant.vosk_available, assistant.vosk_model = False, None
    assistant.last_phrases = []
    assistant.grid = mock.Mock(visible=False)
    assistant.messages = []
    assistant.notify = lambda message, toast=True, failed=None: assistant.messages.append(message)
    return assistant


def silent(function, *args):
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return function(*args)


class ScreenCorner(unittest.TestCase):
    def test_keys_work_with_the_cursor_in_a_corner(self):
        sent = []
        platform = pyautogui.platformModule
        with mock.patch.object(pyautogui, 'position', lambda *a: pyautogui.Point(0, 0)), \
                mock.patch.object(platform, '_keyDown', lambda key: sent.append(key)), \
                mock.patch.object(platform, '_keyUp', lambda key: None):
            pyautogui.press('enter', _pause=False)
        self.assertEqual(sent, ['enter'])


class CommandThread(unittest.TestCase):
    def test_survives_an_exception(self):
        assistant = make_assistant()
        done = []

        def handle(text):
            if text == 'falla':
                raise RuntimeError('fallo provocado')
            done.append(text)

        assistant._handle_command = handle
        thread = threading.Thread(target=silent, args=(assistant._process_commands,), daemon=True)
        thread.start()
        assistant.command_queue.put(('falla', 1.0))
        assistant.command_queue.put(('sigue', 2.0))
        deadline = time.time() + 3
        while not done and time.time() < deadline:
            time.sleep(0.02)
        assistant.running = False
        self.assertEqual(done, ['sigue'])
        self.assertEqual(assistant._heard_at, 2.0)


class NoInternet(unittest.TestCase):
    AUDIO = sr.AudioData(b'\0\0' * 1600, 16000, 2)

    def recognize(self, assistant, google, vosk_text='enter'):
        class Kaldi:
            def __init__(self, *args): pass
            def AcceptWaveform(self, data): return True
            def Result(self): return '{"text": "%s"}' % vosk_text

        with mock.patch.object(assistant._google, 'recognize', google), \
                mock.patch('vosk.KaldiRecognizer', Kaldi):
            return silent(assistant._recognize_audio, self.AUDIO)

    def test_falls_back_to_vosk_and_says_so_once(self):
        assistant = make_assistant()
        assistant.vosk_available, assistant.vosk_model = True, object()
        google = mock.Mock(side_effect=sr.RequestError('sin red'))
        self.assertEqual(self.recognize(assistant, google), ('vosk', 'enter'))
        self.assertEqual(self.recognize(assistant, google), ('vosk', 'enter'))
        self.assertEqual(google.call_count, 1, 'la segunda frase no debe volver a esperar a Google')
        self.assertEqual(len([m for m in assistant.messages if 'Sin conexión' in m]), 1)
        assistant._google_down_until = time.time() - 1
        self.assertEqual(self.recognize(assistant, mock.Mock(return_value='copiar')), ('google', 'copiar'))
        self.assertIn('Conexión recuperada', assistant.messages[-1])

    def test_a_hung_connection_is_a_network_failure(self):
        assistant = make_assistant()
        assistant.vosk_available, assistant.vosk_model = True, object()
        self.assertEqual(self.recognize(assistant, mock.Mock(side_effect=TimeoutError())), ('vosk', 'enter'))

    def test_not_understood_is_not_a_network_failure(self):
        assistant = make_assistant()
        assistant.vosk_available, assistant.vosk_model = True, object()
        self.assertEqual(self.recognize(assistant, mock.Mock(side_effect=sr.UnknownValueError())), ('google', ''))
        self.assertEqual(assistant.messages, [])

    def test_without_vosk_the_user_is_told(self):
        assistant = make_assistant()
        self.assertEqual(self.recognize(assistant, mock.Mock(side_effect=sr.RequestError('sin red'))), ('google', ''))
        self.assertIn('no se puede reconocer', assistant.messages[0])


class Microphone:
    """Micrófono falso: `stream` es None si no se pudo abrir, como hace SpeechRecognition."""
    def __init__(self, opens):
        self.stream = object() if opens else None

    def __enter__(self): return self
    def __exit__(self, *exc): self.stream = None


class MicrophoneFailures(unittest.TestCase):
    def run_loop(self, assistant, microphones, phrases, seconds=0.6):
        assistant.MIC_RETRY_SECONDS = (0.05,)
        opened = []

        def open_microphone():
            opened.append(1)
            return microphones(len(opened))

        assistant._open_microphone = open_microphone
        assistant._listener.phrases = phrases
        thread = threading.Thread(target=silent, args=(assistant._listen_loop,), daemon=True)
        thread.start()
        time.sleep(seconds)
        assistant.running = False
        thread.join(2)
        self.assertFalse(thread.is_alive())
        return len(opened)

    @staticmethod
    def talking(source, keep_going, paused):
        while keep_going():
            time.sleep(0.05)
            yield 'frase'

    def test_retries_until_the_microphone_opens(self):
        assistant = make_assistant()
        opened = self.run_loop(assistant, lambda n: Microphone(opens=n >= 4), self.talking)
        self.assertEqual(opened, 4)
        self.assertEqual(assistant.messages, ['Error de micrófono: se reintenta solo', 'Micrófono recuperado'])
        self.assertFalse(assistant._phrase_queue.empty())

    def test_reopens_when_it_is_unplugged_without_a_busy_loop(self):
        assistant = make_assistant()
        calls = []

        def unplugged(source, keep_going, paused):
            calls.append(1)
            raise OSError('dispositivo desconectado')
            yield

        opened = self.run_loop(assistant, lambda n: Microphone(opens=True), unplugged)
        self.assertGreater(opened, 1)
        self.assertLess(len(calls), 20)

    def test_keeps_listening_while_a_phrase_is_being_recognized(self):
        assistant = make_assistant()
        assistant._process_phrase = lambda phrase: time.sleep(0.5)
        threading.Thread(target=silent, args=(assistant._recognize_loop,), daemon=True).start()
        self.run_loop(assistant, lambda n: Microphone(opens=True), self.talking, seconds=0.45)
        self.assertGreater(assistant._phrase_queue.qsize(), 3)

    def test_the_pause_does_not_listen(self):
        assistant = make_assistant()
        asked = []

        def phrases(source, keep_going, paused):
            asked.append(paused())
            assistant.running = False
            return iter(())

        for active, until in ((False, time.time() + 60), (False, 0), (True, 0)):
            assistant.running, assistant.active, assistant.silenced_until = True, active, until
            silent(self.run_loop, assistant, lambda n: Microphone(opens=True), phrases, 0.1)
        self.assertEqual(asked, [True, False, False])


    def test_a_microphone_that_is_open_but_does_not_hear(self):
        """Colgado dentro de una lectura, o entregando solo ceros: se abre otra vez, y el hilo de antes no vuelve a escuchar."""
        for hung in (True, False):
            with self.subTest(hung=hung):
                assistant, wake, opened, ended = make_assistant(), threading.Event(), [], []
                ears = assistant._listener

                def phrases(source, keep_going, paused):
                    turn = len(opened)
                    if turn == 1 and hung:
                        wake.wait(5)
                    while keep_going():
                        ears.beats += 1
                        ears.mute, ears.heard = (99, ears.heard) if turn == 1 else (0.0, ears.heard + 1)
                        time.sleep(0.005)
                    ended.append(turn)
                    return
                    yield

                assistant._listener.phrases = phrases
                assistant._open_microphone = lambda: opened.append(1) or Microphone(opens=True)
                assistant._say = mock.Mock()
                with mock.patch.object(xulia2.MicrophoneWatch, "STUCK", 5), contextlib.redirect_stdout(io.StringIO()), \
                        mock.patch.object(threading.Thread, "join", lambda thread, seconds=None: None):
                    assistant._start_listening()
                    watcher = threading.Thread(target=assistant._watch_microphone, args=(0.02,), daemon=True)
                    watcher.start()
                    time.sleep(0.5)
                    wake.set()
                    time.sleep(0.1)
                    self.assertEqual((len(opened), ended), (2, [1]), "una sola vez, y el de antes terminó")
                    assistant.running = False
                    time.sleep(0.1)
                self.assertEqual(ended, [1, 2])
                assistant._say.assert_not_called()

    def test_opening_it_is_not_hearing(self):
        """Ya se avisó de que no oye: abrirlo otra vez no basta para decir que se recuperó."""
        assistant = make_assistant()
        assistant._mic_failed, assistant._mic_watch = True, mock.Mock(lost=True)
        self.run_loop(assistant, lambda n: Microphone(opens=True), self.talking, seconds=0.1)
        self.assertEqual((assistant._mic_failed, assistant.messages), (True, []))

    def test_retrying_is_not_being_stuck(self):
        assistant = make_assistant()
        opened = self.run_loop(assistant, lambda n: Microphone(opens=False), self.talking, seconds=0.3)
        self.assertGreater(opened, 2)
        self.assertEqual(assistant._listener.beats, opened)

    def test_it_is_watched_from_the_start(self):
        assistant = make_assistant()
        assistant.running, assistant.ia = False, mock.Mock()
        for name in ("_start_listening", "_watch_microphone", "_recognize_loop", "_process_commands", "_mouse_move_loop"):
            setattr(assistant, name, mock.Mock())
        silent(assistant.start)
        time.sleep(0.05)
        assistant._start_listening.assert_called_once_with()
        assistant._watch_microphone.assert_called_once_with()

    def test_it_is_told_when_opening_it_again_does_not_help(self):
        for hung in (True, False):
            with self.subTest(hung=hung):
                assistant = make_assistant()
                assistant._start_listening, assistant._say = mock.Mock(), mock.Mock()
                ears = assistant._listener
                with contextlib.redirect_stdout(io.StringIO()), mock.patch.multiple(xulia2.MicrophoneWatch, STUCK=3, TELL=3):
                    threading.Thread(target=assistant._watch_microphone, args=(0.01,), daemon=True).start()
                    for _ in range(60):
                        ears.beats, ears.mute = ears.beats + (not hung), 99
                        time.sleep(0.005)
                    self.assertTrue(assistant._mic_failed)
                    self.assertEqual(assistant._say.called, hung, "con ceros puede ser un micrófono que calla del todo: solo en el panel")
                    for _ in range(20):
                        ears.beats, ears.heard, ears.mute = ears.beats + 1, ears.heard + 1, 0.0
                        time.sleep(0.005)
                    assistant.running = False
                self.assertFalse(assistant._mic_failed)
                self.assertEqual(assistant.messages, ["El micrófono está abierto, pero no llega ningún sonido", "Micrófono recuperado"])


class Watch(unittest.TestCase):
    def look(self, seconds, reading=True, sound=False, mute=None):
        """Lo que pide en cada segundo: [(segundo, qué)]."""
        found = []
        for _ in range(seconds):
            self.at += 1
            self.beats, self.heard = self.beats + 15 * reading, self.heard + sound
            self.mute = 0.0 if sound else self.mute + reading
            what = self.watch.look(self.beats, self.heard, self.mute if mute is None else mute)
            if what:
                found.append((self.at, what))
            if what == 'reopen':
                self.mute = 0.0
        return found

    def setUp(self):
        self.watch, self.at, self.beats, self.heard, self.mute = xulia2.MicrophoneWatch(), 0, 0, 0, 0.0

    def test_a_microphone_that_works(self):
        self.assertEqual(self.look(3600, sound=True), [])
        self.assertEqual(self.look(20), [], "un rato de ceros")

    def test_only_zeros(self):
        self.look(10, sound=True)
        self.assertEqual(self.look(170), [(40, 'reopen'), (50, 'lost'), (100, 'reopen'), (160, 'reopen')])
        self.assertEqual(self.look(5, sound=True), [(181, 'back')])

    def test_nothing_is_read(self):
        self.look(10, sound=True)
        self.assertEqual(self.look(40, reading=False), [(25, 'reopen'), (35, 'lost')])
        self.assertTrue(self.watch.stuck)
        self.assertEqual(self.look(5, sound=True), [(51, 'back')])

    def test_opening_it_again_was_enough(self):
        self.look(10, sound=True)
        self.assertEqual(self.look(32), [(40, 'reopen')])
        self.assertEqual(self.look(60, sound=True), [], "no hay nada que contar")
        self.assertEqual(self.look(35), [(132, 'reopen')], "y otra vez a los 30 s")

    def test_a_microphone_that_is_silent_between_phrases(self):
        self.look(10, sound=True)
        self.look(60)
        self.assertEqual(self.look(3, sound=True), [(71, 'back')])
        self.assertEqual(self.look(290), [], "ya se sabe que vuelve solo")
        self.assertEqual(self.look(20), [(373, 'reopen'), (383, 'lost')], "pero 5 minutos ya es demasiado")

    def test_while_paused_nothing_is_missing(self):
        self.look(10, sound=True)
        self.assertEqual(self.look(900, mute=0.0), [])


class Heard:
    def __init__(self, result, voice=0.6):
        self.result, self.voice, self.ended = lambda: result, voice, time.time() - 0.7


class PhraseHeard(unittest.TestCase):
    """Lo que se oyó llega al comando o se dice que no se entendió: nada se pierde en silencio."""
    def setUp(self):
        self.who = make_assistant()
        self.who._panel_last = None
        self.who._correction_window = None

    def process(self, phrase):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.who._process_phrase(phrase)
        return out.getvalue()

    def test_understood(self):
        phrase = Heard(('google', 'copiar'))
        self.assertIn('entendida', self.process(phrase))
        self.assertEqual(self.who.command_queue.get_nowait(), ('copiar', phrase.ended))

    def test_not_understood_is_shown_also_while_dictating(self):
        for self.who.dictation_mode in (False, True):
            self.who._panel_last = None
            self.assertIn('SIN TEXTO', self.process(Heard(('google', ''))))
            self.assertEqual(self.who._panel_last[1:], ('', 'refused'))
            self.assertTrue(self.who.command_queue.empty())

    def test_a_noise_or_the_own_voice_says_nothing(self):
        self.process(Heard(('google', ''), voice=0.2))
        self.process(Heard(None))
        self.assertIsNone(self.who._panel_last)

    def test_the_diary_never_has_the_words(self):
        self.who.dictation_mode = True
        self.assertNotIn('privado', self.process(Heard(('google', 'texto muy privado'))))

    def test_asleep_only_activate_goes_through(self):
        self.who.active = False
        self.process(Heard(('google', 'hay que activar el sistema')))
        self.process(Heard(('google', 'activar')))
        self.assertEqual(self.who.command_queue.get_nowait()[0], 'activar')
        self.assertTrue(self.who.command_queue.empty())

    def test_when_a_phrase_is_complete(self):
        complete = lambda text: self.who._phrase_is_complete(('google', text))
        self.assertTrue(complete('copiar'))
        self.assertFalse(complete('mostrar'))
        self.assertFalse(complete('tres'))
        self.assertFalse(complete('') or self.who._phrase_is_complete(None))
        self.who.button_mode = True
        self.assertTrue(complete('tres') and complete('12') and complete('cancelar'))
        self.who.button_mode, self.who.grid.visible = False, True
        self.assertTrue(complete('casilla 120') and complete('posición 7') and complete('cancelar'))
        self.assertFalse(complete('casilla'))


class ReleaseInputs(unittest.TestCase):
    def test_nothing_stays_pressed_when_deactivated(self):
        for leave in ('deactivate', 'pause_temporarily'):
            assistant = make_assistant()
            assistant._update_tray_icon = lambda: None
            assistant._ctrl_down = assistant._shift_down = assistant._mouse_held = True
            assistant.mouse_direction = 'up'
            with mock.patch.object(pyautogui, 'keyUp') as key_up, mock.patch.object(pyautogui, 'mouseUp') as mouse_up:
                getattr(assistant, leave)()
            self.assertEqual({call.args[0] for call in key_up.call_args_list}, {'ctrl', 'shift'})
            mouse_up.assert_called_once()
            self.assertIsNone(assistant.mouse_direction)
            self.assertFalse(assistant._ctrl_down or assistant._shift_down or assistant._mouse_held)


class Dictation(unittest.TestCase):
    def test_dictated_text_never_reaches_the_notification_or_the_console(self):
        assistant = make_assistant()
        assistant.dictation_mode = True
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            assistant._show_recognition_system_message('google', 'texto muy privado')
        self.assertEqual(assistant.messages, [])
        self.assertNotIn('privado', out.getvalue())

    def delete_last(self, foreground):
        assistant = make_assistant()
        assistant.last_phrases = [{'text': ' hola', 'hwnd': 111, 'before': 'Y'}]
        user32 = mock.Mock()
        user32.GetForegroundWindow.return_value = foreground
        with mock.patch.object(xulia2.ctypes, 'windll', mock.Mock(user32=user32)), \
                mock.patch.object(pyautogui, 'press') as press:
            result = assistant._delete_last_phrase()
        return result, press, assistant

    def test_deletes_in_the_window_where_it_was_dictated(self):
        result, press, assistant = self.delete_last(foreground=111)
        self.assertTrue(result)
        self.assertEqual(press.call_args.kwargs['presses'], 5)
        self.assertEqual(assistant.last_phrases, [])

    def test_never_deletes_in_another_window(self):
        result, press, assistant = self.delete_last(foreground=222)
        self.assertFalse(result)
        press.assert_not_called()
        self.assertEqual(len(assistant.last_phrases), 1)


if __name__ == '__main__':
    unittest.main()
