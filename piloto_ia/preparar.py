"""Deja la estación lista para la IA de XULIA2, sin preguntas ni clics. Se abre con preparar_estacao.bat.

Instala lo que falta, descarga el modelo, espera a que la placa de vídeo tenga su controlador, hace la primera prueba y
cuenta el resultado y abre este XULIA2 con las sugerencias de la IA encendidas. Se puede abrir ANTES de instalar los controladores: descarga todo y se queda esperando; si hay
que reiniciar Windows, vuelve a abrirse sola una vez. Lo ya hecho no se repite.

No instala controladores ni BIOS. No cierra ningún XULIA: si hay otro abierto, espera a que la persona lo cierre, porque
dos programas oyendo a la vez harían cada cosa dos veces.
"""
import argparse
import hashlib
import importlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import zipfile

from comun import AQUI, IDIOMAS, RAIZ, cargar_json, carpeta_privada, guardar_json, leer_json, utf8_en_consola

MODELO = 'gemma-4-12b'
LLAMA = 'https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=30'
INTENTOS = 5
ESPERA_REINTENTO = 60
ESPERA_CONTROLADOR = 20
ESPERA_XULIA = 3          # s entre miradas a si el otro XULIA ya se cerró
ARRANQUE_XULIA = 25       # s: si sigue abierto después, arrancó bien
DESPEDIDA = 90            # s que se queda la ventana al terminar
BAT = os.path.join(AQUI, 'preparar_estacao.bat')

TEXTOS = {
    'pt': {
        'titulo': "Preparando a estação", 'bien': "✓", 'ahora': "…", 'mal': "✗",
        'disco': "Espaço no disco", 'piloto': "Programas da IA", 'xulia': "Programas do XULIA 2", 'llama': "Motor da IA",
        'modelo': "Modelo Gemma 12B (7 GB)", 'placa': "Driver da placa de vídeo", 'prueba': "Primeiro teste", 'abrir': "XULIA 2 com a IA",
        'libres': "{n:.0f} GB livres", 'poco_disco': "Só {n:.0f} GB livres; são necessários 25 GB. Libere espaço e abra de novo.",
        'reintento': "Falhou ({error}). Tento de novo em 1 minuto.",
        'fallo': "Não consegui: {error}\nVerifique a internet e abra o programa de novo. O que já foi feito não se perde.",
        'falta_driver': "Tudo baixado. Falta só o driver da placa de vídeo.\nInstale o driver da NVIDIA; eu continuo sozinho, "
                        "mesmo se o Windows reiniciar.",
        'driver_viejo': "O driver da placa de vídeo está instalado, mas o motor da IA não consegue usar a placa.\n"
                        "Instale a versão mais nova do driver da NVIDIA; eu continuo sozinho.",
        'probando': "Testando 90 frases em cada língua. Leva alguns minutos.",
        'sin_driver': "Atenção: o Windows aponta {n} dispositivo(s) com problema de driver: {nombres}",
        'rapida': "A IA respondeu em {s} s, dentro da meta de 1,5 s.",
        'lenta': "A IA respondeu em {s} s, acima da meta de 1,5 s. Mande este resultado no projeto.",
        'aciertos': "{idioma}: {bien} de {pedidos} pedidos certos, {disparos} de {conversaciones} conversas dispararam ação.",
        'pt': "Português", 'es': "Espanhol", 'errores': "O teste não terminou: {error}",
        'cierra': "Tudo pronto. Feche o XULIA que está aberto ({nombres}), e eu abro sozinho este, com a IA.\n"
                  "Dois XULIAs ouvindo ao mesmo tempo fariam tudo em dobro. Para desistir, feche esta janela.",
        'abierto': "XULIA 2 aberto com a IA em modo de sugestão: ela mostra o que faria e só faz se você disser «sim».\nQuando ele avisar "
                   "«IA pronta», fale do seu jeito, por exemplo: «deixa essa janela bem grande».\n"
                   "Para sair, diga «sair de xulia». Esta janela se fecha sozinha.",
        'no_abre': "O XULIA 2 com a IA não abriu: {error}\nAbra de novo o XULIA que você usa.",
    },
    'es': {
        'titulo': "Preparando la estación", 'bien': "✓", 'ahora': "…", 'mal': "✗",
        'disco': "Espacio en el disco", 'piloto': "Programas de la IA", 'xulia': "Programas de XULIA 2", 'llama': "Motor de la IA",
        'modelo': "Modelo Gemma 12B (7 GB)", 'placa': "Controlador de la placa de vídeo", 'prueba': "Primera prueba", 'abrir': "XULIA 2 con la IA",
        'libres': "{n:.0f} GB libres", 'poco_disco': "Solo {n:.0f} GB libres; hacen falta 25 GB. Libera espacio y ábreme de nuevo.",
        'reintento': "Falló ({error}). Lo intento de nuevo en 1 minuto.",
        'fallo': "No pude: {error}\nRevisa internet y abre el programa otra vez. Lo que ya está hecho no se pierde.",
        'falta_driver': "Todo descargado. Solo falta el controlador de la placa de vídeo.\nInstala el controlador de NVIDIA; yo "
                        "sigo solo, aunque Windows se reinicie.",
        'driver_viejo': "El controlador de la placa está instalado, pero el motor de la IA no puede usar la placa.\n"
                        "Instala la versión más nueva del controlador de NVIDIA; yo sigo solo.",
        'probando': "Probando 90 frases en cada lengua. Tarda unos minutos.",
        'sin_driver': "Atención: Windows señala {n} dispositivo(s) con problema de controlador: {nombres}",
        'rapida': "La IA respondió en {s} s, dentro de la meta de 1,5 s.",
        'lenta': "La IA respondió en {s} s, por encima de la meta de 1,5 s. Envía este resultado al proyecto.",
        'aciertos': "{idioma}: {bien} de {pedidos} pedidos bien, {disparos} de {conversaciones} conversaciones dispararon una acción.",
        'pt': "Portugués", 'es': "Español", 'errores': "La prueba no terminó: {error}",
        'cierra': "Todo listo. Cierra el XULIA que está abierto ({nombres}) y yo abro solo este, con la IA.\n"
                  "Dos XULIA oyendo a la vez lo harían todo dos veces. Para dejarlo, cierra esta ventana.",
        'abierto': "XULIA 2 abierto con la IA en modo de sugerencia: muestra lo que haría y solo lo hace si dices «sí».\nCuando avise "
                   "«IA lista», habla a tu manera, por ejemplo: «pon esta ventana bien grande».\n"
                   "Para salir, di «salir de xulia». Esta ventana se cierra sola.",
        'no_abre': "El XULIA 2 con la IA no se abrió: {error}\nAbre otra vez el XULIA que usas.",
    },
}
PASOS = ('disco', 'piloto', 'xulia', 'llama', 'modelo', 'placa', 'prueba', 'abrir')


def idioma_de_windows():
    try:
        import ctypes
        return 'es' if ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x0A else 'pt'
    except Exception:
        return 'pt'


def con_consola(python):
    """pythonw.exe (con el que se abre la ventana) -> python.exe, que sí tiene salida que leer."""
    return re.sub(r'pythonw\.exe$', 'python.exe', python, flags=re.I)


def ejecutar(orden, **mas):
    """Un programa sin ventana; su salida, o RuntimeError con la última línea."""
    r = subprocess.run(orden, capture_output=True, text=True, encoding='utf-8', errors='replace',
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), **mas)
    if r.returncode:
        lineas = [l for l in (r.stderr + r.stdout).splitlines() if l.strip()]
        raise RuntimeError(lineas[-1][:200] if lineas else f'código {r.returncode}')
    return r.stdout


# --- descargas ------------------------------------------------------------------------------------

class _SinSaltos(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def huella_de_huggingface(url):
    """sha256 que publica Hugging Face; va en la primera respuesta, antes del salto a la descarga."""
    try:
        r = urllib.request.build_opener(_SinSaltos).open(urllib.request.Request(url, method='HEAD'), timeout=30)
    except urllib.error.HTTPError as exc:
        if exc.code not in (301, 302, 303, 307, 308):
            raise
        r = exc
    huella = (r.headers.get('X-Linked-ETag') or '').strip('"')
    return huella if re.fullmatch(r'[0-9a-f]{64}', huella) else None


def descargar(url, destino, huella=None, avance=lambda texto: None):
    """Descarga con reanudación. El nombre final solo aparece cuando el archivo está entero y es el publicado."""
    if os.path.exists(destino):
        return
    parte = destino + '.parte'
    hecho = os.path.getsize(parte) if os.path.exists(parte) else 0
    pedido = urllib.request.Request(url, headers={'Range': f'bytes={hecho}-'} if hecho else {})
    try:
        with urllib.request.urlopen(pedido, timeout=60) as r:
            if hecho and r.status != 206:
                hecho = 0   # el servidor no reanuda: desde el principio
            total = hecho + int(r.headers.get('Content-Length') or 0)
            visto = 0
            with open(parte, 'ab' if hecho else 'wb') as f:
                while True:
                    trozo = r.read(1 << 20)
                    if not trozo:
                        break
                    f.write(trozo)
                    hecho += len(trozo)
                    if time.time() - visto > 1 and total:
                        visto = time.time()
                        avance(f'{hecho / 1e9:.1f} / {total / 1e9:.1f} GB')
        if total and hecho < total:
            raise OSError('la descarga se cortó')
    except urllib.error.HTTPError as exc:
        if exc.code != 416:   # 416: la parte ya tiene todo; decide la huella
            raise
    if huella:
        avance('…')
        suma = hashlib.sha256()
        with open(parte, 'rb') as f:
            for trozo in iter(lambda: f.read(1 << 22), b''):
                suma.update(trozo)
        if suma.hexdigest() != huella:
            os.remove(parte)
            raise OSError('el archivo llegó dañado')
    os.replace(parte, destino)


def elegir_llama(publicados):
    """[motor, bibliotecas CUDA]: los dos archivos de la CUDA 13 más nueva para x64."""
    grupos = {}
    for a in publicados:
        m = re.search(r'bin-win-cuda-(13(?:\.\d+)*)-x64\.zip$', a['name'])
        if m:
            tipo = 'cudart' if a['name'].startswith('cudart') else 'llama'
            grupos.setdefault(tuple(map(int, m[1].split('.'))), {})[tipo] = a
    completos = [v for v in sorted(grupos) if len(grupos[v]) == 2]
    if not completos:
        raise RuntimeError('la última versión de llama.cpp no trae los archivos de CUDA 13')
    return [grupos[completos[-1]]['llama'], grupos[completos[-1]]['cudart']]


def elegir_version(versiones):
    """(versión, sus dos archivos): la más nueva que los trae. La marcada «latest» puede venir sin programas."""
    for version in versiones:
        try:
            return version, elegir_llama(version['assets'])
        except RuntimeError:
            continue
    raise RuntimeError('ninguna versión reciente de llama.cpp trae los archivos de CUDA 13')


# --- volver después de reiniciar -------------------------------------------------------------------

def volver_al_reiniciar(activar):
    """RunOnce del usuario: Windows la abre una vez al iniciar la sesión y borra la entrada."""
    try:
        import winreg
    except ImportError:
        return
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r'Software\Microsoft\Windows\CurrentVersion\RunOnce') as clave:
        if activar:
            winreg.SetValueEx(clave, 'Xulia2Piloto', 0, winreg.REG_SZ, f'"{BAT}"')
        else:
            try:
                winreg.DeleteValue(clave, 'Xulia2Piloto')
            except FileNotFoundError:
                pass


# --- el XULIA2 de esta carpeta ----------------------------------------------------------------------

def python_de_xulia():
    return os.path.join(RAIZ, '.venv', 'Scripts' if os.name == 'nt' else 'bin', 'python' + ('.exe' if os.name == 'nt' else ''))


def separar_xulias(procesos):
    """(¿está abierto el de esta carpeta?, nombres de los demás), de [(nombre, línea de órdenes)]."""
    este, otros = False, set()
    propio = os.path.join(RAIZ, 'xulia2.py').lower()
    for nombre, orden in procesos:
        orden = (orden or '').lower()
        if propio in orden:
            este = True
        elif nombre.lower().startswith('xulia'):
            otros.add(nombre)
        elif nombre.lower().startswith('py') and 'xulia2.py' in orden:
            otros.add('XULIA 2')
    return este, sorted(otros)


def xulias_abiertos():
    if os.name != 'nt':
        return False, []
    try:
        salida = ejecutar(['powershell', '-NoProfile', '-Command',
                           '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_Process | Where-Object '
                           "{ $_.Name -match '^(xulia|py)' } | ForEach-Object { $_.Name + '|' + $_.CommandLine }"], timeout=60)
        return separar_xulias(linea.partition('|')[::2] for linea in salida.splitlines() if linea.strip())
    except Exception as exc:   # sin poder mirar se sigue: el aviso de cerrar el otro también está en la guía
        print('procesos:', exc)
        return False, []


class Preparacion:
    """Los pasos, sin saber nada de la ventana. mostrar(estados, texto): estados = {paso: (señal, detalle)}"""

    def __init__(self, idioma, mostrar, sigue=lambda: True, dormir=time.sleep):
        self.t, self._mostrar, self.sigue, self.dormir = TEXTOS[idioma], mostrar, sigue, dormir
        self.estados = {p: ('', '') for p in PASOS}
        self.avisos = []
        self.resultado = ''      # lo que dio la prueba, para que siga a la vista

    def anotar(self, paso, senal, detalle='', texto=None):
        self.estados[paso] = (senal, detalle)
        self._mostrar(dict(self.estados), texto)

    def recorrer(self):
        """True si terminó todo."""
        libre = shutil.disk_usage(carpeta_privada()).free / 1e9
        necesario = 5 if os.path.exists(self._ruta_modelo()) else 25
        if libre < necesario:
            self.anotar('disco', 'mal', '', self.t['poco_disco'].format(n=libre))
            return False
        self.anotar('disco', 'bien', self.t['libres'].format(n=libre))
        for paso in ('piloto', 'xulia', 'llama', 'modelo'):
            if not self._con_reintentos(paso, getattr(self, 'paso_' + paso)):
                return False
        self._dispositivos()
        if not self._esperar_placa():
            return False
        volver_al_reiniciar(False)
        return (self._ya_probado() or self._probar()) and self._abrir_xulia()

    def _con_reintentos(self, paso, hacer):
        for intento in range(INTENTOS):
            if not self.sigue():
                return False
            self.anotar(paso, 'ahora', '', '')
            try:
                hacer(lambda detalle: self.anotar(paso, 'ahora', detalle))
                self.anotar(paso, 'bien')
                return True
            except Exception as exc:
                print(f'{paso}: {type(exc).__name__}: {exc}')
                error = str(exc)[:200] or type(exc).__name__
            if intento < INTENTOS - 1:
                self.anotar(paso, 'ahora', '', self.t['reintento'].format(error=error))
                self.dormir(ESPERA_REINTENTO)
        self.anotar(paso, 'mal', '', self.t['fallo'].format(error=error))
        return False

    # --- pasos ---
    @staticmethod
    def _instalar(python, requisitos, marca):
        """pip install, solo si la lista cambió desde la última vez que terminó bien."""
        with open(requisitos, 'rb') as f:
            huella = hashlib.sha256(f.read()).hexdigest()
        if os.path.exists(marca):
            with open(marca, encoding='ascii') as f:
                if f.read() == huella:
                    return
        ejecutar([python, '-m', 'pip', 'install', '--disable-pip-version-check', '-r', requisitos])
        with open(marca, 'w', encoding='ascii') as f:
            f.write(huella)

    def paso_piloto(self, avance):
        self._instalar(con_consola(sys.executable), os.path.join(AQUI, 'requirements.txt'), os.path.join(sys.prefix, 'piloto_instalado'))
        importlib.invalidate_caches()

    def paso_xulia(self, avance):
        """El entorno propio de XULIA2 (.venv en la raíz). Uno que ya exista y no sea nuestro no se toca."""
        entorno = os.path.join(RAIZ, '.venv')
        python = python_de_xulia()
        marca = os.path.join(entorno, 'xulia_instalado')
        empezado = os.path.join(entorno, 'xulia_a_medias')
        if os.path.exists(python) and not os.path.exists(marca) and not os.path.exists(empezado):
            return
        if not os.path.exists(python):
            ejecutar([con_consola(getattr(sys, '_base_executable', sys.executable)), '-m', 'venv', entorno])
            open(empezado, 'w').close()
        self._instalar(python, os.path.join(RAIZ, 'requirements.txt'), marca)
        if os.path.exists(empezado):
            os.remove(empezado)

    def paso_llama(self, avance):
        carpeta = carpeta_privada('llama')
        if os.path.exists(os.path.join(carpeta, 'completo.txt')):
            return
        with urllib.request.urlopen(LLAMA, timeout=30) as r:
            version, archivos = elegir_version(json.load(r))
        temporal = carpeta_privada('llama_descarga')
        for a in archivos:
            zip_ = os.path.join(temporal, a['name'])
            digest = a.get('digest') or ''
            descargar(a['browser_download_url'], zip_, digest[7:] if digest.startswith('sha256:') else None, avance)
            with zipfile.ZipFile(zip_) as z:
                for nombre in z.namelist():   # todo a una sola carpeta: el motor busca las DLL a su lado
                    if not nombre.endswith('/'):
                        with z.open(nombre) as de, open(os.path.join(carpeta, os.path.basename(nombre)), 'wb') as a_:
                            shutil.copyfileobj(de, a_)
        with open(os.path.join(carpeta, 'completo.txt'), 'w', encoding='utf-8') as f:
            f.write(version.get('tag_name', ''))
        shutil.rmtree(temporal, ignore_errors=True)

    @staticmethod
    def _ruta_modelo():
        return os.path.join(carpeta_privada('modelos'), leer_json('modelos.json')[MODELO]['archivo'])

    def paso_modelo(self, avance):
        destino = self._ruta_modelo()
        if os.path.exists(destino):
            return
        ficha = leer_json('modelos.json')[MODELO]
        url = f"https://huggingface.co/{ficha['hf'].split(':')[0]}/resolve/main/{ficha['archivo']}"
        descargar(url, destino, huella_de_huggingface(url), avance)

    def _dispositivos(self):
        """Los dispositivos sin controlador que Windows conoce (los de la placa madre salen aquí). Solo informa."""
        if os.name != 'nt':
            return
        try:
            salida = ejecutar(['powershell', '-NoProfile', '-Command',
                               '[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-CimInstance Win32_PnPEntity | '
                               'Where-Object { $_.ConfigManagerErrorCode -notin 0,22,45 } | ForEach-Object { $_.Name }'], timeout=90)
        except Exception as exc:
            print('dispositivos:', exc)
            return
        nombres = [n.strip() or '?' for n in salida.splitlines()]
        if nombres:
            self.avisos.append(self.t['sin_driver'].format(n=len(nombres), nombres=', '.join(sorted(set(nombres))[:5])))

    def _esperar_placa(self):
        import revisar
        avisado = None
        while self.sigue():
            hay_controlador, detalle = revisar.placa()
            if hay_controlador and revisar.llama()[0]:
                self.anotar('placa', 'bien', detalle.split(',')[0], '')
                return True
            texto = 'driver_viejo' if hay_controlador else 'falta_driver'
            if texto != avisado:
                volver_al_reiniciar(True)
                avisado = texto
                self.anotar('placa', 'ahora', '', '\n'.join([self.t[texto]] + self.avisos))
            self.dormir(ESPERA_CONTROLADOR)
        return False

    @staticmethod
    def _huella_de_ordenes():
        """La prueba vale mientras no cambie lo que se le pregunta al modelo."""
        suma = hashlib.sha256()
        for nombre in ('comandos.json', 'decidir.py'):
            with open(os.path.join(AQUI, nombre), 'rb') as f:
                suma.update(f.read())
        return suma.hexdigest()

    def _ya_probado(self):
        hecho = cargar_json(os.path.join(carpeta_privada(), 'preparado.json'), {})
        if hecho.get('ordenes') != self._huella_de_ordenes():
            return False
        self.anotar('prueba', 'bien', hecho['fecha'], '')
        return True

    def _abrir_xulia(self):
        """Abre el XULIA2 de esta carpeta cuando ningún otro escucha. La primera vez, con las sugerencias encendidas."""
        python, guion = python_de_xulia(), os.path.join(RAIZ, 'xulia2.py')
        self.anotar('abrir', 'ahora')
        try:
            # antes de pedirle a nadie que cierre su XULIA: ¿este se puede abrir?
            ejecutar([python, '-c', 'import xulia2'], cwd=RAIZ, timeout=120)
            avisado = None
            while True:
                if not self.sigue():
                    return False
                este, otros = xulias_abiertos()
                if este:
                    break
                if not otros:
                    self._encender_sugerencias()
                    self._lanzar(python, guion)
                    break
                if otros != avisado:
                    avisado = otros
                    self.anotar('abrir', 'ahora', '', self._con_resultado(self.t['cierra'].format(nombres=', '.join(otros))))
                self.dormir(ESPERA_XULIA)
        except Exception as exc:
            print('abrir:', exc)
            self.anotar('abrir', 'mal', '', self.t['no_abre'].format(error=str(exc)[:300]))
            return False
        self.anotar('abrir', 'bien', '', self._con_resultado(self.t['abierto']))
        return True

    def _con_resultado(self, texto):
        return '\n\n'.join(x for x in (self.resultado, texto) if x)

    @staticmethod
    def _encender_sugerencias():
        """Solo si nadie eligió ya un modo: después manda lo que la persona diga por voz."""
        ruta = os.path.join(carpeta_privada(), 'ia.json')
        if not os.path.exists(ruta):
            guardar_json(ruta, {'modo': 'sugerir'})

    def _lanzar(self, python, guion):
        """RuntimeError si se cierra enseguida. A la carpeta privada van solo los errores, nunca lo que se dice."""
        registro = os.path.join(carpeta_privada('registros'), 'xulia_error.txt')
        with open(registro, 'w', encoding='utf-8') as errores:
            proceso = subprocess.Popen([python, guion], cwd=RAIZ, stderr=errores,
                                       creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))
        fin = time.time() + ARRANQUE_XULIA
        while time.time() < fin and self.sigue():
            if proceso.poll() is not None:
                with open(registro, encoding='utf-8', errors='replace') as f:
                    lineas = [l.strip() for l in f if l.strip()]
                raise RuntimeError(lineas[-1] if lineas else registro)
            self.dormir(1)

    def _probar(self):
        import comparar
        self.anotar('prueba', 'ahora', '', self.t['probando'])
        try:
            resultados, ruta = comparar.medir([MODELO], comparar.conjuntos_texto(IDIOMAS), leer_json('situaciones.json'))
            if len(resultados) < len(IDIOMAS) or any(r['resumen']['errores'] for r in resultados):
                raise RuntimeError(carpeta_privada('registros'))
        except (Exception, SystemExit) as exc:
            self.anotar('prueba', 'mal', '', self.t['errores'].format(error=exc))
            return False
        texto = self.contar(resultados)
        guardar_json(os.path.join(carpeta_privada(), 'preparado.json'),
                     {'fecha': time.strftime('%Y-%m-%d %H:%M'), 'informe': ruta, 'ordenes': self._huella_de_ordenes()})
        self.resultado = texto
        self.anotar('prueba', 'bien', '', texto)
        return True

    def contar(self, resultados):
        lento = max(r['resumen']['mediana'] for r in resultados)
        lineas = [self.t['rapida' if lento <= 1.5 else 'lenta'].format(s=f'{lento:.1f}'.replace('.', ','))]
        lineas += [self.t['aciertos'].format(**{**r['resumen'], 'idioma': self.t[r['idioma']]}) for r in resultados]
        return '\n'.join(lineas + self.avisos)


def ventana(idioma):
    import tkinter as tk
    t = TEXTOS[idioma]
    raiz = tk.Tk()
    raiz.title('XULIA2 - ' + t['titulo'])
    raiz.configure(bg='#101418')
    raiz.geometry('1000x760')
    tk.Label(raiz, text=t['titulo'], bg='#101418', fg='#ffffff', font=('Segoe UI', 28)).pack(pady=(24, 12))
    caja = tk.Frame(raiz, bg='#101418')
    caja.pack()
    filas = {}
    for n, paso in enumerate(PASOS):
        senal = tk.Label(caja, width=3, bg='#101418', fg='#7ee081', font=('Segoe UI', 18))
        senal.grid(row=n, column=0)
        nombre = tk.Label(caja, bg='#101418', fg='#6b7a88', font=('Segoe UI', 18), anchor='w')
        nombre.grid(row=n, column=1, sticky='w')
        filas[paso] = (senal, nombre)
        nombre.configure(text=t[paso])
    abajo = tk.Label(raiz, bg='#101418', fg='#ffd866', font=('Segoe UI', 18), wraplength=920, justify='center')
    abajo.pack(expand=True, pady=12)
    cola, cerrado, terminado = queue.Queue(), threading.Event(), threading.Event()
    colores = {'bien': '#7ee081', 'ahora': '#ffd866', 'mal': '#ff7b72'}

    def refrescar():
        try:
            while True:
                estados, texto = cola.get_nowait()
                for paso, (senal, detalle) in estados.items():
                    if senal:
                        filas[paso][0].configure(text=t[senal], fg=colores[senal])
                        filas[paso][1].configure(text=t[paso] + (f'   {detalle}' if detalle else ''), fg='#ffffff')
                if texto is not None:
                    abajo.configure(text=texto)
        except queue.Empty:
            pass
        if terminado.is_set():
            raiz.destroy()
        elif not cerrado.is_set():
            raiz.after(150, refrescar)

    def dormir(segundos):
        cerrado.wait(segundos)

    def trabajar():
        try:
            if Preparacion(idioma, lambda e, x: cola.put((e, x)), lambda: not cerrado.is_set(), dormir).recorrer():
                dormir(DESPEDIDA)
                terminado.set()
        except Exception as exc:
            import traceback
            traceback.print_exc()
            cola.put(({}, t['fallo'].format(error=exc)))

    raiz.protocol('WM_DELETE_WINDOW', lambda: (cerrado.set(), raiz.destroy()))
    refrescar()
    threading.Thread(target=trabajar, daemon=True).start()
    raiz.mainloop()
    cerrado.set()


def main():
    if sys.stdout is None:   # pythonw no tiene consola
        sys.stdout = sys.stderr = open(os.path.join(carpeta_privada('registros'), 'preparar.txt'), 'a', encoding='utf-8', buffering=1)
    utf8_en_consola()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--idioma', choices=IDIOMAS, default=idioma_de_windows())
    ventana(p.parse_args().idioma)


if __name__ == '__main__':
    main()
