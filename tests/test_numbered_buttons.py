"""Pruebas de las partes puras de numbered_buttons.py (números hablados, colocación de etiquetas) y del clic, con UI Automation falsa.
Sin ventanas ni ratón: python -m unittest discover -s tests
"""
import os
import sys
import threading
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import buttons_rules as br  # noqa: E402
import numbered_buttons as nb  # noqa: E402
from buttons_rules import Rect  # noqa: E402


class SpokenNumber(unittest.TestCase):
    def test_digits_and_words_in_both_languages(self):
        for text, expected in (("12", 12), ("número 12", 12), ("botón siete", 7), ("doce", 12), ("veintiuno", 21),
                               ("treinta y cinco", 35), ("trinta e cinco", 35), ("noventa y nueve", 99),
                               ("quarenta e dois", 42), ("três", 3), ("tres", 3)):
            self.assertEqual(nb.spoken_number(text), expected, text)

    def test_a_command_with_a_number_is_not_a_number(self):
        for text in ("función cinco", "copiar dos", "abrir 3", "dos cosas", "tecla 5"):
            self.assertIsNone(nb.spoken_number(text), text)

    def test_out_of_range_and_noise(self):
        for text in ("100", "0", "cero", "cien", "nada", "", None):
            self.assertIsNone(nb.spoken_number(text), text)


class _Target:
    def __init__(self, rect):
        self.rect = rect


class LayoutLabels(unittest.TestCase):
    def test_small_element_anchors_top_left_wide_element_anchors_center(self):
        targets = [_Target(Rect(100, 100, 40, 20)), _Target(Rect(300, 50, 256, 30))]
        spots = nb.layout_labels(targets, [False, False], [(20, 16), (20, 16)])
        self.assertEqual(spots[0][:2], (98, 98))
        self.assertEqual(spots[1][:2], (300 + 128 - 10, 52))

    def test_labels_never_overlap(self):
        targets = [_Target(Rect(100, 100, 10, 10)) for _ in range(8)]   # todos en el mismo sitio
        spots = nb.layout_labels(targets, [False] * 8, [(20, 16)] * 8)
        rects = [Rect(x, y, w, h) for (x, y, w, h) in spots.values()]
        for i, a in enumerate(rects):
            for b in rects[i + 1:]:
                self.assertFalse(a.intersects(b))

    def test_a_label_that_collides_stays_inside_its_own_element_if_it_fits(self):
        field, inner = Rect(4, 92, 164, 24), Rect(10, 92, 150, 24)
        spots = nb.layout_labels([_Target(field), _Target(inner)], [False, False], [(30, 20), (30, 20)])
        (x, y, w, _), first = spots[1], spots[0]
        self.assertEqual(y, first[1], "no baja")
        self.assertTrue(inner.x <= x and x + w <= inner.right and (x >= first[0] + 30 or x + w <= first[0]))
        icons = nb.layout_labels([_Target(Rect(70, 92, 30, 24))] * 2, [False, False], [(30, 20), (30, 20)])
        self.assertGreater(icons[1][1], icons[0][1], "no cabe al lado: baja")

    def test_hidden_numbers_are_not_drawn_but_keep_their_number(self):
        targets = [_Target(Rect(10, 10, 10, 10)), _Target(Rect(100, 10, 10, 10))]
        spots = nb.layout_labels(targets, [True, False], [(20, 16), (20, 16)])
        self.assertEqual(list(spots), [1])


class AboveTheMenus(unittest.TestCase):
    """Ventanas de verdad, fuera de la pantalla: entre dos "siempre encima" gana la última que llegó."""
    def test_a_menu_opened_later_does_not_cover_the_numbers(self):
        import tkinter as tk
        try:
            root = tk.Tk()
        except tk.TclError:
            self.skipTest("sin escritorio")
        self.addCleanup(root.destroy)
        root.withdraw()
        overlay = nb.NumberOverlay(mock.Mock(), lambda: root)
        bounds = Rect(-4000, -4000, 200, 100)
        overlay._show([], [], bounds)
        menu = tk.Toplevel(root)
        menu.overrideredirect(True)
        menu.attributes("-topmost", True)
        menu.geometry("150x80+-4000+-4000")

        def above(one, other):
            return root.tk.call("wm", "stackorder", one, "isabove", other)
        for hidden_first in (False, True):      # el seguimiento redibuja sin ocultar; tras un clic se oculta antes
            menu.lift()
            root.update()
            self.assertTrue(above(menu, overlay.window), "el menú no quedó encima: la prueba no prueba nada")
            if hidden_first:
                overlay._hide()
            overlay._show([], [], bounds)
            root.update()
            self.assertTrue(above(overlay.window, menu), hidden_first)


class ShowPattern(unittest.TestCase):
    """La palabra suelta "botones"/"botões" abre (o renueva) el modo; con un nombre detrás es otro comando."""

    def setUp(self):
        import re
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "patterns.txt")
        with open(path, encoding="utf-8") as fh:
            line = next(l for l in fh if l.startswith("buttons_show="))
        self.pattern = re.compile(line.split("=", 1)[1].strip(), re.I)

    def test_bare_word_and_phrases(self):
        for text in ("botones", "botões", "Botões", "mostrar botones", "mostrar botónes"):
            self.assertTrue(self.pattern.search(text), text)

    def test_with_a_name_it_is_not_show(self):
        for text in ("botón guardar", "botões salvar", "clicar botões", "cancelar"):
            self.assertFalse(self.pattern.search(text), text)


class _Element:
    """Elemento UIA falso: `invoke` es lo que hace su Invoke (None = no admite ningún patrón)."""
    def __init__(self, invoke=None, rect=(10, 10, 60, 30), answers_in=0):
        self.invoke, self.rect, self.answers_in = invoke, rect, answers_in
        self.CurrentIsOffscreen = False

    @property
    def CurrentBoundingRectangle(self):
        left, top, right, bottom = self.rect
        return mock.Mock(left=left, top=top, right=right, bottom=bottom)

    def GetCurrentPattern(self, pattern_id):
        time.sleep(self.answers_in)
        if self.invoke and pattern_id == nb._PATTERN_INVOKE:
            return mock.Mock(QueryInterface=lambda interface: mock.Mock(Invoke=self.invoke))
        return None


class Clicking(unittest.TestCase):
    WINDOW = 500

    def setUp(self):
        self.clicks, self.foreground, self.pointed, self.program, self.reachable = [], self.WINDOW, [], "explorer", True
        for name, value in (("start_com", lambda: None), ("physical_click", self.clicks.append), ("load_uia", lambda: (mock.MagicMock(), None)),
                            ("point_at", self.pointed.append), ("program_name", lambda hwnd: self.program),
                            ("within_reach", lambda point, window: self.reachable),
                            ("CLICK_PATTERN_TIMEOUT", 0.2), ("user32", mock.Mock(GetForegroundWindow=lambda: self.foreground))):
            patcher = mock.patch.object(nb, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def controller(self, element, is_content=False, ctype=nb.br.CHECKBOX):
        buttons = nb.NumberedButtons(mock.Mock(), lambda: None, log=lambda *a: None)
        self.addCleanup(buttons.hide)
        rect = nb.Rect.from_ltrb(10, 10, 60, 30)
        buttons.enumeration = mock.Mock(reload_button=None, targets=[mock.Mock(element=element, is_content=is_content, rect=rect, point=(35, 20), ctype=ctype, loose=-1)])
        buttons.covered, buttons.active, buttons._hwnd = [False], True, self.WINDOW
        return buttons

    def test_a_button_that_opens_a_dialog_is_not_clicked_twice(self):
        opened = []
        def invoke():
            opened.append(1)
            time.sleep(0.6)          # Invoke no vuelve mientras el diálogo está abierto
        self.assertTrue(self.controller(_Element(invoke)).click(1))
        self.assertEqual((len(opened), self.clicks), (1, []))

    def test_a_dialog_in_front_ends_the_wait(self):
        def invoke():
            self.foreground = 900    # el diálogo, delante; Invoke sigue sin volver
            time.sleep(1.5)
        started = time.time()
        with mock.patch.object(nb, "CLICK_PATTERN_TIMEOUT", 1.4):
            self.assertTrue(self.controller(_Element(invoke)).click(1))
        self.assertLess(time.time() - started, 0.9)
        self.assertEqual(self.clicks, [])

    def test_a_button_of_a_program_is_clicked_with_the_mouse_unless_something_covers_it(self):
        acted = []
        element = _Element(lambda: acted.append(1))
        self.assertTrue(self.controller(element, ctype=nb.br.BUTTON).click(1))
        self.assertEqual((acted, self.clicks), ([], [(35, 20)]))
        self.reachable = False
        self.assertTrue(self.controller(element, ctype=nb.br.BUTTON).click(1))
        self.assertEqual((acted, self.clicks), ([1], [(35, 20)]))

    def test_the_pointer_goes_along_with_the_click(self):
        acted = []
        self.assertTrue(self.controller(_Element(lambda: acted.append(1), rect=(10, 210, 60, 230))).click(1))
        self.assertEqual((acted, self.pointed, self.clicks), ([1], [(35, 220)], []))

    def test_office_is_clicked_with_the_mouse_except_split_buttons(self):
        acted, self.program = [], "EXCEL"
        element = _Element(lambda: acted.append(1))
        self.assertTrue(self.controller(element).click(1))
        self.assertEqual((acted, self.clicks), ([], [(35, 20)]))
        self.assertTrue(self.controller(element, ctype=nb.br.SPLITBUTTON).click(1))
        self.assertEqual((acted, self.clicks), ([1], [(35, 20)]))

    def test_a_button_that_closes_its_window_is_not_clicked_twice(self):
        def invoke():
            raise OSError("la ventana ya no existe")
        self.assertTrue(self.controller(_Element(invoke)).click(1))
        self.assertEqual(self.clicks, [])

    def test_a_program_that_answers_late_is_not_clicked_twice(self):
        acted = []
        self.assertTrue(self.controller(_Element(lambda: acted.append(1), answers_in=0.4)).click(1))
        time.sleep(0.5)          # el patrón llega cuando el clic físico ya se hizo
        self.assertEqual((self.clicks, acted), ([(35, 20)], []))

    def test_without_a_pattern_the_physical_click_is_used(self):
        self.assertTrue(self.controller(_Element()).click(1))
        self.assertEqual(self.clicks, [(35, 20)])

    def test_another_window_in_front_is_never_clicked(self):
        buttons = self.controller(_Element(), is_content=True)
        self.foreground = 900
        self.assertFalse(buttons.click(1))
        self.assertTrue(buttons.window_changed)
        self.assertEqual(self.clicks, [])

    def test_the_click_follows_an_element_that_moved(self):
        self.assertTrue(self.controller(_Element(rect=(10, 210, 60, 230)), is_content=True).click(1))
        self.assertEqual(self.clicks, [(35, 220)])

    def test_the_numbers_do_not_expire_in_the_middle_of_a_click(self):
        buttons = self.controller(_Element())
        buttons._restart_timer()
        buttons.click(1)
        self.assertIsNone(buttons._timer)

    def test_a_number_that_does_not_exist_keeps_the_time_limit(self):
        buttons = self.controller(_Element())
        self.assertFalse(buttons.click(7))
        self.assertIsNotNone(buttons._timer)

    def test_a_number_said_before_these_numbers_is_not_clicked(self):
        buttons = self.controller(_Element())
        buttons.numbered_at = 1000.0
        self.assertFalse(buttons.click(1, said_at=999.0))
        self.assertEqual(self.clicks, [])
        self.assertTrue(buttons.click(1, said_at=1001.0))

    def test_a_click_that_windows_refuses_is_reported(self):
        nb.user32.SendInput = lambda *a: 0
        nb.user32.GetSystemMetrics = lambda index: 1000
        with self.assertRaises(OSError):
            nb._send_mouse((10, 10), 0)


class SlowPages(unittest.TestCase):
    """La búsqueda terminó, pero las comprobaciones previas no caben en el tiempo: tiene que haber números."""
    def test_numbers_are_shown_without_the_checks(self):
        found = nb.Enumeration()
        found.targets = ["uno", "dos"]
        def enumerate_targets(hwnd, area, show_close_tab, on_found, quick):
            on_found(found)
            time.sleep(1)
        with mock.patch.object(nb, "enumerate_targets", enumerate_targets), mock.patch.object(nb, "ENUM_TIMEOUT", 0.1):
            result, why = nb.collect_targets(12345)
        self.assertEqual((result.targets, why), (["uno", "dos"], ""))


class RemadeLists(unittest.TestCase):
    """"Actualizar" en un correo web rehace las filas en el mismo sitio: lo nuevo no está "encima" de lo viejo."""
    def check(self, exists, strip=False):
        class Row:
            @property
            def CurrentControlType(self):
                if not exists:
                    raise OSError("el elemento ya no existe")
                return br.LISTITEM
        result = nb.Enumeration()
        result.targets = [mock.Mock(is_content=True, element=Row(), layer=-1, point=(10, 10 + i)) for i in range(4)]
        covered = [False, False, False, True]
        answers = iter(["OK", "OK", "COVERED"])
        precise = mock.Mock(island=False, last="", classify=lambda *a: next(answers))
        with mock.patch.object(nb, "load_uia", lambda: (None, None)), mock.patch.object(nb, "PrecisePoint", lambda *a: precise), \
                mock.patch.object(nb, "user32", mock.Mock(WindowFromPoint=lambda p: 0)), mock.patch.object(nb, "strip_at", lambda point, main: strip):
            nb.check_points(result, 1, covered, lambda: True, log=lambda *a: None)
        return covered

    def test_a_remade_row_keeps_its_number(self):
        self.assertEqual(self.check(exists=False), [False, False, False, True])

    def test_the_strip_with_the_address_of_a_link_does_not_take_numbers(self):
        self.assertEqual(self.check(exists=True, strip=True), [False, False, False, True])

    def test_a_covered_row_loses_it(self):
        self.assertEqual(self.check(exists=True), [False, False, True, True])


class DeepPages(unittest.TestCase):
    """Word en internet: el botón está 41 niveles por debajo de la ventana, y el punto responde a veces la raíz de la
    página, 32 niveles por encima. Con un tope de 30 eso pasaba por "otra cosa lo tapa" y el botón perdía el número."""
    def test_a_distant_ancestor_does_not_cover_the_button(self):
        parents = {f"n{i}": f"n{i - 1}" for i in range(1, 42)}
        parents.update(icono="n41", vecino="n20", bucle="bucle")
        uia = mock.Mock(CompareElements=lambda a, b: a == b)
        uia.RawViewWalker.GetParentElement = parents.get
        precise = nb.PrecisePoint(uia, 0)
        for hit, element, expected in (("n9", "n41", "ROUGH"), ("n0", "n41", "ROUGH"), ("icono", "n41", "OK"), ("icono", "n5", "OK"),
                                       ("vecino", "n41", "COVERED"), ("bucle", "n41", "COVERED"), (None, "n41", "ERROR")):
            self.assertEqual(precise._classify_uia(hit, element), expected, (hit, element))


class OldChecks(unittest.TestCase):
    """La comprobación de la página anterior termina cuando ya se numeró otra ventana."""
    def test_it_does_not_redraw_the_old_numbers(self):
        def page(content):
            result = nb.Enumeration()
            result.targets = [mock.Mock(is_content=content, rect=nb.Rect(0, 0, 10, 10))]
            return result, ""
        release, finished = threading.Event(), threading.Event()
        def check_points(result, hwnd, covered, current, log):
            release.wait(2)
            finished.set()
            return True
        buttons = nb.NumberedButtons(mock.Mock(), lambda: None, log=lambda *a: None)
        self.addCleanup(buttons.hide)
        buttons.overlay = mock.Mock()
        with mock.patch.object(nb, "check_points", check_points), mock.patch.object(nb, "class_name", lambda hwnd: ""), \
                mock.patch.object(nb, "monitor_rect", lambda hwnd: None):
            with mock.patch.object(nb, "collect_targets", lambda hwnd, quick=False: page(True)):
                buttons.show()
            with mock.patch.object(nb, "collect_targets", lambda hwnd, quick=False: page(False)):
                buttons.show()          # un diálogo nativo: no lanza comprobación propia
            release.set()
            self.assertTrue(finished.wait(2))
            time.sleep(0.05)
        buttons.overlay.redraw.assert_not_called()


class PassingStrip(unittest.TestCase):
    def test_the_click_waits_until_the_strip_moves_away(self):
        sent, strip = [], iter([True, True, False])
        with mock.patch.object(nb, "_send_mouse", lambda point, flag: sent.append(flag)), mock.patch.object(nb, "user32", mock.Mock()), \
                mock.patch.object(nb, "strip_at", lambda point, main: next(strip) or sent.append("libre")):
            nb.physical_click((10, 10))
        self.assertEqual(sent, [0, "libre", nb._MOUSEEVENTF_LEFTDOWN, nb._MOUSEEVENTF_LEFTUP])

    def test_a_strip_that_never_leaves_does_not_block_the_voice(self):
        started = time.time()
        with mock.patch.object(nb, "_send_mouse", lambda point, flag: None), mock.patch.object(nb, "user32", mock.Mock()), \
                mock.patch.object(nb, "strip_at", lambda point, main: True), mock.patch.object(nb, "STRIP_WAIT", 0.1):
            nb.physical_click((10, 10))
        self.assertLess(time.time() - started, 0.6)


class Reach(unittest.TestCase):
    def test_the_point_has_to_belong_to_the_window_of_the_button(self):
        main, menu, notice = 500, 600, 900
        button, option = mock.Mock(is_content=False, ctype=nb.br.BUTTON, window=None), mock.Mock(is_content=False, ctype=nb.br.MENUITEM, window=menu)
        for root, target, expected in ((main, button, True), (menu, button, False), (notice, button, False), (None, button, False),
                                       (menu, option, True), (main, option, False), (notice, option, False)):
            with mock.patch.object(nb, "user32", mock.Mock(WindowFromPoint=lambda p: root, GetAncestor=lambda h, flag: h)), \
                    mock.patch.object(nb, "program_name", lambda hwnd: "programa"), mock.patch.object(nb, "loose_windows", lambda hwnd: [notice, menu]):
                self.assertEqual(nb.mouse_first(target, (1, 1), main), expected, (root, target.ctype))


class _Node:
    """Nodo de un árbol UIA falso. `rect` = (izquierda, arriba, derecha, abajo)."""
    CachedIsEnabled, CachedIsOffscreen, CachedProcessId = True, False, 1

    def __init__(self, ctype, name="", rect=(0, 0, 1000, 800), children=(), focusable=None, window=None, automation_id=""):
        self.CachedControlType, self.CachedName, self.rect, self.children = ctype, name, rect, list(children)
        self.CachedIsKeyboardFocusable = ctype in nb.br.INTERACTIVE_TYPES if focusable is None else focusable
        self.CurrentAutomationId, self.properties = automation_id, {nb._P_WINDOW: window}
        self.CurrentIsOffscreen = False
        for child, following in zip(self.children, self.children[1:] + [None]):
            child.following = following

    @property
    def CachedBoundingRectangle(self):
        return mock.Mock(**dict(zip(("left", "top", "right", "bottom"), self.rect)))
    CurrentBoundingRectangle = CachedBoundingRectangle

    def GetCachedPropertyValue(self, prop):
        return self.properties.get(prop)


class Enumerating(unittest.TestCase):
    """La búsqueda entera sobre árboles falsos: qué se queda con número."""
    MAIN, MENU = 500, 600
    B = nb.br

    def names(self, root, loose=None, classes=None):
        loose = loose or {}
        roots = {self.MAIN: root, **loose}
        walker = mock.Mock(GetFirstChildElementBuildCache=lambda el, cache: el.children[0] if el.children else None,
                           GetNextSiblingElementBuildCache=lambda el, cache: el.following)
        uia = mock.Mock(RawViewWalker=walker, ElementFromHandleBuildCache=lambda hwnd, cache: roots[hwnd])
        with mock.patch.multiple(nb, load_uia=lambda: (None, uia), render_windows=lambda hwnd, *a: [], behind_taskbar=lambda x, y: False,
                                 loose_windows=lambda hwnd: list(loose), class_name=lambda hwnd: (classes or {}).get(hwnd, ""),
                                 window_rect=lambda hwnd: nb.Rect.from_ltrb(*roots[hwnd].rect)):
            self.result = nb.enumerate_targets(self.MAIN, nb.Rect(0, 0, 1000, 800))
        return [target.element.CachedName for target in self.result.targets]

    def test_an_open_menu_takes_the_place_of_what_it_covers(self):
        B = self.B
        def menu():
            return _Node(B.MENU, "", (100, 100, 300, 300), [_Node(50011, "Copiar", (100, 100, 300, 130)), _Node(50011, "Pegar", (100, 130, 300, 160))],
                         window=self.MENU)
        bar = [_Node(B.BUTTON, "Negrita", (110, 105, 140, 125)), _Node(B.BUTTON, "Zoom", (700, 105, 740, 125))]
        # la ventana del menú también cuelga de la principal: se mira una sola vez
        names = self.names(_Node(B.WINDOW, children=[_Node(B.TOOLBAR, children=bar), menu()]), {self.MENU: menu()})
        self.assertEqual(sorted(names), ["Copiar", "Pegar", "Zoom"])
        self.assertEqual(self.result.loose_rects, [nb.Rect(100, 100, 200, 200)])

    def test_a_menu_that_sticks_out_of_the_window_keeps_all_its_numbers(self):
        menu = _Node(self.B.MENU, "", (900, 700, 1200, 1000), [_Node(50011, "Abrir", (900, 900, 1200, 930))], window=self.MENU)
        self.assertEqual(self.names(_Node(self.B.WINDOW), {self.MENU: menu}), ["Abrir"])

    def test_a_menu_whose_window_comes_empty(self):
        B = self.B
        submenu = _Node(B.MENUITEM, "Negrita", (440, 60, 600, 80))
        options = [_Node(B.MENUITEM, "Texto", (200, 47, 430, 67), [submenu]), _Node(B.MENUITEM, "Celdas", (200, 69, 430, 89))]
        bar = _Node(B.MENUBAR, "", (0, 23, 1000, 43), [_Node(B.MENUITEM, "Formato", (197, 23, 260, 43), options)])
        tools = _Node(B.TOOLBAR, "", (0, 46, 1000, 86), [_Node(B.BUTTON, "Tapado", (260, 50, 290, 85)), _Node(B.BUTTON, "Libre", (700, 50, 730, 85))])
        loose = {601: _Node(B.WINDOW, "", (431, 45, 700, 200)), self.MENU: _Node(B.WINDOW, "", (197, 45, 431, 600))}
        self.assertEqual(sorted(self.names(_Node(B.WINDOW, children=[bar, tools]), loose)), ["Celdas", "Formato", "Libre", "Negrita", "Texto"])
        self.assertEqual({t.element.CachedName: t.window for t in self.result.targets},
                         {"Celdas": self.MENU, "Formato": None, "Libre": None, "Negrita": 601, "Texto": self.MENU})

    def test_an_old_dotnet_menu_says_its_options_are_off_screen(self):
        B = self.B
        def option(name, top, offscreen, rect=None, children=()):
            node = _Node(B.MENUITEM, name, rect or (424, top, 589, top + 22), children)
            node.CachedIsOffscreen = offscreen
            return node
        closed = option("Oculta", 0, True, (0, 0, 0, 0))
        file_menu = _Node(B.MENUITEM, "Archivo", (424, 199, 485, 219),
                          [option("Abrir", 220, False), option("Guardar", 242, True), option("Salir", 264, True, None, [closed])])
        bar = _Node(B.MENUBAR, "", (400, 199, 1000, 219), [file_menu])
        loose = {601: _Node(B.WINDOW, "", (424, 242, 589, 264)), self.MENU: _Node(B.WINDOW, "", (424, 218, 590, 310))}
        self.assertEqual(sorted(self.names(_Node(B.WINDOW, children=[bar]), loose)), ["Abrir", "Archivo", "Guardar", "Salir"])
        self.assertEqual({t.window for t in self.result.targets if t.element.CachedName != "Archivo"}, {self.MENU}, "el aviso no se queda con la opción que tapa")

    def test_a_menu_whose_frame_gives_the_wrong_place(self):
        B = self.B
        frame = _Node(B.PANE, "", (0, -6, 990, 90), [_Node(B.MENUITEM, "Nombre", (360, 140, 600, 170))])
        self.assertEqual(self.names(_Node(B.WINDOW), {self.MENU: _Node(B.WINDOW, "", (353, 131, 620, 400), [frame])}), ["Nombre"])

    def test_the_wrapper_of_a_field_leaves_the_number_to_the_field(self):
        B = self.B
        wrapper = _Node(B.CUSTOM, "Nombre de celda", (4, 127, 148, 151), [_Node(B.EDIT, "Celda", (4, 127, 148, 151))], focusable=True)
        self.assertEqual(self.names(_Node(B.WINDOW, children=[wrapper])), ["Celda"])

    def test_with_more_than_99_the_rows_keep_their_number(self):
        B = self.B
        rows = [_Node(B.DATAITEM, f"correo {i}", (300, 10 * i, 900, 10 * i + 9), focusable=True, children=[
                    _Node(B.CHECKBOX, f"marcar {i}", (300, 10 * i, 309, 10 * i + 9)), _Node(B.BUTTON, f"estrella {i}", (320, 10 * i, 329, 10 * i + 9)),
                    _Node(B.BUTTON, f"etiqueta {i}", (340, 10 * i, 349, 10 * i + 9))]) for i in range(50)]
        folders = [_Node(B.BUTTON, f"carpeta {i}", (10, 20 * i, 200, 20 * i + 15)) for i in range(20)]
        tabs = [_Node(B.TABITEM, f"pestaña {i}", (50 * i, 700, 50 * i + 40, 720)) for i in range(18)]
        names = self.names(_Node(B.WINDOW, children=tabs + [_Node(B.DOCUMENT, children=[_Node(B.LIST, children=rows), _Node(B.LIST, children=folders)])]))
        self.assertEqual(len(names), 99)
        count = lambda word: sum(name.startswith(word) for name in names)
        self.assertEqual([count(w) for w in ("correo", "carpeta", "pestaña", "estrella", "etiqueta")], [50, 20, 18, 0, 0])
        self.assertEqual(count("marcar"), 11, "lo que sobra es para las casillas")

    def test_with_room_for_everybody_nothing_changes(self):
        B = self.B
        row = _Node(B.DATAITEM, "correo", (300, 10, 900, 40), focusable=True, children=[_Node(B.CHECKBOX, "marcar", (300, 10, 320, 40)),
                                                                                       _Node(B.BUTTON, "estrella", (340, 10, 360, 40))])
        self.assertEqual(self.names(_Node(B.WINDOW, children=[_Node(B.DOCUMENT, children=[row])])), ["correo", "marcar", "estrella"])

    def test_a_column_where_nobody_can_type_gets_no_number(self):
        B = self.B
        columns = [_Node(B.EDIT, "Nombre", (300, 10, 500, 40), focusable=True), _Node(B.EDIT, "Fecha", (520, 10, 700, 40), focusable=False)]
        file = _Node(B.LISTITEM, "informe.pdf", (300, 10, 900, 40), focusable=True, children=columns)
        self.assertEqual(self.names(_Node(B.WINDOW, children=[_Node(B.LIST, children=[file])])), ["informe.pdf", "Nombre"])

    def test_excel_numbers_the_ribbon_and_the_sheet_tabs(self):
        B, sheet = self.B, 701
        cells = [_Node(B.DATAITEM, f"A{i}", (10, 100 + 10 * i, 90, 109 + 10 * i), focusable=True) for i in range(30)]
        book = _Node(B.PANE, window=sheet, children=[_Node(B.DATAGRID, children=cells), _Node(B.TABITEM, "Hoja1", (10, 700, 60, 720))])
        ribbon = _Node(B.TOOLBAR, children=[_Node(B.BUTTON, "Negrita", (10, 60, 40, 80))])
        self.assertEqual(self.names(_Node(B.WINDOW, children=[ribbon, book]), classes={sheet: "EXCEL7"}), ["Negrita", "Hoja1"])

    def test_the_text_of_word_is_one_number(self):
        B, page = self.B, 702
        text = _Node(B.EDIT, "Página 1", (200, 100, 800, 700), window=page, automation_id="UIA_AutomationId_Word_Content_1",
                     children=[_Node(B.HYPERLINK, "un enlace", (210, 110, 300, 120)), _Node(B.IMAGE, "foto", (210, 200, 300, 300), focusable=True)])
        ribbon = _Node(B.TOOLBAR, children=[_Node(B.BUTTON, "Negrita", (10, 60, 40, 80))])
        self.assertEqual(self.names(_Node(B.WINDOW, children=[ribbon, text]), classes={page: "_WwG"}), ["Página 1", "Negrita"])


class Completing(unittest.TestCase):
    """La pantalla sigue cambiando después de numerar. `screen` es lo que ve cada lectura."""
    PAGE = 700

    def setUp(self):
        self.screen, self.cut, self.front, self.title, self.hint, self.reads = [], False, self.PAGE, "Correo", "", 0
        self.drawn = []
        overlay = mock.Mock()
        overlay.show = lambda targets, hidden, bounds: self.drawn.append([None if gone else t.point for t, gone in zip(targets, hidden)])
        reload_button = mock.Mock(GetCurrentPropertyValue=lambda prop: self.hint)

        def collect_targets(hwnd, quick=False):
            self.reads += 1
            result = nb.Enumeration()
            result.targets = [mock.Mock(point=p, rect=nb.Rect(p[0], p[1], 40, 20), is_content=False) for p in self.screen]
            result.points, result.cut, result.reload_button = list(self.screen), self.cut, reload_button
            return (result, "") if result.targets else (None, "nada")

        user32 = mock.Mock(GetForegroundWindow=lambda: self.front)
        for name, value in (("collect_targets", collect_targets), ("user32", user32), ("class_name", lambda hwnd: ""), ("monitor_rect", lambda hwnd: None),
                            ("window_title", lambda hwnd: self.title), ("_in_time", lambda work, seconds, default=None: work()), ("RENEW_WAIT", 0.02), ("OLD_PAGE_CAP", 0.3), ("FOLLOW_PAUSE", 0.03),
                            ("FOLLOW_SETTLE", 0), ("FOLLOW_CAP", 1.0), ("FOLLOW_LOADING_CAP", 0.6)):
            patcher = mock.patch.object(nb, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.loaded = []
        self.buttons = nb.NumberedButtons(mock.Mock(), lambda: None, log=lambda *a: None, on_page_loaded=self.loaded.append)
        self.buttons.overlay = overlay
        self.addCleanup(self.buttons.hide)

    def row(self, count, y=100):
        return [(60 * i, y) for i in range(count)]

    def wait(self, condition, seconds=2):
        limit = time.time() + seconds
        while time.time() < limit and not condition():
            time.sleep(0.01)
        return condition()

    def test_the_rest_of_a_page_gets_numbers_without_moving_the_others(self):
        self.screen = self.row(4)
        self.assertEqual(self.buttons.show(), 4)
        since = self.buttons.numbered_at
        self.screen = self.row(2, y=300) + self.row(4)
        self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
        self.assertEqual(self.drawn[1], self.row(4) + self.row(2, y=300))
        self.assertEqual(self.buttons.numbered_at, since, "los números ya leídos siguen valiendo")

    def test_a_quiet_screen_is_read_twice_and_never_redrawn(self):
        self.screen = self.row(5)
        self.buttons.show()
        self.assertTrue(self.wait(lambda: self.reads == 3))
        time.sleep(0.15)
        self.assertEqual((self.reads, len(self.drawn)), (3, 1))

    def test_what_arrives_after_two_equal_readings_gets_numbers_too(self):
        self.screen = self.row(4)
        with mock.patch.object(nb, "FOLLOW_SETTLE", 0.5):
            self.buttons.show()
            self.assertTrue(self.wait(lambda: self.reads >= 4))
            self.screen = self.row(9)
            self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
            self.assertEqual(self.drawn[1], self.row(9))
            time.sleep(0.8)
            before = self.reads
            time.sleep(0.15)
            self.assertEqual(self.reads, before, "ya está quieta: no se lee más")

    def test_numbering_again_during_a_reading_is_not_an_error(self):
        """Se dice "botones" otra vez mientras el seguimiento lee: los números vacantes ya son los de la otra numeración."""
        said, again, collect = [], [], nb.collect_targets
        self.buttons.log = said.append

        def collect_and_renumber(hwnd, quick=False):
            answer = collect(hwnd, quick)
            if not quick and self.drawn and not again:
                again.append(True)
                self.screen = self.row(2, y=500)
                self.buttons.show()
            return answer
        self.screen = self.row(6)
        with mock.patch.object(nb, "collect_targets", collect_and_renumber):
            self.buttons.show()
            self.screen = self.row(7)
            self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
            time.sleep(0.2)
        self.assertEqual([line for line in said if "error" in line], [])
        self.assertEqual(self.drawn[-1], self.row(2, y=500))

    def test_another_window_or_title_wakes_it_up(self):
        self.screen = self.row(5)
        self.buttons.show()
        self.assertTrue(self.wait(lambda: self.reads == 3))
        time.sleep(0.1)
        self.screen, self.title = self.row(3, y=400), "Otra página"
        self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
        self.assertEqual(self.drawn[1], self.row(3, y=400))
        time.sleep(0.15)
        self.screen, self.front = self.row(2, y=700), self.PAGE + 1      # un diálogo delante
        self.assertTrue(self.wait(lambda: len(self.drawn) == 3))
        self.assertEqual(self.drawn[2], self.row(2, y=700))

    def test_a_title_that_keeps_changing_does_not_redraw_forever(self):
        self.screen = self.row(5)
        with mock.patch.object(nb, "FOLLOW_PAUSE", 0.002):
            self.buttons.show()
            limit = time.time() + 1
            while time.time() < limit:
                self.title = str(time.time())
                self.screen = self.row(5, y=100 + 10 * (self.reads % 50))
                time.sleep(0.001)
        self.assertLessEqual(len(self.drawn), 1 + nb.FOLLOW_REDRAWS_TOTAL)

    def test_an_element_that_left_is_not_clicked(self):
        self.screen = self.row(5)
        self.buttons.show()
        self.screen = self.row(5)[:2] + self.row(5)[3:]
        self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
        self.assertIsNone(self.drawn[1][2])
        self.assertFalse(self.buttons.click(3))

    def test_a_menu_that_opens_later_takes_the_number_of_what_it_covers(self):
        def shown(i, point):
            element = mock.Mock(CurrentIsOffscreen=False, CurrentBoundingRectangle=mock.Mock(left=point[0], top=point[1], right=point[0] + 9, bottom=point[1] + 9))
            return mock.Mock(element=element, point=point, rect=nb.Rect(point[0], point[1], 9, 9))
        before, after = nb.Enumeration(), nb.Enumeration()
        before.targets = [shown(i, (10 * i, 100)) for i in range(99)]
        after.targets = before.targets[2:] + [mock.Mock(point=(5, 300)), mock.Mock(point=(5, 340))]      # las dos opciones del menú
        after.loose_rects = [nb.Rect(0, 90, 15, 300)]
        _, vacant = nb.with_stable_numbers(before, [False] * 99, after)
        self.assertEqual([i for i, gone in enumerate(vacant) if gone], [0, 1])

    def test_a_reading_cut_short_proves_nothing(self):
        self.screen = self.row(5)
        self.buttons.show()
        self.screen, self.cut = self.row(2), True
        self.assertTrue(self.wait(lambda: self.reads == 4))
        time.sleep(0.1)
        self.assertEqual(len(self.drawn), 1)

    def test_a_first_reading_cut_short_is_completed_when_the_program_answers(self):
        self.screen, self.cut = self.row(2), True          # el PC va cargado: el diálogo recién abierto casi no contesta
        self.buttons.show()
        self.assertTrue(self.wait(lambda: self.reads >= 7))
        self.screen, self.cut = self.row(9), False
        self.assertTrue(self.wait(lambda: len(self.drawn) == 2))
        self.assertEqual(self.drawn[1], self.row(9))

    def test_something_that_never_stops_moving_is_left_alone(self):
        self.screen = self.row(5)
        with mock.patch.object(nb, "with_stable_numbers", lambda shown, vacant, result: (result, vacant)):
            self.buttons.show()
            limit = time.time() + 1
            while time.time() < limit and self.reads < 30:
                self.screen = self.row(5, y=100 + 10 * self.reads)
                time.sleep(0.005)
        self.assertLessEqual(len(self.drawn), 1 + nb.FOLLOW_REDRAWS)

    def test_closing_stops_it(self):
        self.screen = self.row(4)
        self.buttons.show()
        self.buttons.hide()
        self.screen = self.row(6)
        time.sleep(0.15)
        self.assertEqual(len(self.drawn), 1)

    def test_the_old_page_is_not_numbered_after_a_click(self):
        self.screen = self.row(4)
        self.buttons.show()
        self.buttons._title_before, self.hint = self.title, "Detener la carga de esta página"
        def arrives():
            time.sleep(0.12)
            self.screen, self.title, self.hint = self.row(6, y=500), "Mensaje", ""
        threading.Thread(target=arrives, daemon=True).start()
        self.assertEqual(self.buttons.renew_after_click(), 6)
        self.assertFalse(self.buttons.page_loading)

    def test_a_slow_site_is_numbered_when_it_arrives(self):
        self.screen = self.row(4)
        self.buttons.show()
        self.buttons._title_before, self.hint = self.title, "Stop loading this page"
        self.assertEqual(self.buttons.renew_after_click(), 4)
        self.assertTrue(self.buttons.page_loading)
        self.screen, self.title, self.hint = self.row(6, y=500), "Mensaje", ""
        self.assertTrue(self.wait(lambda: self.loaded))
        self.assertEqual((self.loaded, self.drawn[-1]), ([True], self.row(6, y=500)))

    def test_a_site_that_never_answers_is_reported(self):
        self.screen = self.row(4)
        self.buttons.show()
        self.buttons._title_before, self.hint = self.title, "Parar de carregar esta página"
        self.buttons.renew_after_click()
        self.assertTrue(self.wait(lambda: self.loaded))
        self.assertEqual(self.loaded, [False])
        self.screen, self.title, self.hint = self.row(6, y=500), "Mensaje", ""      # al final sí respondió
        self.assertTrue(self.wait(lambda: len(self.loaded) == 2))
        self.assertEqual((self.loaded, self.drawn[-1]), ([False, True], self.row(6, y=500)))


class EveryNumber(unittest.TestCase):
    TENS = {"es": "treinta cuarenta cincuenta sesenta setenta ochenta noventa", "pt": "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa"}
    UNITS = {"es": "uno dos tres cuatro cinco seis siete ocho nueve", "pt": "um dois três quatro cinco seis sete oito nove"}

    def test_tens_and_units(self):
        for lang, joint, first in (("es", "y", 30), ("pt", "e", 20)):
            for i, ten in enumerate(self.TENS[lang].split()):
                for unit, word in enumerate(self.UNITS[lang].split(), 1):
                    with self.subTest(f"{ten} {joint} {word}"):
                        self.assertEqual(nb.spoken_number(f"{ten} {joint} {word}"), first + 10 * i + unit)
        self.assertEqual(nb.spoken_number("catorze"), 14)


if __name__ == "__main__":
    unittest.main()
