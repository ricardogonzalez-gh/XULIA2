"""«¿Qué puedo decir?»: una sola tarjeta con lo que vale en el modo actual, sin foco ni clic, como el panel de estado.

Se abre con "mostrar comandos" o "ayuda". Se va con la orden siguiente, con "cancelar" u "ocultar ayuda", o sola a los
dos minutos. Las frases se comprueban con las reglas de verdad en tests/test_help_sheet.py.
"""
import status_panel as panel

SECONDS = 120
_TITLE, _PHRASE, _NOTE = 15, 16, 13      # tamaños en px de 96 ppp
_LINE, _GROUP_GAP, _COLUMN_GAP, _PAD = 23, 14, 34, 24

# Una línea por grupo: «Título: frase | frase = para qué sirve». Una línea en blanco empieza otra columna.
SHEETS = {
    'pt': {
        'command': """
Clicar: mostrar botões = números na tela | botão salvar = clica pelo nome | grade | menu de contexto | clique | clique direito | clique duplo | mouse para baixo | parar
Tela: rolar para baixo | rolar para cima | parar rolagem | página seguinte | ampliar tela | reduzir tela

Escrever: modo ditado | modo soletrar | apagar palavra | apagar linha | apagar parágrafo | desfazer | refazer | salvar arquivo | localizar texto
Teclas: enter | tab | espaço | escape | seta abaixo | início | final

Copiar: selecionar tudo | seleção = marca com as setas | parar seleção | copiar | cortar | colar | colar sem formato | copiar tela
Navegador: nova aba | fechar aba | reabrir aba | aba seguinte | navegar atrás | atualizar página | barra de endereço

Janelas: aplicação seguinte | maximizar janela | minimizar janela | fechar janela | mostrar área de trabalho | menu iniciar
Som: aumentar volume | diminuir volume | silenciar som
Xulia: três vezes = repete o próximo | cancelar = para tudo, fecha o menu | xulia dormir | xulia acordar | sair de xulia
""",
        'dictation': """
Pontuação: vírgula | ponto | dois pontos | ponto e vírgula | ponto de interrogação | ponto de exclamação | reticências

Linhas: confirmar = Enter | nova linha | novo parágrafo | espaço
Letras: maiúscula brasil = Brasil | literal vírgula = a palavra

Sinais: aspas | abrir parênteses | fechar parênteses | hífen | sinal arroba | sinal porcentagem | sinal barra

Comandos: risca isso = apaga a última frase | apagar palavra | apagar três palavras | apagar linha | desfazer | modo soletrar | sair do ditado
Cursor: início = da linha | final = da linha | ir para o começo = do texto | ir para o fim = do texto | seta direita três vezes

Corrigir: selecionar casa = marca a palavra casa; diga a certa | apagar casa | selecionar palavra = a última | selecionar de casa até rua | selecionar linha | selecionar tudo | ir para depois de casa | juntar = tira o espaço | era texto = escreve o que virou comando
""",
        'spell': """
Letras: alfa = a | bravo = b | claro = c | delta = d | eco = e | faca = f | gato = g | hotel = h | índia = i

Letras: julieta = j | quilo = k | lima = l | mata = m | novembro = n | oscar = o | papa = p | queijo = q | romeu = r

Letras: serra = s | tango = t | uniforme = u | vista = v | uísque = w | xadrez = x | ípsilon = y | zulu = z | cedilha = ç

Outros: espaço | uma maiúscula | acento = agudo na próxima vogal | circunflexo | acento til | apagar | apagar palavra | pronto = termina
""",
        'grid': """
Mover: célula 120 | 120 = o mesmo | posição 5 = ajusta na célula

Clicar: clique | clique direito | clique duplo | cancelar = fecha a grade
""",
        'buttons': """
Clicar: doze = clica no 12 | número doze = o mesmo | mostrar botões = numera de novo

Sair: cancelar = fecha os números | rolar para baixo = fecha e rola
""",
    },
    'es': {
        'command': """
Hacer clic: mostrar botones = números en la pantalla | botón guardar = clic por su nombre | mostrar rejilla | menú de contexto | ratón clic | ratón pulsar derecho | ratón pulsar doble | ratón abajo | ratón parar
Pantalla: desplazar abajo | desplazar arriba | parar desplazamiento | siguiente página | ampliar pantalla | reducir pantalla

Escribir: modo dictado | modo deletrear | borrar palabra | borrar línea | borrar párrafo | deshacer | rehacer | guardar archivo | buscar texto
Teclas: intro | tabulador | espacio | escape | abajo | inicio | final

Copiar: seleccionar todo | pulsar selección = marca con las flechas | levantar selección | copiar | cortar | pegar | pegar sin formato | copiar pantalla
Navegador: nueva pestaña | cerrar pestaña | reabrir pestaña | siguiente pestaña | navegar atrás | actualizar página | barra de direcciones

Ventanas: siguiente aplicación | maximizar ventana | minimizar ventana | cerrar ventana | mostrar escritorio | windows = menú Inicio
Sonido: subir volumen | bajar volumen | silenciar sonido
Xulia: tres veces = repite lo siguiente | cancelar = lo para todo, cierra el menú | xulia dormir | xulia despertar | salir de xulia
""",
        'dictation': """
Puntuación: coma | punto | dos puntos | punto y coma | abrir interrogación | cerrar interrogación | abrir exclamación | cerrar exclamación | puntos suspensivos

Líneas: confirmar = Intro | nueva línea | punto y aparte | espacio
Letras: mayúscula madrid = Madrid | literal coma = la palabra

Signos: comillas | abrir paréntesis | cerrar paréntesis | guion | signo arroba | signo porcentaje | signo barra

Órdenes: borrar última frase | borrar palabra | borrar tres palabras | borrar línea | deshacer | modo deletrear | salir del dictado
Cursor: inicio = de la línea | final = de la línea | ir al principio = del texto | ir al final = del texto | flecha derecha tres veces

Corregir: seleccionar casa = marca la palabra casa; di la correcta | borrar casa | seleccionar palabra = la última | seleccionar desde casa hasta calle | seleccionar línea | seleccionar todo | ir después de casa | juntar = quita el espacio | era texto = escribe lo que se tomó por orden
""",
        'spell': """
Letras: alicante = a | bilbao = b | cádiz = c | dinamarca = d | españa = e | francia = f | gerona = g | huelva = h | italia = i

Letras: jaén = j | kilo = k | llamar = l | madrid = m | navarra = n | oviedo = o | portugal = p | queso = q | roma = r

Letras: sevilla = s | toledo = t | único = u | valencia = v | uvedoble = w | equis = x | yugoslavia = y | zaragoza = z | ñoño = ñ

Otros: espacio | una mayúscula | acento = en la vocal siguiente | diéresis | borrar | borrar palabra | listo = termina
""",
        'grid': """
Mover: casilla 120 | 120 = lo mismo | posición 5 = afina en la casilla

Hacer clic: ratón clic | ratón pulsar derecho | ratón pulsar doble | cancelar = cierra la rejilla
""",
        'buttons': """
Hacer clic: doce = clic en el 12 | número doce = lo mismo | mostrar botones = numera otra vez

Salir: cancelar = cierra los números | desplazar abajo = los cierra y desplaza
""",
    },
}
_FRAME = {'pt': ("O QUE POSSO DIZER", "Fecha no próximo comando, ou diga «cancelar»"),
          'es': ("QUÉ PUEDO DECIR", "Se cierra con la orden siguiente, o di «cancelar»")}


def _short(language):
    return 'pt' if (language or '').lower().startswith('pt') else 'es'


def columns(mode, language):
    """[[(título, [(frase, nota)])]]: lo que se puede decir en ese modo, columna a columna."""
    sheets = SHEETS[_short(language)]
    text = sheets.get('spell' if mode == 'accent' else mode) or sheets['command']
    result = []
    for block in text.strip().split("\n\n"):
        column = []
        for line in block.splitlines():
            title, _, phrases = line.partition(": ")
            column.append((title, [tuple(part.strip() for part in item.partition(" = ")[::2]) for item in phrases.split(" | ")]))
        result.append(column)
    return result


class HelpSheet:
    """`post(función, *argumentos)` la ejecuta en el hilo de Tk; show() y hide() valen desde cualquiera."""
    def __init__(self, root_getter, post):
        self._root_getter, self._post = root_getter, post
        self.shown = 0            # número de la que está abierta; 0 = ninguna
        self._last = 0
        self._card = None

    def show(self, mode, language):
        if self._root_getter() is None:
            return False
        self._last += 1
        self.shown = self._last
        self._post(self._draw, self.shown, mode, language)
        return True

    def hide(self):
        if self.shown:
            self.shown = 0
            self._post(self._close, 0)

    # --- hilo de Tk ---
    def _close(self, number):
        """Cierra la tarjeta si desde entonces no se pidió otra."""
        if self.shown == number or not self.shown:
            self.shown = 0
            if self._card is not None:
                self._card.destroy()
                self._card = None

    def _draw(self, number, mode, language):
        if number != self.shown:
            return   # se cerró o se pidió otra antes de dibujarla
        import tkinter.font as tkfont
        root = self._root_getter()
        card, old = panel._Card(root), self._card
        family, scale = panel._family(), max(1.0, root.winfo_fpixels('1i') / 96.0)
        left, top, right, bottom = panel._work_area()
        bottom -= round((panel.ALTO + 20) * scale)      # el panel de estado sigue a la vista
        for _ in range(8):      # en una pantalla pequeña, la misma tarjeta más pequeña
            fonts = {(px, bold): tkfont.Font(root=root, family=family, size=-max(9, round(px * scale)), weight='bold' if bold else 'normal')
                     for px, bold in ((_TITLE, True), (_PHRASE, True), (_NOTE, False), (20, True))}
            width, height = self._paint(card.canvas, fonts, scale, mode, language)
            if width <= right - left and height <= bottom - top:
                break
            scale *= 0.9
        card.fonts = fonts      # Tk las borra si nadie las guarda
        card.place(left + (right - left - width) // 2, top + max(0, (bottom - top - height) // 2), width, height)
        card.raise_on_top()
        self._card = card
        if old is not None:
            old.destroy()
        root.after(SECONDS * 1000, self._close, number)

    def _paint(self, canvas, fonts, scale, mode, language):
        """Dibuja la tarjeta y devuelve su tamaño."""
        def text(x, y, value, font, color):
            item = canvas.create_text(x, y, text=value, font=fonts[font], fill=color, anchor='nw')
            return canvas.bbox(item)[2]

        def px(value):
            return round(value * scale)

        canvas.delete('all')
        name = panel.texts_for(language)[mode][0]
        heading, footer = _FRAME[_short(language)]
        x = start = px(_PAD)
        wide = text(x, px(_PAD - 6), f"{heading} · {name}", (20, True), panel.BLANCO)
        top = lowest = px(_PAD + 34)
        for column in columns(mode, language):
            y, right = top, x
            for title, phrases in column:
                right = max(right, text(x, y, title.upper(), (_TITLE, True), panel.AMARILLO))
                y += px(_LINE)
                for phrase, note in phrases:
                    end = text(x, y, phrase, (_PHRASE, True), panel.BLANCO)
                    if note:
                        end = text(end + px(6), y + px(2), note, (_NOTE, False), panel.BORDE)
                    right, y = max(right, end), y + px(_LINE)
                y += px(_GROUP_GAP)
            x, lowest = right + px(_COLUMN_GAP), max(lowest, y)
        wide = max(wide, x - px(_COLUMN_GAP), text(start, lowest, footer, (_NOTE, False), panel.BORDE))
        width, height = wide + px(_PAD), lowest + px(_LINE + _PAD - 8)
        canvas.tag_lower(panel._round_rect(canvas, 1, 1, width - 2, height - 2, px(16), fill=panel.FONDO, outline=panel.BORDE, width=2))
        return width, height
