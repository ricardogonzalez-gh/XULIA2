"""«Cancelar» con un menú abierto: que lo cierre con sus submenús, y que sin menú no pulse Escape nunca.

    python -m unittest tests.test_open_menu      (desde la raíz del repositorio)
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.dont_write_bytecode = True
import buttons_rules as br  # noqa: E402
import open_menu  # noqa: E402
import xulia2  # noqa: E402
from tests.test_everyday import assistant  # noqa: E402

WINDOW = 7


class Program:
    """Un programa de mentira. `levels`: los menús abiertos, uno dentro de otro; cada Escape cierra el último."""
    def __init__(self, levels=0, bar=False, stuck=False, others=()):
        self.levels, self.bar, self.stuck, self.others, self.pressed, self.outside = levels, bar, stuck, list(others), [], 0

    def press(self, key):
        self.pressed.append(key)
        if self.stuck:
            return
        if self.levels:
            self.levels -= 1
        elif self.bar:
            self.bar = False
        else:
            self.outside += 1       # le llegó al documento

    def menus(self):
        return [100 + level for level in range(self.levels)]


class Closing(unittest.TestCase):
    def close(self, program, classic=False, focus_inside=False, name="programa"):
        def start(this, window):
            self.assertEqual(window, WINDOW)
        focus = mock.Mock(GetFocusedElement=lambda: focus_inside)
        with mock.patch.object(open_menu, "CLOSING_SECONDS", 0.05), \
                mock.patch.object(open_menu, "_classic", lambda window: classic and bool(program.levels or program.bar)), \
                mock.patch.object(open_menu.nb, "loose_windows", lambda window: program.menus() + program.others), \
                mock.patch.object(open_menu.nb, "class_name", lambda window: open_menu.CLASSIC if window >= 100 else "aviso"), \
                mock.patch.object(open_menu.nb, "program_name", lambda window: name), \
                mock.patch.multiple(open_menu._Drawn, __init__=start, windows=lambda this: program.menus(), around=lambda this, element: element, _uia=focus, create=True):
            return open_menu.close(program.press, WINDOW)

    def test_a_menu_and_its_submenus(self):
        for classic in (True, False):
            for levels in (1, 2, 3):
                program = Program(levels)
                self.assertTrue(self.close(program, classic))
                self.assertEqual((program.pressed, program.outside), (["esc"] * levels, 0), (classic, levels))

    def test_the_menu_bar_that_keeps_waiting(self):
        program = Program(1, bar=True)
        self.assertTrue(self.close(program, classic=True))
        self.assertEqual((program.pressed, program.outside, program.bar), (["esc"] * 2, 0, False))

    def test_without_a_menu_nothing_is_pressed(self):
        for others in ((), (1, 2)):
            program = Program(others=others)
            self.assertFalse(self.close(program))
            self.assertEqual(program.pressed, [])

    def test_a_program_that_does_not_answer_is_not_flooded(self):
        for classic, most in ((True, 3), (False, 1)):
            program = Program(2, stuck=True)
            self.assertTrue(self.close(program, classic))
            self.assertLessEqual(len(program.pressed), most)

    def test_the_one_inside_a_web_page_and_the_start_menu(self):
        for more in ({"focus_inside": True}, {"name": "StartMenuExperienceHost"}, {"name": "SearchHost"}):
            program = Program()
            self.assertTrue(self.close(program, **more))
            self.assertEqual(program.pressed, ["esc"], more)

    def test_if_it_cannot_look_it_presses_nothing(self):
        program = Program()
        with mock.patch.object(open_menu, "_classic", return_value=False), mock.patch.object(open_menu.nb, "program_name", return_value="x"), \
                mock.patch.object(open_menu, "_Drawn", side_effect=OSError("colgado")), contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(open_menu.close(program.press, WINDOW))
        self.assertEqual(program.pressed, [])


class Around(unittest.TestCase):
    """Dónde está el foco: solo cuenta un menú que quede por debajo del documento."""
    def inside(self, *kinds):
        """`kinds`: el elemento con el foco y los que lo contienen, de dentro afuera."""
        chain = [mock.Mock(CurrentControlType=kind) for kind in kinds]
        drawn = object.__new__(open_menu._Drawn)
        drawn._uia = mock.Mock()
        drawn._uia.ControlViewWalker.GetParentElement = lambda element: (chain[1:] + [None])[chain.index(element)]
        return drawn.around(chain[0] if chain else None)

    def test_around(self):
        edit = 50004
        self.assertTrue(self.inside(br.MENUITEM, br.MENU, br.DOCUMENT))
        self.assertTrue(self.inside(br.MENUITEM, br.GROUP, br.MENU))
        self.assertFalse(self.inside(edit, br.GROUP, br.DOCUMENT, br.MENU))
        self.assertFalse(self.inside(br.MENUITEM, br.MENUBAR, br.WINDOW), "la barra de menús, sin nada desplegado")
        self.assertFalse(self.inside(edit, br.WINDOW))
        self.assertFalse(self.inside())


class LooseWindows(unittest.TestCase):
    def test_a_window_with_a_title_bar_is_not_a_menu(self):
        """La barra de título tiene dentro un "menú del sistema", aunque nadie lo haya abierto."""
        styles = {1: 0x80000000, 2: 0x80C80000, 3: 0x14CF0000, 4: 0x80800000}   # menú, cuadro, ventana, menú con borde
        drawn = object.__new__(open_menu._Drawn)
        drawn._window, drawn._uc, drawn._uia, drawn._option = WINDOW, mock.Mock(), mock.Mock(), None
        with mock.patch.object(open_menu.nb, "loose_windows", lambda window: list(styles)), \
                mock.patch.object(open_menu.nb, "user32", mock.Mock(GetWindowLongW=lambda window, which: styles[window])):
            self.assertEqual(drawn.windows(), [1, 4])


class Saying(unittest.TestCase):
    def cancel(self, closed, dragging=False, language="pt-BR"):
        who, order = assistant(language), []
        who._mouse_held, who._update_tray_icon = dragging, mock.Mock()
        who._release_inputs = lambda: order.append("soltar")
        with mock.patch.object(xulia2.open_menu, "close", lambda press: order.append("menú") or closed), mock.patch.object(xulia2, "pyautogui") as keys, \
                contextlib.redirect_stdout(io.StringIO()):
            keys.press = order.append
            who._handle_command("cancelar")
        self.assertEqual(who._panel_last[2], "done")
        return order, who.notify.call_args.args[0]

    def test_first_it_lets_go_of_everything(self):
        """Con Ctrl todavía pulsado, Escape abriría el menú Inicio."""
        for language in ("pt-BR", "es-ES"):
            self.assertEqual(self.cancel(True, language=language), (["soltar", "menú"], "Menú cerrado"))
            self.assertEqual(self.cancel(False, language=language), (["soltar", "menú"], "Cancelado"))

    def test_dragging_one_escape_is_enough(self):
        self.assertEqual(self.cancel(True, dragging=True), (["esc", "soltar"], "Cancelado"))


if __name__ == "__main__":
    unittest.main()
