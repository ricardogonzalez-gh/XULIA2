"""El panel de estado: qué modo muestra, cuándo sale la dica y que las frases que enseña existen.

Sin micrófono y sin ventanas.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import status_panel as panel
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


if __name__ == '__main__':
    unittest.main()
