"""Pruebas de speech.py (voz de respuesta). Sin micrófono: python -m unittest discover -s tests

La más importante: NINGÚN texto hablado puede casar con una regla de comando de ningún idioma. El micrófono
oye la propia voz, y un aviso que contuviera una palabra de comando la ejecutaría.
"""
import array
import io
import json
import os
import random
import re
import sys
import time
import unittest
import unittest.mock
import wave
from collections import namedtuple

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import speech  # noqa: E402

HERE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def load_rules(path):
    """[(clave, regex)] de un archivo de patrones (solo las líneas clave=regex; sin reemplazos '=>')."""
    rules = []
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line or "=>" in line:
                continue
            key, pattern = line.split("=", 1)
            if key.strip() in ("language", "vosk_language", "spell_prefix", "command_prefix", "recognition_engine",
                               "recognition_engine_command", "recognition_engine_dictation"):
                continue
            try:
                rules.append((key.strip(), re.compile(pattern.strip(), re.I)))
            except re.error:
                pass
    return rules


class EventTexts(unittest.TestCase):
    def test_every_event_has_text_in_both_languages(self):
        self.assertEqual(set(speech.EVENTS['es']), set(speech.EVENTS['pt']))
        for lang in ('es', 'pt'):
            for event, text in speech.EVENTS[lang].items():
                self.assertTrue(text.strip(), (lang, event))

    def test_no_spoken_text_matches_any_command_rule(self):
        files = [os.path.join(HERE, "patterns.txt")]
        files += [os.path.join(HERE, f) for f in os.listdir(HERE) if f.startswith("patterns.") and f.endswith(".txt")
                  and f != "patterns.txt"]
        checked = 0
        for path in files:
            rules = load_rules(path)
            for lang, events in speech.EVENTS.items():
                for event, text in events.items():
                    for key, rule in rules:
                        checked += 1
                        self.assertIsNone(rule.search(text),
                                          f"«{text}» ({lang}/{event}) casa con la regla '{key}' de {os.path.basename(path)}")
        self.assertGreater(checked, 500)

    def test_language_and_text(self):
        self.assertEqual(speech.language_key('pt-BR'), 'pt')
        self.assertEqual(speech.language_key('es-ES'), 'es')
        self.assertEqual(speech.language_key('es'), 'es')
        self.assertIsNone(speech.language_key('fr-FR'))
        self.assertEqual(speech.event_text('pt-BR', 'activated'), "Ativada")
        self.assertEqual(speech.event_text('es-ES', 'activated'), "Activada")
        self.assertIsNone(speech.event_text('fr-FR', 'activated'))
        self.assertIsNone(speech.event_text('pt-BR', 'no_existe'))


class Recordings(unittest.TestCase):
    def samples(self, wav):
        with wave.open(io.BytesIO(wav)) as source:
            self.assertEqual((source.getsampwidth(), source.getnchannels()), (2, 1))
            return array.array('h', source.readframes(source.getnframes())), source.getframerate()

    NOT_RECORDED = {'ia_confirm', 'closing'}    # salen con la voz de Windows

    def test_every_event_is_recorded_with_its_current_text(self):
        with open(os.path.join(speech.RECORDINGS, 'avisos.json'), encoding='utf-8') as fh:
            recorded = json.load(fh)
        for lang, events in speech.EVENTS.items():
            self.assertEqual(set(events) - set(recorded[lang]), self.NOT_RECORDED, 'aviso sin grabar: ¿a propósito?')
            events = {event: text for event, text in events.items() if event not in self.NOT_RECORDED}
            self.assertEqual(recorded[lang], events, 'cambió un texto: hay que volver a grabarlo')
            for event in events:
                samples, rate = self.samples(speech.recording(lang, event))
                self.assertTrue(0.4 < len(samples) / rate < speech.MAX_SPEECH, (lang, event))
                self.assertGreater(max(map(abs, samples)), 3000, (lang, event))

    def test_volume(self):
        full, half = (self.samples(speech.recording('pt-BR', 'activated', v))[0] for v in (100, 50))
        self.assertEqual(len(full), len(half))
        self.assertAlmostEqual(max(half) / max(full), 0.5, places=2)

    def test_what_is_not_recorded_is_none(self):
        self.assertIsNone(speech.recording('fr-FR', 'activated'))
        self.assertIsNone(speech.recording('pt-BR', 'no_existe'))

    def spoken(self, play, **options):
        """(grabaciones que sonaron, textos que dijo Windows, el Speaker) tras pedir un aviso."""
        played, windows = [], []
        speaker = speech.Speaker(lambda: 'pt-BR', log=lambda _: None, **options)

        def fake_play(wav):
            play()
            played.append(wav)
        with unittest.mock.patch.object(speech, '_play', fake_play), \
                unittest.mock.patch.object(speaker, '_say_with_windows', lambda text, _: windows.append(text)):
            speaker.say('activated')
            speaker._queue.put(None)
            speaker._thread.join(5)
        return played, windows, speaker

    def test_the_recording_plays_and_its_span_is_noted(self):
        played, windows, speaker = self.spoken(lambda: time.sleep(0.05))
        self.assertEqual((len(played), windows), (1, []))
        (start, end), = speaker._spans
        self.assertGreaterEqual(end - start, 0.04)
        self.assertIsNone(speaker._speaking_since)

    def test_if_the_recording_fails_windows_speaks(self):
        def fail():
            raise RuntimeError('sin dispositivo')
        played, windows, speaker = self.spoken(fail)
        self.assertEqual((played, windows), ([], ["Ativada"]))
        self.assertIsNone(speaker._speaking_since)

    def test_recordings_can_be_turned_off(self):
        played, windows, _ = self.spoken(lambda: None, recorded=False)
        self.assertEqual((played, windows), ([], ["Ativada"]))
        with unittest.mock.patch.dict(os.environ, {'XULIA2_VOZ_GRABADA': '0'}):
            self.assertFalse(speech.recordings_enabled())


class VoiceChoice(unittest.TestCase):
    def test_voice_language_attribute(self):
        self.assertTrue(speech.voice_matches("416", 'pt-BR'))
        self.assertTrue(speech.voice_matches("816", 'pt-BR'))           # portugués de Portugal: mismo idioma primario
        self.assertTrue(speech.voice_matches("40A;C0A", 'es-ES'))
        self.assertTrue(speech.voice_matches("2C0A", 'es'))
        self.assertFalse(speech.voice_matches("409", 'pt-BR'))
        self.assertFalse(speech.voice_matches("416", 'es-ES'))
        self.assertFalse(speech.voice_matches("", 'pt-BR'))
        self.assertFalse(speech.voice_matches("zzz", 'pt-BR'))


Audio = namedtuple('Audio', 'frame_data sample_rate sample_width')
RATE = 16000


def sound(*parts):
    """Audio de 16 bits: partes (segundos, 'voz' o 'fondo')."""
    generator = random.Random(1)
    samples = array.array('h')
    for seconds, kind in parts:
        volume = 6000 if kind == 'voz' else 60
        samples.extend(int(generator.uniform(-volume, volume)) for _ in range(int(seconds * RATE)))
    return Audio(samples.tobytes(), RATE, 2)


class SelfHearingGuard(unittest.TestCase):
    def setUp(self):
        self.speaker, self.now = speech.Speaker(lambda: 'pt-BR', enabled=True), time.time()

    def test_audio_without_the_voice_is_untouched(self):
        audio = sound((0.5, 'fondo'), (1, 'voz'), (0.9, 'fondo'))
        self.assertIs(self.speaker.without_own_voice(audio, self.now), audio)
        self.speaker._spans = [(self.now - 9, self.now - 8)]
        self.assertIs(self.speaker.without_own_voice(audio, self.now), audio)

    def test_only_the_own_voice_is_nothing_to_recognize(self):
        audio = sound((0.5, 'fondo'), (1, 'voz'), (0.9, 'fondo'))   # la voz sonó entre -1,9 y -0,9 s
        self.speaker._spans = [(self.now - 1.9, self.now - 0.9)]
        self.assertIsNone(self.speaker.without_own_voice(audio, self.now))

    def test_what_the_user_says_right_after_the_voice_is_kept(self):
        # "Dictado encendido" (1 s), medio segundo de pausa y 3 s dictados, todo en la misma captura
        audio = sound((0.2, 'fondo'), (1, 'voz'), (0.5, 'fondo'), (3, 'voz'), (0.9, 'fondo'))
        self.speaker._spans = [(self.now - 5.4, self.now - 4.4)]
        result = self.speaker.without_own_voice(audio, self.now)
        self.assertEqual(len(result.frame_data), len(audio.frame_data))
        second = RATE * 2
        self.assertEqual(result.frame_data[int(0.3 * second):int(1.2 * second)].strip(b'\0'), b'', 'la voz propia no se borró')
        self.assertEqual(result.frame_data[int(1.7 * second):], audio.frame_data[int(1.7 * second):], 'se tocó lo dictado')

    def test_a_hung_voice_does_not_leave_the_program_deaf(self):
        self.speaker._speaking_since = self.now - 60
        audio = sound((0.5, 'fondo'), (1, 'voz'), (0.9, 'fondo'))
        self.assertIs(self.speaker.without_own_voice(audio, self.now), audio)

    def test_a_volume_that_is_not_a_number_is_ignored(self):
        with unittest.mock.patch.dict(os.environ, {'XULIA2_VOZ_VOLUMEN': 'alto'}):
            self.assertEqual(speech.speech_volume(), 100)

    def test_disabled_speaker_says_nothing(self):
        spoken = speech.Speaker(lambda: 'pt-BR', enabled=False)
        self.assertIsNone(spoken.say('activated'))
        self.assertEqual(spoken._spans, [])

    def test_unsupported_language_says_nothing(self):
        spoken = speech.Speaker(lambda: 'fr-FR', enabled=True)
        self.assertIsNone(spoken.say('activated'))

    def test_enabled_by_environment_variable(self):
        old = os.environ.get('XULIA2_VOZ')
        try:
            os.environ['XULIA2_VOZ'] = '0'
            self.assertFalse(speech.speech_enabled())
            os.environ['XULIA2_VOZ'] = '1'
            self.assertTrue(speech.speech_enabled())
        finally:
            if old is None:
                os.environ.pop('XULIA2_VOZ', None)
            else:
                os.environ['XULIA2_VOZ'] = old


if __name__ == "__main__":
    unittest.main()
