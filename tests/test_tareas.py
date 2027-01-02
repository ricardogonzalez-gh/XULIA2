"""Tareas con textos libres (tareas.py) y el diario: dejan escrito, nunca envían, y nada se abre sin un «sí».

Sin navegador, sin modelo y sin contactos de verdad.
    python -m unittest tests.test_tareas
"""
import glob
import json
import os
import sys
import time
import unittest
from queue import Queue
from unittest import mock
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True
import ia
import tareas
from comun import guardar_json, leer_json
from decidir import Decisor
from tests.test_ia import Base

CONTACTOS = {'Maria Silva': {'telefone': '(11) 98765-4321', 'email': 'maria@exemplo.com'}, 'Maria Souza': {'telefone': '11 91111-1111'},
             'João': {'telefone': '+34 612 345 678'}, 'Ana': {'telefone': '123'}}


def parts(address):
    url = urlsplit(address)
    return url.hostname, {k: v[0] for k, v in parse_qs(url.query).items()}


class Addresses(unittest.TestCase):
    def test_a_name_that_fits_two_people_is_nobody(self):
        self.assertEqual(tareas.contacto('maria', CONTACTOS), (None, {}))
        self.assertEqual(tareas.contacto('Maria Silva', CONTACTOS)[0], 'Maria Silva')
        self.assertEqual(tareas.contacto('joao', CONTACTOS)[0], 'João')
        self.assertEqual(tareas.contacto('mar', CONTACTOS), (None, {}))
        self.assertEqual(tareas.contacto('', CONTACTOS), (None, {}))

    def test_whatsapp(self):
        for who, phone in (('Maria Silva', '5511987654321'), ('João', '34612345678'), ('maria', None), ('Ana', None), ('', None)):
            address, notice = tareas.preparar('redactar_whatsapp', {'para': who, 'texto': 'chego às 3 & meia'}, CONTACTOS)
            host, query = parts(address)
            self.assertEqual((host, query.get('phone'), query['text']), ('web.whatsapp.com', phone, 'Chego às 3 & meia'), who)
            self.assertEqual(notice, 'borrador_abierto' if phone else 'falta_contacto')

    def test_mail_and_search(self):
        host, query = parts(tareas.preparar('redactar_correo', {'para': 'maria silva', 'asunto': 'relatório', 'texto': 'oi'}, CONTACTOS)[0])
        self.assertEqual((host, query['to'], query['su'], query['body'], query['view']),
                         ('mail.google.com', 'maria@exemplo.com', 'Relatório', 'Oi', 'cm'))
        address, notice = tareas.preparar('redactar_correo', {'para': 'pedro', 'asunto': '', 'texto': 'oi&to=outro@x.com'}, CONTACTOS)
        self.assertNotIn('to', parts(address)[1])       # lo dictado no puede poner un destinatario
        self.assertEqual(notice, 'falta_correo')
        self.assertEqual(parts(tareas.preparar('buscar_internet', {'texto': 'c++ & java'}, {})[0]), ('www.google.com', {'q': 'c++ & java'}))

    def test_every_task_has_its_texts(self):
        for task in leer_json('tareas.json'):
            self.assertIn(task['clave'], tareas.NECESITA)
            for language in ia.TEXTOS:
                self.assertIn('tarea_' + task['clave'], ia.TEXTOS[language])


class Answers(unittest.TestCase):
    def test_the_model_can_only_fill_in_what_the_task_has(self):
        d = Decisor(idioma='pt')
        shapes = d.peticion('x')['response_format']['json_schema']['schema']['anyOf']
        self.assertEqual(len(shapes), 1 + len(d.tareas))
        answer = {'comando': 'redactar_whatsapp', 'para': 'maria', 'texto': ' oi \n tudo bem ', 'enviar': 'si'}
        reply = mock.Mock(status=200)
        reply.read.return_value = json.dumps({'choices': [{'message': {'content': json.dumps(answer)}}]}).encode()
        with mock.patch('http.client.HTTPConnection') as connection:
            connection.return_value.getresponse.return_value = reply
            result = d.decidir('manda oi pra maria')
        self.assertEqual((result['comando'], result['valor'], result['error']), ('redactar_whatsapp', {'para': 'maria', 'texto': 'oi tudo bem'}, None))


class Assistant(Base):
    MESSAGE = {'para': 'Maria Silva', 'texto': 'vou atrasar'}

    def setUp(self):
        super().setUp()
        guardar_json(os.path.join(self.folder, 'contatos.json'), CONTACTOS)
        self.opened = []
        patch = mock.patch.object(tareas.abrir, '__defaults__', (lambda address: self.opened.append(address) or True,))
        patch.start()
        self.addCleanup(patch.stop)

    def suggest(self, mode='sugerir', task='redactar_whatsapp', data=MESSAGE):
        a = self.assistant(mode=mode)
        a._handle_command('manda uma mensagem pra maria silva dizendo que vou atrasar')
        self.answer(a, task, data)
        if task != 'buscar_internet' and data['texto']:
            self.written(a)
        return a

    def test_nothing_opens_without_a_yes(self):
        for mode in ('sugerir', 'ejecutar'):
            for reply, count in (('sim', 1), ('não', 0), ('que horas são', 0)):
                self.opened.clear()
                a = self.suggest(mode)
                self.assertEqual(self.opened, [], mode)
                self.assertIn('Maria Silva', a._ia_notice[0][0])
                self.assertIn('vou atrasar', a._ia_notice[0][1])
                a._handle_command(reply)
                self.assertEqual(len(self.opened), count, (mode, reply))
                self.assertEqual(self.ran, [])      # ni Enter ni ningún otro comando: enviar es de la persona

    def test_a_search_without_a_subject_is_not_understood(self):
        a = self.suggest(task='buscar_internet', data={'texto': ''})
        self.assertIsNone(a._ia_confirm)
        self.assertEqual(a._panel_last[2], 'refused')

    def test_no_browser_says_so(self):
        a = self.suggest()
        with mock.patch.object(tareas.abrir, '__defaults__', (lambda address: False,)):
            a._handle_command('sim')
        self.assertEqual(a._panel_last[2], 'failed')
        a.notify.assert_called_with(ia.TEXTOS['pt']['no_abrio'])


class EditByName(Base):
    def test_only_words_that_were_said(self):
        for data, said in (({'texto': 'ontem', 'por': 'hoje'}, True), ({'texto': 'ayer', 'por': 'hoy'}, False), ({'texto': 'ont', 'por': 'hoje'}, False)):
            self.assertIs(tareas.completa('cambiar_texto', data, 'corrige a palavra Ontem pra hoje'), said, data)

    def suggest(self, found, command='borrar_texto', data=None, said='apaga a palavra casa'):
        a = self.assistant(mode='sugerir')
        a._editor = mock.Mock()
        a._editor.find.return_value, a._editor.phrase.return_value = found, True
        a._shift_down = False
        a._handle_command(said)
        self.answer(a, command, data or {'texto': 'casa'})
        return a

    def test_it_shows_where_and_waits(self):
        a = self.suggest('a minha [casa] é azul')
        self.assertIn('a minha [casa] é azul', a._ia_notice[0][0])
        a._editor.phrase.assert_not_called()
        a._handle_command('sim')
        a._editor.phrase.assert_called_once_with('delete', 'casa', '', a._paste_text, 'a minha [casa] é azul')
        self.assertEqual((a._panel_last[2], self.ran), ('done', []))

    def test_no_or_nothing_there_touches_nothing(self):
        a = self.suggest('a [casa]')
        a._handle_command('não')
        a._editor.phrase.assert_not_called()
        for found in ('', None):
            a = self.suggest(found)
            self.assertIsNone(a._ia_confirm)
            self.assertEqual(a._panel_last[2], 'failed')

    def test_replace_says_both_words(self):
        a = self.suggest('a [casa]', 'cambiar_texto', {'texto': 'casa', 'por': 'carro'}, 'troca casa por carro')
        self.assertIn('carro', a._ia_notice[0][0])
        a._handle_command('sim')
        self.assertEqual(a._editor.phrase.call_args[0][:3], ('replace', 'casa', 'carro'))

    def test_how_many(self):
        a = self.assistant(mode='sugerir')
        a._handle_command('apaga as três últimas palavras')
        self.answer(a, 'borrar_varios', '3 palavras')
        a._handle_command('sim')
        self.assertEqual(self.ran, [('borrar_varios', 'apagar 3 palavras')])


def open_lines(name):
    with open(name, encoding='utf-8') as f:
        return f.readlines()


class Diary(Base):
    def lines(self):
        return [json.loads(line) for name in glob.glob(os.path.join(self.folder, 'diario', '*.jsonl'))
                for line in open_lines(name)]

    def say(self, a, *phrases):
        a.command_queue, a.running = Queue(), True
        for phrase in phrases:
            a.command_queue.put((phrase, time.time()))
        a.command_queue.put((None, 0))
        a._handle_command, handle = (lambda text: setattr(a, 'running', False) if text is None else handle(text)), a._handle_command
        a._process_commands()

    def test_it_is_off_unless_asked_for(self):
        a = self.assistant(mode='sugerir')
        self.say(a, 'abrir calculadora', 'bla bla')
        self.answer(a, 'copiar')
        self.assertEqual(self.lines(), [])

    def test_it_keeps_what_was_said_suggested_and_done(self):
        a = self.assistant(mode='sugerir')
        a.ia.config['diario'] = True
        self.say(a, 'abrir calculadora', 'copia isso pra mim')
        self.answer(a, 'copiar')
        self.say(a, 'sim')
        lines = self.lines()
        self.assertEqual((lines[0]['frase'], lines[0]['resultado']), ('abrir calculadora', 'done'))
        self.assertEqual((lines[1]['frase'], lines[1]['sugerencia']), ('copia isso pra mim', 'copiar'))
        self.assertEqual((lines[2]['respuesta'], lines[2]['a']), ('si', 'copiar'))

    def test_long_talk_and_private_modes_are_not_kept(self):
        a = self.assistant(mode='sugerir')
        a.ia.config['diario'] = True
        a._handle_command('ontem eu fui ao médico e ele disse que está tudo bem comigo')
        self.answer(a, 'ninguno')
        self.assertNotIn('médico', json.dumps(self.lines(), ensure_ascii=False))
        before = len(self.lines())
        a._obey_dictating = a._command_not_recognized = mock.Mock()
        for mode in ('dictation_mode', 'spell_mode'):
            setattr(a, mode, True)
            self.say(a, 'minha senha é azul')
            setattr(a, mode, False)
        a.active = False
        self.say(a, 'conversa particular')
        self.assertEqual(len(self.lines()), before)

    def test_old_days_are_deleted(self):
        a = self.assistant(mode='sugerir')
        a.ia.config['diario'] = True
        os.makedirs(os.path.join(self.folder, 'diario'))
        old = os.path.join(self.folder, 'diario', '2020-01-01.jsonl')
        open(old, 'w').close()
        os.utime(old, (1, 1))
        a.ia.anotar('oi')
        self.assertFalse(os.path.exists(old))


if __name__ == '__main__':
    unittest.main()
