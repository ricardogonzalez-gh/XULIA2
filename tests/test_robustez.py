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
    assistant._google, assistant._listener = mock.Mock(), mock.Mock()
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
