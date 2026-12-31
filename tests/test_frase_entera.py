"""Un comando es la frase ENTERA: ni la conversación ni el dictado ejecutan nada, y ningún comando de la guía se pierde.

    python -m unittest tests.test_frase_entera      (desde la raíz del repositorio)
"""
import contextlib
import io
import os
import sys
import unittest
from unittest import mock

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
import xulia2  # noqa: E402
from tests.test_everyday import nothing_marked  # noqa: E402

# de la guía DOCS/COMANDOS_x2
GUIDE = {"es-ES": """mostrar rejilla|ocultar rejilla|modo deletrear|modo dictado|enter|tecla enter|tabulador|tecla tabulador|escape|
borrar|tecla borrar|suprimir|borrar palabra|borrar siguiente palabra|borrar palabra siguiente|borrar línea|arriba|abajo|derecha|
izquierda|tecla arriba|inicio|final|siguiente página|página anterior|primera página|última página|siguiente solapa|solapa 3|
mayúsculas|fin mayúsculas|una mayúscula|pulsar control|pulsar alternativo|pulsar selección|levantar control|levantar alternativo|
levantar selección|seleccionar palabra|seleccionar línea|siguiente palabra|anterior palabra|acento|grave|circunflejo|diéresis|
acento tilde|siguiente campo|campo anterior|función uno|función 5|función doce|tecla roma|roma|tecla espacio|tecla cero|tecla 5|
tecla comillas|comillas|tecla comillas simples|tecla asterisco|tecla abrir paréntesis|barra invertida|tecla barra|tecla arroba|
mayor que|menor que|igual a|punto|tecla punto|coma|punto y coma|dos puntos|punto y aparte|copiar|cortar|pegar|copiar uno|pegar dos|
por tres|ratón clic|ratón pulsar|ratón pulsar doble|ratón pulsar derecho|ratón mantener|ratón levantar|ratón arriba|ratón parar|
ratón rápido|ratón diagonal uno|ratón diagonal cuatro|ratón uno|ratón centro|ratón mostrar|ratón cuadrante uno|xulia activar|activar|
desactivar|windows|mostrar escritorio|corregir palabra veinte|activar ventana veinte|siguiente aplicación|maximizar ventana|
ventana normal|ventana derecha|cerrar ventana|cerrar aplicación|ejecutar editor|ejecutar notas|ejecutar skype|explorar disco|
casilla 120|mostrar botones|botones|botón guardar|clicar guardar|ayuda|ocultar ayuda|pausar|salir del modo dictado""",
         "pt-BR": """mostrar grade|fechar grade|modo ditado|sair do ditado|enter|tecla enter|tabulador|escape|apagar|suprimir|apagar palavra|
apagar palavra seguinte|apagar linha|seta abaixo|seta para cima|acima|direita|início|final|página seguinte|primeira página|última página|
próxima aba|aba 3|maiúsculas|uma maiúscula|pressionar control|soltar control|pressionar seleção|selecionar palavra|palavra seguinte|
próximo campo|função cinco|função 5|tecla roma|tecla 7|número 7|espaço|aspas|arroba|ponto|vírgula|dois pontos|copiar|colar|colar 2|
por três|clicar|clique direito|duplo clique|mouse cima|mouse para baixo|parar mouse|mouse centro|velocidade 3|ativar|desativar|
mostrar área de trabalho|ativar janela 2|maximizar janela|fechar janela|abrir word|bloco de notas|calculadora|célula 120|botões|
botão salvar|clicar em salvar|ajuda|menu de contexto"""}
TALK = {"es-ES": ("el resultado final fue bueno", "voy a cerrar la ventana porque hace frío", "necesito un poco más de tiempo",
                  "gracias por la ayuda", "vive en madrid con su familia", "hay que activar el sistema mañana", "quiero copiar esto",
                  "nos vemos abajo", "voy a duplicar el documento", "clica en el botón que está arriba a la derecha de la pantalla"),
        "pt-BR": ("o resultado final ficou bom", "vamos entrar agora", "pode apagar a luz", "quero copiar isso", "a barra está pesada",
                  "tá logo abaixo", "preciso de um navegador novo", "manda um arroba para mim", "o início do filme foi bom",
                  "eu queria clicar naquele negócio que apareceu ali em cima da tela", "botão que eu apertei ontem não funcionou mais")}


def assistant(language):
    """Las reglas y las acciones de verdad, sin arrancar nada; lo que tocaría el equipo está sustituido."""
    result = object.__new__(xulia2.VoiceControlAssistant)
    result.language = language
    with contextlib.redirect_stdout(io.StringIO()):
        result.commands = result._build_command_patterns()
        result._init_command_handlers()
    result.active = True
    result.dictation_mode = result.spell_mode = result.button_mode = result._single_shift = False
    result._pending_repeat = result._panel_last = result._correction_window = None
    result._scroller = mock.Mock(direction=None)
    result.grid = mock.Mock(visible=False)
    result.notify = mock.Mock(return_value=None)
    result._blind, result._words = set(), nothing_marked(language)
    result.ran = []
    for key in result._command_handlers:
        result._command_handlers[key] = lambda m, t, n, key=key: result.ran.append(key) or True
    result.written = []
    result._dictate_text = result.written.append
    return result


def say(who, phrase):
    del who.ran[:], who.written[:]
    with contextlib.redirect_stdout(io.StringIO()):
        who._handle_command(phrase)
    return who.ran


class WholePhrase(unittest.TestCase):
    def setUp(self):
        self.who = {language: assistant(language) for language in GUIDE
                    if language == "es-ES" or os.path.exists(os.path.join(ROOT, f"patterns.{language}.txt"))}

    def test_every_command_of_the_guide_still_works(self):
        for language, who in self.who.items():
            for phrase in GUIDE[language].replace("\n", "").split("|"):
                self.assertEqual(len(say(who, phrase)), 1, (language, phrase, who.ran))

    def test_talking_runs_nothing(self):
        for language, who in self.who.items():
            with mock.patch.object(xulia2, "pyautogui") as mouse:
                for phrase in TALK[language]:
                    self.assertEqual(say(who, phrase), [], (language, phrase))
                    self.assertEqual(who._panel_last[2], "refused")
                mouse.doubleClick.assert_not_called()
                mouse.click.assert_not_called()

    def test_capital_letters_and_final_punctuation_do_not_matter(self):
        self.assertEqual(say(self.who["es-ES"], "Cerrar ventana."), ["cerrar_ventana"])
        self.assertEqual(say(self.who["es-ES"], "comando copiar"), ["copiar"])

    def test_keys_said_in_a_row(self):
        who = self.who["es-ES"]
        self.assertEqual(say(who, "abajo abajo enter"), ["cursor_down", "cursor_down", "enter"])
        self.assertEqual(say(who, "tecla borrar tecla enter"), ["backspace", "enter"])
        self.assertEqual(say(who, "abajo por favor"), [], "sobra una palabra")
        self.assertEqual(say(who, "abajo cerrar ventana"), [], "solo se encadenan teclas")

    def test_the_name_in_the_question_is_the_command_that_runs(self):
        who = self.who["es-ES"]
        self.assertEqual(who._get_recognized_command("tecla enter"), "enter")
        self.assertIsNone(who._get_recognized_command("el resultado final fue bueno"))
        self.assertEqual(who.ran, [], "preguntar no ejecuta")


class Modes(unittest.TestCase):
    def setUp(self):
        self.who = assistant("es-ES")

    def test_only_activate_wakes_it_up(self):
        self.who.active = False
        self.assertEqual(say(self.who, "hay que activar el sistema mañana"), [])
        self.assertEqual(say(self.who, "copiar"), [])
        self.assertEqual(say(self.who, "activar"), ["activate"])

    def test_dictating_a_sentence_with_a_command_inside_writes_it(self):
        self.who.dictation_mode = True
        for phrase in ("gracias por la ayuda que me diste", "al salir del dictado me llamó", "copiar"):
            self.assertEqual(say(self.who, phrase), [], phrase)
            self.assertEqual(self.who.written, [phrase])

    def test_leaving_the_dictation(self):
        self.who.dictation_mode = True
        self.assertEqual(say(self.who, "salir del dictado"), ["dictation_off"])
        self.assertEqual(self.who.written, [])
        self.assertEqual(say(self.who, "nos vemos mañana salir del dictado"), ["dictation_off"])
        self.assertEqual(self.who.written, ["nos vemos mañana "])

    def test_spelling_only_accepts_letters(self):
        self.who.spell_mode = True
        self.assertEqual(say(self.who, "tecla roma"), ["roma"])
        self.assertEqual(say(self.who, "alicante"), ["alicante"])
        self.assertEqual(say(self.who, "cerrar ventana"), [])
        self.assertEqual(self.who._panel_last[2], "refused")

    def test_a_long_sentence_does_not_leave_the_numbers(self):
        self.who.button_mode = True
        self.who._buttons_exit = mock.Mock()
        self.assertEqual(say(self.who, "yo quería clicar en aquella cosa que salió ahí arriba a la derecha"), [])
        self.who._buttons_exit.assert_not_called()
        self.assertEqual(say(self.who, "copiar"), ["copiar"])
        self.who._buttons_exit.assert_called_once()


if __name__ == "__main__":
    unittest.main()
