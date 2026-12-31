"""Órdenes de todos los días traídas de la 1.5: lo que se dice, en los dos idiomas, y lo que se pulsa.

    python -m unittest tests.test_everyday      (desde la raíz del repositorio)

No se pulsa ninguna tecla de verdad, no se toca el portapapeles y las ventanas que se mueven son propias y no se muestran.
"""
import contextlib
import ctypes
import io
import os
import struct
import sys
import time
import unittest
from ctypes import wintypes
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import everyday  # noqa: E402
import status_panel  # noqa: E402
import xulia2  # noqa: E402

# (portugués, español) -> lo que se pulsa
PRESSED = {
    ("desfazer", "deshacer"): "ctrl+z", ("refazer", "rehacer"): "ctrl+y", ("selecionar tudo", "seleccionar todo"): "ctrl+a",
    ("salvar arquivo", "guardar archivo"): "ctrl+s", ("localizar texto", "buscar texto"): "ctrl+f", ("nova aba", "nueva pestaña"): "ctrl+t",
    ("fechar aba", "cerrar pestaña"): "ctrl+w", ("reabrir aba", "reabrir solapa"): "ctrl+shift+t", ("atualizar página", "actualizar página"): "f5",
    ("navegar atrás", "navegar atrás"): "alt+left", ("navegar adiante", "navegar adelante"): "alt+right",
    ("barra de endereço", "barra de direcciones"): "ctrl+l", ("ampliar tela", "ampliar pantalla"): "ctrl+add",
    ("reduzir tela", "reducir pantalla"): "ctrl+subtract", ("tamanho normal", "tamaño original"): "ctrl+0",
    ("colar sem formato", "pegar sin formato"): "ctrl+shift+v", ("windows executar", "windows ejecutar"): "winleft+r",
    ("aplicar negrito", "aplicar negrita"): "ctrl+b", ("aplicar itálico", "aplicar cursiva"): "ctrl+i",
    ("aplicar sublinhado", "aplicar subrayado"): "ctrl+u", ("aumentar volume", "subir volumen"): " ".join(["volumeup"] * 5),
    ("diminuir volume", "bajar volumen"): " ".join(["volumedown"] * 5), ("silenciar som", "silenciar sonido"): "volumemute",
    ("corta seleção", "cortar"): "ctrl+x", ("desfazer três vezes", "deshacer tres veces"): "ctrl+z ctrl+z ctrl+z",
    ("seta abaixo duas vezes", "abajo dos veces"): "down down",
    ("cursor arrastar", "ratón arrastrar"): "botón-abajo", ("cursor soltar", "ratón soltar"): "botón-arriba",
}


def assistant(language="pt-BR"):
    """El asistente con sus reglas y acciones de verdad. `pressed` recoge las teclas."""
    result = object.__new__(xulia2.VoiceControlAssistant)
    result.language = language
    with contextlib.redirect_stdout(io.StringIO()):
        result.commands = result._build_command_patterns()
        result._init_command_handlers()
    result.active, result.silenced_until = True, 0
    result.dictation_mode = result.spell_mode = result.button_mode = result._single_shift = False
    result._pending_repeat = result._panel_last = result._correction_window = result.pending_accent = result.mouse_direction = None
    result.grid, result.speaker, result.icon = mock.Mock(visible=False), mock.Mock(), None
    result.notify, result._dictated, result._blind = mock.Mock(return_value=None), None, set()
    result._scroller = everyday.PageScroller(turn=mock.Mock())
    result._snapper, result._editor = mock.Mock(), mock.Mock()
    result._editor.words.return_value = result._editor.lines.return_value = result._editor.paragraphs.return_value = 1
    return result


class Spoken(unittest.TestCase):
    def test_spelling_a_name(self):
        """"uma maiúscula" es solo para la letra siguiente, también con acento; y al final "pronto"."""
        who = assistant()
        who._paste_text = lambda text, settle=0: self.pressed.append(text) or True
        for said in ("modo soletrar", "uma maiúscula", "alfa", "bravo", "maiúscula", "acento", "alfa", "apagar", "pronto"):
            who._handle_command(said)
        self.assertEqual(self.pressed, ["shift-abajo", "shift-arriba", "A", "b", "shift-abajo", "shift-arriba", "Á", "backspace"])
        self.assertFalse(who.spell_mode)
        who._handle_command("pronto")
        self.assertEqual(who._panel_last[2], "refused")

    def setUp(self):
        self.keys, self.pressed = mock.Mock(), []
        self.keys.hotkey = lambda *keys: self.pressed.append("+".join(keys))
        self.keys.press = lambda key, presses=1: self.pressed.extend([key] * presses)
        self.keys.keyDown = lambda key: self.pressed.append(key + "-abajo")
        self.keys.keyUp = lambda key: self.pressed.append(key + "-arriba")
        self.keys.mouseDown = lambda button: self.pressed.append("botón-abajo")
        self.keys.mouseUp = lambda button: self.pressed.append("botón-arriba")
        self.program = mock.Mock(return_value="chrome.exe")
        for target, name, value in ((xulia2, "pyautogui", self.keys), (everyday, "foreground_program", self.program), (xulia2.open_menu, "close", mock.Mock(return_value=False))):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def say(self, who, *phrases):
        with contextlib.redirect_stdout(io.StringIO()):
            for phrase in phrases:
                who._handle_command(phrase)
        return who._panel_last[2]

    def test_each_order_presses_its_keys(self):
        for index, language in enumerate(("pt-BR", "es-ES")):
            who = assistant(language)
            for phrases, expected in PRESSED.items():
                with self.subTest(phrase=phrases[index]):
                    self.pressed.clear()
                    self.assertEqual(self.say(who, phrases[index]), "done")
                    self.assertEqual(" ".join(self.pressed), expected)

    def test_deleting(self):
        for language, phrases in (("pt-BR", ("apagar palavra", "suprimir palavra", "apagar três palavras", "suprimir 2 palavras", "apagar linha",
                                             "suprimir linha", "apagar duas linhas", "apagar parágrafo", "suprimir parágrafo", "suprimir dois parágrafos")),
                                  ("es-ES", ("borrar palabra", "suprimir palabra", "borrar tres palabras", "suprimir 2 palabras", "borrar línea",
                                             "suprimir línea", "borrar dos líneas", "borrar párrafo", "suprimir párrafo", "suprimir dos párrafos"))):
            who = assistant(language)
            self.say(who, *phrases)
            self.assertEqual(who._editor.mock_calls, [
                mock.call.words(1, False), mock.call.words(1, True), mock.call.words(3, False), mock.call.words(2, True), mock.call.lines(1, False),
                mock.call.lines(1, True), mock.call.lines(2, False), mock.call.paragraphs(1, False), mock.call.paragraphs(1, True),
                mock.call.paragraphs(2, True)])

    def test_what_could_not_be_done_says_so(self):
        who = assistant()
        who._editor.paragraphs.return_value = None
        self.assertEqual(self.say(who, "apagar parágrafo"), "failed")
        self.program.return_value = "windowsterminal.exe"
        self.assertEqual(self.say(who, "aplicar sublinhado"), "failed")
        self.assertEqual(self.pressed, [])

    def test_word_has_its_own_shortcuts(self):
        self.program.return_value = "winword.exe"
        with mock.patch.object(everyday, "word_language", return_value="pt"):
            self.say(assistant(), "salvar arquivo", "selecionar tudo", "aplicar negrito", "aplicar sublinhado", "aplicar itálico", "desfazer")
        self.assertEqual(self.pressed, ["shift+f12", "ctrl+t", "ctrl+n", "ctrl+s", "ctrl+i", "ctrl+z"])

    def test_copying_ends_the_selection(self):
        """Con el Shift de la selección pulsado, Ctrl+C sería Ctrl+Shift+C."""
        who = assistant()
        self.say(who, "seleção", "seta direita", "copiar", "seta direita")
        self.assertEqual(self.pressed, ["shift-abajo", "right", "shift-arriba", "ctrl+c", "right"])

    def test_times_before_the_key_expire(self):
        who = assistant()
        self.say(who, "três vezes", "enter", "enter")
        self.assertEqual(self.pressed, ["enter"] * 4)
        self.pressed.clear()
        self.say(who, "dez vezes")
        with mock.patch.object(xulia2.time, "time", return_value=time.time() + who.REPEAT_SECONDS + 1):
            self.say(who, "enter")
        self.assertEqual(self.pressed, ["enter"])

    def test_only_keys_repeat(self):
        who = assistant()
        self.say(who, "fechar aba três vezes", "nova aba duas vezes")
        self.assertEqual(self.pressed, [])
        self.say(who, "enter noventa vezes")
        self.assertEqual(len(self.pressed), who.MAX_TIMES)

    def test_cancel_stops_and_releases_everything(self):
        who = assistant()
        self.say(who, "mouse cima", "rolar para baixo", "pressionar control", "três vezes")
        self.assertEqual(who._scroller.direction, "down")
        self.pressed.clear()
        self.assertEqual(self.say(who, "cancelar"), "done")
        self.assertEqual((who.mouse_direction, who._scroller.direction, who._pending_repeat), (None, None, None))
        self.assertEqual(self.pressed, ["ctrl-arriba"])   # y ningún Escape: podría cerrar algo
        self.pressed.clear()
        self.say(who, "cursor arrastar", "cancelar")
        self.assertEqual(self.pressed, ["botón-abajo", "esc", "botón-arriba"])
        who.spell_mode = True
        self.say(who, "cancelar")
        self.assertFalse(who.spell_mode)

    def test_cancel_is_text_while_dictating(self):
        who = assistant()
        who.dictation_mode, who._dictate_text = True, mock.Mock()
        who._handle_command("cancelar")
        who._dictate_text.assert_called_once_with("cancelar")

    def test_going_to_sleep_while_dictating(self):
        who = assistant()
        who.dictation_mode, who._dictate_text = True, mock.Mock()
        who._handle_command("desativar")
        who._handle_command("a xulia dormir cedo é raro")
        self.assertEqual((who._dictate_text.call_count, who.active, who.dictation_mode), (2, True, True))
        who._handle_command("xulia dormir")
        self.assertEqual((who._dictate_text.call_count, who.active, who.dictation_mode), (2, False, False))

    def test_scrolling_stops(self):
        for stop in ("parar rolagem", "parar", "cancelar", "modo ditado", "desativar"):
            who = assistant()
            self.say(who, "rolar para cima")
            self.assertEqual(who._scroller.direction, "up")
            self.say(who, stop)
            self.assertIsNone(who._scroller.direction, stop)

    def test_sleep_wake_and_leave(self):
        who = assistant()
        self.say(who, "enter", "xulia dormir")
        self.assertFalse(who.active)
        self.say(who, "fechar aba", "júlia acordar")   # así lo escribe a veces Google
        self.assertTrue(who.active)
        self.assertEqual(self.pressed, ["enter"])
        who.stop = mock.Mock()
        self.say(who, "sair de xulia")
        who.speaker.finish.assert_called_once()
        who.stop.assert_called_once()

    def test_windows_and_screen(self):
        for language, sides in (("pt-BR", ("janela direita", "janela esquerda", "janela acima", "janela abaixo")),
                                ("es-ES", ("ventana derecha", "ventana izquierda", "ventana arriba", "ventana abajo"))):
            who = assistant(language)
            self.say(who, *sides)
            self.assertEqual([call.args[0] for call in who._snapper.snap.mock_calls], ["right", "left", "up", "down"])
        with mock.patch.object(everyday, "copy_screen") as copy:
            self.say(who, "copiar pantalla")
        copy.assert_called_once_with()

    def test_the_panel_tells_the_page_is_moving(self):
        who = assistant()
        self.say(who, "rolar para baixo")
        state = who._panel_state()
        self.assertEqual((state.mode, [chip[0] for chip in state.chips]), ("scroll", ["↓"]))
        self.assertTrue(status_panel.hint_visible(state.mode, 1, False), "cómo pararla se dice al empezar")
        self.say(who, "parar rolagem")
        self.assertEqual(who._panel_state().mode, "command")

    def test_one_page_with_the_words_people_use(self):
        for language, down, up in (("pt-BR", ("página abaixo", "descer tela", "página seguinte"), ("página acima", "subir tela", "página anterior")),
                                   ("es-ES", ("página abajo", "siguiente página"), ("página arriba", "anterior página"))):
            who = assistant(language)
            with mock.patch.object(xulia2.pyautogui, "press") as press:
                self.say(who, *down, *up)
            self.assertEqual([call.args[0] for call in press.call_args_list], ["pagedown"] * len(down) + ["pageup"] * len(up))

    def test_symbols_with_the_names_of_1_5(self):
        who = assistant()
        for phrase, key in (("sinal arroba", "arroba"), ("sinal contra barra", "barrainvertida"), ("sinal barra", "barra"), ("sinal maior que", "mayorque"),
                            ("sinal circunflexo", "angulo"), ("acento circunflexo", "circunflejo"), ("sinal e comercial", "ampersan")):
            self.assertEqual(who._get_recognized_command(phrase), key, phrase)

    def test_what_google_writes_wrong(self):
        who = assistant()
        for phrase, key in (("nova ava", "nueva_solapa"), ("fechar a aba", "cerrar_solapa"), ("ava 3", "solapa_numero"), ("água seguinte", "next_tab"),
                            ("centro abaixo", "cursor_down"), ("celta para baixo", "cursor_down"), ("para a seleção", "levantar_seleccion"),
                            ("mostrar grátis", "grid_show"), ("página cema", "page_prev"), ("mouse centro", "raton_centro"), ("tabi", "tab")):
            self.assertEqual(who._get_recognized_command(phrase), key, phrase)

    def test_the_version_that_is_an_order_wins(self):
        import listening
        import speech_recognition as sr

        def heard(who, *texts):
            answer = {"alternative": [{"transcript": text, **({} if n else {"confidence": 0.9})} for n, text in enumerate(texts)]}
            return listening.GoogleSpeech._choose(answer, who._can_be_done_now)
        who = assistant()
        self.assertEqual(heard(who, "quarta seleção", "corta seleção", "copiar"), "corta seleção")
        self.assertEqual(heard(who, "que calor", "que cor"), "que calor")   # ninguna: la mejor
        who.dictation_mode = True
        self.assertEqual(heard(who, "a pagar", "apagar"), "a pagar")        # dictando es texto
        self.assertEqual(heard(who, "saí do ditado", "sair do ditado"), "sair do ditado")
        who.dictation_mode, who.active = False, False
        self.assertEqual(heard(who, "é entre", "enter"), "é entre")
        self.assertEqual(heard(who, "e ativar", "ativar"), "ativar")
        with self.assertRaises(sr.UnknownValueError):
            heard(who)

    def dictate(self, who, phrase):
        with contextlib.redirect_stdout(io.StringIO()):
            who._handle_command(phrase)

    def test_dictating_the_cursor_moves_and_several_words_are_deleted(self):
        orders = {"pt-BR": ("início", "Final.", "ir para o começo", "ir para o fim", "apagar três palavras", "Apagar duas linhas."),
                  "es-ES": ("inicio", "Final.", "ir al principio", "ir al final", "borrar tres palabras", "Borrar dos líneas.")}
        for language, phrases in orders.items():
            who = assistant(language)
            who.dictation_mode, who._dictate_text = True, mock.Mock()
            self.pressed.clear()
            for phrase in phrases:
                who.last_phrases, who._dictated = [{"text": "hola", "hwnd": 1, "before": ""}], "algo"
                self.dictate(who, phrase)
                self.assertEqual((who.last_phrases, who._dictated), ([], None), f"{phrase}: después, «borrar última frase» borraría otra cosa")
            self.assertEqual(self.pressed, ["home", "end", "ctrl+home", "ctrl+end"])
            self.assertEqual((who._editor.words.call_args.args[0], who._editor.lines.call_args.args[0]), (3, 2))
            who._dictate_text.assert_not_called()

    def test_dictating_the_last_word_is_deleted_or_selected(self):
        for language, delete, select in (("pt-BR", ("apagar palavra", "Excluir palavra."), "Selecionar palavra."), ("es-ES", ("borrar palabra", "Eliminar palabra."), "seleccionar palabra")):
            who = assistant(language)
            who.dictation_mode, who._dictate_text = True, mock.Mock()
            for phrase in delete:
                who._editor.words.reset_mock()
                self.dictate(who, phrase)
                who._editor.words.assert_called_once_with(1, False)
            for word, keys, outcome in (("carro ", [], None), ("", [], "failed"), (None, ["ctrl+shift+left"], None)):
                self.pressed.clear()
                who.notify.reset_mock()
                who.last_phrases, who._dictated = [{"text": "o carro", "hwnd": 1, "before": ""}], "algo"
                with mock.patch.object(xulia2, "select_last_word", lambda: word), mock.patch.object(xulia2, "in_google_docs", lambda: False):
                    self.dictate(who, select)
                self.assertEqual((self.pressed, who.notify.call_args.kwargs.get("failed")), (keys, outcome))
                self.assertEqual(bool(who.last_phrases), outcome == "failed", "lo de después sustituye a la palabra: ya no se borra por letras")
            who._dictate_text.assert_not_called()

    def test_several_phrases_are_taken_back(self):
        for phrase, left in (("risca isso", 4), ("Riscar isso três vezes.", 2), ("risca isso 2 vezes", 3), ("risca isso dez vezes", 0)):
            who = assistant()
            who.dictation_mode, who._dictate_text = True, mock.Mock()
            who.last_phrases = [{"text": "x" * size, "before": "", "hwnd": None} for size in range(1, 6)]
            with mock.patch.object(who, "_place", lambda: (1, "")), mock.patch.object(xulia2.pyautogui, "press"):
                self.dictate(who, phrase)
            self.assertEqual(len(who.last_phrases), left, phrase)
            self.assertNotIn("failed", str(who.notify.call_args_list))
            who._dictate_text.assert_not_called()
        self.dictate(who, "risca isso")
        self.assertEqual(who.notify.call_args.kwargs.get("failed"), "failed", "ya no queda ninguna")
        self.dictate(who, "ele risca isso três vezes")
        who._dictate_text.assert_called_once()

    def test_the_word_that_is_selected(self):
        from last_word import last_word, select_last_word
        for before, word in (("o que você acho", "acho"), ("Bom dia, ", "dia, "), ("acho...", "acho..."), ("um\n", ""), ("", ""), ("...", "")):
            self.assertEqual(last_word(before), word)
        document = mock.Mock()
        document.before.return_value = "Uma linha\nbom dia"
        self.assertEqual(select_last_word(document), "dia")
        place = document._selection.return_value.Clone.return_value
        self.assertEqual((place.MoveEndpointByUnit.call_args.args[2], place.Select.call_count), (-3, 1))
        document.before.return_value = None
        self.assertIsNone(select_last_word(document))
        self.assertEqual(place.Select.call_count, 1)

    def test_dictating_the_same_words_inside_a_sentence_are_written(self):
        written = {"pt-BR": ("o início foi bom", "no final deu certo", "primeira página", "última página", "vou apagar três palavras", "selecionar tudo", "desativar", "vou selecionar palavra por palavra", "é bom excluir palavra repetida"),
                   "es-ES": ("el inicio fue bueno", "al final salió bien", "primera página", "última página", "voy a borrar tres palabras", "seleccionar todo", "desactivar")}
        for language, phrases in written.items():
            who = assistant(language)
            who.dictation_mode, who._dictate_text = True, mock.Mock()
            self.pressed.clear()
            for phrase in phrases:
                self.dictate(who, phrase)
            self.assertEqual([call.args[0] for call in who._dictate_text.call_args_list], list(phrases))
            self.assertEqual(self.pressed, [])

    def test_talking_does_nothing(self):
        for language, talk in (("pt-BR", ("vou cancelar a consulta", "quero salvar o arquivo depois", "ele quer desfazer o negócio", "apagar essas palavras",
                                          "sair de casa cedo", "a júlia vai dormir", "já falei três vezes", "a seleção jogou bem", "a grade da janela", "fechar a água", "sabe")),
                               ("es-ES", ("voy a cancelar la cita", "la selección jugó bien", "lo dije tres veces", "julia va a dormir", "sube el volumen un poco"))):
            who = assistant(language)
            for phrase in talk:
                self.assertIsNone(who._get_recognized_command(phrase), phrase)


class Scroller(unittest.TestCase):
    def test_turns_until_stopped_and_inverts(self):
        turned = []
        scroller = everyday.PageScroller(turn=turned.append)
        scroller.SECONDS_PER_STEP = 0.02
        scroller.start("down")
        time.sleep(0.15)
        scroller.start("up")
        time.sleep(0.15)
        self.assertTrue(scroller.stop())
        time.sleep(0.05)
        total = len(turned)
        time.sleep(0.1)
        self.assertEqual(len(turned), total)
        self.assertFalse(scroller.stop())
        first_up = turned.index(1)
        self.assertTrue(first_up >= 2 and set(turned[:first_up]) == {-1} and set(turned[first_up:]) == {1}, turned)

    def test_the_wheel_goes_to_the_active_window(self):
        with mock.patch.object(everyday, "user32") as user32:
            user32.GetForegroundWindow.return_value, user32.WindowFromPoint.return_value = 10, 20

            def rect(window, pointer):
                pointer._obj.left, pointer._obj.top, pointer._obj.right, pointer._obj.bottom = -800, 0, 0, 600   # monitor de la izquierda
                return 1
            user32.GetWindowRect.side_effect = rect
            everyday.turn_wheel(-1)
            window, message, wparam, lparam = user32.PostMessageW.call_args.args
        self.assertEqual((window, message, ctypes.c_short(wparam >> 16).value), (20, 0x020A, -120))
        self.assertEqual((ctypes.c_short(lparam & 0xFFFF).value, lparam >> 16), (-400, 300))


class Snapping(unittest.TestCase):
    WORK = (0, 0, 1000, 800)

    def test_halves_and_quarters(self):
        for side, current, expected in (("right", (5, 5, 300, 300), (500, 0, 1000, 800)), ("up", (500, 0, 1000, 800), (500, 0, 1000, 400)),
                                        ("left", (0, 0, 1000, 400), (0, 0, 500, 400)), ("left", (500, 0, 1000, 800), (0, 0, 500, 800)),
                                        ("down", (3, 3, 990, 790), (0, 400, 1000, 800))):
            self.assertEqual(everyday.snap_box(side, self.WORK, current), expected)

    def test_a_real_window_goes_and_comes_back(self):
        import win32con
        import win32gui
        window = win32gui.CreateWindow("Static", "", win32con.WS_OVERLAPPEDWINDOW, 60, 70, 420, 310, 0, 0, 0, None)
        try:
            snapper = everyday.WindowSnapper()
            self.assertFalse(snapper.restore(window))
            before = win32gui.GetWindowRect(window)
            info = everyday._MonitorInfo(size=ctypes.sizeof(everyday._MonitorInfo))
            ctypes.windll.user32.GetMonitorInfoW(wintypes.HWND(everyday.user32.MonitorFromWindow(window, 2)), ctypes.byref(info))
            work = (info.work.left, info.work.top, info.work.right, info.work.bottom)
            for side in ("right", "up"):
                expected = everyday.snap_box(side, work, snapper._rects(window)[0])
                self.assertTrue(snapper.snap(side, window))
                for wanted, got in zip(expected, snapper._rects(window)[0]):
                    self.assertAlmostEqual(wanted, got, delta=2)
            self.assertTrue(snapper.restore(window))
            self.assertEqual(win32gui.GetWindowRect(window), before)
        finally:
            win32gui.DestroyWindow(window)


class Screen(unittest.TestCase):
    def test_the_copy_is_a_valid_bitmap(self):
        from PIL import Image
        clipboard = mock.Mock(CF_DIB=8)
        clipboard.OpenClipboard.side_effect = [OSError("ocupado"), None]
        with mock.patch.dict(sys.modules, {"win32clipboard": clipboard}):
            everyday.copy_screen(grab=lambda: Image.new("RGBA", (7, 5), (255, 0, 0, 255)))
        kind, data = clipboard.SetClipboardData.call_args.args
        size, width, height, _, bits = struct.unpack("<IiiHH", data[:16])
        self.assertEqual((kind, size, width, height, bits), (8, 40, 7, 5, 24))
        self.assertEqual(data[40:43], b"\x00\x00\xff")
        clipboard.CloseClipboard.assert_called_once()


if __name__ == "__main__":
    unittest.main()
