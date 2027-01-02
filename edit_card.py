"""La tarjeta de corregir dictando: qué está marcado, por qué se puede cambiar, dónde más aparece y qué se puede decir.

Organizada como la de la versión 1.5, que salió de muchas pruebas, con los colores del panel (panel_art.py):
  - la palabra, grande, y "2 de 3" si se repite;
  - dos listas numeradas: TROCAR POR ("número 2") y ONDE APARECE ("ocorrência 2"), con la marcada resaltada;
  - abajo, solo lo que vale en ese momento, y cada frase con lo que hace al lado: "excluir palavra apaga";
  - un aviso lleva su título y su texto, que pasa de renglón en lugar de cortarse.
"""
from collections import namedtuple

from PIL import Image, ImageDraw

from panel_art import AMARILLO, BLANCO, BORDE, ESCUCHANDO, FINE, FONDO, NEGRITA, NORMAL, _font, fit_text

Card = namedtuple("Card", "title word count body options places current heads actions spot",
                  defaults=("", "", "", (), (), -1, ("", ""), (), None))

EFFECT = "#B9CEDA"          # lo que hace cada frase; contraste 7,9 sobre el fondo
BAR, LEFT, RIGHT, TOP, GAP = 6, 24, 26, 15, 40
LEAST, MOST = 420, 900      # de ancho, en px de 96 ppp
ROW, ACTION_ROW, HEAD_ROW = 27, 22, 24
PX_TITLE, PX_WORD, PX_TEXT, PX_ACTION, PX_HEAD = 12, 25, 17, 14, 12


def _wrap(measure, text, width):
    lines = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split():
            if line and measure(line + " " + word) > width:
                lines.append(line)
                line = word
            else:
                line = (line + " " + word).strip()
        lines.append(line)
    return lines


def draw(card, most=MOST, scale=1.0):
    """La imagen de la tarjeta; `most`: el ancho que no puede pasar, en px de 96 ppp."""
    z = scale * FINE

    def font(px, weight=NEGRITA):
        return _font(round(px * z), weight)

    def wide(px, weight=NEGRITA):
        face = font(px, weight)
        return lambda text: face.getlength(text) / z
    most, title = max(LEAST, min(most, MOST)) - LEFT - RIGHT, " ".join(card.title)
    text, number, action, effect, head = wide(PX_TEXT, NORMAL), wide(PX_TEXT), wide(PX_ACTION), wide(PX_ACTION, NORMAL), wide(PX_HEAD)
    pill = wide(13)(card.count) + 18 if card.count else 0
    # cada lista: (título, color, filas, ancho)
    lists = []
    for rows, name, color in ((card.options, card.heads[0], AMARILLO), (card.places, card.heads[1], BORDE)):
        if rows:
            room = number("00") + 12
            lists.append((name, color, rows, max(head(name), max(room + text(line) for _, line in rows)), room))
    beside = sum(item[3] for item in lists) + GAP * (len(lists) - 1) <= most
    content = max([wide(PX_TITLE)(title), wide(PX_WORD)(card.word) + (pill + 12 if pill else 0),
                   sum(item[3] for item in lists) + GAP * max(0, len(lists) - 1) if beside else max(item[3] for item in lists)])
    body = _wrap(text, card.body, min(most, 620)) if card.body else []
    content = max([content, *(text(line) for line in body)])
    spaces = [action(said) + (effect(" " + does) if does else 0) for said, does in card.actions]
    dot = effect("  ·  ")
    if sum(spaces) + dot * max(0, len(spaces) - 1) <= most:
        content = max(content, sum(spaces) + dot * max(0, len(spaces) - 1))
    content = min(most, max(content, LEAST - LEFT - RIGHT, *spaces or [0]))
    rows, used = [[]], 0                # las acciones, en los renglones que hagan falta
    for index, space in enumerate(spaces):
        if rows[-1] and used + dot + space > content + 1:
            rows.append([])
            used = 0
        used += space + (dot if rows[-1] else 0)
        rows[-1].append(index)
    tall = TOP + 20 + (34 if card.word else 0) + len(body) * 23
    if lists:
        sizes = [HEAD_ROW + len(item[2]) * ROW for item in lists]
        tall += 8 + (max(sizes) if beside else sum(sizes) + 8 * (len(sizes) - 1))
    tall += 10 + len(rows) * ACTION_ROW + 8 if card.actions else 12
    width = content + LEFT + RIGHT
    image = Image.new("RGBA", (round(width * z), round(tall * z)), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)

    def write(x, y, what, px, color, weight=NEGRITA):
        d.text((round(x * z), round(y * z)), what, color, font(px, weight), anchor="ls")

    def rounded(x0, y0, x1, y1, radius, fill, outline=None):
        d.rounded_rectangle([round(v * z) for v in (x0, y0, x1, y1)], radius * z, fill, outline, round(1.5 * z))
    d.rounded_rectangle((0, 0, image.width - 1, image.height - 1), 12 * z, FONDO, BORDE, round(1.5 * z))
    rounded(8, 12, 8 + BAR - 1, tall - 12, 2, ESCUCHANDO)
    write(LEFT, TOP + 12, title, PX_TITLE, ESCUCHANDO)
    y = TOP + 20
    if card.word:
        word = fit_text(wide(PX_WORD), card.word, content - (pill + 12 if pill else 0))
        write(LEFT, y + 25, word, PX_WORD, BLANCO)
        if pill:
            x = LEFT + wide(PX_WORD)(word) + 12
            rounded(x, y + 5, x + pill, y + 27, 11, BORDE)
            write(x + 9, y + 20.5, card.count, 13, FONDO)
        y += 34
    for line in body:
        write(LEFT, y + 17, line, PX_TEXT, BLANCO, NORMAL)
        y += 23
    if lists:
        x, y, below = LEFT, y + 8, 0
        for name, color, lines, space, room in lists:
            write(x, y + 14, fit_text(head, name, content), PX_HEAD, color)
            space = min(space, LEFT + content - x)
            for index, (ordinal, line) in enumerate(lines):
                base = y + HEAD_ROW + index * ROW
                marked = color == BORDE and index == card.current
                if marked:
                    rounded(x - 7, base + 1, x + number(str(ordinal)) + 7, base + 23, 7, ESCUCHANDO)
                write(x, base + 18, str(ordinal), PX_TEXT, FONDO if marked else color)
                write(x + room, base + 18, fit_text(text, line, space - room), PX_TEXT, BLANCO if marked or color == AMARILLO else EFFECT, NORMAL)
            below = HEAD_ROW + len(lines) * ROW
            if beside:
                x += space + GAP
            else:
                y += below + 8
        y += max(sizes) if beside else 0
    y = tall - 8 - len(rows) * ACTION_ROW
    for line in rows if card.actions else ():
        x = LEFT
        for index in line:
            said, does = card.actions[index]
            if index != line[0]:
                write(x, y + 15, "  ·  ", PX_ACTION, BORDE, NORMAL)
                x += dot
            write(x, y + 15, said, PX_ACTION, AMARILLO)
            x += action(said)
            if does:
                write(x, y + 15, " " + does, PX_ACTION, EFFECT, NORMAL)
                x += effect(" " + does)
        y += ACTION_ROW
    return image.resize((round(width * scale), round(tall * scale)), Image.LANCZOS)
