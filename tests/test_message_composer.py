"""Mensajes hablados sin prisa: contar, dejar que la IA escriba, corregir hablando y ponerlo en su sitio."""
import json
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ia
import message_composer as mc
from redactar import TEXTOS, Redactor
from tests.test_ia import Base


def answer(text, changes=True, error=None):
    return {'texto': text, 'asunto': '', 'cambia': changes, 'error': error}


class Conversation(unittest.TestCase):
    def composer(self, *phrases, **more):
        self.asked = []
        c = mc.Composer('redactar_whatsapp', 'Bia', lambda c, asked, change: self.asked.append((asked, change)), **more)
        for phrase in phrases:
            c.hear(phrase)
        return c

    def test_it_waits_for_as_long_as_it_takes(self):
        c = self.composer('oi Bia', 'sim', 'enviar', 'hoje eu trabalhei muito')     # contando, nada es una orden
        self.assertEqual((c.state, self.asked, c.said()), (mc.HEARING, [], 'oi Bia sim enviar hoje eu trabalhei muito'))
        c.hear('Risca isso.')
        c.hear('Pronto.')
        self.assertEqual((c.state, self.asked, c.said()), (mc.WRITING, [(1, '')], 'oi Bia sim enviar'))

    def test_nothing_said_is_nothing_to_write(self):
        c = self.composer('pronto', 'sim', 'risca isso', 'pronto')
        self.assertEqual((c.state, c.notes, self.asked), (mc.HEARING, [], []))

    def test_changes_versions_and_going_back(self):
        c = self.composer(notes=['oi'], text='Oi, Bia!')
        c.hear('mais comprida')
        self.assertEqual(self.asked, [(1, 'mais comprida')])
        self.assertTrue(c.written(1, answer('Oi, Bia! Tudo bem?'), 'mais comprida'))
        c.hear('voltar')
        self.assertEqual(c.text, 'Oi, Bia!')
        c.hear('voltar')
        self.assertEqual(c.text, 'Oi, Bia!')
        c.hear('do jeito que eu falei')
        self.assertEqual(c.text, 'oi')                      # sin «mais comprida», que era para la IA
        self.assertEqual(c.hear('sim'), 'place')

    def test_dictating_more_adds_to_what_is_written(self):
        c = self.composer('quero ditar', 'e amanhã eu vou', 'às oito', 'pronto', notes=['oi'], text='Oi!')
        self.assertEqual(self.asked, [(1, 'e amanhã eu vou às oito')])
        c.written(1, answer('Oi! Amanhã eu vou às oito.', changes=False), 'e amanhã eu vou às oito')
        self.assertEqual((c.text, c.trouble), ('Oi! Amanhã eu vou às oito.', None))
        c.hear('quero ditar')
        c.hear('risca isso')                                # lo ya escrito no se tacha a ciegas
        c.hear('pronto')
        self.assertEqual((c.state, len(self.asked), len(c.notes)), (mc.REVIEW, 1, 3))

    def test_without_the_model_nothing_said_is_lost(self):
        c = self.composer('oi Bia', 'pronto')
        c.written(1, answer('', error='x'))
        self.assertEqual((c.text, c.trouble), ('oi Bia', 'sin_redactor'))
        c.hear('mais curta')
        c.written(2, answer('', error='x'), 'mais curta')
        self.assertEqual((c.text, c.trouble), ('oi Bia', 'sin_redactor_cambio'))
        for phrase in ('quero ditar', 'até amanhã', 'pronto'):
            c.hear(phrase)
        c.written(3, answer('', error='x'), 'até amanhã')
        self.assertEqual(c.text, 'oi Bia até amanhã')

    def test_talk_nearby_changes_nothing(self):
        c = self.composer('fecha a porta', notes=['oi'], text='Oi!')
        c.written(1, answer('Oi! Fecha a porta.', changes=False), 'fecha a porta')
        self.assertEqual((c.text, c.trouble, c.state), ('Oi!', 'sin_cambio', mc.REVIEW))
        c.hear('não')
        self.assertEqual((c.trouble, len(self.asked)), ('que_cambio', 1))

    def test_a_late_answer_is_ignored(self):
        c = self.composer('oi', 'pronto')
        self.assertEqual(c.hear('cancelar'), 'cancel')
        self.assertFalse(c.written(1, answer('Oi!')))
        self.assertEqual((c.state, c.notes), (mc.HEARING, ['oi']))

    def test_what_counts_as_a_change_when_only_offered(self):
        for phrase in ('mais curta', 'Acrescenta que eu chego às oito', 'quero ditar', 'do jeito que eu falei', 'añade que voy', 'troca Bia por Ana'):
            self.assertTrue(mc.asks_for_a_change(phrase), phrase)
        for phrase in ('que horas são', 'o café está pronto', 'ela já foi'):
            self.assertFalse(mc.asks_for_a_change(phrase), phrase)


class Writer(unittest.TestCase):
    def ask(self, reply, *what, language='pt'):
        response = mock.Mock(status=200)
        response.read.return_value = json.dumps({'choices': [{'message': {'content': json.dumps(reply)}}]}).encode()
        with mock.patch('http.client.HTTPConnection') as connection:
            connection.return_value.getresponse.return_value = response
            result = Redactor('http://127.0.0.1:1', language).redactar(*what)
            self.sent = json.loads(connection.return_value.request.call_args[0][2])
        return result

    def test_first_text_and_changes(self):
        result = self.ask({'asunto': '', 'texto': ' Oi! '}, 'WhatsApp', 'Bia', 'mexi no chulha com a Júlia')
        self.assertEqual((result['texto'], result['cambia'], result['error']), ('Oi!', True, None))
        self.assertIn('mexi no XULIA com a Júlia', self.sent['messages'][1]['content'])
        for language in TEXTOS:
            for kind, changes in zip(TEXTOS[language]['clases'], (True, True, False)):
                result = self.ask({'ahora': kind, 'asunto': '', 'texto': 'Oi, Bia!'}, 'WhatsApp', 'Bia', 'oi', 'Oi!', 'x', language=language)
                self.assertIs(result['cambia'], changes, kind)

    def test_an_empty_text_or_no_server_is_an_error(self):
        self.assertTrue(self.ask({'asunto': '', 'texto': ' '}, 'WhatsApp', 'Bia', 'oi')['error'])
        self.assertTrue(Redactor('http://127.0.0.1:1', 'pt', espera=2).redactar('WhatsApp', 'Bia', 'oi')['error'])


class Assistant(Base):
    def suggest(self, text='', who='Bia', key='redactar_whatsapp'):
        a = self.assistant(mode='sugerir')
        self.drafts = []
        a._write_draft = lambda key, value, heard: self.drafts.append((key, value['para'], value['texto']))
        a._handle_command('manda mensagem pra bia')
        self.answer(a, key, {'para': who, 'texto': text})
        return a

    def shown(self, a):
        return '\n'.join(a._ia_notice[0])

    def test_a_message_without_text_is_asked_for(self):
        for first in (('sim',), ()):
            a = self.suggest()
            self.assertIn(ia.TEXTOS['pt']['empezar'], self.shown(a))
            for phrase in first + ('oi Bia tudo bem', 'abrir calculadora', 'até amanhã'):
                a._handle_command(phrase)
            self.assertEqual((self.drafts, self.ran, self.wrote), ([], [], []))
            self.assertIn('oi Bia tudo bem abrir calculadora até amanhã', self.shown(a))
            a._handle_command('pronto')
            self.written(a)
            self.assertEqual(self.drafts, [])
            a._handle_command('sim')
            self.assertEqual(self.drafts, [('redactar_whatsapp', 'Bia', 'oi Bia tudo bem abrir calculadora até amanhã')])
            self.assertIsNone(a._compose)
            a._handle_command('abrir calculadora')
            self.assertEqual(len(self.ran), 1)

    def test_a_command_right_after_the_question_is_a_command(self):
        a = self.suggest()
        a._handle_command('abrir calculadora')
        self.assertEqual((self.ran, a._compose), ([('ejecutar_calculadora', 'abrir calculadora')], None))

    def test_the_text_is_written_before_asking_and_can_change(self):
        a = self.suggest('que eu amo ela')
        self.assertIn(ia.TEXTOS['pt']['escribiendo'], self.shown(a))
        self.written(a)
        self.assertEqual(self.wrote[0][:3], ('redactar_whatsapp', 'Bia', 'manda mensagem pra bia'))     # la frase entera, no el resumen
        a._handle_command('que horas são')                  # alguien habla al lado
        self.assertIsNotNone(a._ia_confirm)
        a._handle_command('mais carinhosa')
        self.written(a)
        self.assertIn('manda mensagem pra bia mais carinhosa', self.shown(a))
        a._handle_command('sim')
        self.assertEqual(self.drafts, [('redactar_whatsapp', 'Bia', 'manda mensagem pra bia mais carinhosa')])

    def test_the_window_may_change_meanwhile(self):
        a = self.suggest('oi')
        self.written(a)
        self.window = 8
        a._handle_command('sim')
        self.assertEqual(len(self.drafts), 1)

    def test_it_can_be_recovered(self):
        a = self.suggest('oi')
        self.written(a)
        a._handle_command('não')
        self.assertEqual((self.drafts, a._ia_confirm), ([], None))
        a._handle_command('recuperar mensagem')
        self.assertIn('manda mensagem pra bia', self.shown(a))
        a._handle_command('cancelar')
        self.assertIsNone(a._compose)
        a._handle_command('recuperar a mensagem')
        a._handle_command('enviar')                         # tampoco así se envía
        self.assertEqual((len(self.drafts), self.ran), (1, []))

    def test_a_command_while_it_is_written_wins(self):
        a = self.suggest('oi')
        a._handle_command('abrir calculadora')
        self.written(a)
        self.assertIsNone(a._ia_confirm)

    def test_it_is_private_and_can_be_paused(self):
        a = self.suggest()
        a._handle_command('sim')
        self.assertTrue(a._is_private())
        a._show_recognition_system_message('google', 'segredo')
        self.assertNotIn('segredo', str(a.notify.call_args_list))
        a._handle_command('oi')
        a._handle_command('desativar')
        self.assertEqual((self.ran[-1][0], a._compose.notes), ('deactivate', ['oi']))

    def test_forgotten_after_a_long_silence(self):
        a = self.suggest()
        a._handle_command('sim')
        a._handle_command('oi')
        a._compose_heard = time.time() - mc.FORGET - 1
        a._handle_command('abrir calculadora')
        self.assertEqual((a._compose, len(self.ran), a._compose_kept.notes), (None, 1, ['oi']))

    def test_the_decision_that_arrives_late_does_not_interrupt(self):
        a = self.suggest()
        a._handle_command('sim')
        a._handle_ia_decision(ia.Decision('x', 'minimize', '', None, time.time(), a._ia_epoch, 7))
        self.assertEqual((self.ran, a._ia_confirm), ([], None))


if __name__ == '__main__':
    unittest.main()
