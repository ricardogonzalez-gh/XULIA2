"""Pruebas de la escucha: dónde empieza y termina una frase, cuánto se espera y cómo se pregunta.

Sin micrófono ni Internet: audio fabricado, un reloj que avanza con el audio y un servidor en esta misma máquina.
    python -m unittest tests.test_listening      (desde la raíz del repositorio)
"""
import array
import http.server
import json
import math
import os
import random
import sys
import threading
import time
import unittest
import unittest.mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True
import speech_recognition as sr  # noqa: E402

import listening  # noqa: E402

RATE = 16000


def sound(seconds, level, syllables=False, seed=1):
    """Ruido de `level`; con `syllables`, sube y baja cinco veces por segundo como el habla."""
    generator = random.Random(seed)
    values = [generator.gauss(0, 1) for _ in range(int(seconds * RATE))]
    if syllables:
        values = [v * (1.0 if (i / RATE * 5) % 1 < 0.7 else 0.12) for i, v in enumerate(values)]
    return array.array('h', (max(-32768, min(32767, int(v * level))) for v in values)).tobytes()


def quiet(seconds):
    return sound(seconds, 30)


def voice(seconds, level=1500):
    return sound(seconds, level, syllables=True)


class Stream:
    def __init__(self, data):
        self.data, self.position = data, 0

    def read(self, samples):
        chunk = self.data[self.position:self.position + samples * 2]
        self.position += samples * 2
        return chunk if len(chunk) == samples * 2 else b""

    def now(self):
        return self.position / 2 / RATE


class Source(sr.AudioSource):
    CHUNK, SAMPLE_RATE, SAMPLE_WIDTH = 512, RATE, 2

    def __init__(self, data):
        self.stream = Stream(data)


class WhatArrives(unittest.TestCase):
    """Lo que se le cuenta a MicrophoneWatch."""

    def test_zeros_and_sound(self):
        chunk = Source.CHUNK * 2
        quiet = b"\x02\x00\xfd\xff" * (chunk // 4)
        for data, heard, mute in ((bytes(chunk * 100), 0, 3.2), (quiet * 100, 100, 0.0), (bytes(chunk * 50) + quiet + bytes(chunk * 25), 1, 0.8)):
            listener = listening.PhraseListener(lambda audio, end: None, lambda result: False, lambda: False, detector=listening.PhraseDetector)
            list(listener.phrases(Source(data), lambda: True))
            self.assertEqual((listener.heard, round(listener.mute, 3)), (heard, mute))
            self.assertEqual(listener.beats, len(data) // chunk + 1)
            list(listener.phrases(Source(b""), lambda: True))
            self.assertEqual(listener.mute, 0.0, "recién abierto, se empieza a contar")

    def test_in_pause_it_goes_on_and_nothing_is_missing(self):
        listener = listening.PhraseListener(lambda audio, end: None, lambda result: False, lambda: False, detector=listening.PhraseDetector)
        turns = iter([True] * 60 + [False])
        with unittest.mock.patch.object(listening.time, "sleep"):
            list(listener.phrases(Source(bytes(Source.CHUNK * 2 * 100)), lambda: next(turns), lambda: listener.beats > 50))
        self.assertEqual((listener.beats, listener.mute), (60, 0.0))


class Later:
    """Una respuesta que llega `delay` segundos (de audio) después de preguntar."""

    def __init__(self, stream, delay, value):
        self.stream, self.ready, self.value = stream, stream.now() + delay, value

    def done(self):
        return self.stream.now() >= self.ready

    def result(self):
        return self.value


def listen(data, complete=False, dictating=False, delay=0.5, paused=lambda now: False, told=None,
           detector=listening.PhraseDetector, final=False):
    """[(comienzo, fin de la voz, entrega)] de cada frase, en segundos, y cuántas veces se preguntó. En `told` se
    apunta lo que el panel puede contar en cada instante: (segundo, estado, nivel de la voz)."""
    source, asked = Source(data), []
    listener = listening.PhraseListener(lambda audio, end: (end - len(audio.frame_data) / 2 / RATE, end), lambda result: complete,
                                        lambda: dictating, clock=lambda: source.stream.now(), detector=detector,
                                        may_go_on=lambda result: not final)

    class Pool:
        def submit(self, function, *arguments):
            asked.append(function(*arguments))
            return Later(source.stream, delay, asked[-1])

    listener._pool.shutdown()
    listener._pool = Pool()
    found = []

    def keep_going():
        if told is not None:
            told.append((source.stream.now(), *listener.now()))
        return True

    for phrase in listener.phrases(source, keep_going, lambda: paused(source.stream)):
        found.append((phrase.result()[0], phrase.ended, max(source.stream.now(), phrase._future.ready)))
    return found, len(asked)


class WhenAPhraseEnds(unittest.TestCase):
    def test_a_command_does_not_wait_for_the_whole_silence(self):
        found, asked = listen(quiet(1) + voice(0.8) + quiet(2), complete=True)
        self.assertEqual((len(found), asked), (1, 1))
        start, ended, delivered = found[0]
        self.assertLess(start, 1.0)
        self.assertAlmostEqual(ended, 1.8, delta=0.12)
        self.assertLess(delivered - ended, 0.85, "con la biblioteca eran 0,9 s de silencio más la respuesta")

    def test_a_command_that_cannot_go_on_is_done_at_once(self):
        """Con la respuesta en el propio equipo, esperar medio segundo era lo que más tardaba."""
        for final, least, most in ((True, 0.24, 0.32), (False, 0.48, 0.56)):
            found, _ = listen(quiet(1) + voice(0.8) + quiet(2), complete=True, delay=0.05, final=final)
            self.assertGreater(found[0][2] - found[0][1], least)
            self.assertLess(found[0][2] - found[0][1], most)

    def test_what_is_not_a_command_yet_waits_but_its_answer_is_ready(self):
        found, _ = listen(quiet(1) + voice(0.8) + quiet(2), complete=False)
        self.assertAlmostEqual(found[0][2] - found[0][1], 0.9, delta=0.08)

    def test_a_pause_in_the_middle_does_not_cut_the_phrase(self):
        found, asked = listen(quiet(1) + voice(0.6) + quiet(0.6) + voice(0.6) + quiet(2), complete=False)
        self.assertEqual(len(found), 1)
        self.assertEqual(asked, 2, "la primera respuesta se tira")
        self.assertAlmostEqual(found[0][1], 2.8, delta=0.12)

    def test_dictating_never_ends_early(self):
        found, _ = listen(quiet(1) + voice(0.6) + quiet(0.7) + voice(0.6) + quiet(2), complete=True, dictating=True, delay=0.1)
        self.assertEqual(len(found), 1)

    def test_a_slow_answer_does_not_hold_the_phrase(self):
        found, _ = listen(quiet(1) + voice(0.6) + quiet(4), complete=True, delay=2.5)
        self.assertAlmostEqual(found[0][2] - found[0][1], 0.25 + 2.5, delta=0.1)

    def test_two_phrases(self):
        found, _ = listen(quiet(1) + voice(0.6) + quiet(1.3) + voice(0.6) + quiet(2), complete=True)
        self.assertEqual(len(found), 2)
        self.assertGreater(found[1][0], found[0][1])

    def test_nobody_loses_the_end_of_a_very_long_phrase(self):
        found, _ = listen(quiet(1) + voice(18) + quiet(0.3) + voice(3) + quiet(2), dictating=True)
        self.assertEqual(len(found), 1)
        found, _ = listen(quiet(1) + voice(18) + quiet(0.6) + voice(3) + quiet(2), dictating=True)
        self.assertEqual(len(found), 2, "pasados 15 s basta una pausa corta")


class WhatThePanelTells(unittest.TestCase):
    """Que se vea que la voz llegó y que ya se está entendiendo: sin eso, se repite el comando."""

    def told(self, data, **options):
        told = []
        listen(data, told=told, **options)
        return told

    def states(self, told):
        order = [state for _, state, _ in told]
        return [state for i, state in enumerate(order) if i == 0 or state != order[i - 1]]

    def test_from_hearing_to_thinking_to_rest(self):
        told = self.told(quiet(1) + voice(0.8) + quiet(3), complete=True)
        self.assertEqual(self.states(told), [None, 'hearing', 'thinking', None])
        first = next(now for now, state, _ in told if state == 'hearing')
        self.assertLess(first, 1.3)
        first = next(now for now, state, _ in told if state == 'thinking')
        self.assertLess(first, 1.8 + 0.4, "nada más callarse")

    def test_it_waits_for_a_slow_answer(self):
        told = self.told(quiet(1) + voice(0.8) + quiet(4), delay=2)
        last = max(now for now, state, _ in told if state == 'thinking')
        self.assertAlmostEqual(last, 1.8 + 0.25 + 2, delta=0.15)

    def test_going_on_talking_is_hearing_again(self):
        told = self.told(quiet(1) + voice(0.6) + quiet(0.4) + voice(0.6) + quiet(3), delay=0.3)
        self.assertEqual(self.states(told), [None, 'hearing', 'thinking', 'hearing', 'thinking', None])

    def test_a_knock_is_not_announced(self):
        self.assertEqual(self.states(self.told(quiet(1) + sound(0.11, 3000) + quiet(2))), [None])

    def test_the_ring_follows_the_voice(self):
        def highest(level):
            return max(loud for _, state, loud in self.told(quiet(1) + voice(0.8, level) + quiet(2)) if state == 'hearing')
        self.assertLess(highest(120), highest(300))
        self.assertLess(highest(300), highest(3000))
        self.assertEqual(highest(3000), 1.0)
class MicrophoneThatChangesItsVolume(unittest.TestCase):
    """Muchos micrófonos se bajan el volumen con la voz y se lo suben al callarse. Medido en uso real: 29 de 43 frases
    duraban más de 3 s, casi todas de una o dos palabras, porque el ruido que volvía parecía voz."""

    def test_the_noise_that_comes_back_is_not_voice(self):
        found, asked = listen(sound(3, 60) + voice(0.8) + sound(0.5, 15) + sound(6, 60), complete=True)
        self.assertEqual((len(found), asked), (1, 1))
        self.assertAlmostEqual(found[0][1], 3.8, delta=0.12)
        self.assertLess(found[0][2] - found[0][1], 0.85)

    def test_the_same_with_a_weak_voice(self):
        found, asked = listen(sound(3, 60) + voice(0.8, 300) + sound(0.5, 15) + sound(6, 60), complete=True)
        self.assertEqual((len(found), asked), (1, 1))
        self.assertLess(found[0][2], 3.8 + 1.0)

    def test_a_noise_gate_that_opens_with_the_voice(self):
        found, _ = listen(sound(3, 8) + voice(0.8) + sound(6, 80), complete=True)
        self.assertEqual(len(found), 1)
        self.assertLess(found[0][2], 3.8 + 1.0)

    def test_a_loose_noise_does_not_hold_the_phrase(self):
        clicks = b"".join(sound(0.02, 900) + quiet(0.28) for _ in range(12))
        found, _ = listen(quiet(1) + voice(0.8) + clicks, complete=True)
        self.assertEqual(len(found), 1)
        self.assertLess(found[0][2], 1.8 + 1.2)

    def test_a_knock_before_a_weak_voice_does_not_hide_it(self):
        found, _ = listen(quiet(1) + sound(0.06, 9000) + voice(1.5, 400) + quiet(2), complete=False)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0][1], 2.56, delta=0.15)


class WhatIsVoice(unittest.TestCase):
    def test_a_short_word_is_heard_and_a_click_is_not(self):
        self.assertEqual(len(listen(quiet(1) + voice(0.3, 3000) + quiet(2))[0]), 1)
        self.assertEqual(len(listen(quiet(1) + sound(0.05, 3000) + quiet(2))[0]), 0)

    def test_a_weak_voice_is_heard(self):
        self.assertEqual(len(listen(quiet(1) + voice(0.8, 120) + quiet(2))[0]), 1)

    def test_the_word_right_after_a_long_phrase_is_not_lost(self):
        found, _ = listen(quiet(1) + voice(5, 3000) + quiet(1) + voice(0.5, 400) + quiet(2))
        self.assertEqual(len(found), 2, "el umbral no puede subir con la voz")

    def test_a_noise_that_starts_and_stays_becomes_background(self):
        found, _ = listen(quiet(2) + sound(12, 400) + sound(1, 400) + sound(0.8, 3000, syllables=True) + sound(3, 400))
        self.assertLessEqual(len(found), 2)
        self.assertAlmostEqual(found[-1][1], 15.8, delta=0.2)

    def test_the_pause_does_not_listen(self):
        found, asked = listen(quiet(1) + voice(1) + quiet(2), paused=lambda stream: stream.read(8000) is None or stream.now() < 3)
        self.assertEqual((found, asked), ([], 0))


class Network:
    """Una red de mentira: la probabilidad de cada trozo es su primera muestra entre mil."""

    def __init__(self):
        self.blocks = []

    @staticmethod
    def chunk_bytes():
        return 1024

    def process_samples(self, samples):
        self.blocks.append(len(samples))
        return samples[0] * 32.767

    def reset(self):
        self.blocks.append('reset')


class TiredNetwork(Network):
    """Como la de verdad con un zumbido fuerte: se queda sorda a los 10 s, y recién empezada tarda medio segundo en oír."""

    def process_samples(self, samples):
        heard = super().process_samples(samples)
        since = self.blocks[::-1].index('reset') if 'reset' in self.blocks else len(self.blocks)
        return heard if 16 < since < 312 else 0


def probabilities(*values):
    return b"".join(array.array('h', [int(value * 1000)] * 512).tobytes() for value in values)


class RecognizingAVoice(unittest.TestCase):
    """VoiceDetector: la red dice cuánto se parece a una voz; aquí se decide cuándo empieza y cuándo sigue."""

    def detector(self, rate=RATE, chunk=512, network=Network):
        with unittest.mock.patch.object(listening, 'SileroVoiceActivityDetector', network):
            detector = listening.VoiceDetector(rate, 2, chunk)
        detector._without_bass = lambda block: [sample / 32767 for sample in array.array('h', block)]
        return detector

    def test_one_block_alone_is_a_knock(self):
        detector = self.detector()
        heard = [detector.voiced(probabilities(p), False) for p in (0, 0.9, 0, 0.9, 0.9, 0.9)]
        self.assertEqual(heard, [False, False, False, False, True, True])

    def test_the_microphone_can_deliver_any_size(self):
        detector, data = self.detector(chunk=700), probabilities(0, 0, 0.9, 0.9, 0.9, 0.9, 0.9)
        heard = [detector.voiced(data[i:i + 1400], False) for i in range(0, len(data) - 1399, 1400)]
        self.assertEqual(set(detector._networks[0].blocks), {512}, "la red solo admite trozos de 512 muestras")
        self.assertEqual((heard[0], heard[-1]), (False, True))

    def test_a_network_that_goes_deaf_is_renewed(self):
        detector = self.detector(network=TiredNetwork)
        for phrase in range(60):        # cuatro minutos largos, y una frase en cualquier momento de cada turno
            for _ in range(60 + phrase * 37 % 101):
                self.assertFalse(detector.voiced(probabilities(0), False))
            heard = [detector.voiced(probabilities(0.9), False) for _ in range(20)]
            self.assertEqual(heard, [False] + [True] * 19, f"frase {phrase + 1}")

    def test_they_are_never_renewed_in_the_middle_of_a_word_nor_both_at_once(self):
        detector, resets = self.detector(), []
        for i in range(6000):
            voice = i % 900 > 300     # 19 s hablando y 10 callada: las dos llegan cumplidas a la pausa
            before = [network.blocks.count('reset') for network in detector._networks]
            detector.voiced(probabilities(0.9 if voice else 0), voice)
            for network, count in zip(detector._networks, before):
                if network.blocks.count('reset') > count:
                    self.assertFalse(voice)
                    resets.append(i)
        self.assertGreater(len(resets), 8)
        self.assertGreater(min(b - a for a, b in zip(resets, resets[1:])), 30, "una recién empezada no oye bien todavía")

    def test_the_hum_is_removed_and_the_voice_is_not(self):
        for hertz, least, most in ((0, 0, 0.01), (30, 0, 0.1), (60, 0, 0.4), (200, 0.9, 1.01), (1000, 0.99, 1.01)):
            detector = listening.VoiceDetector.__new__(listening.VoiceDetector)
            with unittest.mock.patch.object(listening, 'SileroVoiceActivityDetector', Network):
                detector.__init__(RATE, 2, 512)
            tone = array.array('h', [int(8000 * math.cos(2 * math.pi * hertz * i / RATE)) for i in range(RATE)])
            out = [sample for at in range(0, RATE - 511, 512) for sample in detector._without_bass(tone[at:at + 512].tobytes())]
            loud = max(map(abs, out[RATE // 2:])) * 32767 / 8000
            self.assertTrue(least <= loud <= most, f"{hertz} Hz: {loud:.2f}")

    def test_other_rates_are_converted(self):
        for rate, chunk in ((44100, 1024), (48000, 1024), (8000, 256)):
            detector = self.detector(rate, chunk)
            for _ in range(rate // chunk):
                detector.voiced(bytes(chunk * 2), False)
            self.assertAlmostEqual(len(detector._networks[0].blocks), 16000 / 512, delta=2, msg=str(rate))

    def test_without_it_the_volume_decides(self):
        with unittest.mock.patch.object(listening, 'SileroVoiceActivityDetector', None):
            found, _ = listen(quiet(1) + voice(0.8) + quiet(2), detector=None)
        self.assertEqual(len(found), 1)


def spoken(text):
    """`text` dicho por una voz de Windows, en memoria. None si no se puede."""
    try:
        import win32com.client
        stream, speaker = win32com.client.Dispatch("SAPI.SpMemoryStream"), win32com.client.Dispatch("SAPI.SpVoice")
        stream.Format.Type = 18     # 16 kHz, 16 bits, mono
        speaker.AudioOutputStream = stream
        speaker.Speak(text)
        return bytes(stream.GetData())
    except Exception:
        return None


def mixed(voice_data, level, noise_level, before=3.0, after=2.0):
    """La voz a `level` de media, con ruido constante de `noise_level` también antes y después."""
    samples = array.array('h', voice_data)
    loud = [v for v in samples if abs(v) > 300]
    gain = level / (sum(v * v for v in loud) / len(loud)) ** 0.5
    start, generator = int(before * RATE), random.Random(3)
    data = [generator.gauss(0, noise_level) for _ in range(start + len(samples) + int(after * RATE))]
    for i, v in enumerate(samples):
        data[start + i] += v * gain
    return array.array('h', (max(-32768, min(32767, int(v))) for v in data)).tobytes()


@unittest.skipUnless(listening.SileroVoiceActivityDetector, "pysilero-vad no está instalado")
class ARealVoice(unittest.TestCase):
    """Con la red de verdad y una voz sintética de Windows: el mismo resultado con cualquier micrófono."""

    @classmethod
    def setUpClass(cls):
        cls.voice = spoken("maximizar ventana")
        if not cls.voice:
            raise unittest.SkipTest("no hay voz de Windows con la que probar")

    def test_loud_or_soft_microphones(self):
        for noise in (8, 60, 300, 1000):
            found, _ = listen(mixed(self.voice, noise * 3, noise), complete=True, detector=None)
            self.assertEqual(len(found), 1, f"ruido {noise}")
            self.assertLess(found[0][0], 3.3, f"ruido {noise}: se perdió el principio")

    def test_the_panel_sees_the_voice_arrive(self):
        told = []
        listen(mixed(self.voice, 900, 60), complete=True, told=told, detector=None)
        self.assertGreater(max(level for _, state, level in told if state == 'hearing'), 0.5)

    def test_noise_alone_is_not_a_phrase(self):
        knocks = bytearray(sound(6, 200))
        for second in (1, 2, 3, 4):
            knocks[second * RATE * 2:second * RATE * 2 + 640] = sound(0.02, 6000)
        self.assertEqual(listen(bytes(knocks), complete=True, detector=None)[0], [])
        breath = sound(3, 200) + sound(0.7, 900) + sound(3, 200)
        self.assertEqual(listen(breath, complete=True, detector=None)[0], [], "por volumen, un soplo es una frase")

    def test_a_quiet_minute_does_not_put_it_to_sleep(self):
        found, _ = listen(mixed(self.voice, 600, 200, before=60), complete=True, detector=None)
        self.assertEqual(len(found), 1)


class Server(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    connections, posts, status, close_after = 0, [], 200, False

    def setup(self):
        type(self).connections += 1
        super().setup()

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).posts.append((self.path, body[:4]))
        answer = ('{"result":[]}\n' + json.dumps({"result": [{"alternative": [{"transcript": "tres"}], "final": True}]})).encode()
        self.send_response(self.status)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)
        if self.close_after:
            self.close_connection = True      # como Google con las que llevan rato sin usarse

    def log_message(self, *arguments):
        pass


class AskingGoogle(unittest.TestCase):
    AUDIO = sr.AudioData(voice(0.5), RATE, 2)

    def setUp(self):
        self.handler = type("Handler", (Server,), {"posts": []})
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), self.handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        recognizer = sr.Recognizer()
        recognizer.operation_timeout = 3
        self.google = listening.GoogleSpeech(recognizer, f"http://127.0.0.1:{self.server.server_port}/recognize")
        self.google._behind_proxy = lambda: False

    def tearDown(self):
        for connection, _ in self.google._idle:
            connection.close()
        self.server.shutdown()
        self.server.server_close()

    def test_the_connection_is_reused(self):
        self.assertEqual([self.google.recognize(self.AUDIO, "pt-BR") for _ in range(3)], ["tres"] * 3)
        self.assertEqual(self.handler.connections, 1)
        path, start = self.handler.posts[0]
        self.assertIn("lang=pt-BR", path)
        self.assertEqual(start, b"fLaC")

    def test_opening_it_while_the_person_speaks(self):
        self.google.warm()
        deadline = time.time() + 2
        while not self.google._idle and time.time() < deadline:
            time.sleep(0.01)
        self.google.warm()
        self.google.recognize(self.AUDIO, "es-ES")
        self.assertEqual(self.handler.connections, 1)

    def test_a_connection_closed_by_the_server_is_not_a_network_failure(self):
        self.handler.close_after = True
        self.assertEqual([self.google.recognize(self.AUDIO, "es") for _ in range(2)], ["tres"] * 2)
        self.assertEqual(self.handler.connections, 2)

    def test_failures_are_told(self):
        self.handler.status = 503
        with self.assertRaises(sr.RequestError):
            self.google.recognize(self.AUDIO, "es")
        self.assertEqual(self.google._idle, [])

    def test_a_short_word_travels_with_silence(self):
        audio = self.google._completed(self.AUDIO)
        self.assertAlmostEqual(len(audio.frame_data) / 2 / RATE, 3.0, delta=0.01)
        self.assertTrue(audio.frame_data.startswith(self.AUDIO.frame_data))
        self.assertFalse(any(audio.frame_data[len(self.AUDIO.frame_data):]))
        long_audio = sr.AudioData(bytes(RATE * 2 * 5), RATE, 2)
        self.assertAlmostEqual(len(self.google._completed(long_audio).frame_data) / 2 / RATE, 5.65, delta=0.01)

    def test_the_voice_never_travels_in_the_clear(self):
        self.assertTrue(listening.GOOGLE_ENDPOINT.startswith("https://"))


if __name__ == "__main__":
    unittest.main()
