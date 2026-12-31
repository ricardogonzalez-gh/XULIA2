"""Dictando, "seleccionar palabra": la última, con los signos que lleve detrás, para decir otra encima."""
import re


def last_word(before):
    """La última palabra de la línea, tal como la borraría "borrar palabra"; "" si no la hay."""
    found = re.search(r"\w+[^\w\n]*\Z", before)
    return found.group() if found else ""
