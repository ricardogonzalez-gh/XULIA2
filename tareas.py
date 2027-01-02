"""Tareas que la IA entiende con textos libres: buscar en internet y dejar escrito un correo o un mensaje de WhatsApp.

También cambiar una palabra por su nombre (EDICION); de eso se encarga text_editing.py.

Las demás solo dejan el texto puesto en una página; a quién no está en contatos.json lo busca web_drafts.py en la propia
página. NUNCA envían: enviar lo hace la persona, después de leerlo.
Las personas se buscan en contatos.json, en la carpeta privada del piloto (nunca en el repositorio):
    {"Maria Silva": {"telefone": "11 98765-4321", "email": "maria@exemplo.com"}}
"""
import os
import re
import webbrowser
from urllib.parse import urlencode

from comun import cargar_json, carpeta_privada, sin_acentos

EDICION = {'borrar_texto': 'delete', 'seleccionar_texto': 'select', 'cambiar_texto': 'replace'}   # -> TextEditor.phrase
NECESITA = {'borrar_texto': ('texto',), 'seleccionar_texto': ('texto',), 'cambiar_texto': ('texto', 'por'),
            'buscar_internet': ('texto',), 'redactar_correo': (), 'redactar_whatsapp': ()}


def completa(tarea, datos, frase=''):
    """¿Dijo lo imprescindible? Al cambiar un texto, solo valen palabras que la persona dijo: el modelo a veces traduce."""
    if not isinstance(datos, dict) or not all(datos.get(campo) for campo in NECESITA[tarea]):
        return False
    dichas = f' {sin_acentos(frase)} '
    return tarea not in EDICION or all(f' {sin_acentos(datos[campo])} ' in dichas for campo in NECESITA[tarea])


def leer_contactos():
    try:
        contactos = cargar_json(os.path.join(carpeta_privada(), 'contatos.json'), {})
        return {nombre: datos for nombre, datos in contactos.items() if isinstance(datos, dict)}
    except (Exception, SystemExit) as exc:
        print("Tareas: no se pudo leer contatos.json:", exc)
        return {}


def contacto(nombre, contactos):
    """(nombre completo, datos) si solo hay UNO que responde a ese nombre; si no, (None, {}): no se adivina a quién."""
    dicho = sin_acentos(nombre).split()
    if not dicho:
        return None, {}
    iguales = [n for n in contactos if sin_acentos(n).split() == dicho]
    parecidos = iguales or [n for n in contactos if set(dicho) <= set(sin_acentos(n).split())]
    return (parecidos[0], contactos[parecidos[0]]) if len(parecidos) == 1 else (None, {})


def _telefono(datos):
    """Con el código del país: a un número de Brasil dicho sin él se le pone el 55."""
    escrito = str(datos.get('telefone') or '')
    cifras = re.sub(r'\D', '', escrito)
    if len(cifras) in (10, 11) and not escrito.strip().startswith('+'):
        cifras = '55' + cifras
    return cifras if 11 <= len(cifras) <= 15 else ''


def _frase(texto):
    texto = texto.strip()
    return texto[:1].upper() + texto[1:]


def asunto(datos):
    """El del modelo o, si no puso ninguno, el comienzo del mensaje."""
    palabras = datos.get('texto', '').split()
    return _frase(datos.get('asunto') or ' '.join(palabras[:6]).rstrip(' .,;:!?') + ('...' if len(palabras) > 6 else ''))


def hay_que_buscar(tarea, datos):
    """¿Hay que encontrar a la persona en la página? No, si está en contatos.json o si no se dijo a quién va el correo."""
    ficha = contacto(datos.get('para', ''), leer_contactos())[1]
    return tarea == 'redactar_whatsapp' and not _telefono(ficha) or tarea == 'redactar_correo' and bool(datos.get('para')) and not ficha.get('email')


def preparar(tarea, datos, contactos):
    """(dirección que se abre, clave del aviso)."""
    texto = _frase(datos.get('texto', ''))
    _, ficha = contacto(datos.get('para', ''), contactos)
    if tarea == 'buscar_internet':
        return 'https://www.google.com/search?' + urlencode({'q': datos['texto']}), 'busqueda_abierta'
    if tarea == 'redactar_correo':
        correo = str(ficha.get('email') or '').strip()
        return ('https://mail.google.com/mail/?' + urlencode({'view': 'cm', 'fs': 1, 'to': correo, 'su': asunto(datos),
                                                              'body': texto}), 'borrador_abierto' if correo else 'falta_correo')
    telefono = _telefono(ficha)
    if telefono:
        return 'https://web.whatsapp.com/send?' + urlencode({'phone': telefono, 'text': texto}), 'borrador_abierto'
    return 'https://web.whatsapp.com/' + ('send?' + urlencode({'text': texto}) if texto else ''), 'falta_contacto'


def abrir(tarea, datos, navegador=webbrowser.open):
    """Clave del aviso, o None si no se pudo abrir el navegador."""
    direccion, aviso = preparar(tarea, datos, leer_contactos())
    return aviso if navegador(direccion) else None
