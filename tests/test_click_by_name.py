"""Clic por nombre con un árbol de UI Automation falso: qué se acepta, qué se rechaza y dónde cae el clic.
Sin ventanas ni ratón: python -m unittest discover -s tests
"""
import os
import sys
import time
import types
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.dont_write_bytecode = True

import buttons_rules as br
import click_by_name as cn
import numbered_buttons as nb

WINDOW = 500


class Element:
    def __init__(self, name="", ctype=br.BUTTON, rect=(100, 100, 300, 130), children=(), delay=0):
        self.CachedName, self.CachedControlType, self.children, self.delay = name, ctype, list(children), delay
        self.CachedIsKeyboardFocusable = ctype not in (br.TEXT, br.DOCUMENT)
        self.CachedIsEnabled, self.CachedIsOffscreen, self.following = True, False, None
        left, top, right, bottom = rect
        self.CachedBoundingRectangle = types.SimpleNamespace(left=left, top=top, right=right, bottom=bottom)
        for one, other in zip(self.children, self.children[1:]):
            one.following = other


class Walker:
    def GetFirstChildElementBuildCache(self, element, cache):
        time.sleep(element.delay)
        return element.children[0] if element.children else None

    def GetNextSiblingElementBuildCache(self, element, cache):
        return element.following


class ByName(unittest.TestCase):
    def setUp(self):
        self.acted, self.clicks, self.covered, self.root, self.menus, self.on_top = [], [], set(), None, {}, WINDOW
        outer = self

        class PrecisePoint:
            island = False
            def __init__(self, uia, hwnd): pass
            def classify(self, point, element, rect, own_pid):
                return "COVERED" if element.CachedName in outer.covered else "OK"

        uia = types.SimpleNamespace(RawViewWalker=Walker(), ElementFromHandleBuildCache=lambda hwnd, cache: self.menus.get(hwnd, self.root))
        user32 = mock.Mock(GetForegroundWindow=lambda: WINDOW, WindowFromPoint=lambda point: self.on_top, GetAncestor=lambda hwnd, flag: hwnd)
        for name, value in (("load_uia", lambda: (None, uia)), ("_make_cache", lambda uia: None), ("render_windows", lambda hwnd: []),
                            ("class_name", lambda hwnd: "Notepad"), ("window_pid", lambda hwnd: 1), ("loose_windows", lambda hwnd: list(self.menus)),
                            ("program_name", lambda hwnd: "notepad"), ("PrecisePoint", PrecisePoint),
                            ("window_rect", lambda hwnd: br.Rect(0, 0, 1900, 1000)), ("user32", user32), ("physical_click", self.clicks.append),
                            ("act_by_pattern", lambda element: self.acted.append(element.CachedName) or True)):
            patcher = mock.patch.object(nb, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def window(self, *items, web=False):
        """Ventana con un elemento por fila: "nombre" (botón) o ("nombre", tipo)."""
        rows = []
        for i, item in enumerate(items):
            name, ctype = item if isinstance(item, tuple) else (item, br.BUTTON)
            rows.append(Element(name, ctype, (100, 100 + 40 * i, 300, 130 + 40 * i)))
        if web:
            rows = [Element("título de la página", br.DOCUMENT, (0, 0, 1900, 1000), rows)]
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), rows)

    def test_exact_name_without_case_or_accents(self):
        self.window("Cancelar", "Guardar como", "Guardar")
        self.assertEqual(cn.click_by_name("guardar"), ("clicked", "Guardar"))
        self.window("Configuração", "Voltar")
        self.assertEqual(cn.click_by_name("configuracao"), ("clicked", "Configuração"))
        self.assertEqual(self.clicks, [(200, 195), (200, 115)])

    def test_the_shortcut_after_the_name_does_not_count(self):
        self.window("Enviar (Ctrl-Enter)", "Descartar")
        self.assertEqual(cn.click_by_name("enviar")[0], "clicked")

    def test_a_whole_word_of_the_name_is_enough(self):
        self.window("Configuración avanzada", "Cancelar")
        self.assertEqual(cn.click_by_name("configuración"), ("clicked", "Configuración avanzada"))
        self.window("Salvar no computador", "Cancelar")
        self.assertEqual(cn.click_by_name("salvar"), ("clicked", "Salvar no computador"))

    def test_a_name_that_only_looks_alike_is_never_clicked(self):
        for said, names in (("ok", ["Abrir Facebook"]), ("sí", ["Siguiente"]), ("sim", ["Simplificar vista"]), ("não", ["Senão salvar"]),
                            ("excluir", ["Excluir permanentemente"]), ("excluir", ["Não excluir"]), ("guardar", ["No guardar"]),
                            ("guardar", ["Cerrar sin guardar"]), ("save", ["Don't save"]), ("mensaje", ["Eliminar mensaje"]),
                            ("fechar", ["Fechar guia"]), ("cerrar", ["Cerrar pestaña"]), ("cancelar", ["Cancelar suscripción"])):
            with self.subTest(said=said, names=names):
                self.window(*names)
                self.assertEqual(cn.click_by_name(said), ("none", None))
        self.assertEqual((self.acted, self.clicks), ([], []))

    def test_running_text_and_the_page_title_are_not_buttons(self):
        self.window(("Haga clic en comprar para terminar", br.TEXT), web=True)
        self.assertEqual(cn.click_by_name("clic en comprar"), ("none", None))
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), [Element("Comprar pasajes", br.DOCUMENT, (0, 0, 1900, 1000))])
        self.assertEqual(cn.click_by_name("pasajes"), ("none", None))
        self.assertEqual(cn.click_by_name("comprar pasajes"), ("none", None))

    def test_the_window_frame_is_left_alone(self):
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), [Element(next(iter(br.CAPTION_NAMES)), br.BUTTON, (1850, 0, 1900, 30))])
        self.assertEqual(cn.click_by_name(next(iter(br.CAPTION_NAMES))), ("none", None))

    def test_two_with_the_same_name_are_not_clicked(self):
        self.window("Abrir", "Otro", "Abrir")
        self.assertEqual(cn.click_by_name("abrir"), ("ambiguous", 2))
        self.window(("Archivo", br.TEXT), "Archivo")
        self.assertEqual(cn.click_by_name("archivo")[0], "clicked")

    def test_a_search_that_ran_out_of_time_does_not_click(self):
        slow = Element("grupo", br.GROUP, (0, 0, 1900, 1000), [Element("Abrir", br.BUTTON, (900, 500, 990, 530))], delay=0.3)
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), [Element("Abrir"), slow, Element("g", br.GROUP, (0, 0, 1900, 1000), [Element("x")])])
        with mock.patch.object(nb, "BFS_BUDGET", 0.1):
            self.assertEqual(cn.click_by_name("abrir"), ("incomplete", None))
        self.assertEqual(self.acted, [])

    def test_a_button_goes_by_mouse_and_what_is_covered_or_is_not_a_button_by_pattern(self):
        self.window("Examinar", ("Recordar", br.CHECKBOX))
        self.assertEqual(cn.click_by_name("examinar"), ("clicked", "Examinar"))
        self.assertEqual((self.acted, self.clicks), ([], [(200, 115)]))
        self.assertEqual(cn.click_by_name("recordar"), ("clicked", "Recordar"))
        self.on_top = 900          # otra ventana tapa el botón
        self.assertEqual(cn.click_by_name("examinar"), ("clicked", "Examinar"))
        self.assertEqual((self.acted, self.clicks), (["Recordar", "Examinar"], [(200, 115)]))

    def test_the_options_of_an_open_menu_are_found_even_outside_the_window(self):
        self.window("Negrita")
        self.menus = {600: Element("", br.MENU, (1800, 900, 2100, 1200), [Element("Copiar", br.MENUITEM, (1800, 1100, 2100, 1130))])}
        self.on_top = 600
        with mock.patch.object(nb, "window_rect", lambda hwnd: br.Rect(1800, 900, 300, 300) if hwnd == 600 else br.Rect(0, 0, 1900, 1000)):
            self.assertEqual(cn.click_by_name("copiar"), ("clicked", "Copiar"))
        self.assertEqual((self.acted, self.clicks), ([], [(1950, 1115)]))

    def test_the_options_of_a_menu_whose_window_comes_empty(self):
        option = Element("Texto", br.MENUITEM, (200, 47, 430, 67), [Element("Negrita", br.MENUITEM, (440, 60, 600, 80))])
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), [Element("Formato", br.MENUITEM, (197, 23, 260, 43), [option])])
        places = {601: br.Rect(431, 45, 270, 155), 600: br.Rect(197, 45, 234, 555)}
        self.menus = {handle: Element("", br.WINDOW, (0, 0, 10, 10)) for handle in places}
        with mock.patch.object(nb, "window_rect", lambda hwnd: places.get(hwnd, br.Rect(0, 0, 1900, 1000))):
            self.on_top = 601
            self.assertEqual(cn.click_by_name("negrita"), ("clicked", "Negrita"))
        self.assertEqual((self.acted, self.clicks), ([], [(520, 70)]))

    def test_the_options_of_an_old_dotnet_menu(self):
        options = [Element(name, br.MENUITEM, (424, top, 589, top + 22)) for name, top in (("Abrir", 220), ("Guardar", 242), ("Salir", 264))]
        for option in options[1:]:
            option.CachedIsOffscreen = True        # así lo dicen esos programas, con el menú abierto
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000), [Element("Archivo", br.MENUITEM, (424, 199, 485, 219), options)])
        self.menus = {600: Element("", br.WINDOW, (424, 218, 590, 310))}
        self.on_top = 600
        with mock.patch.object(nb, "window_rect", lambda hwnd: br.Rect(424, 218, 166, 92) if hwnd == 600 else br.Rect(0, 0, 1900, 1000)):
            self.assertEqual(cn.click_by_name("salir"), ("clicked", "Salir"))
        self.assertEqual((self.acted, self.clicks), ([], [(506, 275)]))

    def test_an_option_under_a_notice_is_not_clicked_with_the_mouse(self):
        self.root = Element("ventana", br.WINDOW, (0, 0, 1900, 1000))
        self.menus = {601: Element("", br.WINDOW, (0, 0, 900, 900)),
                      600: Element("", br.WINDOW, (0, 0, 900, 900), [Element("Guardar", br.MENUITEM, (20, 40, 200, 60))])}
        self.on_top = 601           # el aviso, sin botones
        self.assertEqual(cn.click_by_name("guardar"), ("clicked", "Guardar"))
        self.assertEqual((self.acted, self.clicks), (["Guardar"], []))

    def test_a_button_of_a_hidden_dialog_does_not_count(self):
        self.window("Aceptar", "Otro", web=True)
        self.covered = {"Aceptar"}
        self.assertEqual(cn.click_by_name("aceptar"), ("none", None))
        self.covered = set()
        self.assertEqual(cn.click_by_name("aceptar")[0], "clicked")
        self.assertEqual(self.clicks, [(200, 115)])


class SpokenName(unittest.TestCase):
    def test_command_words_are_removed_only_from_the_beginning(self):
        import xulia2
        assistant = object.__new__(xulia2.VoiceControlAssistant)
        for phrase, name in (("botón guardar", "guardar"), ("clicar em salvar", "salvar"), ("botão salvar", "salvar"), ("opción menú archivo", "archivo"),
                             ("botón menú", "menú"), ("botão sobre", "sobre"), ("botón hacer clic aquí", "aquí"), ("botón", "botón")):
            with self.subTest(phrase):
                self.assertEqual(assistant._name_to_click(phrase), name)


if __name__ == "__main__":
    unittest.main()
