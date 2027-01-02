"""La rejilla: números en palabras, convivencia con otros modos y cierre automático.

Sin micrófono, sin mover el ratón y sin ventanas.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import sys
import unittest
from queue import Queue
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import xulia2
from tests.test_everyday import nothing_marked  # noqa: E402


def make_assistant():
    """Asistente sin __init__ (sin bandeja, micrófono ni tkinter) con las reglas y acciones reales."""
    assistant = object.__new__(xulia2.VoiceControlAssistant)
    assistant.language = 'es-ES'
    with contextlib.redirect_stdout(io.StringIO()):
        assistant.commands = assistant._build_command_patterns()
        assistant._init_command_handlers()
    assistant.active = True
    assistant.dictation_mode = assistant.spell_mode = assistant.button_mode = False
    assistant.pending_accent = assistant._pending_repeat = assistant.mouse_direction = assistant.icon = None
    assistant._scroller = mock.Mock(direction=None)
    assistant.grid, assistant._words = xulia2.GridOverlay(), nothing_marked('es-ES')
    assistant.grid.configure_tk(Queue(), lambda: None)
    assistant.messages, assistant.moves, assistant.written = [], [], []
    assistant.notify = lambda message, toast=True, failed=None: assistant.messages.append(message)
    assistant._update_tray_icon = lambda: None
    assistant._dictate_text = assistant.written.append
    return assistant


class Numbers(unittest.TestCase):
    def test_digits_and_words_in_both_languages(self):
        for phrase, number in {
            '45': 45, 'cinco': 5, 'doce': 12, 'cuarenta y cinco': 45, 'cien': 100, 'ciento veintitrés': 123, 'doscientos ochenta y siete': 287,
            'trescientos': 300, 'três': 3, 'vinte e um': 21, 'quarenta e cinco': 45, 'cento e vinte e três': 123, 'duzentos e oitenta e sete': 287,
            'cento e cinco': 105, 'veintiún': 21,
        }.items():
            with self.subTest(phrase):
                self.assertEqual(xulia2.number_from_words(phrase), number)

    def test_anything_else_is_not_a_number(self):
        for phrase in ('', 'función cinco', 'cinco dos', 'y cinco', 'cinco y', 'diez uno', 'cero', '0', 'uno cien', 'tengo dos', None):
            with self.subTest(phrase):
                self.assertIsNone(xulia2.number_from_words(phrase))


class Voice(unittest.TestCase):
    def setUp(self):
        self.assistant = make_assistant()
        self.addCleanup(self.assistant.grid.hide)
        for patcher in (mock.patch.object(xulia2.pyautogui, 'moveTo', lambda x, y, **kw: self.assistant.moves.append((x, y))),
                        mock.patch.object(xulia2.pyautogui, 'size', lambda: (1920, 1080))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def say(self, *phrases):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            for phrase in phrases:
                self.assistant._handle_command(phrase)

    def test_cell_and_position(self):
        for cell, position in (('casilla 45', 'posición 7'), ('casilla cuarenta y cinco', 'posición siete'), ('número cuarenta y cinco', 'siete')):
            with self.subTest(cell):
                self.assistant.moves.clear()
                self.say('mostrar rejilla', cell)
                self.assertEqual(self.assistant.grid.selected, 45)
                self.say(position)
                self.assertFalse(self.assistant.grid.visible)
                self.assertEqual(self.assistant.moves, [self.assistant.grid.cell_center(45), self.assistant.grid.sub_center(45, 7)])

    def test_another_cell_can_be_chosen_after_the_first(self):
        self.say('mostrar rejilla', 'casilla 45', 'casilla 3')
        self.assertEqual(self.assistant.grid.selected, 3)
        self.assertTrue(self.assistant.grid.visible)

    def test_dictation_writes_the_numbers_instead_of_moving_the_mouse(self):
        self.say('mostrar rejilla', 'modo dictado')
        self.assertFalse(self.assistant.grid.visible)
        self.say('cinco', 'no quiero volver tarde')
        self.assertEqual(self.assistant.written, ['cinco', 'no quiero volver tarde'])
        self.assertEqual(self.assistant.moves, [])

    def test_only_the_word_cancel_closes_the_grid(self):
        self.say('mostrar rejilla', 'hay que volver a la casa')
        self.assertTrue(self.assistant.grid.visible)
        self.say('cancelar')
        self.assertFalse(self.assistant.grid.visible)

    def test_a_timer_that_expired_while_the_grid_was_used_does_not_close_it(self):
        self.say('mostrar rejilla')
        old = self.assistant.grid._timer
        self.say('casilla 45')
        self.assistant.grid._auto_close(old)
        self.assertTrue(self.assistant.grid.visible)
        self.assistant.grid._auto_close(self.assistant.grid._timer)
        self.assertFalse(self.assistant.grid.visible)


if __name__ == '__main__':
    unittest.main()
