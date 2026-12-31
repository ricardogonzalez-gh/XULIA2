"""Mensajes y correos a una persona dicha por su nombre (web_drafts.py), con páginas falsas y nombres inventados.

    python -m unittest tests.test_web_drafts
"""
import contextlib
import io
import os
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True
import ia
import tareas
import web_drafts as wd
from tests.test_ia import Base

EDIT, COMBO, CELL, DOC = 50004, 50003, 50029, 50030


def item(kind, name, role="", rect=(700, 700, 300, 20), section=""):
    return wd.Item(object(), kind, name, role, rect, section)


class FakePage:
    """WhatsApp o Gmail: `people` = [(sección, nombre)]; se abre la conversación de quien se pulsa o de `user_opens`."""
    def __init__(self, people=(), draft="", user_opens=None, wrong_chat=None, loads=True, options=()):
        self.people, self.draft, self.user_opens, self.wrong_chat, self.loads, self.options = people, draft, user_opens, wrong_chat, loads, options
        self.query, self.chat, self.clicked, self.address = "", None, [], None

    def open(self, address, title):
        self.address = address
        return self.loads

    def items(self):
        found = [item(DOC, "", rect=(0, 80, 1400, 780))]
        if "mail.google" in self.address:
            chosen = self.options if self.query and not self.clicked else ()
            return found + [item(COMBO, "Destinatários", "combobox")] + [item(50007, o, "option") for o in chosen if wd.sin_acentos(self.query) in wd.sin_acentos(o)]
        found.append(item(EDIT, "Pesquisar ou começar uma nova conversa", "textbox", (130, 157, 390, 20)))
        if self.query:
            found.append(item(50028, "Resultados da pesquisa.", "grid", (65, 234, 469, 3000)))
            for section, name in self.people:
                if wd.sin_acentos(self.query) in wd.sin_acentos(name):
                    found += [item(CELL, name + " e a última mensagem", "gridcell", (65, 286, 469, 72), section),
                              item(CELL, name, "gridcell", (151, 300, 358, 24), section)]
        if self.chat:
            found += [item(50020, self.chat, "", (800, 100, 200, 20)), item(EDIT, "Digite uma mensagem", "textbox", (800, 800, 500, 20))]
        return found

    def wait(self, find, seconds):
        if seconds == wd.CHOOSING:
            self.chat = self.user_opens
        return find(self.items())

    def settled(self, read, seconds):
        return read(self.items())

    def text(self, found):
        return self.draft

    def write(self, found, text, clear=False):
        if found.type == COMBO or "Pesquisar" in found.name:
            self.query = text
        else:
            self.draft = text
        return True

    def click(self, found):
        self.clicked.append(found.name)
        self.chat = self.wrong_chat or found.name
        return True


class Names(unittest.TestCase):
    def test_the_name_without_the_rest_of_the_row(self):
        for row, name in (("2 mensagens não lidas Bia Prado 18:35", "Bia Prado"), ("Bia Prado ontem", "Bia Prado"), ("Bia Prado 03/11/2026", "Bia Prado"),
                          ("1 mensaje no leído Bia 9:05", "Bia"), ("Bia Domingos", "Bia Domingos"), ("Bia terça-feira", "Bia")):
            self.assertEqual(wd.person(row), name)

    def test_who_was_named(self):
        for names, spoken, expected in ((["Bia Souza", "Ana"], "bia sousa", [0]), (["Paola Prado"], "Paula Prado", []),
                                        (["Bia Prado", "Bia Prado Lima"], "Bia Prado", [0]), (["BIA", "Bia Prado"], "bia", [0, 1]),
                                        (["João Só"], "joao", [0]), (["Ana"], "", []), (["Bia Souza", "Bia Sousa"], "Bia Sousa", [1])):
            self.assertEqual(wd.pick(names, spoken), expected, (names, spoken))


class WhatsApp(unittest.TestCase):
    def run_it(self, page, who="Bia Sousa", text="Oi."):
        said = []
        with mock.patch.object(wd.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
            return wd.whatsapp(page, who, text, lambda key, **data: said.append(key)), said

    def test_one_person(self):
        page = FakePage([("Conversas", "Bia Souza"), ("Contatos", "Bia Prado"), ("Grupos em comum", "Família da Bia Souza")])
        self.assertEqual(self.run_it(page), ("borrador_abierto", []))
        self.assertEqual((page.clicked, page.draft), (["Bia Souza"], "Oi."))

    def test_several_people_waits_for_the_person_to_open_one(self):
        people = [("Contatos", "Bia Prado"), ("Contatos", "Bia Lima")]
        page = FakePage(people, user_opens="Bia Lima")
        self.assertEqual(self.run_it(page, "Bia"), ("borrador_abierto", ["elige"]))
        self.assertEqual((page.clicked, page.draft), ([], "Oi."))
        for opened in (None, "Carlos"):
            page = FakePage(people, user_opens=opened)
            self.assertEqual(self.run_it(page, "Bia")[0], "interrumpido")
            self.assertEqual(page.draft, "")

    def test_nothing_is_written_in_another_chat_or_over_a_draft(self):
        page = FakePage([("Contatos", "Bia Souza")], wrong_chat="Carlos")
        self.assertEqual((self.run_it(page)[0], page.draft), ("no_comprobado", ""))
        page = FakePage([("Contatos", "Bia Souza")], draft="algo a medias")
        self.assertEqual((self.run_it(page)[0], page.draft), ("ya_habia", "algo a medias"))

    def test_nobody_and_no_page(self):
        page = FakePage([("Contatos", "Carlos")])
        self.assertEqual(self.run_it(page), ("interrumpido", ["no_encontrado"]))
        self.assertEqual(self.run_it(FakePage(loads=False))[0], "no_cargo")

    def test_the_keys_never_send(self):
        with open(wd.__file__, encoding="utf-8") as f:
            source = f.read()
        self.assertNotRegex(source, r"""["'](?:enter|return|intro|\\n)["']""")


class Gmail(unittest.TestCase):
    OPTIONS = ("Bia Prado bia@exemplo.com", "Caio Lima caio@exemplo.com", "Caio Reis reis@exemplo.com")

    def run_it(self, who):
        page = FakePage(options=self.OPTIONS)
        with mock.patch.object(wd.time, "sleep"):
            return wd.gmail(page, who, "Atraso", "Vou me atrasar.", None), page

    def test_who(self):
        notice, page = self.run_it("Bia")
        self.assertEqual((notice, page.clicked), ("borrador_abierto", [self.OPTIONS[0]]))
        self.assertIn("su=Atraso", page.address)
        notice, page = self.run_it("Caio")
        self.assertEqual((notice, page.clicked, page.query), ("elige_correo", [], "Caio"))
        notice, page = self.run_it("Zeca")
        self.assertEqual((notice, page.clicked, page.query), ("falta_correo", [], ""))


class Assistant(Base):
    def setUp(self):
        super().setUp()
        self.drafts = []

    def suggest(self, data, key='redactar_whatsapp'):
        a = self.assistant(mode='sugerir')
        a._write_draft = lambda *what: self.drafts.append(what[:2])
        a._handle_command('manda mensagem pra bia')
        self.answer(a, key, data)
        return a

    def test_the_message_may_come_after_a_pause(self):
        a = self.suggest({'para': 'Bia', 'texto': ''})
        self.assertEqual(a._ia_notice[0][1], ia.TEXTOS['pt']['dicta'])
        a._handle_command('Eu te amo meu amor')
        self.assertEqual(self.drafts, [])
        self.assertIn('Eu te amo meu amor', a._ia_notice[0][0])
        a._handle_command('sim')
        self.assertEqual(self.drafts, [('redactar_whatsapp', {'para': 'Bia', 'texto': 'Eu te amo meu amor'})])

    def test_no_and_commands_are_not_the_message(self):
        for phrase in ('não', 'abrir calculadora'):
            a = self.suggest({'para': 'Bia', 'texto': ''})
            a._handle_command(phrase)
            self.assertIsNone(a._ia_confirm)
        self.assertEqual((self.drafts, self.ran), ([], [('ejecutar_calculadora', 'abrir calculadora')]))

    def test_the_subject_is_never_empty(self):
        self.assertEqual(tareas.asunto({'asunto': '', 'texto': 'eu vou me atrasar.'}), 'Eu vou me atrasar')
        self.assertEqual(tareas.asunto({'asunto': 'atraso', 'texto': 'x'}), 'Atraso')

    def test_a_draft_reports_how_it_ended_and_can_be_stopped(self):
        a = self.assistant(mode='sugerir')
        with mock.patch.object(ia.tareas.webbrowser, 'open'), mock.patch('web_drafts.whatsapp', return_value='borrador_abierto') as run:
            a._write_draft('redactar_whatsapp', {'para': 'Bia', 'texto': 'oi'}, 'sim')
            limit = time.time() + 5
            while a._panel_last is None and time.time() < limit:
                time.sleep(0.01)
        self.assertEqual((a._panel_last[2], run.call_args[0][1:3]), ('done', ('Bia', 'Oi')))
        page = run.call_args[0][0]
        self.assertFalse(page.stop())
        a._stop_draft()
        self.assertTrue(page.stop())


if __name__ == '__main__':
    unittest.main()
