"""Graba las situaciones del piloto SOLO CON LA VOZ: no hace falta teclado ni ratón después de abrirlo.

    python piloto_ia/grabar.py --persona p01 --idioma pt

La pantalla cuenta una situación y la persona dice lo que diría, a su manera. Al terminar la frase, el programa la
guarda y espera un momento por si se dice «repetir», «saltar» o «pausa». Cada 15 situaciones propone descansar.
En pausa, «terminar» cierra la ventana: al volver a abrirlo sigue donde quedó.

Los mandos se reconocen en el propio ordenador (Vosk) y las grabaciones se quedan en la carpeta privada.
"""
import argparse
import json
import os
import queue
import random
import sys
import threading
import time

from comun import (IDIOMAS, RAIZ, cargar_json, carpeta_privada, guardar_json, leer_json, nombre_valido, sin_acentos,
                   utf8_en_consola)

DESCANSO_CADA = 15
ESPERA_MANDO = 3.0        # s para decir «repetir», «saltar» o «pausa» tras cada frase
MANDOS = {
    'pt': {'repetir': ('repetir', 'repetir essa'), 'saltar': ('pular', 'pular essa', 'próxima'), 'pausa': ('pausa',),
           'continuar': ('continuar',), 'acepto': ('aceito', 'eu aceito'), 'terminar': ('terminar', 'encerrar')},
    'es': {'repetir': ('repetir', 'repetir esa'), 'saltar': ('saltar', 'saltar esa', 'siguiente'), 'pausa': ('pausa',),
           'continuar': ('continuar',), 'acepto': ('acepto', 'yo acepto'), 'terminar': ('terminar',)},
}
MODELO_VOSK = {'pt': 'vosk-model-small-pt-0.3', 'es': 'vosk-model-small-es-0.42'}
TEXTOS = {
    'pt': {
        'permiso': "Suas gravações ficam só neste computador e servem para testar o XULIA.\n"
                   "Você pode parar quando quiser e pedir que tudo seja apagado.\n\nSe concorda, diga: ACEITO",
        'explica': "Vou mostrar uma situação de cada vez.\nFale do seu jeito, como falaria no dia a dia.\n"
                   "Não existe resposta certa.\n\nPara começar, diga: CONTINUAR",
        'pedido': "O que você diria ao XULIA?", 'conversacion': "Fale com alguém, não com o XULIA:",
        'escucho': "● Pode falar", 'guardado': "Gravado.  Espere, ou diga: REPETIR · PULAR · PAUSA",
        'pausa': "Em pausa.\nPara voltar, diga: CONTINUAR\nPara fechar, diga: TERMINAR", 'descanso': "Hora de descansar, se quiser.\nPara seguir, diga: CONTINUAR\nPara fechar, diga: TERMINAR",
        'corto': "Não ouvi bem. Tente de novo.", 'fin': "Terminou! Muito obrigado.\nEsta janela se fecha sozinha.",
        'microfono': "O microfone não responde. Verifique o headset; vou tentar de novo.",
    },
    'es': {
        'permiso': "Tus grabaciones se quedan solo en este ordenador y sirven para probar XULIA.\n"
                   "Puedes parar cuando quieras y pedir que se borre todo.\n\nSi estás de acuerdo, di: ACEPTO",
        'explica': "Voy a mostrar una situación cada vez.\nHabla a tu manera, como hablarías cualquier día.\n"
                   "No hay respuesta correcta.\n\nPara empezar, di: CONTINUAR",
        'pedido': "¿Qué le dirías a XULIA?", 'conversacion': "Habla con alguien, no con XULIA:",
        'escucho': "● Puedes hablar", 'guardado': "Grabado.  Espera, o di: REPETIR · SALTAR · PAUSA",
        'pausa': "En pausa.\nPara volver, di: CONTINUAR\nPara cerrar, di: TERMINAR", 'descanso': "Hora de descansar, si quieres.\nPara seguir, di: CONTINUAR\nPara cerrar, di: TERMINAR",
        'corto': "No te oí bien. Inténtalo otra vez.", 'fin': "¡Terminado! Muchas gracias.\nEsta ventana se cierra sola.",
        'microfono': "El micrófono no responde. Revisa los auriculares; lo intento de nuevo.",
    },
}


def orden_de(persona, idioma):
    """Mezcla órdenes y conversación, siempre igual para la misma persona (para poder seguir otro día)."""
    situaciones = leer_json('situaciones.json')
    random.Random(f'{persona}-{idioma}').shuffle(situaciones)
    return situaciones


class Sesion:
    """El recorrido, sin saber nada de micrófonos ni ventanas.

    oir(maximo) -> audio con get_wav_data(), None si no se dijo nada en `maximo` s
    mando(audio) -> clave de MANDOS o None
    mostrar(titulo, texto, pie)
    """

    def __init__(self, persona, idioma, oir, mando, mostrar, sigue=lambda: True):
        self.persona, self.idioma = nombre_valido(persona), idioma
        self.oir, self.mando, self.mostrar, self.sigue = oir, mando, mostrar, sigue
        self.t = TEXTOS[idioma]
        self.carpeta = carpeta_privada('grabaciones', f'{persona}-{idioma}')
        self.ruta_indice = os.path.join(self.carpeta, 'indice.json')
        self.indice = cargar_json(self.ruta_indice, {'persona': persona, 'idioma': idioma, 'permiso': None, 'frases': {}})

    def _esperar_mando(self, buscado, titulo, texto):
        self.mostrar(titulo, texto, '')
        while self.sigue():
            audio = self.oir(5)
            orden = self.mando(audio) if audio is not None else None
            if orden == buscado:
                return True
            if orden == 'terminar':   # solo en las pantallas de espera: en una situación cortaría sin querer
                return False
        return False

    def recorrer(self):
        if not self.indice['permiso']:
            if not self._esperar_mando('acepto', '', self.t['permiso']):
                return
            self.indice['permiso'] = time.strftime('%Y-%m-%d %H:%M')
            guardar_json(self.ruta_indice, self.indice)
        lista = orden_de(self.persona, self.idioma)
        pendientes = [s for s in lista if s['id'] not in self.indice['frases']]
        if pendientes and not self._esperar_mando('continuar', '', self.t['explica']):
            return
        for n, situacion in enumerate(pendientes):
            if n and n % DESCANSO_CADA == 0 and not self._esperar_mando('continuar', '', self.t['descanso']):
                return
            if not self._una(situacion, len(lista) - len(pendientes) + n + 1, len(lista)):
                return
        self.mostrar('', self.t['fin'], '')

    def _una(self, situacion, numero, total):
        """Graba una situación. False si se cerró el programa."""
        titulo = f"{numero}/{total}   {self.t[situacion['tipo']]}"
        aviso = ''
        while self.sigue():
            self.mostrar(titulo, situacion[self.idioma], (aviso + '   ' if aviso else '') + self.t['escucho'])
            audio = self.oir(30)
            if audio is None:
                continue
            aviso = ''
            # los mandos también valen antes de grabar: quien se cansa no tiene que decir la frase para parar
            orden = self.mando(audio)
            if orden is None:
                datos = audio.get_wav_data(convert_rate=16000, convert_width=2)
                if len(datos) < 44 + 16000 * 2 * 0.3:
                    aviso = self.t['corto']
                    continue
                self._guardar(situacion, datos)
                self.mostrar(titulo, situacion[self.idioma], self.t['guardado'])
                orden = self._mando_tras_frase()
            if orden == 'repetir':
                self._olvidar(situacion)
                continue
            if orden == 'pausa':
                if not self._esperar_mando('continuar', '', self.t['pausa']):
                    return False
                if situacion['id'] not in self.indice['frases']:
                    continue
            if orden == 'saltar':
                self._olvidar(situacion)
                self.indice['frases'][situacion['id']] = {'saltada': True}
                guardar_json(self.ruta_indice, self.indice)
            elif situacion['id'] not in self.indice['frases']:
                continue   # un mando que no toca aquí («aceito», «continuar»): se vuelve a escuchar
            return True
        return False

    def _mando_tras_frase(self):
        """El mando dicho en los segundos siguientes, o None. Lo que no sea un mando no se guarda."""
        fin = time.monotonic() + ESPERA_MANDO
        while self.sigue() and time.monotonic() < fin:
            audio = self.oir(max(0.2, fin - time.monotonic()))
            if audio is None:
                return None
            orden = self.mando(audio)
            if orden in ('repetir', 'saltar', 'pausa'):
                return orden
        return None

    def _guardar(self, situacion, datos):
        nombre = situacion['id'] + '.wav'
        with open(os.path.join(self.carpeta, nombre), 'wb') as f:
            f.write(datos)
        self.indice['frases'][situacion['id']] = {'archivo': nombre, 'fecha': time.strftime('%Y-%m-%d %H:%M')}
        guardar_json(self.ruta_indice, self.indice)

    def _olvidar(self, situacion):
        """Borra también el archivo: «repetir» y «saltar» no dejan voz guardada."""
        if self.indice['frases'].pop(situacion['id'], None) is not None:
            guardar_json(self.ruta_indice, self.indice)
        ruta = os.path.join(self.carpeta, situacion['id'] + '.wav')
        if os.path.exists(ruta):
            os.remove(ruta)


class MandosVosk:
    """Reconoce solo los mandos, en este ordenador.

    Con la gramática corta, Vosk a veces oye un mando donde hubo una frase entera («copiei a receita» → «aceito»).
    Por eso se escucha también con el vocabulario completo: si ahí salen más de dos palabras, no era un mando.
    """

    def __init__(self, idioma):
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        self.palabras = {sin_acentos(p): m for m, frases in MANDOS[idioma].items() for p in frases}
        self.modelo = Model(os.path.join(RAIZ, 'models', MODELO_VOSK[idioma]))
        self.gramatica = json.dumps([p for frases in MANDOS[idioma].values() for p in frases] + ['[unk]'],
                                    ensure_ascii=False)   # Vosk no entiende «pr\u00f3xima»
        self._crear = KaldiRecognizer

    def _oir(self, datos, *gramatica):
        reconocedor = self._crear(self.modelo, 16000, *gramatica)
        reconocedor.AcceptWaveform(datos)
        return json.loads(reconocedor.FinalResult()).get('text', '')

    def __call__(self, audio):
        datos = audio.get_raw_data(convert_rate=16000, convert_width=2)
        if len(datos) > 16000 * 2 * 4:   # más de 4 s no es un mando
            return None
        mando = self.palabras.get(sin_acentos(self._oir(datos, self.gramatica)))
        if mando and len(self._oir(datos).split()) > 2:
            return None
        return mando


class Microfono:
    """La misma escucha que XULIA2 (listening.py): empieza una frase cuando hay voz, no cuando hay ruido.

    Por volumen, el zumbido de un aire acondicionado contaba como respuesta y la de verdad caía en la situación siguiente.
    """

    def __init__(self, sigue, al_fallar):
        if RAIZ not in sys.path:
            sys.path.append(RAIZ)
        import listening
        import speech_recognition as sr
        self.sr, self.sigue, self.al_fallar = sr, sigue, al_fallar
        self.fuente = None
        self.escucha = listening.PhraseListener(lambda audio, instante: audio, lambda audio: False, lambda: False)

    def _abrir(self):
        fuente = self.sr.Microphone()
        fuente.__enter__()
        if fuente.stream is None:
            raise OSError("no se pudo abrir el micrófono")
        self.fuente = fuente

    def cerrar(self):
        if self.fuente is not None:
            try:
                self.fuente.__exit__(None, None, None)
            except Exception:
                pass
            self.fuente = None

    def __call__(self, maximo):
        while self.sigue():
            try:
                if self.fuente is None:
                    self._abrir()
                fin = time.monotonic() + maximo
                # si ya se está hablando, se espera al final de la frase
                esperar = lambda: self.sigue() and (self.escucha.now()[0] is not None or time.monotonic() < fin)
                for frase in self.escucha.phrases(self.fuente, esperar):
                    return frase.result()
                return None
            except Exception as exc:
                print("Micrófono:", exc)
                self.cerrar()
                self.al_fallar()
                time.sleep(3)
        return None


def ventana(persona, idioma):
    """Letra grande y mucho contraste; la grabación va en otro hilo y tkinter solo en este."""
    import tkinter as tk
    raiz = tk.Tk()
    raiz.title('XULIA2 - piloto')
    raiz.configure(bg='#101418')
    raiz.geometry('1000x600')
    ancho = 900
    partes = [tk.Label(raiz, bg='#101418', fg=color, font=('Segoe UI', letra), wraplength=ancho, justify='center')
              for color, letra in (('#9fb4c7', 20), ('#ffffff', 32), ('#7ee081', 22))]
    partes[0].pack(pady=(40, 10))
    partes[1].pack(expand=True)
    partes[2].pack(pady=(10, 40))
    cola, cerrado = queue.Queue(), threading.Event()
    sigue = lambda: not cerrado.is_set()
    mostrar = lambda *textos: cola.put(textos)

    def refrescar():
        try:
            while True:
                textos = cola.get_nowait()
                if textos is None:
                    cerrado.set()
                    raiz.destroy()
                    return
                for etiqueta, texto in zip(partes, textos):
                    etiqueta.configure(text=texto)
        except queue.Empty:
            pass
        if sigue():
            raiz.after(100, refrescar)

    def trabajar():
        microfono = Microfono(sigue, lambda: mostrar('', TEXTOS[idioma]['microfono'], ''))
        try:
            Sesion(persona, idioma, microfono, MandosVosk(idioma), mostrar, sigue).recorrer()
            time.sleep(5)
            cola.put(None)   # cierra la ventana sin manos
        except Exception as exc:
            import traceback
            traceback.print_exc()
            mostrar('', f'Error: {exc}', '')
        finally:
            microfono.cerrar()

    raiz.protocol('WM_DELETE_WINDOW', lambda: (cerrado.set(), raiz.destroy()))
    refrescar()
    hilo = threading.Thread(target=trabajar, daemon=True)
    hilo.start()
    raiz.mainloop()
    cerrado.set()
    hilo.join(3)


def main():
    utf8_en_consola()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--persona', default='p01', help='código corto, no el nombre')
    p.add_argument('--idioma', choices=IDIOMAS, required=True)
    a = p.parse_args()
    nombre_valido(a.persona)
    ventana(a.persona, a.idioma)


if __name__ == '__main__':
    main()
