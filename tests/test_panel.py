"""El panel de estado: qué modo muestra, cuándo sale la dica y que las frases que enseña existen.

Sin micrófono y sin ventanas.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import re
import sys
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import panel_art
import status_panel as panel
import taskbar
import xulia2


def make_assistant(language):
    assistant = object.__new__(xulia2.VoiceControlAssistant)
    assistant.language = language
    with contextlib.redirect_stdout(io.StringIO()):
        assistant.commands = assistant._build_command_patterns()
        assistant._init_command_handlers()
    return assistant


class Mode(unittest.TestCase):
    def test_priority(self):
        everything = dict(active=True, paused=False, grid=True, buttons=True, dictation=True, spell=True, accent=True)
        self.assertEqual(panel.mode_from_state(**{**everything, 'active': False, 'paused': True}), 'paused')
        self.assertEqual(panel.mode_from_state(**{**everything, 'active': False}), 'inactive')
        for mode, flag in (('grid', 'grid'), ('buttons', 'buttons'), ('dictation', 'dictation'), ('spell', 'spell'), ('accent', 'accent')):
            self.assertEqual(panel.mode_from_state(**everything), mode)
            everything[flag] = False
        self.assertEqual(panel.mode_from_state(**everything), 'command')


class Hint(unittest.TestCase):
    def test_how_to_come_back_never_disappears(self):
        self.assertTrue(panel.hint_visible('inactive', 3600, True))

    def test_the_others_leave_after_a_while_or_at_the_first_command(self):
        self.assertTrue(panel.hint_visible('dictation', 1, False))
        self.assertFalse(panel.hint_visible('dictation', 1, True))
        self.assertFalse(panel.hint_visible('dictation', panel.HINT_SECONDS, False))

    def test_it_does_not_cover_numbers(self):
        self.assertFalse(panel.hint_visible('grid', 0, False))
        self.assertFalse(panel.hint_visible('buttons', 3, False))


class Phrases(unittest.TestCase):
    def test_every_mode_has_texts_in_both_languages(self):
        for texts in panel.TEXTS.values():
            for mode in panel.MODES:
                self.assertEqual(len(texts[mode]), 4)

    def test_every_phrase_it_teaches_runs_a_command(self):
        """Con las reglas reales de cada idioma. «cancelar» y «posición» son de la rejilla y los botones."""
        languages = {'es': 'es-ES', 'pt': 'pt-BR'}
        folder = os.path.dirname(os.path.abspath(xulia2.__file__))
        for key, language in languages.items():
            if key == 'pt' and not os.path.exists(os.path.join(folder, 'patterns.pt-BR.txt')):
                continue
            assistant = make_assistant(language)
            for mode in panel.MODES:
                for text in panel.TEXTS[key][mode]:
                    for phrase in re.findall('«(.+?)»', text):
                        if phrase == 'cancelar' or ' 1-9' in phrase or mode == 'buttons':
                            continue
                        phrase = re.sub(r'\bN\b', '45', phrase)
                        with self.subTest(f'{language} {mode}: {phrase}'):
                            self.assertTrue(any(pattern.search(phrase) for name, pattern in assistant.commands.items()
                                                if name in assistant._command_handlers))


class Text(unittest.TestCase):
    def test_what_was_heard_is_never_shown_while_dictating(self):
        self.assertEqual(panel.main_line('texto privado', 'dictando…', True), ('dictando…', False))
        self.assertEqual(panel.main_line('copiar', 'di un comando', False), ('copiar', True))

    def test_a_failed_command_is_not_shown_as_done(self):
        self.assertEqual(panel.signal_for('command', 'failed'), 'error')

    def test_chips_leave_room_for_the_text(self):
        chips = [(text, True, panel.AMARILLO) for text in ('ROLANDO', 'Ctrl', 'Alt', 'AltGr', 'AA')]
        placed, left = panel_art.chips_fit(lambda text: 8 * len(text), chips, 380, 196)
        self.assertGreaterEqual(left, 196 - panel_art.CHIP_GAP)
        self.assertEqual([chip[0] for chip in placed], ['ROLANDO', 'Ctrl', 'Alt'])


class Drawing(unittest.TestCase):
    """Qué se dibuja en cada estado, sin ventanas: se apuntan las órdenes que recibe panel_art.draw."""

    def drawn(self, language='pt-BR', **state):
        art, seen = panel_art.draw, []
        board = panel.StatusPanel(None, None)
        state = panel.PanelState(language=language, **state)
        texts = panel.texts_for(language)
        panel_art.draw = lambda *args, **options: seen.append((args, options)) or art(*args, **options)
        try:
            image = board._draw_panel(texts, state, texts[state.mode][0], texts[state.mode][3], state.heard, state.verdict, 392)
        finally:
            panel_art.draw = art
        self.assertEqual(image.size, (392, 44))
        return seen[0]

    def test_it_shows_that_the_voice_arrived(self):
        (_, main, status, *_), options = self.drawn(listening=('hearing', 0.8))
        self.assertEqual((main, status), ('pode falar', 'ouvindo você'))
        self.assertGreater(options['level'], 0.5)
        (_, main, status, *_), options = self.drawn(heard='copiar', verdict='done', listening=('thinking', 0))
        self.assertEqual((main, status), ('um instante…', 'entendendo'))

    def test_asleep_it_does_not_look_like_it_listens(self):
        (name, main, status, color, *_), options = self.drawn(mode='inactive', listening=('hearing', 1))
        self.assertEqual((name, main, status), ('DORMINDO', 'diga «xulia acordar»', 'não obedeço'))
        self.assertTrue(options['asleep'] and options['alert'])
        self.assertEqual((color, options['level']), (panel.RECHAZO, 0))

    def test_only_what_was_done_is_yellow(self):
        for verdict, color in (('done', panel.AMARILLO), ('refused', panel.BLANCO), ('failed', panel.BLANCO)):
            (_, main, _, _, main_color), _ = self.drawn(heard='copiar', verdict=verdict)
            self.assertEqual((main, main_color), ('“copiar”', color))

    def test_what_is_dictated_is_not_drawn(self):
        for voice in (None, 'hearing', 'thinking'):
            args, _ = self.drawn(mode='dictation', heard='texto privado', verdict='done', listening=(voice, 0.5))
            self.assertNotIn('privado', ' '.join(map(str, args)))

    def test_text_can_be_read_on_the_background(self):
        def light(color):
            parts = [int(color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            r, g, b = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts]
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        for color in (panel_art.BLANCO, panel_art.AMARILLO, panel_art.BORDE, panel_art.ESCUCHANDO, panel_art.RECHAZO):
            self.assertGreater((light(color) + 0.05) / (light(panel_art.FONDO) + 0.05), 4.5, color)

    def test_the_whole_border_is_drawn(self):
        image = panel_art.draw('COMANDO', 'pode falar', 'ouvindo', panel.ESCUCHANDO)
        border = tuple(int(panel.BORDE[i:i + 2], 16) for i in (1, 3, 5))
        for point in ((0, 22), (391, 22), (196, 0), (196, 43)):
            self.assertLess(max(abs(a - b) for a, b in zip(image.getpixel(point), border)), 25, point)


class Place(unittest.TestCase):
    """La barra de 1920 px: el tiempo a la izquierda, los programas en medio y el reloj a la derecha."""
    BAR = (0, 1032, 1920, 1080)
    WEATHER, CLOCK = (6, 158), (1650, 1920)

    def fit(self, *occupied, bar=BAR, **options):
        return taskbar.fit(bar, list(occupied), 392, 240, 44, **options)

    def test_beside_the_weather_and_never_over_it(self):
        self.assertEqual(self.fit(self.WEATHER, (650, 1094), self.CLOCK), (166, 1034, 392))

    def test_icons_on_the_left_send_it_next_to_the_clock(self):
        self.assertEqual(self.fit((0, 700), self.CLOCK), (1650 - 8 - 392, 1034, 392))

    def test_it_stays_while_its_gap_is_enough(self):
        programs = (560, 1100)
        self.assertEqual(self.fit(self.WEATHER, programs, self.CLOCK)[0], 1250)
        self.assertEqual(self.fit(self.WEATHER, (650, 1094), self.CLOCK, now_at=1250)[0], 1250)

    def test_a_tight_gap_makes_it_narrower_and_a_full_bar_sends_it_out(self):
        self.assertEqual(self.fit(self.WEATHER, (474, 1600), self.CLOCK), (166, 1034, 300))
        self.assertIsNone(self.fit(self.WEATHER, (380, 1600), self.CLOCK))

    def test_what_is_inside_another_thing_does_not_free_its_place(self):
        self.assertEqual(self.fit((0, 700), (10, 60), self.CLOCK)[0], 1250)

    def test_a_low_bar_is_not_enough(self):
        self.assertIsNone(self.fit(self.WEATHER, self.CLOCK, bar=(0, 1040, 1920, 1080)))

    def test_it_floats_until_the_bar_is_read_and_when_there_is_none(self):
        ready = threading.Event()
        bar = [self.BAR]
        place = taskbar.Taskbar(bar=lambda: bar[0], read=lambda _: ready.wait(5) and [self.WEATHER, self.CLOCK])
        self.assertIsNone(place.place(392, 240, 44))
        ready.set()
        for _ in range(100):
            if place.place(392, 240, 44):
                break
            time.sleep(0.02)
        self.assertEqual(place.place(392, 240, 44), (166, 1034, 392))
        bar[0] = None
        self.assertIsNone(place.place(392, 240, 44))

    def test_a_failed_reading_does_not_break_the_panel(self):
        def broken(_):
            raise OSError('sin accesibilidad')
        place = taskbar.Taskbar(bar=lambda: self.BAR, read=broken)
        with contextlib.redirect_stdout(io.StringIO()):
            place.place(392, 240, 44)
            time.sleep(0.1)
            self.assertIsNone(place.place(392, 240, 44))


if __name__ == '__main__':
    unittest.main()
