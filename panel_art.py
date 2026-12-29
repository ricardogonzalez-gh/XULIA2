"""El dibujo del panel de estado, de trazo liso. Medidas de la versión 1.5 (392 x 44) y color propio de la 2.0.

El color nunca va solo: al lado siempre está la palabra. Contraste de los textos sobre el fondo: 7,8 a 12,7.
"""
import ctypes
import functools
import io
import os

from PIL import Image, ImageDraw, ImageFont

FONDO = "#12364A"        # azul petróleo; la 1.5 es morada: se ve de lejos cuál de las dos está en marcha
BORDE = "#8FC7DE"
AMARILLO = "#EEC833"     # lo que se oyó / alertas
BLANCO = "#FFFFFF"
ESCUCHANDO = "#6BC9A6"   # señal "escuchando"
RECHAZO = "#E08E8A"      # señal "error" / dormida / no entendí
CLAVE = "#FF00FF"        # color que la ventana deja transparente (las esquinas redondeadas)

ANCHO, ANCHO_MINIMO, ALTO, PAD, MIC, GAP, CHIP_ALTO, CHIP_GAP, RADIO = 392, 240, 44, 5, 34, 7, 20, 4, 9
PX_HABLA, PX_LINEA2, PX_CHIP = 16, 14, 11.5     # tamaños en píxeles
PISO_TEXTO = 150         # las fichas no pueden dejar menos sitio que este al texto
FINE = 4                 # se dibuja más grande y se reduce: así los bordes salen lisos
FONT_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "Montserrat-Variable.ttf")
NORMAL, NEGRITA = 500, 700


def load_font():
    """Presta la letra a las ventanas de este programa, sin instalarla. Devuelve si se pudo."""
    return os.path.exists(FONT_FILE) and ctypes.windll.gdi32.AddFontResourceExW(FONT_FILE, 0x10, 0) > 0


@functools.lru_cache(maxsize=32)
def _font(size, weight):
    try:
        font = ImageFont.truetype(FONT_FILE, size)
        font.set_variation_by_axes([weight])
        return font
    except OSError:
        return ImageFont.truetype("segoeuib.ttf" if weight == NEGRITA else "segoeui.ttf", size)


def fit_text(measure, text, width):
    """Recorta `text` con «…» para que `measure(texto)` no pase de `width` (mejor un recorte que texto cortado)."""
    if not text or width <= 0:
        return ""
    if measure(text) <= width:
        return text
    cut = text
    while len(cut) > 1 and measure(cut + "…") > width:
        cut = cut[:-1]
    return cut.rstrip() + "…"


def chips_fit(measure, chips, right, limit):
    """Qué fichas caben entre `limit` y `right` (de derecha a izquierda, sin partir ninguna). Devuelve
    [(texto, relleno, color, x_izq, x_der)] y la x donde termina el espacio ocupado."""
    placed, x = [], right
    for text, filled, color in chips:
        width = max(CHIP_ALTO, measure(text) + 10)
        left = x - width
        if left < limit:
            break   # dejó de caber: se para de golpe
        placed.append((text, filled, color, left, x))
        x = left - CHIP_GAP
    return placed, x


def draw(name, main, status, color, main_color=BLANCO, dot=None, chips=(), level=0.0, asleep=False, alert=False,
         width=ANCHO, scale=1.0):
    """La imagen del panel. `color`: micrófono y punto de estado; `dot`: el punto, si es de otro color;
    `level`: 0 a 1, el anillo que se mueve con la voz."""
    z = scale * FINE
    image = Image.new("RGBA", (round(width * z), round(ALTO * z)), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)

    def at(*values):
        return [round(v * z) for v in values]

    def measure(font):
        return lambda text: font.getlength(text) / z

    def line(points, fill, thick):
        d.line(at(*points), fill, round(thick * z))

    d.rounded_rectangle((0, 0, image.width - 1, image.height - 1), RADIO * z, FONDO, AMARILLO if alert else BORDE, round(1.5 * z))
    # micrófono: anillo de la voz, círculo, cápsula, arco y pie; tachado si está dormida
    cx, cy = PAD + MIC / 2, ALTO / 2
    if level > 0 and not asleep:
        r = MIC / 2 + 3 * min(1.0, level)
        d.ellipse(at(cx - r, cy - r, cx + r, cy + r), None, BORDE, round(1.5 * z))
    r = MIC / 2 - 1
    d.ellipse(at(cx - r, cy - r, cx + r, cy + r), FONDO, color, round(2 * z))
    top, tall, wide, arc = cy - MIC * .29, MIC * .34, MIC * .23, MIC * .21
    d.rounded_rectangle(at(cx - wide / 2, top, cx + wide / 2, top + tall), wide / 2 * z, color)
    y = top + tall - arc * 1.05
    d.arc(at(cx - arc, y, cx + arc, y + arc * 1.8), 20, 160, color, round(1.9 * z))
    y += arc * 1.8 * .9
    line((cx, y, cx, y + MIC * .11), color, 1.9)
    if asleep:
        line((cx - 11, cy + 11, cx + 11, cy - 11), color, 2.6)
    # fichas, a la derecha
    font = _font(round(PX_CHIP * z), NEGRITA)
    left = PAD + MIC + GAP
    placed, right = chips_fit(measure(font), chips, width - PAD - 5, left + PISO_TEXTO)
    for text, filled, chip_color, x0, x1 in placed:
        box = at(x0, (ALTO - CHIP_ALTO) / 2, x1, (ALTO + CHIP_ALTO) / 2)
        d.rounded_rectangle(box, 6 * z, chip_color if filled else None, chip_color, round(1.5 * z))
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2), text, FONDO if filled else chip_color, font, anchor="mm")
    # línea de arriba, y debajo el modo y el estado
    room = right - left - GAP
    font = _font(round(PX_HABLA * z), NEGRITA)
    d.text(at(left, 17.5), fit_text(measure(font), main, room), main_color, font, anchor="ls")
    font, thin = _font(round(PX_LINEA2 * z), NEGRITA), _font(round(PX_LINEA2 * z), NORMAL)
    d.text(at(left, 36.5), name, BLANCO, font, anchor="ls")
    x = left + measure(font)(name) + 7
    d.ellipse(at(x, 28, x + 7, 35), dot or color)
    d.text(at(x + 12, 36.5), fit_text(measure(thin), status, left + room - x - 12), BLANCO, thin, anchor="ls")
    return image.resize((round(width * scale), round(ALTO * scale)), Image.LANCZOS)


def for_window(image):
    """El PNG para una ventana que solo sabe de píxeles transparentes u opacos."""
    alpha = image.getchannel("A").point(lambda a: 255 if a > 127 else 0)
    flat = Image.new("RGB", image.size, CLAVE)
    flat.paste(image.convert("RGB"), (0, 0), alpha)
    out = io.BytesIO()
    flat.save(out, "PNG", compress_level=1)
    return out.getvalue()
