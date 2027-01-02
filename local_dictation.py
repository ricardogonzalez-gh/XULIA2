"""Lo que escribe el modelo del propio equipo, puesto como lo espera dictation.py.

El modelo puntúa solo, empieza siempre con mayúscula y no conoce las cifras ni el guion. Aquí:
  - si la persona dijo la puntuación ("vírgula"), manda ella: se quita la del modelo, que si no saldría repetida;
  - si no la dijo, quedan sus comas, pero no el punto final: lo pone en cada pausa, también a mitad de una frase. Si toca,
    lo escribe natural_punctuation.py al empezar la frase siguiente;
  - la mayúscula del principio la decide dictation.py, que sabe qué hay escrito antes;
  - "vinte e cinco de março" pasa a "25 de março", y "enviá lo" a "enviá-lo";
  - "novaempresa ponto com ponto br" pasa a "novaempresa.com.br".
"""
import re

import dictation

_ONES = {
    "pt": "zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove",
    "es": "cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis diecisiete dieciocho diecinueve "
          "veinte veintiuno veintidós veintitrés veinticuatro veinticinco veintiséis veintisiete veintiocho veintinueve",
}
_TENS = {"pt": "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa", "es": "veinte treinta cuarenta cincuenta sesenta setenta ochenta noventa"}
_HUNDREDS = {"pt": "cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos",
             "es": "ciento doscientos trescientos cuatrocientos quinientos seiscientos setecientos ochocientos novecientos"}
_ALSO = {"pt": {"uma": 1, "duas": 2, "catorze": 14, "cem": 100, "duzentas": 200, "trezentas": 300, "quatrocentas": 400, "quinhentas": 500,
                "seiscentas": 600, "setecentas": 700, "oitocentas": 800, "novecentas": 900},
         "es": {"un": 1, "una": 1, "cien": 100, "doscientas": 200, "trescientas": 300, "quinientas": 500}}
_AND = {"pt": "e", "es": "y"}
_PERCENT = {"pt": "por cento", "es": "por ciento"}
_NUMBERED = {"pt": "dia|número|página|artigo|item|sala|apartamento|capítulo", "es": "día|número|página|artículo|sala|apartamento|capítulo"}
_AT = {"pt": "às as das pelas", "es": "las"}      # detrás va una hora: "às quatorze e trinta" -> às 14:30
_HOURS, _MINUTES = ("hora", "horas"), ("minuto", "minutos")
SMALL = 10          # hasta aquí se deja en palabras: "três caixas"
DIGITS_IN_A_ROW = 4     # "dois um nove oito...": un teléfono; con menos puede ser contar

_HYPHENS = {"pt": (
    (r"\b(segunda|terça|quarta|quinta|sexta) (feiras?)\b", r"\1-\2"),
    (r"\b(\w{2,}[áêéíôi]) (l[oa]s?)\b", r"\1-\2"),      # enviá-lo; el adverbio lleva tilde: "está lá"
    (r"\b(pós|pré) (gradua\w+|operatóri\w+|vendas?|produ\w+|escola\w*|natal|requisitos?|candidat\w+)\b", r"\1-\2"),
    (r"\b(recém) (nascid|chegad|casad|formad|contratad)(\w+)\b", r"\1-\2\3"),
    (r"\b(e) (mails?)\b", r"\1-\2"),
    (r"\b(bem) (vind[oa]s?|estar)\b", r"\1-\2"),
    (r"\b(mal) (estar)\b", r"\1-\2"),
    (r"\b(guarda) (chuvas?|roupas?|costas)\b", r"\1-\2"),
    (r"\b(meio) (dia)\b(?! de\b)", r"\1-\2"),
    (r"\b(meia) (noite)\b", r"\1-\2"),
    (r"\b(vice) (president[ea]s?|diretor[ae]?s?)\b", r"\1-\2"),
)}


def _values(language):
    values = {word: value for value, word in enumerate(_ONES[language].split())}
    values.update({word: (position + 2) * 10 for position, word in enumerate(_TENS[language].split())})
    values.update({word: (position + 1) * 100 for position, word in enumerate(_HUNDREDS[language].split())})
    return {**values, **_ALSO[language]}


def _number_at(words, start, values, joint):
    """(valor, cuántas palabras) del número más largo que empieza en `start`; (None, 0) si ahí no hay ninguno."""
    total = block = 0
    limit, position, end = 1000, start, start
    thousand = False
    while position < len(words):
        word = words[position]
        if word == joint and end > start and position == end:
            position += 1
            continue
        if word == "mil" and not thousand and (position == end):
            total, block, thousand, limit = (block or 1) * 1000, 0, True, 1000
        elif word in values and values[word] < limit and (values[word] or end == start):
            value = values[word]
            block += value
            limit = 100 if value >= 100 else 10 if value >= 20 and value % 10 == 0 else 1
        else:
            break
        position += 1
        end = position
    return (total + block, end - start) if end > start else (None, 0)


def _time_at(words, start, values, joint):
    """("14:30", cuántas palabras) de la hora con minutos que empieza en `start`; (None, 0) si no la hay."""
    hour, size = _number_at(words, start, values, joint)
    if not size or hour > 23:
        return None, 0
    end = start + size
    end += end < len(words) and words[end] in _HOURS
    if end >= len(words) or words[end] != joint:
        return None, 0
    minutes, size = _number_at(words, end + 1, values, joint)
    end += 1 + size
    named = end < len(words) and words[end] in _MINUTES
    if not size or not 0 < minutes < 60 or (minutes < 10 and not named):    # "das duas e três pessoas"
        return None, 0
    return f"{hour}:{minutes:02d}", end + named - start


def with_digits(text, language):
    """Los números en cifras, como los escribe Google: "vinte e cinco" -> 25, "quinze por cento" -> 15%. Los pequeños, no."""
    language = language[:2]
    if language not in _ONES:
        return text
    values, joint = _values(language), _AND[language]
    tokens = re.findall(r"\w+|\W+", text)
    words = [token.lower() for token in tokens[::2]] if re.match(r"\w", text) else None
    if words is None:
        return text
    gaps = tokens[1::2] + [""] * (len(words) - len(tokens[1::2]))     # lo que hay detrás de cada palabra
    result, position = [], 0
    while position < len(words):
        # cifras sueltas seguidas, aunque el modelo las separe con comas
        row = position
        while row < len(words) and (values.get(words[row], 99) < 10 or (language == "pt" and words[row] == "meia" and row > position)):
            row += 1
            if gaps[row - 1] not in (" ", ", "):
                break
        if row - position >= DIGITS_IN_A_ROW:
            result.append("".join(str(values.get(word, 6)) for word in words[position:row]) + gaps[row - 1])
            position = row
            continue
        plain = position        # hasta dónde solo hay espacios: "vinte, trinta" son dos números
        while plain < len(words) and gaps[plain] == " ":
            plain += 1
        if position and words[position - 1] in _AT[language].split():
            time, size = _time_at(words[:plain + 1], position, values, joint)
            if size:
                result.append(time + gaps[position + size - 1])
                position += size
                continue
        value, size = _number_at(words[:plain + 1], position, values, joint)
        if not size or (words[position] in ("cento", "ciento") and size == 1):
            result.append(tokens[2 * position] + gaps[position])
            position += 1
            continue
        after = " ".join(words[position + size:position + size + 2])
        numbered = position and re.fullmatch(_NUMBERED[language], words[position - 1]) and value > 1
        alone = size == 1 and words[position] in ("cem", "cien", "mil")
        last = gaps[position + size - 1]
        if after == _PERCENT[language] and last == " ":
            result.append(f"{value}%" + gaps[position + size + 1])
            position += size + 2
            continue
        if (value > SMALL and not alone) or numbered:
            result.append(str(value) + last)
        else:
            result += [tokens[2 * i] + gaps[i] for i in range(position, position + size)]
        position += size
    return "".join(result)


_BEFORE_A_NOUN = "o do no ao um pelo este esse nosso todo de el del al un nuestro".split()


def _bare(text):
    return " ".join(re.sub(r"[.,?!]", " ", text).split())


# "cheguei a esse ponto com ele" no es una dirección: tiene que acabar ahí, o seguir con el país
_ADDRESS = {"pt": r"\b(?!(?:[ao]s?|ao|aos|um|uns|no|do|neste|nesse|naquele|deste|desse|este|esse|aquele|que|outro|mesmo|certo|e|de|em|ponto)\b)([\w-]{2,}),? ponto,? "
                  r"(com|org|net|gov|edu)(?:,? ponto,? (br|pt)\b|(?=\W*\Z|[,;.?!]))",
            "es": r"\b(?!(?:el|los|un|unos|al|del|este|ese|aquel|qué|que|otro|mismo|cierto|y|de|en|punto)\b)([\w-]{2,}),? punto,? (com|org|net|gob|edu)(?:,? punto,? (es|mx|ar)\b|(?=\W*\Z|[,;.?!]))"}


def with_addresses(text, language):
    def join(found):
        return ".".join(part.lower() for part in found.groups() if part)
    rule = _ADDRESS.get(language[:2])
    return re.sub(rule, join, text, flags=re.I) if rule else text


def says_the_signs(text, rules, literal="literal"):
    """¿La persona dijo la puntuación, además de las palabras?"""
    return dictation.has_orders(_bare(text), rules, literal)


def _not_the_coast(text, rules, literal):
    """"litoral vírgula" es "literal vírgula", salvo que delante haya un artículo: "no litoral, ..."."""
    def word(found):
        before = text[:found.start()].split()
        signs = any(pattern.match(text, found.end()) for pattern, _ in rules)
        return literal + " " if signs and (not before or before[-1].lower() not in _BEFORE_A_NOUN) else found.group()
    return re.sub(r"\blitoral[ ,]+", word, text, flags=re.I) if literal == "literal" else text


def as_dictated(text, rules, language, literal="literal"):
    text = with_addresses(_not_the_coast(" ".join(text.split()), rules, literal), language)
    if says_the_signs(text, rules, literal):
        text = _bare(text)
    else:
        text = text.rstrip(" .,")
    if text[:1].isupper() and not text[1:2].isupper():
        text = text[0].lower() + text[1:]
    text = with_digits(text, language)
    for pattern, output in _HYPHENS.get(language[:2], ()):
        text = re.sub(pattern, output, text)
    return text
