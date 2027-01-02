"""Habla natural (ia.py): apagada no cambia nada, sugerir espera un «sí», y ejecutar exige la prueba de voz y el «sí».

Con un modelo falso, sin teclas ni ventanas.
    python -m unittest tests.test_ia
"""
import contextlib
import io
import queue
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import ia
import xulia2
from comun import guardar_json, leer_json
from status_panel import texts_for
from tests.test_everyday import nothing_marked

LANGUAGES = {'pt': 'pt-BR', 'es': 'es-ES'}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = tmp.name
        patch = mock.patch.dict(os.environ, {'XULIA2_PILOTO': tmp.name})
        patch.start()
        self.addCleanup(patch.stop)
        output = contextlib.redirect_stdout(io.StringIO())
        output.__enter__()
        self.addCleanup(output.__exit__, None, None, None)

    def assistant(self, language='pt', mode='no', approved=True):
        """El asistente con acciones falsas: self.ran guarda [(comando, frase)]. La IA está conectada pero no contesta sola."""
        if approved:
            guardar_json(os.path.join(self.folder, 'aprobado.json'), {f'{language}/gemma-4-12b/google': 'x'})
        a = object.__new__(xulia2.VoiceControlAssistant)
        a.language = LANGUAGES[language]
        a.commands = a._build_command_patterns()
        a.recognition_engine = 'google'
        a._init_command_handlers()
        self.ran, self.asked = [], []
        for key in a._command_handlers:
            if not key.startswith('ia_'):
                a._command_handlers[key] = lambda m, t, n, key=key: self.ran.append((key, t)) or True
        a.active, a.dictation_mode, a.spell_mode, a._single_shift = True, False, False, False
        a.grid, a._scroller = mock.Mock(visible=False), mock.Mock(direction=None)
        a._pending_repeat = a._panel_last = a._correction_window = a.status_panel = a._ia_confirm = a._ia_notice = None
        a._ia_epoch, a.notify, a._say, a._words = 0, mock.Mock(), mock.Mock(), nothing_marked()
        self.window = 7
        a._foreground_window = lambda: self.window
        a.ia = ia.IA(lambda: a.language, a._listening_engine, lambda d: None)
        a.ia.config['modo'], a.ia.lista = mode, True
        a.ia.preguntar = lambda *question: self.asked.append(question)
        self.wrote = []         # lo que se le pide escribir a la IA; contesta lo mismo que se dijo
        a.ia.redactar = lambda *what: self.wrote.append(what) or self.writes(*what)
        a.command_queue = queue.Queue()
        return a

    def writes(self, key, who, said, text='', change=''):
        return {'texto': f'{text} {change}'.strip() if change else said, 'asunto': '', 'cambia': True, 'error': None}

    def written(self, a):
        """Espera a que llegue el mensaje de la IA y lo entrega, como el hilo de comandos."""
        a.command_queue.get(timeout=5)[0]()

    def answer(self, a, command, value='', error=None, age=0):
        text, epoch, window = self.asked.pop(0)
        a._handle_ia_decision(ia.Decision(text, command, value, error, time.time() - age, epoch, window))


class Data(Base):
    def test_each_command_has_a_phrase_that_runs_it(self):
        for language in LANGUAGES:
            a = self.assistant(language)
            for c in leer_json('comandos.json'):
                several = '3 palavras' if language == 'pt' else '3 palabras'
                value = {'button': 'Guardar', 'borrar_varios': several, 'suprimir_varios': several,
                         'aplicar_formato': 'negrito' if language == 'pt' else 'negrita'}.get(c['clave'], '3') if c.get('valor') else ''
                phrase = a.ia.frase(c['clave'], value)
                self.assertIsNotNone(a._ia_match(c['clave'], value), (language, c['clave'], phrase))
                # es lo que se le enseña a la persona: dicha por ella tiene que hacer lo mismo
                self.assertIn(a._get_recognized_command(phrase), (c['clave'], 'click_button' if c['clave'] == 'button' else None), (language, phrase))
                self.assertNotIn('(', a.ia.accion(c['clave'], value))

    def test_both_languages_have_every_text(self):
        self.assertEqual(set(ia.TEXTOS['pt']), set(ia.TEXTOS['es']))

    def test_answers(self):
        for yes in ('sim', 'Sí.', 'pode', 'sim, pode fechar', 'claro', 'sí, por favor'):
            self.assertIs(ia.respuesta(yes), True, yes)
        for no in ('não', 'no', 'cancelar', 'não, por favor', 'não fecha'):
            self.assertIs(ia.respuesta(no), False, no)
        for other in ('', 'sim mas espera', 'não sei se sim', 'fechar janela', 'abrir calculadora', 'por favor', 'pode não'):
            self.assertIsNone(ia.respuesta(other), other)

    def test_the_words_that_switch_it(self):
        for language, words in {'pt': ('ligar sugestões', 'ligar fala natural', 'desligar sugestões', 'desligar a fala natural'),
                                'es': ('activar sugerencias', 'activar habla natural', 'desactivar sugerencias', 'desactivar habla natural')}.items():
            a = self.assistant(language)
            a.ia.arrancar = a.ia.cerrar = lambda: None
            for phrase, mode in zip(words, ('sugerir', 'ejecutar', 'no', 'no')):
                a._handle_command(phrase)
                self.assertEqual(ia.leer_config()['modo'], mode, phrase)
                self.assertEqual(self.ran, [])


class Off(Base):
    def test_it_is_off_by_default_and_never_asks(self):
        self.assertEqual(ia.leer_config()['modo'], 'no')
        a = self.assistant()
        a._handle_command('deixa essa janela bem grande')
        self.assertEqual((self.asked, self.ran, a._panel_last[2]), ([], [], 'refused'))
        a._handle_command('abrir calculadora')
        self.assertEqual((self.asked, self.ran[0][0]), ([], 'ejecutar_calculadora'))

    def test_a_broken_config_is_off(self):
        with open(os.path.join(self.folder, 'ia.json'), 'w') as f:
            f.write('{')
        self.assertEqual(ia.leer_config()['modo'], 'no')

    def test_a_model_that_is_not_ready_is_off(self):
        a = self.assistant(mode='ejecutar')
        a.ia.lista = False
        a._handle_command('deixa essa janela bem grande')
        self.assertEqual((self.asked, self.ran, a._panel_last[2]), ([], [], 'refused'))


class Suggest(Base):
    def suggested(self, command='maximizar_ventana', language='pt'):
        a = self.assistant(language, 'sugerir', approved=False)
        a._handle_command('bla bla')
        self.answer(a, command)
        self.assertEqual(self.ran, [])
        return a

    def test_it_shows_and_waits_for_a_yes(self):
        a = self.suggested('cerrar_ventana')
        self.assertIn('fechar a janela atual', a._ia_notice[0][0])
        self.assertIn('sim', a._ia_notice[0][1])
        a._say.assert_called_with('ia_confirm')
        for language, yes in (('pt', 'Sim.'), ('pt', 'sim, por favor'), ('es', 'Sí')):
            a = self.suggested(language=language)
            a._say.assert_not_called()          # lo que no es de riesgo no interrumpe con la voz
            a._handle_command(yes)
            self.assertEqual([k for k, _ in self.ran], ['maximizar_ventana'], yes)
            a._handle_command(yes)              # un segundo «sí» no lo repite
            self.assertEqual(len(self.ran), 1, yes)

    def test_only_the_word_yes_accepts_a_suggestion(self):
        for reply in ('ok', 'claro que pode', 'isso', 'pode', 'não', 'cancelar', 'que horas são', 'acho que sim, amanhã a gente vê'):
            a = self.suggested()
            a._handle_command(reply)
            self.assertEqual(self.ran, [], reply)
            self.assertIsNone(a._ia_confirm, reply)
            a._handle_command('sim')            # la pregunta ya se fue
            self.assertEqual(self.ran, [], reply)

    def test_a_late_yes_or_another_window_does_not_accept_it(self):
        a = self.suggested()
        self.window = 8
        a._handle_command('sim')
        self.assertEqual(self.ran, [])
        a = self.suggested()
        a._ia_confirm = a._ia_confirm[:3] + (time.time() - 1,)
        a._handle_command('sim')
        self.assertEqual(self.ran, [])

    def test_a_whole_command_replaces_the_suggestion(self):
        a = self.suggested()
        a._handle_command('abrir calculadora')
        a._handle_command('sim')
        self.assertEqual([k for k, _ in self.ran], ['ejecutar_calculadora'])

    def test_the_rules_still_rule(self):
        a = self.assistant(mode='sugerir')
        a._handle_command('abrir calculadora')
        self.assertEqual((self.asked, len(self.ran)), ([], 1))

    def test_without_the_voice_test_run_is_only_suggest(self):
        a = self.assistant(mode='ejecutar', approved=False)
        self.assertEqual(a.ia.modo, 'sugerir')
        self.assertEqual(a.ia.cambiar_modo('ejecutar') if not setattr(a.ia, 'arrancar', lambda: None) else None, 'sin_aprobar')
        for language, engine, model in (('pt', 'vosk', 'gemma-4-12b'), ('es', 'google', 'gemma-4-12b'), ('pt', 'google', 'otro')):
            self.assistant('pt', approved=True)
            self.assertFalse(ia.aprobado(language, model, engine))


class Run(Base):
    def test_the_approval_is_only_for_the_engine_that_listens(self):
        a = self.assistant('pt', 'ejecutar')        # aprobado con Google
        self.assertEqual(a._ia_mode(), 'ejecutar')
        a._local = mock.Mock(engine='local', ready=True)
        self.assertEqual(a._ia_mode(), 'sugerir')
        guardar_json(os.path.join(self.folder, 'aprobado.json'), {'pt/gemma-4-12b/local': 'x'})
        self.assertEqual(a._ia_mode(), 'ejecutar')
        a._local.ready = False                      # se cayó: vuelve a oír Google
        self.assertEqual(a._ia_mode(), 'sugerir')

    def test_a_whole_command_does_not_wait_for_the_model(self):
        a = self.assistant(mode='ejecutar')
        a._handle_command('Abrir calculadora.')
        self.assertEqual((self.asked, self.ran[0][0]), ([], 'ejecutar_calculadora'))

    def test_a_conversation_with_a_command_inside_goes_to_the_model(self):
        a = self.assistant(mode='ejecutar')
        a._handle_command('minha calculadora quebrou ontem')
        self.assertEqual(self.ran, [])
        self.answer(a, 'ninguno')
        self.assertEqual((self.ran, a._panel_last[2]), ([], 'refused'))

    def test_it_runs_what_the_model_chose(self):
        for language, phrase in (('pt', 'maximizar janela'), ('es', 'maximizar ventana')):
            a = self.assistant(language, 'ejecutar')
            a._handle_command('bla bla')
            self.answer(a, 'maximizar_ventana')
            self.assertEqual(self.ran, [('maximizar_ventana', phrase)])

    def test_values(self):
        a = self.assistant(mode='ejecutar')
        for value, expected in (('3', ['solapa_numero']), ('noventa', []), ('', [])):
            self.ran.clear()
            a._handle_command('vai pra aba tal')
            self.answer(a, 'solapa_numero', value)
            self.assertEqual([k for k, _ in self.ran], expected, value)

    def test_risky_actions_wait_for_a_yes(self):
        for command, value in (('cerrar_ventana', ''), ('cerrar_aplicacion', ''), ('borrarlinea', ''), ('enter', ''), ('delete', ''),
                               ('button', 'Enviar'), ('button', 'Finalizar compra'), ('button', 'Excluir')):
            for reply, runs in (('sim', 1), ('não', 0), ('que horas são', 0)):
                a = self.assistant(mode='ejecutar')
                a._handle_command('faz aquilo')
                self.answer(a, command, value)
                self.assertEqual(self.ran, [], command)
                a._say.assert_called_with('ia_confirm')
                a._handle_command(reply)
                self.assertEqual(len(self.ran), runs, (command, reply))
                self.assertIsNone(a._ia_confirm)
        self.assertFalse(a.ia.de_riesgo('button', 'Início'))

    def test_a_late_yes_or_another_window_does_nothing(self):
        for change in ('time', 'window'):
            a = self.assistant(mode='ejecutar')
            a._handle_command('fecha isso')
            self.answer(a, 'cerrar_ventana')
            if change == 'window':
                self.window = 8
            else:
                a._ia_confirm = a._ia_confirm[:3] + (time.time() - 1,)
            a._handle_command('sim')
            self.assertEqual(self.ran, [], change)

    def test_a_decision_that_arrives_late_is_dropped(self):
        a = self.assistant(mode='ejecutar')
        for spoil in ('command', 'age', 'dictation', 'inactive'):
            self.ran.clear()
            a.dictation_mode, a.active = False, True
            a._handle_command('deixa grande')
            if spoil == 'command':
                a._handle_command('mouse parar')
                self.ran.clear()
            a.dictation_mode, a.active = spoil == 'dictation', spoil != 'inactive'
            self.answer(a, 'maximizar_ventana', age=10 if spoil == 'age' else 0)
            self.assertEqual(self.ran, [], spoil)

    def test_two_requests_in_a_row_both_run(self):
        a = self.assistant(mode='ejecutar')
        a._handle_command('deixa grande')
        a._handle_command('abre um lugar pra anotar')
        self.answer(a, 'maximizar_ventana')
        self.answer(a, 'ejecutar_notas')
        self.assertEqual([k for k, _ in self.ran], ['maximizar_ventana', 'ejecutar_notas'])

    def test_answering_the_question_google_gets_no_second_guess(self):
        a = self.assistant(mode='ejecutar')
        a.button_mode = False
        self.assertTrue(a._can_be_done_now('final'))
        a._handle_command('fecha isso')
        self.answer(a, 'cerrar_ventana')
        self.assertFalse(a._can_be_done_now('final'))    # otra versión de lo oído no pulsa una tecla en vez del «sim»
        a._ia_confirm = a._ia_confirm[:3] + (time.time() - 1,)
        self.assertTrue(a._can_be_done_now('final'))

    def test_the_help_card_stays_until_the_model_finds_a_command(self):
        a = self.assistant(mode='ejecutar')
        a.help_sheet = mock.Mock(shown=1)
        a._handle_command('blá blá')
        self.answer(a, 'ninguno')
        a.help_sheet.hide.assert_not_called()
        a._handle_command('deixa grande')
        self.answer(a, 'maximizar_ventana')
        a.help_sheet.hide.assert_called_once()
        a._handle_command('fecha isso')
        self.answer(a, 'cerrar_ventana')
        a._handle_command('cancelar')      # contesta a la pregunta, no a la tarjeta
        self.assertIsNone(a._ia_confirm)
        self.assertNotIn('cerrar_ventana', [k for k, _ in self.ran])

    def test_no_answer_runs_nothing_and_says_so(self):
        a = self.assistant(mode='ejecutar')
        a._handle_command('fecha isso')
        self.answer(a, 'ninguno', error='timeout')
        self.assertEqual((self.ran, a._panel_last[2]), ([], 'failed'))
        a.notify.assert_called_with(ia.TEXTOS['pt']['sin_respuesta'])

    def test_dictation_and_spelling_never_reach_the_model(self):
        a = self.assistant(mode='ejecutar')
        a._dictate_text = mock.Mock()
        a.dictation_mode = True
        a._handle_command('minha senha é azul')
        a.dictation_mode, a.spell_mode = False, True
        a._handle_command('qualquer coisa')
        self.assertEqual(self.asked, [])


class Threads(Base):
    """El hilo con el modelo, contra un Decisor falso."""

    def wait(self, condition):
        limit = time.time() + 5
        while not condition() and time.time() < limit:
            time.sleep(0.01)
        self.assertTrue(condition())

    def test_ready_answer_failure_and_recovery(self):
        fail, got, notices = [True], [], []

        class Fake:
            def __init__(self, *_, **__):
                self.espera = 0

            def decidir(self, text):
                return {'comando': 'ninguno', 'valor': '', 'segundos': 0, 'error': 'caído' if fail[0] else None}

        guardar_json(os.path.join(self.folder, 'ia.json'), {'modo': 'sugerir', 'servidor': 'https://ejemplo.invalid'})
        with mock.patch.object(ia, 'Decisor', Fake), mock.patch.object(ia, 'REINTENTO', 0.02):
            x = ia.IA(lambda: 'pt-BR', lambda: 'google', got.append, notices.append)
            x.arrancar()
            time.sleep(0.1)
            self.assertEqual(x.modo, 'no')
            fail[0] = False
            self.wait(lambda: x.modo == 'sugerir')
            self.assertEqual(notices, ['lista'])
            x.preguntar('oi', 1, 2)
            self.wait(lambda: got)
            self.assertEqual((got[0].texto, got[0].epoca, got[0].ventana, got[0].error), ('oi', 1, 2, None))
            fail[0] = True
            x.preguntar('oi', 1, 2)
            self.wait(lambda: len(got) == 2 and not x.lista)
            x.cerrar()
            x._hilo.join(3)
            self.assertFalse(x._hilo.is_alive())


class Panel(Base):
    def test_the_panel_is_redrawn_when_only_the_notice_changes(self):
        from status_panel import PanelState
        plain = PanelState().key(0)
        self.assertNotEqual(plain, PanelState(notice=("Sugestão: copiar",)).key(0))
        self.assertNotEqual(plain, PanelState(offline=True).key(0))

    def test_the_notice_reaches_the_panel(self):
        a = self.assistant(mode='ejecutar')
        a._handle_command('fecha isso')
        self.answer(a, 'cerrar_ventana')
        state = a._panel_state()
        self.assertEqual(state.notice, a._ia_notice[0])
        self.assertIn('sim', state.notice[1])
        a._ia_notice = (a._ia_notice[0], time.time() - 1)
        self.assertEqual(a._panel_state().notice, ())
        self.assertTrue(texts_for('pt-BR'))


if __name__ == '__main__':
    unittest.main()
