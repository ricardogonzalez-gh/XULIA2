"""Mide cuántas personas aguanta la estación a la vez.

    python piloto_ia/carga.py --modelo gemma-4-12b
    python piloto_ia/carga.py --modelo gemma-4-12b --con-whisper grabacion.wav

Cada usuario simulado pide algo, espera la respuesta y deja pasar una pausa al azar, con la media de pedidos por
minuto indicada. Con --con-whisper cada pedido pasa antes por Whisper en la misma placa, de uno en uno.
"""
import argparse
import os
import random
import threading
import time

from comun import IDIOMAS, carpeta_privada, guardar_json, leer_json, percentil, utf8_en_consola
from decidir import Decisor
from servidor import Servidor

MAXIMO_P95 = 3.0
GRUPOS = [1, 3, 5, 8, 10, 15]


def simular(usuarios, segundos, por_minuto, responder, semilla=1):
    """Tiempos de respuesta y errores. responder(usuario, n) -> error o None."""
    tiempos, errores, cerrojo = [], [], threading.Lock()
    inicio = time.perf_counter()

    def usuario(u):
        azar = random.Random(semilla * 1000 + u)
        n = 0
        while True:
            time.sleep(azar.expovariate(por_minuto / 60))
            pedido = time.perf_counter()
            if pedido - inicio > segundos:
                return
            error = responder(u, n)
            n += 1
            with cerrojo:
                tiempos.append(time.perf_counter() - pedido)
                if error:
                    errores.append(error)

    hilos = [threading.Thread(target=usuario, args=(u,)) for u in range(usuarios)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return tiempos, errores


def main():
    utf8_en_consola()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--modelo', default='gemma-4-12b')
    p.add_argument('--usuarios', nargs='+', type=int, default=GRUPOS)
    p.add_argument('--segundos', type=int, default=180, help='duración de cada grupo')
    p.add_argument('--por-minuto', type=float, default=4, help='pedidos por minuto de cada usuario (4 normal, 10 intenso)')
    p.add_argument('--turnos', type=int, default=4, help='respuestas que el modelo atiende a la vez')
    p.add_argument('--con-whisper', metavar='WAV', help='reconocer este WAV con Whisper antes de cada pedido')
    a = p.parse_args()
    if min(a.usuarios) < 1 or a.segundos <= 0 or a.por_minuto <= 0 or a.turnos < 1:
        raise SystemExit("Los usuarios, los segundos, los pedidos por minuto y los turnos tienen que ser mayores que cero.")
    ejemplos = leer_json('ejemplos_texto.json')
    voz, cerrojo_voz = None, threading.Lock()
    if a.con_whisper:
        from transcribir import motor_whisper
        voz = motor_whisper('pt', 'cuda')
        voz(a.con_whisper)
    filas = []
    with Servidor(a.modelo, a.turnos) as url:
        decisores = [Decisor(url, i, espera=60) for i in IDIOMAS]
        # calienta todos los turnos en los dos idiomas a la vez, como estarían a media mañana
        calor = [threading.Thread(target=decisores[n % 2].decidir, args=('.',)) for n in range(a.turnos * 2)]
        for h in calor:
            h.start()
        for h in calor:
            h.join()

        def responder(u, n):
            if voz:
                with cerrojo_voz:
                    voz(a.con_whisper)
            idioma = IDIOMAS[u % 2]
            return decisores[u % 2].decidir(ejemplos[(u * 17 + n) % len(ejemplos)][idioma])['error']

        for usuarios in a.usuarios:
            tiempos, errores = simular(usuarios, a.segundos, a.por_minuto, responder)
            p95 = percentil(tiempos, 95)
            fila = {'usuarios': usuarios, 'pedidos': len(tiempos), 'errores': len(errores),
                    'mediana': percentil(tiempos, 50), 'p95': p95,
                    'cumple': bool(tiempos) and not errores and p95 <= MAXIMO_P95}
            filas.append(fila)
            if not tiempos:
                print(f"{usuarios:3} usuarios: ningún pedido en ese tiempo; sube --segundos")
                continue
            print(f"{usuarios:3} usuarios: {len(tiempos):4} pedidos, mediana {fila['mediana']:.2f} s, p95 {p95:.2f} s, "
                  f"{len(errores)} errores  {'CUMPLE' if fila['cumple'] else 'NO CUMPLE'}")
            if len(tiempos) < 20:
                print("      (menos de 20 pedidos: el p95 es orientativo)")
    ruta = os.path.join(carpeta_privada('resultados'), time.strftime('carga-%Y%m%d-%H%M%S.json'))
    guardar_json(ruta, {'opciones': vars(a), 'grupos': filas})
    print("Guardado en", ruta)


if __name__ == '__main__':
    main()
