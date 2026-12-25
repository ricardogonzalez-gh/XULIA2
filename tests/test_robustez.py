"""Casos que dejaban XULIA2 sorda, atascada o borrando texto ajeno.

Sin micrófono, sin teclas y sin ventanas: todo lo que toca el equipo está sustituido.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import random
import struct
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
    assistant.silenced_until = assistant._google_down_until = 0
    assistant._mic_failed = assistant._mouse_held = False
    assistant.mic_index = None
    assistant.command_queue, assistant._audio_queue = Queue(), Queue()
    assistant.recognizer = sr.Recognizer()
    assistant.recognition_engine = 'google'
    assistant.vosk_available, assistant.vosk_model = False, None
    assistant.last_phrases = []
    assistant.grid = mock.Mock(visible=False)
    assistant.messages = []
    assistant.notify = lambda message, toast=True: assistant.messages.append(message)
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

        with mock.patch.object(assistant.recognizer, 'recognize_google', google, create=True), \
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
        assistant._tune_recognizer()
        self.assertTrue(assistant.recognizer.operation_timeout)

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
    def run_loop(self, assistant, microphones, listen, seconds=0.6):
        assistant.MIC_RETRY_SECONDS = (0.05,)
        opened = []

        def open_microphone():
            opened.append(1)
            return microphones(len(opened))

        assistant._open_microphone = open_microphone
        assistant.recognizer.adjust_for_ambient_noise = lambda source, duration: None
        assistant.recognizer.listen = listen
        thread = threading.Thread(target=silent, args=(assistant._listen_loop,), daemon=True)
        thread.start()
        time.sleep(seconds)
        assistant.running = False
        thread.join(2)
        self.assertFalse(thread.is_alive())
        return len(opened)

    def test_retries_until_the_microphone_opens(self):
        assistant = make_assistant()

        def listen(source, timeout):
            time.sleep(0.05)
            return 'audio'

        opened = self.run_loop(assistant, lambda n: Microphone(opens=n >= 4), listen)
        self.assertEqual(opened, 4)
        self.assertEqual(assistant.messages, ['Error de micrófono: se reintenta solo', 'Micrófono recuperado'])
        self.assertFalse(assistant._audio_queue.empty())

    def test_reopens_when_it_is_unplugged_without_a_busy_loop(self):
        assistant = make_assistant()
        calls = []

        def listen(source, timeout):
            calls.append(1)
            raise OSError('dispositivo desconectado')

        opened = self.run_loop(assistant, lambda n: Microphone(opens=True), listen)
        self.assertGreater(opened, 1)
        self.assertLess(len(calls), 20)

    def test_keeps_listening_while_a_phrase_is_being_recognized(self):
        assistant = make_assistant()

        def listen(source, timeout):
            time.sleep(0.05)
            return 'audio'

        def slow(audio, captured_end):
            time.sleep(0.5)

        assistant._process_audio = slow
        threading.Thread(target=silent, args=(assistant._recognize_loop,), daemon=True).start()
        self.run_loop(assistant, lambda n: Microphone(opens=True), listen, seconds=0.45)
        self.assertGreater(assistant._audio_queue.qsize(), 3)

    def test_the_pause_does_not_listen(self):
        assistant = make_assistant()
        assistant.active, assistant.silenced_until = False, time.time() + 60
        calls = []
        self.run_loop(assistant, lambda n: Microphone(opens=True), lambda source, timeout: calls.append(1), seconds=0.2)
        self.assertEqual(calls, [])


class ShortWords(unittest.TestCase):
    """El `listen` real de SpeechRecognition con los umbrales del programa."""
    RATE = 44100

    def heard(self, milliseconds):
        generator = random.Random(3)

        def noise(seconds, volume):
            return b''.join(struct.pack('<h', max(-32768, min(32767, int(generator.gauss(0, volume)))))
                            for _ in range(int(seconds * self.RATE)))

        class Source(sr.AudioSource):
            CHUNK, SAMPLE_RATE, SAMPLE_WIDTH = 1024, self.RATE, 2
            stream = io.BytesIO(noise(0.5, 40) + noise(milliseconds / 1000, 3000) + noise(1.5, 40))

        assistant = make_assistant()
        assistant._tune_recognizer()
        source = Source.__new__(Source)
        assistant.recognizer.listen(source)
        return bool(source.stream.read(1))   # queda audio sin leer: la frase se entregó

    def test_a_short_word_is_heard_and_a_click_is_not(self):
        self.assertTrue(self.heard(300))
        self.assertFalse(self.heard(60))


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
        assistant.last_phrases = [{'text': 'hola', 'hwnd': 111, 'title': ''}]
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
