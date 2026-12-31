"""El programa de prueba del piloto: datos en las dos lenguas, privacidad, evaluación y grabador.

Sin micrófono, sin placa y sin modelos.
    python -m unittest tests.test_piloto
"""
import ast
import contextlib
import hashlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'piloto_ia'))
sys.dont_write_bytecode = True

import carga
import comparar
import comun
import decidir
import grabar
import preparar
import servidor
import transcribir

COMANDOS = comun.leer_json('comandos.json')
SITUACIONES = comun.leer_json('situaciones.json')
EJEMPLOS = comun.leer_json('ejemplos_texto.json')


def acciones_de_xulia():
    """Claves de _command_handlers, leídas del código: así la prueba no necesita Windows."""
    with open(os.path.join(RAIZ, 'xulia2.py'), encoding='utf-8') as f:
        arbol = ast.parse(f.read())
    es_tabla = lambda n: getattr(n, 'attr', '') == '_command_handlers'
    acciones = set()
    for nodo in ast.walk(arbol):
        if not isinstance(nodo, ast.Assign):
            continue
        destino = nodo.targets[0]
        if es_tabla(destino) and isinstance(nodo.value, ast.Dict):
            acciones |= {k.value for k in nodo.value.keys if isinstance(k, ast.Constant)}
        elif isinstance(destino, ast.Subscript) and es_tabla(destino.value) and isinstance(destino.slice, ast.Constant):
            acciones.add(destino.slice.value)
    with open(os.path.join(RAIZ, 'everyday.py'), encoding='utf-8') as f:
        atajos = next(n.value for n in ast.parse(f.read()).body if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'SHORTCUTS')
    if acciones:
        return acciones | set(ast.literal_eval(atajos))
    raise AssertionError("no encuentro _command_handlers en xulia2.py")


class Privada(unittest.TestCase):
    """Cada prueba con su carpeta privada."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        parche = mock.patch.dict(os.environ, {'XULIA2_PILOTO': self.tmp.name})
        parche.start()
        self.addCleanup(parche.stop)


class Datos(unittest.TestCase):
    def test_todo_esta_en_portugues_y_en_espanol(self):
        for lista in (COMANDOS, SITUACIONES, EJEMPLOS):
            for d in lista:
                for idioma in comun.IDIOMAS:
                    self.assertTrue(d.get(idioma, '').strip(), d)
        for textos in (grabar.TEXTOS, grabar.MANDOS, decidir.TEXTOS, preparar.TEXTOS):
            self.assertEqual(set(textos['pt']), set(textos['es']))

    def test_cada_orden_existe_en_xulia(self):
        acciones = acciones_de_xulia()
        self.assertEqual([c['clave'] for c in COMANDOS if c['clave'] not in acciones], [])

    def test_sin_claves_repetidas(self):
        for claves in ([c['clave'] for c in COMANDOS], [s['id'] for s in SITUACIONES], [e['id'] for e in EJEMPLOS]):
            self.assertEqual(len(claves), len(set(claves)))

    def test_situaciones(self):
        claves = {c['clave'] for c in COMANDOS} | {comun.NINGUNO}
        self.assertEqual(sum(s['tipo'] == 'pedido' for s in SITUACIONES), 60)
        self.assertEqual(sum(s['tipo'] == 'conversacion' for s in SITUACIONES), 30)
        self.assertEqual([s['id'] for s in SITUACIONES], [e['id'] for e in EJEMPLOS])
        for s in SITUACIONES:
            self.assertLessEqual(set(s['espera']), claves, s['id'])
            if s['tipo'] == 'conversacion':
                self.assertEqual(s['espera'], [comun.NINGUNO])

    def test_los_ejemplos_no_chocan_con_un_atajo_equivocado(self):
        por_id = {s['id']: s for s in SITUACIONES}
        for idioma in comun.IDIOMAS:
            atajos = comun.cargar_atajos(idioma)
            self.assertGreater(len(atajos), 50)
            for e in EJEMPLOS:
                clave = comun.atajo_exacto(e[idioma], atajos)
                if clave:
                    self.assertIn(clave, por_id[e['id']]['espera'], (e['id'], e[idioma]))


class Comun(Privada):
    def test_la_carpeta_privada_no_puede_estar_en_el_repositorio(self):
        for dentro in (RAIZ, os.path.join(RAIZ, 'datos')):
            with mock.patch.dict(os.environ, {'XULIA2_PILOTO': dentro}), self.assertRaises(SystemExit):
                comun.carpeta_privada('grabaciones')
        self.assertFalse(os.path.exists(os.path.join(RAIZ, 'datos')))

    def test_nombre_valido(self):
        self.assertEqual(comun.nombre_valido('p01'), 'p01')
        for malo in ('', '../x', 'José', 'a b', None):
            with self.assertRaises(SystemExit):
                comun.nombre_valido(malo)

    def test_el_atajo_exige_la_frase_entera(self):
        for idioma, frase in (('pt', 'minimizar janela'), ('es', 'minimizar ventana')):
            atajos = comun.cargar_atajos(idioma)
            self.assertEqual(comun.atajo_exacto(frase + '.', atajos), 'minimizar_ventana')
            self.assertIsNone(comun.atajo_exacto('ontem tentei ' + frase + ' e nada', atajos))

    def test_evaluar(self):
        s = {'espera': ['solapa_numero'], 'valor': ['3']}
        self.assertEqual(comun.evaluar(s, 'solapa_numero', 'três'), 'bien')
        self.assertEqual(comun.evaluar(s, 'solapa_numero', '2'), 'mal')
        self.assertEqual(comun.evaluar(s, 'ninguno'), 'nada')
        self.assertEqual(comun.evaluar({'espera': ['ninguno']}, 'cerrar_ventana'), 'mal')
        self.assertEqual(comun.evaluar({'espera': ['ninguno']}, 'ninguno'), 'bien')

    def test_percentil(self):
        self.assertIsNone(comun.percentil([], 95))
        self.assertEqual(comun.percentil([1], 95), 1)
        self.assertEqual(comun.percentil(list(range(1, 101)), 95), 95)


class Decidir(unittest.TestCase):
    """Contra un servidor falso con la forma de llama-server."""

    def responder(self, cuerpo, estado=200):
        recibido = {}

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                recibido['llave'] = self.headers.get('Authorization')
                recibido['pedido'] = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                datos = cuerpo.encode('utf-8')
                self.send_response(estado)
                self.send_header('Content-Length', str(len(datos)))
                self.end_headers()
                self.wfile.write(datos)

            def log_message(self, *_):
                pass

        s = http.server.HTTPServer(('127.0.0.1', 0), Manejador)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f'http://127.0.0.1:{s.server_port}', recibido

    @staticmethod
    def mensaje(contenido):
        return json.dumps({'choices': [{'message': {'content': contenido}}]})

    def test_orden_valida(self):
        url, recibido = self.responder(self.mensaje('{"comando": "minimizar_ventana", "valor": ""}'))
        d = decidir.Decisor(url, 'es', llave='abc').decidir('quita esto de delante')
        self.assertEqual((d['comando'], d['error']), ('minimizar_ventana', None))
        self.assertEqual(recibido['llave'], 'Bearer abc')
        self.assertIn('quita esto de delante', recibido['pedido']['messages'][1]['content'])

    def test_cualquier_fallo_es_ninguno(self):
        for cuerpo, estado in ((self.mensaje('{"comando": "formatear_disco", "valor": ""}'), 200),
                               (self.mensaje('no es json'), 200), (self.mensaje(None), 200), ('{}', 200), ('caído', 500)):
            url, _ = self.responder(cuerpo, estado)
            d = decidir.Decisor(url).decidir('oi')
            self.assertEqual(d['comando'], comun.NINGUNO)
            self.assertTrue(d['error'], cuerpo)
        d = decidir.Decisor('http://127.0.0.1:1').decidir('oi')
        self.assertEqual(d['comando'], comun.NINGUNO)
        self.assertTrue(d['error'])


class Comparar(Privada):
    def filas(self, **cambios):
        filas = [{'id': s['id'], 'tipo': s['tipo'], 'nota': 'bien', 'error': None, 'segundos': 0.5, 'segundos_voz': 0.3}
                 for s in SITUACIONES]
        for i, cambio in cambios.items():
            filas[[f['id'] for f in filas].index(i)].update(cambio)
        return filas

    def test_marcas(self):
        self.assertEqual(comparar.resumir(self.filas(), 'whisper')['veredicto'], 'CUMPLE')
        self.assertIn('conversación', comparar.resumir(self.filas(C01={'nota': 'mal'}), 'texto')['veredicto'])
        self.assertIn('equivocadas', comparar.resumir(self.filas(P01={'nota': 'mal'}, P02={'nota': 'mal'}), 'texto')['veredicto'])
        siete = {f'P0{n}': {'nota': 'nada'} for n in range(1, 8)}
        self.assertIn('poco', comparar.resumir(self.filas(**siete), 'texto')['veredicto'])
        siete.pop('P07')
        self.assertEqual(comparar.resumir(self.filas(**siete), 'texto')['veredicto'], 'CUMPLE')

    def test_un_servidor_caido_no_aprueba(self):
        self.assertIn('sin veredicto', comparar.resumir(self.filas(C01={'error': 'OSError'}), 'texto')['veredicto'])
        self.assertIn('sin veredicto', comparar.resumir(self.filas()[:50], 'texto')['veredicto'])

    def test_la_voz_local_cuenta_en_el_tiempo_y_google_no(self):
        self.assertAlmostEqual(comparar.resumir(self.filas(), 'whisper')['mediana'], 0.8)
        self.assertAlmostEqual(comparar.resumir(self.filas(), 'google')['mediana'], 0.5)

    def test_el_atajo_no_llama_al_modelo(self):
        decisor = mock.Mock()
        decisor.decidir.return_value = {'comando': 'ninguno', 'valor': '', 'segundos': 1, 'error': None}
        s = {'id': 'P02', 'tipo': 'pedido', 'espera': ['minimizar_ventana']}
        conjunto = {'frases': {'P02': {'texto': 'Minimizar janela.', 'segundos': 0}}}
        fila, = comparar.decidir_conjunto(conjunto, decisor, comun.cargar_atajos('pt'), [s])
        self.assertEqual((fila['via'], fila['nota']), ('atajo', 'bien'))
        decisor.decidir.assert_not_called()


class Carga(unittest.TestCase):
    def test_simular_cuenta_pedidos_y_errores(self):
        tiempos, errores = carga.simular(3, 0.5, 1200, lambda u, n: 'fallo' if u == 0 else None)
        self.assertGreater(len(tiempos), 3)
        self.assertTrue(0 < len(errores) < len(tiempos))


class ServidorLlama(Privada):
    def test_solo_atiende_a_este_ordenador(self):
        for modelo in list(comun.leer_json('modelos.json')) + ['x.gguf']:
            a = servidor.argumentos(modelo, 4)
            self.assertEqual(a[a.index('--host') + 1], '127.0.0.1')
            self.assertEqual(a[a.index('-c') + 1], str(6144 * 4))

    def test_usa_el_archivo_descargado(self):
        archivo = os.path.join(comun.carpeta_privada('modelos'), comun.leer_json('modelos.json')['gemma-4-12b']['archivo'])
        self.assertEqual(servidor.argumentos('gemma-4-12b')[0], '-hf')
        open(archivo, 'w').close()
        self.assertEqual(servidor.argumentos('gemma-4-12b')[:2], ['-m', archivo])

    def test_no_mide_el_modelo_de_otro_servidor(self):
        import socket
        with socket.create_server(('127.0.0.1', 0)) as s, mock.patch.object(servidor, 'PUERTO', s.getsockname()[1]), \
                mock.patch.object(servidor, 'ruta_llama', return_value='x'), self.assertRaises(SystemExit) as e:
            servidor.Servidor('x.gguf').__enter__()
        self.assertIn('Ya hay una IA', str(e.exception))


class Audio:
    def __init__(self, dicho, segundos=1.0):
        self.dicho, self.segundos = dicho, segundos

    def get_wav_data(self, **_):
        return self.dicho.encode('utf-8').ljust(int(44 + 32000 * self.segundos), b'\0')


class Grabador(Privada):
    def sesion(self, guion, situaciones=None):
        """Recorre con lo que «se dice» en guion (None = silencio). Se cierra al acabarse el guion."""
        guion, pantallas = list(guion), []
        mandos = {p: k for k, frases in grabar.MANDOS['pt'].items() for p in frases}

        def oir(_):
            if not guion:
                return None
            dicho = guion.pop(0)
            return dicho if dicho is None or isinstance(dicho, Audio) else Audio(dicho)

        s = grabar.Sesion('p01', 'pt', oir, lambda a: mandos.get(a.dicho), lambda *t: pantallas.append(t), lambda: bool(guion))
        with mock.patch.object(grabar, 'orden_de', return_value=(situaciones or SITUACIONES[:3])):
            s.recorrer()
        return s, pantallas

    def archivos(self, s):
        return sorted(f for f in os.listdir(s.carpeta) if f.endswith('.wav'))

    def test_sin_permiso_no_se_guarda_nada(self):
        s, _ = self.sesion(['bom dia', 'continuar', 'minimiza isso'])
        self.assertIsNone(s.indice['permiso'])
        self.assertEqual(self.archivos(s), [])

    def test_recorrido_completo_y_continuacion(self):
        s, _ = self.sesion(['aceito', 'continuar', 'frase um', None, 'fim'])
        self.assertEqual(self.archivos(s)[0], 'P01.wav')
        # al volver no pide permiso otra vez y empieza por la segunda
        s, pantallas = self.sesion(['continuar', 'frase dois', None, 'frase três', None, 'fim'])
        self.assertEqual(self.archivos(s), ['P01.wav', 'P02.wav', 'P03.wav'])
        self.assertIn(grabar.TEXTOS['pt']['fin'], pantallas[-1])

    def test_repetir_sustituye_y_saltar_borra(self):
        s, _ = self.sesion(['aceito', 'continuar', 'errada', 'repetir', 'certa', None, 'segunda', 'pular', 'terceira', None, 'fim'])
        with open(os.path.join(s.carpeta, 'P01.wav'), 'rb') as f:
            self.assertTrue(f.read().startswith(b'certa'))
        self.assertEqual(self.archivos(s), ['P01.wav', 'P03.wav'])
        self.assertTrue(s.indice['frases']['P02']['saltada'])

    def test_pausa_antes_y_despues_de_la_frase(self):
        s, _ = self.sesion(['aceito', 'continuar', 'pausa', 'conversa na pausa', 'continuar', 'um', 'pausa', 'outra conversa',
                            'continuar', 'dois', None, 'fim'])
        self.assertEqual(self.archivos(s)[:2], ['P01.wav', 'P02.wav'])
        for nombre, texto in (('P01.wav', b'um'), ('P02.wav', b'dois')):
            with open(os.path.join(s.carpeta, nombre), 'rb') as f:
                self.assertTrue(f.read().startswith(texto))

    def test_terminar_solo_en_pausa(self):
        s, _ = self.sesion(['aceito', 'continuar', 'terminar', 'um', 'pausa', 'terminar', 'dois', None, 'fim'])
        self.assertEqual(self.archivos(s), ['P01.wav'])

    def test_un_ruido_corto_no_es_una_frase(self):
        s, pantallas = self.sesion(['aceito', 'continuar', Audio('tos', 0.1), 'frase', None, 'fim'], SITUACIONES[:1])
        with open(os.path.join(s.carpeta, 'P01.wav'), 'rb') as f:
            self.assertTrue(f.read().startswith(b'frase'))
        self.assertTrue(any(grabar.TEXTOS['pt']['corto'] in p[2] for p in pantallas))

    def test_descanso(self):
        guion = ['aceito', 'continuar'] + ['frase', None] * grabar.DESCANSO_CADA + ['conversa', 'continuar', 'última', None, 'fim']
        s, _ = self.sesion(guion, SITUACIONES[:grabar.DESCANSO_CADA + 1])
        self.assertEqual(len(self.archivos(s)), grabar.DESCANSO_CADA + 1)

    def test_el_orden_es_estable_por_persona(self):
        ids = lambda p: [s['id'] for s in grabar.orden_de(p, 'pt')]
        self.assertEqual(ids('p01'), ids('p01'))
        self.assertNotEqual(ids('p01'), ids('p02'))
        self.assertEqual(sorted(ids('p01')), sorted(s['id'] for s in SITUACIONES))


class Transcribir(Privada):
    def test_no_repite_y_reintenta_los_fallos(self):
        indice = {'frases': {'P01': {'archivo': 'P01.wav', 'fecha': '1'}, 'P02': {'archivo': 'P02.wav', 'fecha': '1'},
                             'P03': {'saltada': True}}}
        with contextlib.redirect_stdout(io.StringIO()):
            falla = mock.Mock(side_effect=lambda r: 'oi' if 'P01' in r else 1 / 0)
            self.assertEqual(transcribir.transcribir_sesion(indice, self.tmp.name, 'vosk', falla), (1, 1))
            self.assertEqual(transcribir.transcribir_sesion(indice, self.tmp.name, 'vosk', lambda r: 'olá'), (1, 0))
            indice['frases']['P01']['fecha'] = '2'   # se grabó de nuevo
            self.assertEqual(transcribir.transcribir_sesion(indice, self.tmp.name, 'vosk', lambda r: 'nova'), (1, 0))
        hechas = comun.cargar_json(os.path.join(self.tmp.name, 'transcripciones.json'), {})['vosk']
        self.assertEqual({i: h['texto'] for i, h in hechas.items()}, {'P01': 'nova', 'P02': 'olá'})

    def test_un_candidato_que_no_carga_no_detiene_a_los_demas(self):
        crear = lambda motor, idioma, leer: (lambda ruta: 'oi') if motor == 'gigaam' else 1 / 0
        sesion = ({'persona': 'p01', 'idioma': 'pt', 'frases': {'P01': {'archivo': 'P01.wav', 'fecha': '1'}}}, self.tmp.name)
        salida = io.StringIO()
        with mock.patch.object(sys, 'argv', ['transcribir.py', '--motores', 'tinyasr', 'gigaam']), \
                mock.patch.object(transcribir, 'sesiones', return_value=[sesion]), \
                mock.patch.object(transcribir.candidatos, 'crear', crear), contextlib.redirect_stdout(salida):
            transcribir.main()
        hechas = comun.cargar_json(os.path.join(self.tmp.name, 'transcripciones.json'), {})
        self.assertEqual(hechas['gigaam']['P01']['texto'], 'oi')
        self.assertNotIn('tinyasr', hechas)
        self.assertIn('sin medir: tinyasr (pt)', salida.getvalue())

    def test_candidatos_en_las_dos_lenguas_y_con_version_fija(self):
        for nombre in transcribir.candidatos.CANDIDATOS:
            for idioma in comun.IDIOMAS:
                self.assertRegex(transcribir.candidatos.ficha(nombre, idioma)['version'], '^[0-9a-f]{40}$')

    def test_lista_de_comandos_sin_huecos(self):
        for idioma, orden in (('pt', 'fechar janela'), ('es', 'cerrar la ventana')):
            with open(transcribir.candidatos.lista_de_comandos(idioma), encoding='utf-8') as f:
                lineas = f.read().splitlines()
            self.assertIn(orden, lineas)
            self.assertFalse([linea for linea in lineas if '{' in linea or not linea.strip()])

    def test_google_exige_permiso(self):
        with mock.patch.object(sys, 'argv', ['transcribir.py', '--motores', 'google']), self.assertRaises(SystemExit) as e:
            transcribir.main()
        self.assertIn('--permito-google', str(e.exception))


class Aprobar(Privada):
    def resultado(self, veredicto, voz='google', idioma='pt'):
        return {'modelo': 'gemma-4-12b', 'voz': voz, 'persona': 'p01', 'idioma': idioma, 'resumen': {'veredicto': veredicto}}

    def lista(self):
        return sorted(comun.cargar_json(os.path.join(self.tmp.name, 'aprobado.json'), {}))

    def test_solo_aprueba_la_voz_que_cumple(self):
        comparar.aprobar([self.resultado('CUMPLE', 'texto'), self.resultado('sin veredicto: 5 de 90 frases')])
        self.assertEqual(self.lista(), [])
        comparar.aprobar([self.resultado('CUMPLE'), self.resultado('NO CUMPLE: lento', idioma='es')])
        self.assertEqual(self.lista(), ['pt/gemma-4-12b/google'])
        comparar.aprobar([self.resultado('CUMPLE'), self.resultado('NO CUMPLE: lento')])   # otra persona no cumple
        self.assertEqual(self.lista(), [])


class Preparar(Privada):
    DATOS = bytes(range(256)) * 5000

    def servidor(self, corta=0):
        """Sirve DATOS con reanudación; las primeras `corta` veces se corta a la mitad."""
        prueba, pedidos = self, []

        class Manejador(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                rango = self.headers.get('Range')
                pedidos.append(rango)
                desde = int(rango[6:-1]) if rango else 0
                if desde >= len(prueba.DATOS):
                    self.send_error(416)
                    return
                cuerpo = prueba.DATOS[desde:]
                self.send_response(206 if rango else 200)
                self.send_header('Content-Length', str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo[:len(cuerpo) // 2] if len(pedidos) <= corta else cuerpo)

            def log_message(self, *_):
                pass

        s = http.server.HTTPServer(('127.0.0.1', 0), Manejador)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f'http://127.0.0.1:{s.server_port}/x', pedidos

    def test_descarga_reanuda_y_comprueba(self):
        huella = hashlib.sha256(self.DATOS).hexdigest()
        destino = os.path.join(self.tmp.name, 'x.gguf')
        url, pedidos = self.servidor(corta=1)
        with self.assertRaises(Exception):
            preparar.descargar(url, destino, huella)
        self.assertFalse(os.path.exists(destino))
        preparar.descargar(url, destino, huella)
        self.assertTrue(pedidos[1])
        with open(destino, 'rb') as f:
            self.assertEqual(f.read(), self.DATOS)
        preparar.descargar(url, destino, huella)
        self.assertEqual(len(pedidos), 2)

    def test_un_archivo_danado_no_se_queda(self):
        destino = os.path.join(self.tmp.name, 'x')
        with self.assertRaises(OSError):
            preparar.descargar(self.servidor()[0], destino, '0' * 64)
        self.assertEqual([f for f in os.listdir(self.tmp.name) if f.startswith('x')], [])

    def test_elige_la_cuda_13_mas_nueva(self):
        nombres = ['llama-b1-bin-win-cuda-12.4-x64.zip', 'cudart-llama-bin-win-cuda-12.4-x64.zip', 'llama-b1-bin-win-cuda-13.5-x64.zip',
                   'cudart-llama-bin-win-cuda-13.5-x64.zip', 'llama-b1-bin-win-cuda-13.5-arm64.zip', 'llama-b1-bin-win-cuda-13.10-x64.zip',
                   'cudart-llama-b1-bin-win-cuda-13.10-x64.zip', 'llama-b1-bin-ubuntu-cuda-13.5-x64.tar.gz']
        self.assertEqual([a['name'] for a in preparar.elegir_llama([{'name': n} for n in nombres])], nombres[5:7])
        with self.assertRaises(RuntimeError):
            preparar.elegir_llama([{'name': n} for n in nombres[:3]])

    def preparacion(self, placas):
        """Con los pasos de instalar simulados; `placas` = lo que contesta la placa en cada consulta."""
        import revisar
        placas, vistos = list(placas), []
        p = preparar.Preparacion('pt', lambda e, x: vistos.append((e, x)), lambda: bool(placas), lambda s: None)
        for paso in ('piloto', 'xulia', 'llama', 'modelo'):
            setattr(p, 'paso_' + paso, lambda avance: None)
        p._dispositivos = lambda: None
        p._abrir_xulia = lambda: True
        actual = [None]

        def placa():
            actual[0] = placas.pop(0)
            return actual[0] != 'nada', 'RTX'
        resumen = {'mediana': 0.7, 'bien': 60, 'pedidos': 60, 'disparos': 0, 'conversaciones': 30, 'errores': 0}
        resultados = [{'idioma': i, 'resumen': resumen} for i in comun.IDIOMAS]
        uso = mock.Mock(free=100e9)
        with mock.patch.object(revisar, 'placa', placa), mock.patch.object(revisar, 'llama', lambda: (actual[0] == 'bien', '')), \
                mock.patch.object(comparar, 'medir', return_value=(resultados, 'x.md')), \
                mock.patch.object(preparar, 'volver_al_reiniciar') as volver, mock.patch('shutil.disk_usage', return_value=uso):
            return p.recorrer(), vistos, volver

    def test_espera_el_controlador_y_sigue_sola(self):
        fin, vistos, volver = self.preparacion(['nada', 'nada', 'viejo', 'bien', 'x'])
        self.assertTrue(fin)
        t = preparar.TEXTOS['pt']
        textos = [x for _, x in vistos if x]
        self.assertEqual([textos.count(t['falta_driver']), textos.count(t['driver_viejo'])], [1, 1])
        self.assertIn('0,7 s', textos[-1])
        self.assertIn('60 de 60', textos[-1])
        self.assertEqual([c.args[0] for c in volver.call_args_list], [True, True, False])
        self.assertTrue(os.path.exists(os.path.join(self.tmp.name, 'preparado.json')))

    def test_la_prueba_no_se_repite_si_las_ordenes_son_las_mismas(self):
        self.preparacion(['bien', 'x'])
        with mock.patch.object(preparar.Preparacion, '_probar', side_effect=AssertionError):
            self.assertTrue(self.preparacion(['bien', 'x'])[0])
        with mock.patch.object(preparar.Preparacion, '_huella_de_ordenes', return_value='otra'), \
                mock.patch.object(preparar.Preparacion, '_probar', return_value=False) as probar:
            self.assertFalse(self.preparacion(['bien', 'x'])[0])
            probar.assert_called_once()

    def test_distingue_su_xulia_de_los_demas(self):
        propio = os.path.join(RAIZ, 'xulia2.py')
        casos = [([], (False, [])), ([('XULIA.exe', None)], (False, ['XULIA.exe'])), ([('python.exe', f'python "{propio}"')], (True, [])),
                 ([('python.exe', r'python D:\otra\xulia2.py'), ('pythonw.exe', 'preparar.py')], (False, ['XULIA 2'])),
                 ([('python.exe', propio), ('XULIA.exe', '')], (True, ['XULIA.exe']))]
        for procesos, esperado in casos:
            self.assertEqual(preparar.separar_xulias(procesos), esperado, procesos)

    def abrir(self, abiertos, lanzar=None, falla=None):
        abiertos, vistos = list(abiertos), []
        p = preparar.Preparacion('pt', lambda e, x: vistos.append((e, x)), dormir=lambda s: None)
        p._lanzar = lanzar or mock.Mock()
        with mock.patch.object(preparar, 'ejecutar', side_effect=falla), contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(preparar, 'xulias_abiertos', side_effect=lambda: abiertos.pop(0)):
            return p._abrir_xulia(), p, [x for _, x in vistos if x]

    def test_espera_a_que_se_cierre_el_otro_xulia(self):
        fin, p, textos = self.abrir([(False, ['XULIA.exe'])] * 3 + [(False, [])])
        self.assertTrue(fin)
        p._lanzar.assert_called_once()
        self.assertEqual(len(textos), 2)
        self.assertIn('XULIA.exe', textos[0])
        self.assertEqual(comun.cargar_json(os.path.join(self.tmp.name, 'ia.json'), {}), {'modo': 'sugerir'})

    def test_no_abre_dos_veces_ni_cambia_el_modo_elegido(self):
        comun.guardar_json(os.path.join(self.tmp.name, 'ia.json'), {'modo': 'no'})
        self.abrir([(False, [])])
        self.assertEqual(comun.cargar_json(os.path.join(self.tmp.name, 'ia.json'), {}), {'modo': 'no'})
        fin, p, _ = self.abrir([(True, [])])
        self.assertTrue(fin)
        p._lanzar.assert_not_called()

    def test_si_no_puede_abrirse_no_pide_cerrar_el_otro(self):
        fin, p, textos = self.abrir([], falla=RuntimeError('falta tal cosa'))
        self.assertFalse(fin)
        p._lanzar.assert_not_called()
        self.assertEqual(len(textos), 1)
        self.assertIn('falta tal cosa', textos[0])

    def test_cuenta_por_que_se_cerro(self):
        guion = os.path.join(self.tmp.name, 'x.py')
        for codigo, falla in (('raise ValueError("sin micrófono")', True), ('import time; time.sleep(3)', False)):
            with open(guion, 'w', encoding='utf-8') as f:
                f.write(codigo)
            p = preparar.Preparacion('pt', lambda *_: None)
            with mock.patch.object(preparar, 'ARRANQUE_XULIA', 2), mock.patch.dict(os.environ, {'PYTHONIOENCODING': 'utf-8'}):
                if falla:
                    with self.assertRaisesRegex(RuntimeError, 'sin micrófono'):
                        p._lanzar(sys.executable, guion)
                else:
                    p._lanzar(sys.executable, guion)

    def test_cerrar_la_ventana_la_detiene(self):
        fin, _, volver = self.preparacion(['nada'])
        self.assertFalse(fin)
        volver.assert_called_once_with(True)

    def test_reintenta_y_despues_lo_cuenta(self):
        vistos, veces = [], []
        p = preparar.Preparacion('es', lambda e, x: vistos.append((e, x)), dormir=lambda s: veces.append(s))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertFalse(p._con_reintentos('modelo', mock.Mock(side_effect=OSError('sin red'))))
            self.assertTrue(p._con_reintentos('llama', mock.Mock(side_effect=[OSError('x'), None])))
        self.assertEqual(len(veces), preparar.INTENTOS)
        self.assertTrue(any('sin red' in (x or '') and e['modelo'][0] == 'mal' for e, x in vistos))

    def test_el_motor_queda_en_una_sola_carpeta(self):
        zips = {}
        for nombre, dentro in (('llama-b1-bin-win-cuda-13.5-x64.zip', 'build/bin/llama-server.exe'), ('cudart-llama-bin-win-cuda-13.5-x64.zip', 'cublas64_13.dll')):
            memoria = io.BytesIO()
            with zipfile.ZipFile(memoria, 'w') as z:
                z.writestr(dentro, 'x')
            zips[nombre] = memoria.getvalue()
        # la primera viene sin programas, como la que GitHub marca «latest»
        version = json.dumps([{'tag_name': 'v1', 'assets': [{'name': 'nightly-tag.txt'}]},
                              {'tag_name': 'b1', 'assets': [{'name': n, 'browser_download_url': n} for n in zips]}]).encode()

        def descargar(url, destino, *_):
            with open(destino, 'wb') as f:
                f.write(zips[url])
        with mock.patch('urllib.request.urlopen', return_value=io.BytesIO(version)), mock.patch.object(preparar, 'descargar', descargar):
            preparar.Preparacion('pt', lambda *_: None).paso_llama(lambda d: None)
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp.name, 'llama'))), ['completo.txt', 'cublas64_13.dll', 'llama-server.exe'])


if __name__ == '__main__':
    unittest.main()
