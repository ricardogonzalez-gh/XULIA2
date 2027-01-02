"""Escucha de XULIA2: cuándo empieza y termina una frase, y cómo se le pregunta a Google sin esperar de más.

Con `Recognizer.listen` cada comando tardaba 0,9 s de silencio + ~0,55 s de Google. Bajar el silencio sin más
no sirve: con 0,5 s se cortaba una de cada ocho frases de prueba (las dictadas, que tienen pausas). Aquí:

  - VoiceDetector reconoce la voz humana, no el volumen, así que no depende del micrófono. Si no está instalado,
    PhraseDetector compara el nivel con el de los últimos segundos (la biblioteca sube su umbral MIENTRAS se habla,
    y una frase larga, o la que sigue enseguida, podía quedar por debajo y salir cortada);
  - PhraseListener pregunta a Google en cuanto hay un silencio corto, sin dejar de escuchar. Si la persona sigue
    hablando, esa respuesta se tira y no se pierde nada. Si lo dicho ya es un comando entero, la frase termina
    ahí; si no, se espera el silencio de siempre, con la respuesta ya lista;
  - GoogleSpeech usa https (la biblioteca envía la voz por http, sin cifrar) y mantiene abierta la conexión, que
    es lo que hace que cifrar no cueste tiempo.

Sin ventanas ni micrófono: todo se prueba con audio de archivo (tests/test_listening.py).
"""
import array
import audioop
import collections
import http.client
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit
from urllib.request import getproxies, proxy_bypass

import speech_recognition as sr

try:
    from pysilero_vad import SileroVoiceActivityDetector
except Exception as exc:    # falta, o su DLL no carga en este ordenador: se escucha por volumen
    print("Escucha por volumen, sin detector de voz:", exc)
    SileroVoiceActivityDetector = None

GOOGLE_ENDPOINT = "https://www.google.com/speech-api/v2/recognize"


class VoiceDetector:
    """¿Hay una voz humana en este trozo de audio? Lo decide una red neuronal pequeña (Silero VAD), sin Internet.

    El volumen no basta para saberlo: depende del micrófono, de la distancia y del ruido de cada sitio. Con la voz
    casi a la altura del ruido, por volumen llega entera la mitad de las frases; así, más de nueve de cada diez.

    La red recuerda lo que va oyendo, y con un ruido fuerte y seguido ese recuerdo puede hundirse: deja de reconocer
    cualquier voz, también una el doble de fuerte, y no vuelve sola. Por eso son dos, que empiezan de cero por turnos
    (la recién empezada tarda un poco en oír bien), y se les quitan los graves, donde está el zumbido y no la voz."""

    START = KEEP = 0.3          # probabilidad de voz para que empiece una frase y para que siga
    START_CHUNKS = 2            # trozos seguidos con voz: uno solo es un golpe o un clic
    RATE = 16000                # la que la red entiende
    RENEW = 8.0                 # s que recuerda cada red
    PAUSE = 0.2                 # s sin voz para poder empezar de cero: nunca en medio de una palabra
    BASS = 100                  # Hz: por debajo no hay nada que sirva para reconocer una voz

    def __init__(self, sample_rate, sample_width, chunk):
        self.rate, self.width = sample_rate, sample_width
        self._networks = [SileroVoiceActivityDetector() for _ in range(2)]
        self._block = self._networks[0].chunk_bytes()
        seconds = self._block / 2 / self.RATE
        self._renew, self._pause = int(self.RENEW / seconds), math.ceil(self.PAUSE / seconds)
        self._age = [0, self._renew // 2]   # trozos desde que cada una empezó de cero
        self._runs, self._silence = [0, 0], [0, 0]
        k = math.tan(math.pi * self.BASS / self.RATE)   # filtro paso alto de Butterworth, de orden 2
        whole = 1 + math.sqrt(2) * k + k * k
        self._filter = 1 / whole, 2 * (k * k - 1) / whole, (1 - math.sqrt(2) * k + k * k) / whole
        self._before = 0.0, 0.0
        self._audio, self._resampling = b"", None
        self._run = 0               # trozos seguidos con voz, según la red que más oye
        self._background = None     # el nivel cuando nadie habla
        self.loudness = 0.0         # veces el fondo: lo fuerte que llega la voz, solo para el anillo del panel

    def voiced(self, chunk, speaking):
        if self.width != 2:
            chunk = audioop.lin2lin(chunk, self.width, 2)
        level = audioop.rms(chunk, 2)
        if self.rate != self.RATE:
            chunk, self._resampling = audioop.ratecv(chunk, 2, 1, self.rate, self.RATE, self._resampling)
        self._audio += chunk
        while len(self._audio) >= self._block:
            block, self._audio = self._audio[:self._block], self._audio[self._block:]
            self._listen(self._without_bass(block), self.KEEP if speaking else self.START)
        if not speaking and not self._run:
            self._background = level if self._background is None else 0.95 * self._background + 0.05 * level
        self.loudness = level / max(self._background or level, PhraseDetector.MIN_LEVEL)
        return self._run >= self.START_CHUNKS

    def _listen(self, samples, enough):
        for i, network in enumerate(self._networks):
            voice = network.process_samples(samples) >= enough
            self._runs[i], self._silence[i] = (self._runs[i] + 1, 0) if voice else (0, self._silence[i] + 1)
            self._age[i] += 1
            if self._age[i] >= self._renew and self._silence[i] >= self._pause and self._age[i - 1] >= self._renew // 4:
                network.reset()
                self._age[i] = 0
        self._run = max(self._runs)

    def _without_bass(self, block):
        gain, a1, a2 = self._filter
        z1, z2 = self._before
        samples = []
        for sample in array.array('h', block):
            x = sample * gain / 32767
            y = x + z1
            z1, z2 = z2 - 2 * x - a1 * y, x - a2 * y
            samples.append(y)
        self._before = z1, z2
        return samples


class PhraseDetector:
    """¿Hay voz en este trozo de audio? Compara su nivel con el fondo de los últimos segundos."""

    WINDOW = 2.5        # s de audio con los que se estima el fondo
    START = 1.8         # veces el fondo para que empiece una frase...
    KEEP = 1.5          # ...y para que siga (el final de las palabras es más débil que el comienzo)
    MIN_LEVEL = 25      # por debajo de esto es silencio aunque el fondo sea cero
    START_CHUNKS = 2    # trozos seguidos con voz: uno solo es un golpe o un clic
    VOICE_PART = 0.2    # parte de la fuerza de la voz por debajo de la cual ya nadie habla
    LOUD_SECONDS = 0.12 # la fuerza de la voz es la que se alcanza al menos este rato: un golpe no cuenta
    FORGET = 4.0        # s en los que se olvida la mitad de un fondo que ya no se oye

    def __init__(self, sample_rate, sample_width, chunk):
        self.width = sample_width
        self.seconds = chunk / float(sample_rate)
        self._levels = collections.deque(maxlen=max(8, int(self.WINDOW / self.seconds)))
        self._loud = max(2, int(self.LOUD_SECONDS / self.seconds))
        self._run = self._spoken = 0
        self._quiet = 0         # el fondo fuera de las frases
        self._forget = 0.5 ** (self.seconds / self.FORGET)
        self.loudness = 0.0     # veces el fondo: lo fuerte que llega la voz

    def voiced(self, chunk, speaking):
        """Muchos micrófonos se bajan el volumen con la voz y se lo suben al callarse: el ruido se hunde y vuelve, y
        comparado solo con el fondo más reciente parecía que se seguía hablando casi 4 s. Por eso, para seguir en una
        frase hay que superar también una parte de la fuerza de la propia voz."""
        level = audioop.rms(chunk, self.width)
        self._levels.append(level)
        ordered = sorted(self._levels)
        background = ordered[len(ordered) // 10]    # hasta en una frase sin pausas hay trozos casi callados
        self.loudness = level / max(background, self.MIN_LEVEL)
        if speaking:
            self._spoken += 1
            limit = background * self.KEEP
            phrase = sorted(list(self._levels)[-self._spoken:])
            if len(phrase) > self._loud:
                limit = max(limit, phrase[-self._loud] * self.VOICE_PART)
        else:
            if self._spoken:        # acaba de terminar una frase: lo que suena ahora es el fondo
                last = sorted(list(self._levels)[-self._loud * 3:])
                self._quiet, self._spoken = max(self._quiet, last[len(last) // 2]), 0
            self._quiet = max(background, self._quiet * self._forget)
            limit = self._quiet * self.START
        if level <= max(self.MIN_LEVEL, limit):
            self._run = 0
            return False
        self._run += 1
        # también para seguir: un solo trozo suelto en medio del silencio es un ruido
        return self._run >= self.START_CHUNKS


class Phrase:
    """Una frase ya terminada. `result()` espera, si hace falta, a que se acabe de reconocer."""

    def __init__(self, future, ended, voice):
        self._future = future
        self.ended = ended     # instante en que se dejó de hablar
        self.voice = voice     # segundos de voz

    def result(self):
        return self._future.result()


class PhraseListener:
    """Lee el micrófono y entrega frases. Todo lo que decide el asistente entra por funciones:

    recognize(audio, instante) -> lo que devuelva se entrega con la frase (se llama en otro hilo)
    is_complete(resultado)     -> True si ya es un comando entero y no hay que esperar más
    may_go_on(resultado)       -> True si puede ser solo el comienzo de otro más largo
    is_dictating()             -> True en el dictado
    on_voice()                 -> empezó una frase (para ir abriendo la conexión)
    """

    ASK_AFTER = 0.15            # s de silencio para preguntar sin dejar de escuchar
    ASK_AFTER_DICTATING = 0.45  # dictando hay muchas pausas cortas: preguntar en todas sería derrochar
    END_IF_COMPLETE = 0.5       # s de silencio que bastan si lo dicho ya es un comando ("apagar"... "palavra")
    END_IF_FINAL = 0.25         # ...y si ninguno más largo empieza así
    END_AFTER = 0.9             # s de silencio que terminan cualquier frase
    MIN_VOICE = 0.15            # s de voz: menos es un golpe ("enter" y "tab" duran más)
    LONG_PHRASE = 15            # s: a partir de aquí basta una pausa corta (Google no acepta audios muy largos)
    BEFORE = 0.4                # s de audio que se guardan de antes de la voz
    LOUD = 12                   # veces el fondo que llenan el anillo del panel

    def __init__(self, recognize, is_complete, is_dictating, on_voice=None, clock=time.time, detector=None,
                 may_go_on=lambda result: True):
        self._recognize = recognize
        self._is_complete, self._may_go_on = is_complete, may_go_on
        self._is_dictating = is_dictating
        self._on_voice = on_voice or (lambda: None)
        self._clock = clock
        self._make_detector = detector or (VoiceDetector if SileroVoiceActivityDetector else PhraseDetector)
        # dos: si la persona siguió hablando, la pregunta que se tira no puede retrasar a la buena
        self._pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix='reconoce')
        self._hearing = self._last = None
        self._detector = None
        # para MicrophoneWatch
        self.beats = 0          # sube con cada trozo leído, y también en pausa: si se para, la lectura se quedó colgada
        self.heard = 0          # trozos con algún sonido
        self.mute = 0.0         # s seguidos en los que el micrófono solo entregó ceros

    def now(self):
        """(None | 'hearing' | 'thinking', nivel de la voz de 0 a 1), para que el panel muestre que la voz llegó."""
        last, hearing = self._last, self._hearing
        if hearing == 'voice':
            return 'hearing', min(1.0, self._detector.loudness / self.LOUD)
        if hearing == 'asked' or (last is not None and not last._future.done()):
            return 'thinking', 0.0
        return None, 0.0

    def phrases(self, source, keep_going, paused=lambda: False):
        """Genera las frases que se dicen ante `source` (AudioSource abierto) mientras `keep_going()`."""
        seconds = source.CHUNK / float(source.SAMPLE_RATE)
        detector = self._detector = self._make_detector(source.SAMPLE_RATE, source.SAMPLE_WIDTH, source.CHUNK)
        self._hearing = None
        before = max(1, int(math.ceil(self.BEFORE / seconds)))
        frames, speaking = collections.deque(maxlen=before), False
        voice = silence = 0
        asked, self.mute = None, 0.0
        while keep_going():
            self.beats += 1
            if paused():
                self.mute = 0.0
                frames, speaking, asked, self._hearing = collections.deque(maxlen=before), False, None, None
                time.sleep(0.2)
                continue
            chunk = source.stream.read(source.CHUNK)
            if not chunk:
                return
            if audioop.max(chunk, source.SAMPLE_WIDTH) <= 1:    # ni en un cuarto callado hay ceros seguidos
                self.mute += seconds
            else:
                self.mute, self.heard = 0.0, self.heard + 1
            voiced = detector.voiced(chunk, speaking)
            frames.append(chunk)
            if not speaking:
                if voiced:
                    frames, speaking, asked = list(frames), True, None
                    voice, silence = detector.START_CHUNKS, 0
                    self._on_voice()
                continue
            if voiced:
                voice, silence, asked = voice + silence + 1, 0, None    # siguió hablando: la respuesta ya no vale
                if voice * seconds >= self.MIN_VOICE:       # menos es un golpe: no se anuncia
                    self._hearing = 'voice'
                continue
            silence += 1
            quiet = silence * seconds
            if voice * seconds < self.MIN_VOICE:
                if quiet >= self.ASK_AFTER:
                    frames, speaking = collections.deque(frames[-before:], maxlen=before), False
                continue
            dictating = self._is_dictating()
            if asked is None and quiet >= (self.ASK_AFTER_DICTATING if dictating else self.ASK_AFTER):
                asked = self._last = self._ask(frames, source, self._clock() - quiet, voice * seconds)
                self._hearing = 'asked'
            long_phrase = len(frames) * seconds > self.LONG_PHRASE
            if quiet >= self.END_AFTER or (long_phrase and asked is not None) or (
                    not dictating and quiet >= self.END_IF_FINAL and self._answered(asked, quiet)):
                self._hearing = None
                yield asked
                frames, speaking, asked = collections.deque(frames[-before:], maxlen=before), False, None

    def _ask(self, frames, source, ended, voice):
        audio = sr.AudioData(b"".join(frames), source.SAMPLE_RATE, source.SAMPLE_WIDTH)
        return Phrase(self._pool.submit(self._recognize, audio, self._clock()), ended, voice)

    def _answered(self, phrase, quiet):
        future = phrase._future
        try:
            return future.done() and bool(self._is_complete(future.result())) and (
                quiet >= self.END_IF_COMPLETE or not self._may_go_on(future.result()))
        except Exception:
            return False    # el error lo verá quien recoja la frase


class MicrophoneWatch:
    """¿Dejó de oír un micrófono que sigue abierto? Pasa si está silenciado, al volver de una suspensión o al cambiar de
    auriculares: no da ningún error, y la persona habla sin saber que nadie la oye.

    Se le pregunta una vez por segundo, y cuenta preguntas en vez de mirar la hora: tras una suspensión el reloj da un
    salto, y el micrófono necesita un rato para volver."""

    STUCK = 15          # preguntas sin que se haya leído nada
    MUTE = 30           # s de ceros
    PATIENCE = 300      # s de ceros, en un micrófono que ya volvió solo: los hay que callan del todo entre frases
    TELL = 10           # preguntas tras volver a abrirlo sin oír nada: hay que avisar
    AGAIN = 60          # preguntas entre un intento y el siguiente

    def __init__(self):
        self.lost = False       # ya se avisó
        self.stuck = False      # ni siquiera se lee: con ceros puede ser solo un micrófono que calla del todo
        self._beats = self._heard = self._tried = None      # _tried: preguntas desde que se volvió a abrir
        self._still, self._limit = 0, self.MUTE

    def look(self, beats, heard, mute):
        """None, o lo que hay que hacer: 'reopen', 'lost' (avisar) o 'back' (volvió a oír)."""
        moved, sound = beats != self._beats, heard != self._heard
        self._beats, self._heard = beats, heard
        self._still = 0 if moved else self._still + 1
        if sound:
            if self._tried is not None and self._tried > self.TELL:
                self._limit = self.PATIENCE
            back, self.lost, self._tried = self.lost, False, None
            return 'back' if back else None
        if self._tried is None:
            if self._still < self.STUCK and mute < self._limit:
                return None
            self._still = self._tried = 0
            return 'reopen'
        self._tried += 1
        if self._tried == self.TELL:
            self.lost, self.stuck = True, self._still >= self.TELL
            return 'lost'
        return 'reopen' if self._tried % self.AGAIN == 0 else None


class GoogleSpeech:
    """El mismo servicio de `Recognizer.recognize_google`, por https y con la conexión abierta entre frases."""

    IDLE = 60           # s: una conexión sin usar más tiempo puede estar muerta (suspensión, cambio de red)
    # Google no entiende una palabra suelta si el audio es corto: de 14 números dichos solos ("tres", "doce")
    # reconocía 2; completado con silencio hasta 3 s, 12. Y sin silencio al final se come la última sílaba.
    # El silencio se añade aquí, no se espera.
    MIN_AUDIO = 3.0     # s
    MIN_TAIL = 0.65     # s de silencio añadido al final

    def __init__(self, recognizer, endpoint=GOOGLE_ENDPOINT):
        self._recognizer = recognizer       # de él salen `operation_timeout` y, si hay proxy, la petición
        self._endpoint = endpoint
        self._url = urlsplit(endpoint)
        self._idle = []                     # [(conexión, último uso)]
        self._lock = threading.Lock()
        try:
            from speech_recognition.recognizers import google
            self._google = google if hasattr(google, 'create_request_builder') else None
        except ImportError:
            self._google = None

    def recognize(self, audio, language, useful=lambda text: False):
        """El texto. sr.UnknownValueError si no se entendió; sr.RequestError si no se pudo preguntar.

        Google manda varias versiones de lo que oyó: gana la primera que `useful` acepte y, si ninguna, la mejor
        según él. De "nova aba" la mejor era "nova ava", pero la segunda era "nova aba"."""
        audio = self._completed(audio)
        if self._google is None or self._behind_proxy():
            return self._choose(self._recognizer.recognize_google(audio, language=language, endpoint=self._endpoint,
                                                                  show_all=True), useful)
        request = self._google.create_request_builder(endpoint=self._endpoint, language=language).build(audio)
        answer = self._post(request.selector, request.data, dict(request.header_items()))
        return self._choose(self._google.OutputParser(show_all=True, with_confidence=False).parse(answer), useful)

    @staticmethod
    def _choose(answer, useful):
        heard = [option for option in (answer or {}).get('alternative', ()) if option.get('transcript')]
        if not heard:
            raise sr.UnknownValueError()
        best = max(heard, key=lambda option: option.get('confidence', 0))   # sin confianzas, la primera
        return next((option['transcript'] for option in heard if useful(option['transcript'])), best['transcript'])

    def _completed(self, audio):
        """El audio con silencio al final."""
        duration = len(audio.frame_data) / float(audio.sample_rate * audio.sample_width)
        silence = int(max(self.MIN_TAIL, self.MIN_AUDIO - duration) * audio.sample_rate) * audio.sample_width
        return sr.AudioData(audio.frame_data + bytes(silence), audio.sample_rate, audio.sample_width)

    def warm(self):
        """Abre la conexión mientras la persona aún habla: al terminar ya está lista."""
        with self._lock:
            if any(time.time() - used < self.IDLE for _, used in self._idle):
                return
        if self._google is not None and not self._behind_proxy():
            threading.Thread(target=self._warm, daemon=True).start()

    def _warm(self):
        try:
            self._give(self._connect())
        except Exception:
            pass    # sin red: se sabrá al preguntar

    def _behind_proxy(self):
        return bool(getproxies().get(self._url.scheme)) and not proxy_bypass(self._url.hostname)

    def _connect(self):
        kind = http.client.HTTPSConnection if self._url.scheme == 'https' else http.client.HTTPConnection
        connection = kind(self._url.netloc, timeout=self._recognizer.operation_timeout)
        connection.connect()
        return connection

    def _take(self):
        """Una conexión abierta y reciente, o None."""
        with self._lock:
            while self._idle:
                connection, used = self._idle.pop()
                if time.time() - used < self.IDLE:
                    return connection
                connection.close()
        return None

    def _give(self, connection):
        with self._lock:
            self._idle.append((connection, time.time()))

    def _post(self, path, body, headers):
        connection = self._take()
        reused = connection is not None
        while True:
            try:
                connection = connection or self._connect()
                connection.request('POST', path, body=body, headers=headers)
                response = connection.getresponse()
                answer = response.read().decode('utf-8')
            except (OSError, http.client.HTTPException) as exc:
                if connection is not None:
                    connection.close()
                if reused and not isinstance(exc, TimeoutError):
                    connection, reused = None, False    # Google cierra las que no se usan: se repite con una nueva
                    continue
                raise sr.RequestError(f"{type(exc).__name__}: {exc}")
            if response.status != 200:
                connection.close()
                raise sr.RequestError(f"HTTP {response.status}")
            self._give(connection)
            return answer
