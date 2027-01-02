"""Un mensaje hablado sin prisa: la persona cuenta lo que quiere decir, con las pausas que necesite; al decir «pronto» la IA lo
escribe, y se corrige hablando («mais curta», «acrescenta que...») hasta que un «sim» lo pone en la conversación. Nada se envía.

Aquí solo está la conversación: qué significa cada frase según el momento. No hay relojes: quien habla despacio, o ha de parar a
respirar, no puede perder lo que lleva dicho.
"""
import re

import ia
from comun import sin_acentos

HEARING, WRITING, REVIEW = 'hearing', 'writing', 'review'
FORGET = 1800       # s sin decir nada tras los que se cierra solo; el texto se puede recuperar

_DONE = {'pronto', 'terminei', 'acabei', 'e isso', 'e so isso', 'pode escrever', 'fim da mensagem', 'listo', 'termine', 'ya esta', 'eso es todo',
         'puedes escribir', 'fin del mensaje'}
_UNDO = {'risca isso', 'riscar isso', 'apaga isso', 'apagar isso', 'apagar ultima frase', 'apagar a ultima frase', 'corrigir ultima frase', 'excluir ultima frase', 'tacha eso', 'borra eso', 'borrar ultima frase'}
_CANCEL = {'cancelar', 'cancela', 'cancelar mensagem', 'cancelar a mensagem', 'cancelar mensaje', 'cancelar el mensaje'}
_MORE = {'quero ditar', 'vou ditar', 'quero falar', 'quero falar mais', 'continuar', 'continuar ditando', 'quiero dictar', 'voy a dictar',
         'quiero hablar mas', 'seguir dictando'}
_BACK = {'voltar', 'volta', 'desfazer', 'versao anterior', 'volver', 'deshacer', 'version anterior'}
_AS_SAID = {'do jeito que eu falei', 'como eu falei', 'deixa como eu falei', 'tal como lo dije', 'como lo dije', 'dejalo como lo dije'}
RECOVER = {'recuperar mensagem', 'recuperar a mensagem', 'recuperar mensaje', 'recuperar el mensaje'}
_CHANGE = re.compile(r"(?:(?:mais|menos|mas|tambem|tira|troca|poe|bota|faz|faca|diz|diga|fala|fale|conta|muda|mude|quita|pon|haz|di|cambia|"
                     r"quero que|quiero que)\b|(?:acrescent|adicion|coloc|refa|reescrev|melhor|desenvolv|resum|encurt|aument|escrev|deix|"
                     r"explic|anad|agreg|reescrib|mejor|desarroll|acort|alarg|escrib|dej))")


_PLACE = {'enviar', 'envia', 'pode enviar', 'mandar', 'manda', 'pode mandar', 'puedes enviar'}   # tampoco así se envía: se deja escrito


def asks_for_a_change(phrase):
    """Con el mensaje solo ofrecido, ¿habla de él? Lo demás puede ser una conversación."""
    words = sin_acentos(phrase)
    return words in _MORE | _AS_SAID or bool(_CHANGE.match(words))


class Composer:
    """`write(composer, asked, change)` pide el texto y, cuando llega, se llama a `written`.
    `notes`: lo que dijo contando el mensaje; los cambios que pide después no son parte de él."""
    def __init__(self, key, who, write, notes=(), text='', subject=''):
        self.key, self.who, self._write = key, who, write
        self.notes, self.versions, self.state, self.trouble = list(notes), [], HEARING, None
        self.written_notes = len(self.notes) if text else 0     # las que ya están en el texto
        self.asked = 0          # la respuesta a una petición anterior ya no vale
        if text:
            self.versions, self.state = [(text, subject)], REVIEW

    @property
    def text(self):
        return self.versions[-1][0] if self.versions else ''

    @property
    def subject(self):
        return self.versions[-1][1] if self.versions else ''

    def said(self):
        return ' '.join(self.notes)

    def _ask(self, change=''):
        self._added = '' if change else ' '.join(self.notes[self.written_notes:]) if self.versions else ''
        change = change or self._added
        self.state, self.trouble, self.asked = WRITING, None, self.asked + 1
        self._write(self, self.asked, change)

    def written(self, asked, result, change=''):
        """Llegó el texto. False si ya no se esperaba."""
        if asked != self.asked or self.state != WRITING:
            return False
        self.state = REVIEW
        if result['error']:
            # sin la IA, al menos queda lo dicho; lo que se pierde es solo el cambio pedido
            self.trouble = 'sin_redactor' if self._added or not self.versions else 'sin_redactor_cambio'
            if self.trouble == 'sin_redactor':
                self.versions.append(((self.text + ' ' + (self._added or self.said())).strip(), self.subject))
        elif change and not self._added and not result['cambia']:
            self.trouble = 'sin_cambio'
        else:
            self.versions.append((result['texto'], result['asunto'] or self.subject))
        self.written_notes = len(self.notes)
        return True

    def hear(self, phrase):
        """'place', 'cancel' o None (sigue)."""
        words, self.trouble = sin_acentos(phrase), None
        if words in _CANCEL:
            self.asked += 1
            self.state = REVIEW if self.versions else HEARING
            return 'cancel'
        if self.state == HEARING:
            if words in _DONE:
                if len(self.notes) > self.written_notes:
                    self._ask()
                elif self.versions:
                    self.state = REVIEW
            elif words in _UNDO:
                if len(self.notes) > self.written_notes:
                    self.notes.pop()
            elif phrase.strip() and (self.notes or not ia.respuesta(phrase)):      # un segundo «sim» no es el mensaje
                self.notes.append(phrase.strip())
        elif self.state == REVIEW:
            if words in _PLACE or ia.respuesta(phrase) and ia.dijo_si(phrase):
                return 'place'
            if words in _MORE:
                self.state = HEARING
            elif words in _BACK:
                if len(self.versions) > 1:
                    self.versions.pop()
            elif words in _AS_SAID:
                self.versions.append((self.said(), self.subject))
            elif words in _DONE:
                pass
            elif ia.respuesta(phrase) is not None:
                self.trouble = 'que_cambio'     # «não» a secas: falta saber qué
            elif phrase.strip():
                self._ask(phrase.strip())
        return None
