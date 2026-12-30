"""Pregunta al modelo local qué orden quiso dar el usuario.

El modelo corre en llama-server (llama.cpp). La respuesta va atada por un esquema JSON: solo puede ser una
orden de comandos.json o «ninguno». Si falla o tarda, la decisión es «ninguno»: nunca se inventa una acción.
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
            "- Se a frase pede uma ação da lista, mesmo de forma indireta ou informal, responda a chave dela.\n"
            "- Se é conversa, relato, opinião, ou pede algo que não está na lista, responda \"ninguno\".\n"
            "- Se a frase diz para NÃO fazer algo, responda \"ninguno\".\n"
            "- A frase vem de reconhecimento de voz e pode ter erros: use o sentido.\n"
            "- Se a frase manda clicar ou apertar algo pelo nome, a ação é \"button\", mesmo que o nome lembre outra ação.\n"
            "- Na dúvida entre conversa e pedido, responda \"ninguno\".\n"
            "- \"valor\" é só para as ações que o indicam; nas outras, deixe vazio.\n"
            "Ações:\n"),
        'frase': "Frase: ",
    },
    'es': {
        'sistema': (
            "Recibes una frase dicha por una persona que controla el ordenador con la voz y eliges la acción que ha "
            "pedido. El micrófono está siempre abierto: muchas frases son conversación con otras personas, no órdenes.\n"
            "Reglas:\n"
            "- Si la frase pide una acción de la lista, aunque sea de forma indirecta o informal, responde su clave.\n"
            "- Si es conversación, un relato, una opinión, o pide algo que no está en la lista, responde \"ninguno\".\n"
            "- Si la frase dice que NO se haga algo, responde \"ninguno\".\n"
            "- La frase viene de un reconocedor de voz y puede tener errores: usa el sentido.\n"
            "- Si la frase manda pulsar o hacer clic en algo por su nombre, la acción es \"button\", aunque el nombre recuerde a otra.\n"
            "- En la duda entre conversación y orden, responde \"ninguno\".\n"
            "- \"valor\" es solo para las acciones que lo indican; en las demás, déjalo vacío.\n"
            "Acciones:\n"),
        'frase': "Frase: ",
    },
}


class Decisor:
    def __init__(self, url='http://127.0.0.1:8080', idioma='pt', espera=20, llave=None, comandos=None):
        partes = urllib.parse.urlparse(url)
        self.https = partes.scheme == 'https'
        self.servidor = partes.netloc
        self.base = partes.path.rstrip('/')
        self.espera = espera
        self.llave = llave
        self.idioma = idioma
        self.comandos = comandos or leer_json('comandos.json')
        self.claves = [c['clave'] for c in self.comandos]
        # el mismo texto en cada petición: llama-server lo guarda y solo lee la frase nueva
        self.sistema = TEXTOS[idioma]['sistema'] + '\n'.join(f"{c['clave']}: {c[idioma]}" for c in self.comandos)

    def peticion(self, frase):
        return {
            'messages': [{'role': 'system', 'content': self.sistema},
                         {'role': 'user', 'content': TEXTOS[self.idioma]['frase'] + json.dumps(frase, ensure_ascii=False)}],
            'temperature': 0,
            'max_tokens': 400,
            'cache_prompt': True,
            'chat_template_kwargs': {'enable_thinking': False},
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'orden', 'strict': True, 'schema': {
                'type': 'object',
                'properties': {'comando': {'type': 'string', 'enum': self.claves + [NINGUNO]},
                               'valor': {'type': 'string', 'maxLength': 40}},
                'required': ['comando', 'valor'], 'additionalProperties': False}}},
        }

    def decidir(self, frase):
        """{'comando', 'valor', 'segundos', 'error'}. No lanza excepciones."""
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
            elif comando != NINGUNO:
                raise ValueError(f"orden desconocida: {comando!r}")
        except (OSError, socket.timeout, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError) as exc:
            resultado['error'] = f"{type(exc).__name__}: {exc}"
        finally:
            if conexion is not None:
                conexion.close()
        resultado['segundos'] = round(time.perf_counter() - inicio, 3)
        return resultado
