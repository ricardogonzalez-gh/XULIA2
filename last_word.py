"""Dictando, "seleccionar palabra": la última, con los signos que lleve detrás, para decir otra encima.

Se selecciona por UI Automation y no con Mayús+flecha: con el bloqueo numérico puesto, esas teclas mueven el cursor sin seleccionar."""
import re

from text_editing import _CHARACTER, _END, _START, Document

NEAR = 200      # caracteres que se miran antes del cursor


def last_word(before):
    """La última palabra de la línea, tal como la borraría "borrar palabra"; "" si no la hay."""
    found = re.search(r"\w+[^\w\n]*\Z", before)
    return found.group() if found else ""


def select_last_word(document=None):
    """La palabra seleccionada; "" si delante del cursor no hay ninguna; None si aquí no se puede leer."""
    document = document or Document()
    before = document.before(NEAR)
    if before is None:
        return None
    word = last_word(before)
    if word:
        selection = document._selection(document._pattern())
        place = selection.Clone()
        place.MoveEndpointByRange(_END, selection, _START)
        place.MoveEndpointByUnit(_START, _CHARACTER, -len(word))
        place.Select()
    return word
