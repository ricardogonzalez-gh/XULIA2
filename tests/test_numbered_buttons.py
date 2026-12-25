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

    def test_hidden_numbers_are_not_drawn_but_keep_their_number(self):
        targets = [_Target(Rect(10, 10, 10, 10)), _Target(Rect(100, 10, 10, 10))]
        spots = nb.layout_labels(targets, [True, False], [(20, 16), (20, 16)])
        self.assertEqual(list(spots), [1])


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
        self.clicks, self.foreground = [], self.WINDOW
        for name, value in (("start_com", lambda: None), ("physical_click", self.clicks.append), ("load_uia", lambda: (mock.MagicMock(), None)),
                            ("CLICK_PATTERN_TIMEOUT", 0.2), ("user32", mock.Mock(GetForegroundWindow=lambda: self.foreground))):
            patcher = mock.patch.object(nb, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def controller(self, element, is_content=False):
        buttons = nb.NumberedButtons(mock.Mock(), lambda: None, log=lambda *a: None)
        self.addCleanup(buttons.hide)
        rect = nb.Rect.from_ltrb(10, 10, 60, 30)
        buttons.enumeration = mock.Mock(reload_button=None, targets=[mock.Mock(element=element, is_content=is_content, rect=rect, point=(35, 20))])
        buttons.covered, buttons.active, buttons._hwnd = [False], True, self.WINDOW
        return buttons

    def test_a_button_that_opens_a_dialog_is_not_clicked_twice(self):
        opened = []
        def invoke():
            opened.append(1)
            time.sleep(0.6)          # Invoke no vuelve mientras el diálogo está abierto
        self.assertTrue(self.controller(_Element(invoke)).click(1))
        self.assertEqual((len(opened), self.clicks), (1, []))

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
    def check(self, exists):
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
                mock.patch.object(nb, "user32", mock.Mock(WindowFromPoint=lambda p: 0)):
            nb.check_points(result, 1, covered, lambda: True, log=lambda *a: None)
        return covered

    def test_a_remade_row_keeps_its_number(self):
        self.assertEqual(self.check(exists=False), [False, False, False, True])

    def test_a_covered_row_loses_it(self):
        self.assertEqual(self.check(exists=True), [False, False, True, True])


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
                            ("FOLLOW_CAP", 1.0), ("FOLLOW_LOADING_CAP", 0.6)):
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

    def test_a_reading_cut_short_proves_nothing(self):
        self.screen = self.row(5)
        self.buttons.show()
        self.screen, self.cut = self.row(2), True
        self.assertTrue(self.wait(lambda: self.reads == 4))
        time.sleep(0.1)
        self.assertEqual(len(self.drawn), 1)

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
