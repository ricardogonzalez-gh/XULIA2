"""Pregunta al modelo local qué orden quiso dar el usuario.

El modelo corre en llama-server (llama.cpp). La respuesta va atada por un esquema JSON: solo puede ser una
orden de comandos.json, una tarea de tareas.json (con sus textos) o «ninguno». Si falla o tarda, la decisión es «ninguno»: nunca se inventa una acción.
"""
import http.client
import json
import socket
import time
import urllib.parse

from comun import NINGUNO, leer_json

TEXTOS = {
    'pt': {
        'sistema': (
            "Você recebe uma frase dita por uma pessoa que controla o computador com a voz e escolhe a ação que ela "
            "pediu. O microfone fica sempre aberto: muitas frases são conversa com outras pessoas, e não pedidos.\n"
            "Regras:\n"
            "- Se a frase pede uma ação da lista, mesmo de forma indireta, curta ou informal, responda a chave dela.\n"
            "- Se é conversa, relato, opinião, ou pede algo que não está na lista, responda \"ninguno\".\n"
            "- Contar como uma coisa está ou o que aconteceu com ela (está aberta, quebrou, caiu, sumiu) não é pedir: "
            "responda \"ninguno\". Janela, porta, botão, página, rato e conta também são coisas da casa, da roupa ou de um livro.\n"
            "- Só há uma exceção: dizer que o próprio computador está lento ou travado pede o gerenciador de tarefas.\n"
            "- Se a frase diz para NÃO fazer algo, responda \"ninguno\". Só pedir ao XULIA que não escute é um pedido.\n"
            "- A frase vem de reconhecimento de voz e pode ter erros: use o sentido.\n"
            "- Se a frase manda clicar ou apertar algo pelo nome, a ação é \"button\", mesmo que o nome lembre outra ação.\n"
            "- Só feche janela, aba ou programa se a frase falar em fechar ou encerrar. \"Apagar\" é sempre apagar texto.\n"
            "- Se a frase não diz o que apagar, somar ou abrir (só \"isso\"), responda \"ninguno\". Se diz (\"essa "
            "palavra\", \"essa linha\", \"esse arquivo\"), é um pedido claro.\n"
            "- Na dúvida entre conversa e pedido, responda \"ninguno\".\n"
            "- \"valor\" é só para as ações que o indicam; nas outras, deixe vazio.\n"
            "Ações:\n"),
        # detrás de las acciones: mezcladas con las reglas de arriba, el modelo dejaba de entender órdenes cortas
        'textos': (
            "\nRegras para as ações com texto:\n"
            "- Se a frase diz qual palavra (\"a palavra casa\"), use as ações de palavra que a pessoa diz qual é; se diz "
            "quantas (\"três palavras\"), as de várias; se só diz \"essa palavra\", a da palavra onde está o cursor.\n"
            "- Não há ação para outra linha que não a do cursor: \"a linha de cima\", \"a primeira linha\" são \"ninguno\".\n"
            "- Se a frase manda escrever ou mandar mensagem a alguém e não diz por onde, é WhatsApp. Se não fala em mensagem nem "
            "diz a quem (\"escreva bom dia\"), \"ninguno\".\n"
            "- Em \"texto\", escreva a mensagem como a pessoa a mandaria, com pontuação e sem acrescentar nada que ela não "
            "disse: de \"avisando que a nota saiu\", \"A nota saiu.\"; de \"dizendo que eu amo ela\", \"Eu te amo.\"; de \"que ele "
            "esqueceu a chave\", \"Você esqueceu a chave.\"; de \"pedindo a chave\", \"Pode me enviar a chave, por favor?\". O que a "
            "frase não diz fica vazio, menos \"asunto\", que sempre resume a mensagem.\n"
            "- Para apagar, selecionar ou trocar, copie as palavras da frase tal como foram ditas, em português, sem traduzir."),
        'frase': "Frase: ",
    },
    'es': {
        'sistema': (
            "Recibes una frase dicha por una persona que controla el ordenador con la voz y eliges la acción que ha "
            "pedido. El micrófono está siempre abierto: muchas frases son conversación con otras personas, no órdenes.\n"
            "Reglas:\n"
            "- Si la frase pide una acción de la lista, aunque sea de forma indirecta, corta o informal, responde su clave.\n"
            "- Si es conversación, un relato, una opinión, o pide algo que no está en la lista, responde \"ninguno\".\n"
            "- Contar cómo está una cosa o qué le pasó (está abierta, se rompió, se cayó, se perdió) no es pedir: responde "
            "\"ninguno\". Ventana, puerta, botón, página, ratón y cuenta también son cosas de la casa, de la ropa o de un libro.\n"
            "- Solo hay una excepción: decir que el propio ordenador va lento o está bloqueado pide el administrador de tareas.\n"
            "- Si la frase dice que NO se haga algo, responde \"ninguno\". Solo pedir a XULIA que no escuche es una orden.\n"
            "- La frase viene de un reconocedor de voz y puede tener errores: usa el sentido.\n"
            "- Si la frase manda pulsar o hacer clic en algo por su nombre, la acción es \"button\", aunque el nombre recuerde a otra.\n"
            "- Cierra una ventana, pestaña o programa solo si la frase habla de cerrar. \"Borrar\" es siempre borrar texto.\n"
            "- Si la frase no dice qué borrar, sumar o abrir (solo \"eso\"), responde \"ninguno\". Si lo dice (\"esa "
            "palabra\", \"esa línea\", \"ese archivo\"), es una orden clara.\n"
            "- En la duda entre conversación y orden, responde \"ninguno\".\n"
            "- \"valor\" es solo para las acciones que lo indican; en las demás, déjalo vacío.\n"
            "Acciones:\n"),
        # detrás de las acciones: mezcladas con las reglas de arriba, el modelo dejaba de entender órdenes cortas
        'textos': (
            "\nReglas para las acciones con texto:\n"
            "- Si la frase dice qué palabra (\"la palabra casa\"), usa las acciones de palabra que la persona dice cuál es; si "
            "dice cuántas (\"tres palabras\"), las de varias; si solo dice \"esa palabra\", la de la palabra donde está el cursor.\n"
            "- No hay acción para otra línea que no sea la del cursor: \"la línea de arriba\", \"la primera línea\" son \"ninguno\".\n"
            "- Si la frase manda escribir o enviar un mensaje a alguien y no dice por dónde, es WhatsApp. Si no habla de un "
            "mensaje ni dice a quién (\"escribe buenos días\"), \"ninguno\".\n"
            "- En \"texto\", escribe el mensaje como lo mandaría la persona, con puntuación y sin añadir nada que no haya "
            "dicho: de \"avisando que salió la nota\", \"Salió la nota.\"; de \"diciendo que la quiero\", \"Te quiero.\"; de \"que se "
            "olvidó la llave\", \"Te olvidaste la llave.\"; de \"pidiendo la llave\", \"¿Me puedes enviar la llave, por favor?\". Lo que la "
            "frase no dice queda vacío, menos \"asunto\", que siempre resume el mensaje.\n"
            "- Para borrar, seleccionar o cambiar, copia las palabras de la frase tal como se dijeron, en español, sin traducir."),
        'frase': "Frase: ",
    },
}


LARGO = {'para': 60, 'asunto': 80, 'texto': 600, 'por': 200}


class Decisor:
    def __init__(self, url='http://127.0.0.1:8080', idioma='pt', espera=20, llave=None, comandos=None, tareas=None):
        partes = urllib.parse.urlparse(url)
        self.https = partes.scheme == 'https'
        self.servidor = partes.netloc
        self.base = partes.path.rstrip('/')
        self.espera = espera
        self.llave = llave
        self.idioma = idioma
        self.comandos = comandos or leer_json('comandos.json')
        tareas = leer_json('tareas.json') if tareas is None else tareas
        self.claves = [c['clave'] for c in self.comandos]
        self.tareas = {t['clave']: t['campos'] for t in tareas}
        # el mismo texto en cada petición: llama-server lo guarda y solo lee la frase nueva
        self.sistema = TEXTOS[idioma]['sistema'] + '\n'.join(f"{c['clave']}: {c[idioma]}" for c in self.comandos + tareas) + TEXTOS[idioma]['textos']

    def peticion(self, frase):
        return {
            'messages': [{'role': 'system', 'content': self.sistema},
                         {'role': 'user', 'content': TEXTOS[self.idioma]['frase'] + json.dumps(frase, ensure_ascii=False)}],
            'temperature': 0,
            'max_tokens': 400,
            'cache_prompt': True,
            'chat_template_kwargs': {'enable_thinking': False},
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'orden', 'strict': True, 'schema': {
                'anyOf': [self._forma(self.claves + [NINGUNO], {'valor': 40})]
                         + [self._forma([clave], {c: LARGO[c] for c in campos}) for clave, campos in self.tareas.items()]}}},
        }

    @staticmethod
    def _forma(claves, textos):
        return {'type': 'object', 'required': ['comando', *textos], 'additionalProperties': False,
                'properties': {'comando': {'type': 'string', 'enum': claves},
                               **{campo: {'type': 'string', 'maxLength': largo} for campo, largo in textos.items()}}}

    def decidir(self, frase):
        """{'comando', 'valor', 'segundos', 'error'}; en una tarea, `valor` es {campo: texto}. No lanza excepciones."""
        inicio = time.perf_counter()
        resultado = {'comando': NINGUNO, 'valor': '', 'error': None}
        conexion = None
        try:
            clase = http.client.HTTPSConnection if self.https else http.client.HTTPConnection
            conexion = clase(self.servidor, timeout=self.espera)
            cabeceras = {'Content-Type': 'application/json'}
            if self.llave:
                cabeceras['Authorization'] = 'Bearer ' + self.llave
            conexion.request('POST', self.base + '/v1/chat/completions',
                             json.dumps(self.peticion(frase)).encode('utf-8'), cabeceras)
            respuesta = conexion.getresponse()
            cuerpo = respuesta.read().decode('utf-8', 'replace')
            if respuesta.status != 200:
                raise ValueError(f"HTTP {respuesta.status}: {cuerpo[:200]}")
            decision = json.loads(json.loads(cuerpo)['choices'][0]['message']['content'])
            comando = decision.get('comando')
            # el esquema ya lo impide, pero quien ejecuta no debe fiarse del servidor
            if comando in self.claves:
                resultado['comando'] = comando
                resultado['valor'] = str(decision.get('valor') or '')[:40]
            elif comando in self.tareas:
                resultado['comando'] = comando
                resultado['valor'] = {c: ' '.join(str(decision.get(c) or '').split())[:LARGO[c]] for c in self.tareas[comando]}
            elif comando != NINGUNO:
                raise ValueError(f"orden desconocida: {comando!r}")
        except (OSError, socket.timeout, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as exc:
            resultado['error'] = f"{type(exc).__name__}: {exc}"
        finally:
            if conexion is not None:
                conexion.close()
        resultado['segundos'] = round(time.perf_counter() - inicio, 3)
        return resultado
