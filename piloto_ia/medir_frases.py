"""Repite con el modelo encendido las frases conocidas, para ver si un cambio en las instrucciones empeora la elección.

    python piloto_ia/medir_frases.py              escritas y de control (dos o tres minutos)
    python piloto_ia/medir_frases.py voz          además, las transcripciones de p01-pt guardadas en este equipo

Referencia del 30/12/2026: escritas 59 de 60 pedidos y 30 de 30 conversaciones; control 59 de 60 en total.
Con «voz» salen en pantalla frases de una persona: no copiar el resultado al repositorio.
"""
import collections
import os
import sys

from comun import cargar_json, carpeta_privada, evaluar, leer_json
from decidir import Decisor
from servidor import PUERTO


def frases(con_voz=False):
    """(grupo, situación, frase)."""
    situaciones = {s['id']: s for s in leer_json('situaciones.json')}
    for e in leer_json('ejemplos_texto.json'):
        yield 'escritas', situaciones[e['id']], e['pt']
    for i, (frase, espera) in enumerate(leer_json('frases_control.json'), 1):
        yield 'control', {'id': f'N{i:02d}', 'tipo': 'conversacion' if espera == 'ninguno' else 'pedido', 'espera': espera.split()}, frase
    if con_voz:
        dichas = cargar_json(os.path.join(carpeta_privada(), 'grabaciones', 'p01-pt', 'transcripciones.json'), {})
        for clave, dicho in dichas.get('local', {}).items():
            yield 'voz', situaciones[clave], dicho['texto']


def main():
    decisor, cuenta = Decisor(f'http://127.0.0.1:{PUERTO}', 'pt', espera=60), collections.Counter()
    for grupo, situacion, frase in frases('voz' in sys.argv[1:]):
        r = decisor.decidir(frase)
        if r['error']:
            sys.exit(f"El modelo no contesta: {r['error']}")
        nota = evaluar(situacion, r['comando'], r['valor'])
        cuenta[grupo, situacion['tipo'], nota] += 1
        if nota != 'bien':
            print(f"{grupo} {situacion['id']} {nota}: {frase} -> {r['comando']} {r['valor']}", flush=True)
    for clave, n in sorted(cuenta.items()):
        print(*clave, n)


if __name__ == '__main__':
    main()
