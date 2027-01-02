# Piloto de IA local: programa de prueba

Graba frases dichas a la manera de cada persona y compara los reconocedores de voz y los modelos con esas mismas frases, en portugués y en español. Trae también la preparación de la estación y la conexión de la IA con XULIA 2, que viene apagada. [Versão em português](LEIAME.md).

**Privacidad.** Las grabaciones, las transcripciones y los resultados se quedan en `%LOCALAPPDATA%\Xulia2\piloto`, fuera del repositorio, que es público. El programa se niega a grabar dentro de él. Solo el reconocedor de Google envía audio fuera, y únicamente con la opción `--permito-google`.

## Preparar la estación (un único inicio)

Abre `preparar_estacao.bat`. No pregunta nada y no necesita clics:

1. instala Python, si falta, y los programas de la IA y de XULIA 2;
2. descarga el motor de la IA y el modelo Gemma 12B (unos 10 GB en total);
3. espera el controlador de la placa de vídeo. **Se puede abrir antes de instalar el controlador:** cuando esté, la preparación sigue sola. Si Windows se reinicia, se abre de nuevo una vez;
4. prueba 90 frases en cada lengua y muestra el resultado en lenguaje sencillo;
5. abre el XULIA 2 completo, con la IA en modo de sugerencia. Si hay otro XULIA abierto, de la versión 1.5 o 2.0, espera a que lo cierres: dos programas oyendo a la vez lo harían todo dos veces. Nunca cierra el otro por su cuenta.

Ese archivo puede estar suelto, por ejemplo en Descargas. Guarda el programa en `%LOCALAPPDATA%\Xulia2\programa` y no toca ninguna otra carpeta de XULIA. Abre el mismo archivo siempre que quieras usar XULIA con IA: trae la versión nueva, si la hay, y aprovecha lo que ya se descargó y se probó. No instala controladores ni BIOS: solo avisa si Windows señala algún dispositivo con problemas.

Windows puede mostrar un aviso de seguridad al abrir el archivo o al instalar Python.

Sin internet, `abrir_xulia.bat`, dentro de la carpeta del programa, abre XULIA 2 directamente.

<a id="paso-2"></a>Para instalar el motor a mano: descarga de https://github.com/ggml-org/llama.cpp/releases los dos archivos CUDA 13 para `x64` (`bin-win-cuda` y `cudart`) y descomprímelos juntos en `%LOCALAPPDATA%\Xulia2\piloto\llama`.

## Encender la IA en XULIA 2

En el programa viene **apagada**, y así XULIA funciona como siempre. `preparar_estacao.bat` enciende las sugerencias la primera vez. Para cambiar, dile a XULIA:

| Di | Qué ocurre |
|---|---|
| activar sugerencias | cuando no entiende un comando, muestra lo que haría la IA y **solo lo hace si dices «sí»** |
| activar habla natural | la IA pasa a ejecutar; lo difícil de deshacer pide un «sí» |
| desactivar sugerencias, o desactivar habla natural | vuelve a lo normal |

El habla natural solo ejecuta cuando tu voz haya aprobado la prueba de abajo, en la misma lengua y con el mismo reconocedor que usa XULIA, el de Google. Antes de eso, pregunta y espera tu «sí». Si la IA no responde en 4 segundos, XULIA avisa y sigue con los comandos de siempre.

### Pedidos con tus palabras

Con las sugerencias o el habla natural encendidas se puede pedir con frases corrientes. XULIA muestra lo que entendió y solo lo hace después del «sí»:

| Ejemplo | Qué hace |
|---|---|
| busca sobre energía solar | abre la búsqueda en Google |
| manda un mensaje a María diciendo que llego tarde | abre WhatsApp Web con el mensaje escrito, **sin enviar** |
| escribe un correo a Carla pidiendo el informe | abre Gmail con el correo escrito, **sin enviar** |
| borra la palabra casa; selecciona la palabra casa | muestra el trozo y toca solo la palabra más cercana al cursor |
| cambia casa por coche | cambia esa palabra |
| borra las tres últimas palabras; borra dos líneas | borra esa cantidad |

Borrar, seleccionar o cambiar por el nombre no funciona en Google Docs ni donde el programa no deja leer el texto; ahí avisa y no toca nada.

XULIA busca a la persona en el propio WhatsApp Web o en Gmail, abre la conversación, comprueba el nombre y deja el texto escrito. Si hay más de una persona con ese nombre, deja la lista abierta: di «botones» y el número (en WhatsApp, antes de un minuto). Di «cancelar» para parar.

Para ir directo, sin buscar, los contactos pueden estar en `contatos.json`, en la carpeta privada del piloto (`%LOCALAPPDATA%\Xulia2\piloto`), nunca en el repositorio: `{"María Silva": {"telefone": "+34 612 345 678", "email": "maria@ejemplo.com"}}`.

### Mensajes y correos sin prisa

Explícalo en pocas palabras y la IA escribe el texto completo. Lo muestra antes, y nada se envía. Para hablar con calma, pide solo «mandar mensaje a María» y di «sí»: desde ahí no hay límite de tiempo entre las frases.

| Di | Para |
|---|---|
| listo | terminar de hablar; la IA escribe |
| tacha eso | quitar la última parte |
| más corto, más cariñoso, añade que... | cambiar el texto |
| quiero dictar | hablar un poco más |
| volver | deshacer el último cambio |
| como lo dije | usar tus palabras, sin la IA |
| sí | dejarlo escrito en WhatsApp o en Gmail |
| cancelar | salir; «recuperar mensaje» lo trae de vuelta |

Mientras cuentas el mensaje, las demás órdenes no valen, solo «desactivar». Revisa el texto antes del «sí»: la IA puede entender o completar algo mal.

### Diario

Con `"diario": true` en `ia.json`, en la misma carpeta, XULIA guarda durante una semana, solo en este ordenador, la frase, la sugerencia y el resultado (`diario\AAAA-MM-DD.jsonl`). No guarda lo dictado ni lo deletreado, ni lo que se dice con él desactivado. Las frases largas que no son órdenes quedan sin el texto. Atención: la sugerencia de mensaje o correo guarda su texto. Para borrarlo, borra la carpeta `diario`.

## Grabar

**Desactiva o cierra XULIA antes**, porque también oiría las frases y podría ejecutarlas.

Abre `grabar.bat` (español) o `gravar.bat` (portugués). A partir de ahí, todo es con la voz:

| Di | Para |
|---|---|
| acepto | autorizar la grabación, solo la primera vez |
| continuar | empezar o volver de la pausa |
| repetir | grabar otra vez la última frase |
| saltar, o siguiente | dejar una situación sin grabar |
| pausa | descansar |
| terminar | cerrar, cuando esté en pausa |

Di `repetir`, `saltar` o `pausa` hasta 3 segundos después de la frase. Son 90 situaciones, con un descanso cada 15. Al abrirlo de nuevo, el programa sigue donde quedó.

Para otra persona, usa un código, no el nombre:

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\grabar.py --persona p02 --idioma es
```

## Evaluar tu voz

- `avaliar_voz.bat` usa solo reconocedores de la propia estación. Nada sale de ella.
- `avaliar_voz_com_google.bat` **envía las grabaciones a Google**, que es el reconocedor de XULIA hoy. Es el que puede liberar el habla natural. Abrir el archivo es autorizar el envío, así que úsalo solo con el acuerdo de quien grabó.

El informe dice si cada combinación cumple las marcas del plan: 54 de 60 pedidos bien, como mucho 1 acción equivocada, ningún disparo con la conversación y la mitad de las respuestas en 1,5 s o menos. También lista cada frase que falló.

Para comparar los cuatro modelos (unos 39 GB de descarga), con XULIA cerrado:

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --modelos gemma-4-12b qwen3.5-9b gpt-oss-20b gemma-4-26b
```

## Cuántas personas aguanta la estación

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\carga.py --modelo gemma-4-12b
```

Simula de 1 a 15 usuarios y tarda unos 20 minutos. Cumple la marca el grupo que recibe el 95 % de las respuestas en 3 segundos o menos. Con `--con-whisper grabacion.wav`, la voz también pasa por la placa.

## Borrar los datos de una persona

Borra su carpeta en `%LOCALAPPDATA%\Xulia2\piloto\grabaciones` y los informes de `resultados`, que contienen las frases transcritas.
