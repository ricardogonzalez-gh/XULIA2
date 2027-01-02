"""Escribe el mensaje que la persona explicó en pocas palabras, con el mismo modelo local que elige las órdenes.

Es otra pregunta, con sus propias instrucciones: mezcladas con las de elegir la orden, ni escribía bien ni elegía bien.
"""
import json
import re

from decidir import Decisor

# como suele oírse el nombre del programa; «julia» no, que también es una persona
_XULIA = re.compile(r"\b(?:ch|x|sh)[uú]l(?:i?a|ha|ia)s?\b", re.I)

TEXTOS = {
    'pt': {
        'sistema': (
            "Você escreve mensagens por uma pessoa que controla o computador só com a voz. Ela diz em poucas palavras o que "
            "quer e você entrega o texto pronto para enviar, em português do Brasil, na primeira pessoa, como se fosse ela.\n"
            "Regras:\n"
            "- Se ela já disse a mensagem com as palavras dela, mantenha essas palavras: corrija só a pontuação e os erros do "
            "reconhecimento de voz.\n"
            "- Se ela explicou o assunto, deu tópicos ou pediu um texto (conta, explica, agradece, convida, pede desculpas), "
            "desenvolva: uma mensagem completa, natural e simpática, com começo, meio e fim.\n"
            "- Nunca invente fatos: nada de nomes, lugares, datas, motivos, sentimentos, planos ou promessas que ela não disse. "
            "Desenvolver é dizer melhor, não acrescentar notícias nem opiniões (\"foi gratificante\", \"valeu a pena\"). Mais comprida: as mesmas coisas, com frases mais completas. Se ela cita um assunto sem contar o que houve, cite-o sem detalhes (\"também mexi no XULIA\").\n"
            "- A fala vem de reconhecimento de voz e tem erros. Se uma palavra não faz sentido, deixe-a de fora; nunca imagine o que "
            "seria. XULIA é o programa de voz que ela usa.\n"
            "- Fale com quem recebe: \"diz que eu amo ela\" vira \"Eu te amo\".\n"
            "- Tire hesitações, repetições e o que ela disse a você e não ao destinatário (\"manda mensagem\", \"faz um texto\").\n"
            "- WhatsApp: tom de conversa, \"asunto\" vazio. E-mail: saudação com o nome, parágrafos curtos e despedida neutra (\"Um abraço,\"), sem "
            "inventar assinatura; \"asunto\" é um título curto.\n"
            "- Se ela pediu um tamanho ou um tom, obedeça.\n"
            "- Se há um texto atual, mude nele só o que ela pede agora e devolva o texto inteiro. Primeiro decida em \"ahora\": pode ser "
            "um pedido de mudança, algo para acrescentar, ou outra conversa com quem está ao lado (\"fecha a porta\", \"já vou\"); nesse "
            "caso devolva o texto igual.\n"),
        'clases': ("mudar a mensagem", "acrescentar à mensagem", "outra conversa"),
        'canal': "Canal: ", 'para': "Para: ", 'dicho': "O que ela disse: ", 'actual': "Texto atual: ", 'ahora': "Ela diz agora: ",
    },
    'es': {
        'sistema': (
            "Escribes mensajes por una persona que controla el ordenador solo con la voz. Dice en pocas palabras lo que quiere y tú "
            "entregas el texto listo para enviar, en español, en primera persona, como si fueras ella.\n"
            "Reglas:\n"
            "- Si ya dijo el mensaje con sus palabras, mantenlas: corrige solo la puntuación y los errores del reconocimiento de voz.\n"
            "- Si explicó el asunto, dio puntos o pidió un texto (cuenta, explica, agradece, invita, pide perdón), desarróllalo: un "
            "mensaje completo, natural y amable, con principio, medio y final.\n"
            "- Nunca inventes hechos: nada de nombres, lugares, fechas, motivos, sentimientos, planes o promesas que no dijo. "
            "Desarrollar es decirlo mejor, no añadir noticias ni opiniones (\"fue gratificante\", \"valió la pena\"). Más largo: las mismas "
            "cosas, con frases más completas. Si nombra un asunto sin contar qué pasó, nómbralo sin detalles (\"también estuve con el XULIA\").\n"
            "- Lo dicho viene de un reconocedor de voz y tiene errores. Si una palabra no tiene sentido, déjala fuera; nunca imagines "
            "qué sería. XULIA es el programa de voz que usa.\n"
            "- Habla a quien lo recibe: \"dile que la quiero\" es \"Te quiero\".\n"
            "- Quita titubeos, repeticiones y lo que te dijo a ti y no al destinatario (\"manda un mensaje\", \"haz un texto\").\n"
            "- WhatsApp: tono de conversación, \"asunto\" vacío. Correo: saludo con el nombre, párrafos cortos y despedida neutra (\"Un abrazo,\"), sin "
            "inventar firma; \"asunto\" es un título corto.\n"
            "- Si pidió un tamaño o un tono, obedece.\n"
            "- Si hay un texto actual, cambia en él solo lo que pide ahora y devuelve el texto entero. Primero decide en \"ahora\": puede "
            "ser un cambio, algo para añadir, u otra conversación con quien está al lado (\"cierra la puerta\", \"ya voy\"); en ese caso "
            "devuelve el texto igual.\n"),
        'clases': ("cambiar el mensaje", "añadir al mensaje", "otra conversación"),
        'canal': "Canal: ", 'para': "Para: ", 'dicho': "Lo que dijo: ", 'actual': "Texto actual: ", 'ahora': "Ahora dice: ",
    },
}


class Redactor(Decisor):
    LARGO = 2500

    def __init__(self, url, idioma, espera=60, llave=None):
        super().__init__(url, idioma, espera, llave)
        self.t = TEXTOS[idioma]

    def redactar(self, canal, para, dicho, actual='', ahora=''):
        """{'texto', 'asunto', 'cambia', 'error'}. No lanza excepciones."""
        dicho, ahora = _XULIA.sub('XULIA', dicho), _XULIA.sub('XULIA', ahora)
        campos = {'asunto': {'type': 'string', 'maxLength': 80}, 'texto': {'type': 'string', 'maxLength': self.LARGO}}
        if actual:
            campos = {'ahora': {'type': 'string', 'enum': list(self.t['clases'])}, **campos}
        partes = [self.t['canal'] + canal, self.t['para'] + (para or '-'), self.t['dicho'] + json.dumps(dicho, ensure_ascii=False)]
        if actual:
            partes += [self.t['actual'] + json.dumps(actual, ensure_ascii=False), self.t['ahora'] + json.dumps(ahora, ensure_ascii=False)]
        respuesta, error = self.preguntar_json({
            'messages': [{'role': 'system', 'content': self.t['sistema']}, {'role': 'user', 'content': '\n'.join(partes)}],
            'temperature': 0.2, 'max_tokens': 1200, 'cache_prompt': True, 'chat_template_kwargs': {'enable_thinking': False},
            'response_format': {'type': 'json_schema', 'json_schema': {'name': 'mensaje', 'strict': True, 'schema': {
                'type': 'object', 'required': list(campos), 'additionalProperties': False, 'properties': campos}}}})
        texto = str((respuesta or {}).get('texto') or '').strip()
        if not error and not texto:
            error = 'texto vacío'
        return {'texto': texto, 'asunto': str((respuesta or {}).get('asunto') or '').strip(), 'error': error,
                'cambia': bool(respuesta) and respuesta.get('ahora') != self.t['clases'][2] and texto != actual.strip()}
