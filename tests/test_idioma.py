"""El vocabulario pt-BR: qué comando ejecuta cada frase, con las reglas y las acciones reales.

Sin micrófono, sin teclas y sin ventanas.
    python -m unittest discover -s tests
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import xulia2


def make_assistant(language):
    assistant = object.__new__(xulia2.VoiceControlAssistant)
    assistant.language = language
    with contextlib.redirect_stdout(io.StringIO()):
        assistant.commands = assistant._build_command_patterns()
        assistant._init_command_handlers()
    return assistant


ASSISTANT = make_assistant('pt-BR')


def command(phrase, assistant=ASSISTANT):
    """La primera regla que casa y tiene acción, como hace el programa."""
    return next((key for key, pattern in assistant.commands.items()
                 if key in assistant._command_handlers and pattern.search(phrase)), None)


class Phrases(unittest.TestCase):
    EXPECTED = {
        'próxima guia': 'next_tab', 'aba anterior': 'prev_tab', 'guia dois': 'solapa_numero', 'aba três': 'solapa_numero',
        'clicar': 'mouse_click', 'clique direito': 'raton_pulsar_derecho', 'botão direito': 'raton_pulsar_derecho',
        'duplo clique': 'raton_pulsar_doble', 'mouse parar': 'raton_parar', 'mouse para cima': 'mouse_up',
        'ponto': 'punto', 'ponto final': 'punto', 'final': 'end', 'início': 'home', 'ponto e vírgula': 'puntoycoma',
        'ir para o final': 'last_page', 'ir para o início': 'first_page',
        'acento': 'acento', 'acento agudo': 'acento', 'acento til': 'acentotilde', 'acento circunflexo': 'circunflejo', 'crase': 'grave',
        'modo ditado': 'dictation_on', 'ditado português': 'dictation_on', 'cancelar ditado': 'dictation_off', 'sair do ditado': 'dictation_off',
        'ativar': 'activate', 'desativar': 'deactivate', 'desativar maiúsculas': 'fin_mayusculas', 'ajuda': 'help',
        'soltar altgr': 'levantar_alternativo_grafico', 'restaurar desktop': 'escritorio_restaurar', 'confirmar': 'enter',
    }

    def test_each_phrase_runs_its_command(self):
        for phrase, expected in self.EXPECTED.items():
            with self.subTest(phrase):
                self.assertEqual(command(phrase), expected)

    def test_talk_does_not_change_the_mode_or_delete(self):
        for phrase in ('precisamos ativar o sistema amanhã', 'obrigado pela ajuda', 'silenciar a televisão', 'foi um erro grave',
                       'ela viajou para roma', 'esse é o único problema', 'a última frase do livro'):
            with self.subTest(phrase):
                self.assertIsNone(command(phrase))

    def test_the_tab_number_is_understood_in_words(self):
        for phrase, number in (('aba três', 3), ('guia dois', 2), ('aba 7', 7)):
            pressed = []
            with mock.patch.object(xulia2.pyautogui, 'hotkey', lambda *keys, **kw: pressed.append(keys)), \
                    contextlib.redirect_stdout(io.StringIO()):
                ASSISTANT.notify = lambda *a, **k: None
                ASSISTANT._handle_solapa_numero(ASSISTANT.commands['solapa_numero'].search(phrase), phrase, phrase)
            self.assertEqual(pressed, [('ctrl', str(number))], phrase)


class Letters(unittest.TestCase):
    # la ciudad como la escribe un reconocedor en portugués y, después, el alfabeto de la versión anterior
    WORDS = {
        'a': 'alicante alfa', 'b': 'bilbao bravo', 'c': 'cádis claro', 'd': 'dinamarca delta', 'e': 'espanha eco', 'f': 'frança faca',
        'g': 'girona gato', 'h': 'huelva hotel', 'i': 'itália índia', 'j': 'jaén julieta', 'k': 'quilo kilo', 'l': 'lhamar lima',
        'm': 'madri mata', 'n': 'navarra novembro', 'o': 'oviedo oscar', 'p': 'portugal papa', 'q': 'queijo quebec', 'r': 'roma romeu',
        's': 'sevilha serra', 't': 'toledo tango', 'u': 'único uniforme', 'v': 'valência vista', 'w': 'dáblio whisky', 'x': 'xis xadrez',
        'y': 'iugoslávia yankee', 'z': 'zaragoza zulu',
    }

    def test_every_letter_has_its_word(self):
        for letter, words in self.WORDS.items():
            for word in words.split():
                with self.subTest(word):
                    typed = []
                    ASSISTANT._handle_letter = typed.append
                    key = command(word)
                    ASSISTANT._command_handlers[key](None, word, word)
                    self.assertEqual(typed, [letter])


class Dictation(unittest.TestCase):
    def test_spoken_full_stop(self):
        for spoken, written in (('bom dia ponto', 'bom dia.'), ('ponto de vista', 'ponto de vista'), ('dois pontos', 'dois pontos')):
            with self.subTest(spoken):
                text = spoken
                for pattern, replacement in ASSISTANT.dictation_replacements:
                    text = pattern.sub(replacement, text)
                self.assertEqual(text, written)


if __name__ == '__main__':
    unittest.main()
