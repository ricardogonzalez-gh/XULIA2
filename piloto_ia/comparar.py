"""Compara modelos y reconocedores con las mismas frases, y dice cuáles cumplen las marcas del plan.

    python piloto_ia/comparar.py --texto --modelos gemma-4-12b          (frases de ejemplo, sin grabar nada)
    python piloto_ia/comparar.py --modelos gemma-4-12b qwen3.5-9b       (grabaciones ya transcritas)

Cada frase sigue el camino previsto: si es entera un atajo exacto, decide el atajo; si no, el modelo.
Los textos de las personas y los resultados quedan en la carpeta privada.
"""
import argparse
import os
import time

from comun import (IDIOMAS, atajo_exacto, cargar_atajos, cargar_json, carpeta_privada, evaluar, guardar_json, leer_json,
                   percentil, utf8_en_consola)
from decidir import Decisor
from servidor import Servidor
from transcribir import sesiones

# marcas del plan para una persona: 60 pedidos y 30 frases de conversación
MINIMO_BIEN = 0.9          # 54 de 60
MAXIMO_MAL = 1
MAXIMO_DISPAROS = 0
MAXIMO_MEDIANA = 1.5       # s de la estación: voz local + modelo


def conjuntos_texto(idiomas):
    """Las frases escritas de ejemplo, con la misma forma que las transcripciones."""
    ejemplos = leer_json('ejemplos_texto.json')
    return [{'persona': 'ejemplo', 'idioma': i, 'voz': 'texto',
             'frases': {e['id']: {'texto': e[i], 'segundos': 0} for e in ejemplos}} for i in idiomas]


def conjuntos_grabados(persona, idiomas, voces):
    salida = []
    for indice, carpeta in sesiones(persona):
        if indice['idioma'] not in idiomas:
            continue
        grabadas = {i for i, f in indice['frases'].items() if f.get('archivo')}
        for voz, frases in cargar_json(os.path.join(carpeta, 'transcripciones.json'), {}).items():
            if voces and voz not in voces:
                continue
            frases = {i: f for i, f in frases.items() if i in grabadas}
            if len(frases) < len(grabadas):
                print(f"AVISO: {indice['persona']}-{indice['idioma']} con {voz}: faltan "
                      f"{len(grabadas) - len(frases)} frases por transcribir.")
            if frases:
                salida.append({'persona': indice['persona'], 'idioma': indice['idioma'], 'voz': voz, 'frases': frases})
    return salida


def decidir_conjunto(conjunto, decisor, atajos, situaciones):
    filas = []
    for situacion in situaciones:
        frase = conjunto['frases'].get(situacion['id'])
        if frase is None:
            continue
        texto = frase['texto']
        clave = atajo_exacto(texto, atajos)
        if not texto.strip():
            decision = {'comando': 'ninguno', 'valor': '', 'segundos': 0, 'error': None}
            via = 'vacío'
        elif clave:
            decision = {'comando': clave, 'valor': '', 'segundos': 0, 'error': None}
            via = 'atajo'
        else:
            decision = decisor.decidir(texto)
            via = 'modelo'
        filas.append({'id': situacion['id'], 'tipo': situacion['tipo'], 'texto': texto, 'espera': situacion['espera'],
                      'via': via, **decision, 'segundos_voz': frase['segundos'],
                      'nota': evaluar(situacion, decision['comando'], decision['valor'])})
    return filas


def resumir(filas, voz):
    """Cuenta y aplica las marcas. Sin las 90 frases o con errores de conexión no hay veredicto."""
    pedidos = [f for f in filas if f['tipo'] == 'pedido']
    charla = [f for f in filas if f['tipo'] == 'conversacion']
    # la voz de Google no gasta la estación; la local sí
    local = 0 if voz in ('google', 'texto') else 1
    tiempos = [f['segundos'] + local * f['segundos_voz'] for f in filas]
    r = {'pedidos': len(pedidos), 'bien': sum(f['nota'] == 'bien' for f in pedidos),
         'mal': sum(f['nota'] == 'mal' for f in pedidos), 'conversaciones': len(charla),
         'disparos': sum(f['nota'] == 'mal' for f in charla), 'errores': sum(bool(f['error']) for f in filas),
         'mediana': percentil(tiempos, 50), 'p95': percentil(tiempos, 95)}
    fallos = []
    if r['bien'] < MINIMO_BIEN * r['pedidos']:
        fallos.append('acierta poco')
    if r['mal'] > MAXIMO_MAL:
        fallos.append('acciones equivocadas')
    if r['disparos'] > MAXIMO_DISPAROS:
        fallos.append('se dispara con la conversación')
    if r['mediana'] is not None and r['mediana'] > MAXIMO_MEDIANA:
        fallos.append('lento')
    total = len(leer_json('situaciones.json'))
    if r['errores']:
        r['veredicto'] = f"sin veredicto: {r['errores']} errores de conexión"
    elif len(filas) < total:
        r['veredicto'] = f"sin veredicto: {len(filas)} de {total} frases" + (f" ({', '.join(fallos)})" if fallos else '')
    else:
        r['veredicto'] = 'NO CUMPLE: ' + ', '.join(fallos) if fallos else 'CUMPLE'
    return r


def informe(resultados):
    comandos = {c['clave']: c for c in leer_json('comandos.json')}
    lineas = ['# Comparación del piloto', '',
              f"Marcas: {MINIMO_BIEN:.0%} de pedidos bien, hasta {MAXIMO_MAL} acción equivocada, {MAXIMO_DISPAROS} disparos "
              f"con conversación y mediana de la estación de hasta {MAXIMO_MEDIANA} s.", '',
              '| Modelo | Voz | Persona | Idioma | Pedidos bien | Acción equivocada | Disparos | Mediana | p95 | Resultado |',
              '|---|---|---|---|---|---|---|---|---|---|']
    for r in resultados:
        s = r['resumen']
        lineas.append(f"| {r['modelo']} | {r['voz']} | {r['persona']} | {r['idioma']} | {s['bien']}/{s['pedidos']} | {s['mal']} | "
                      f"{s['disparos']}/{s['conversaciones']} | {s['mediana']:.2f} s | {s['p95']:.2f} s | {s['veredicto']} |")
    for r in resultados:
        malas = [f for f in r['filas'] if f['nota'] != 'bien']
        if malas:
            lineas += ['', f"## {r['modelo']} · {r['voz']} · {r['persona']} · {r['idioma']}: lo que falló", '']
        for f in malas:
            riesgo = ' (de riesgo: pediría confirmación)' if comandos.get(f['comando'], {}).get('riesgo') else ''
            valor = f" [{f['valor']}]" if f['valor'] else ''
            lineas.append(f"- {f['id']} «{f['texto']}»: {f['comando']}{valor}{riesgo}; se esperaba {' o '.join(f['espera'])}"
                          + (f"; error {f['error']}" if f['error'] else ''))
    return '\n'.join(lineas) + '\n'


def main():
    utf8_en_consola()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--modelos', nargs='+', default=['gemma-4-12b'],
                   help='de modelos.json (' + ', '.join(leer_json('modelos.json')) + ') o la ruta de un .gguf')
    p.add_argument('--texto', action='store_true', help='usar las frases escritas de ejemplo')
    p.add_argument('--voces', nargs='+', help='solo estos reconocedores')
    p.add_argument('--persona')
    p.add_argument('--idiomas', nargs='+', choices=IDIOMAS, default=list(IDIOMAS))
    p.add_argument('--solo', nargs='+', metavar='ID', help='solo estas situaciones (P01 C03...), para una prueba rápida')
    a = p.parse_args()
    fichas = leer_json('modelos.json')
    for modelo in a.modelos:
        if modelo not in fichas and not os.path.isfile(modelo):
            raise SystemExit(f"No conozco el modelo {modelo}. Opciones: {', '.join(fichas)}")
    conjuntos = conjuntos_texto(a.idiomas) if a.texto else conjuntos_grabados(a.persona, a.idiomas, a.voces)
    if not conjuntos:
        raise SystemExit("No hay transcripciones. Antes: grabar.py y transcribir.py (o usa --texto).")
    situaciones = [s for s in leer_json('situaciones.json') if not a.solo or s['id'] in a.solo]
    resultados, ruta = medir(a.modelos, conjuntos, situaciones)
    if not resultados:
        raise SystemExit("Ningún modelo llegó a responder.")
    print('\n' + informe(resultados) + '\nGuardado en ' + ruta)
    for clave in aprobar(resultados):
        print("APROBADO para XULIA2:", clave)


def aprobar(resultados):
    """Anota en aprobado.json qué idioma/modelo/voz cumplió con personas; sin eso ia.py solo sugiere.

    Las frases escritas de ejemplo no cuentan. Si alguien no cumple, la combinación deja de estar aprobada."""
    ruta = os.path.join(carpeta_privada(), 'aprobado.json')
    lista, nuevas = cargar_json(ruta, {}), {}
    for r in resultados:
        if r['voz'] == 'texto' or r['resumen']['veredicto'].startswith('sin'):
            continue
        clave = f"{r['idioma']}/{r['modelo']}/{r['voz']}"
        nuevas[clave] = nuevas.get(clave, True) and r['resumen']['veredicto'] == 'CUMPLE'
    for clave, cumple in nuevas.items():
        if cumple:
            lista[clave] = time.strftime('%Y-%m-%d')
        else:
            lista.pop(clave, None)
    if nuevas:
        guardar_json(ruta, lista)
    return [c for c, cumple in nuevas.items() if cumple]


def medir(modelos, conjuntos, situaciones):
    """(resultados, ruta del informe). Guarda después de cada conjunto."""
    base = os.path.join(carpeta_privada('resultados'), time.strftime('comparacion-%Y%m%d-%H%M%S'))
    resultados = []
    for modelo in modelos:
        nombre = os.path.basename(modelo)
        print(f"Cargando {nombre} (la primera vez se descarga)...")
        try:
            with Servidor(modelo) as url:
                for conjunto in conjuntos:
                    decisor = Decisor(url, conjunto['idioma'], espera=300)
                    decisor.decidir('.')   # la primera petición lee toda la lista: no se mide
                    filas = decidir_conjunto(conjunto, decisor, cargar_atajos(conjunto['idioma']), situaciones)
                    resultados.append({'modelo': nombre, 'voz': conjunto['voz'], 'persona': conjunto['persona'],
                                       'idioma': conjunto['idioma'], 'resumen': resumir(filas, conjunto['voz']), 'filas': filas})
                    guardar_json(base + '.json', resultados)   # si un modelo falla, lo anterior no se pierde
        except SystemExit as exc:
            print(f"{nombre}: {exc}")
    with open(base + '.md', 'w', encoding='utf-8') as f:
        f.write(informe(resultados))
    return resultados, base + '.md'


if __name__ == '__main__':
    main()
