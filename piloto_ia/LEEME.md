# Piloto de IA local: programa de prueba

Graba frases dichas a la manera de cada persona y compara los reconocedores de voz y los modelos con esas mismas frases, en portugués y en español. No ejecuta ninguna orden en el ordenador y no cambia XULIA 2. [Versão em português](LEIAME.md).

**Privacidad.** Las grabaciones, las transcripciones y los resultados se quedan en `%LOCALAPPDATA%\Xulia2\piloto`, fuera del repositorio, que es público. El programa se niega a grabar dentro de él. Solo el reconocedor de Google envía audio fuera, y únicamente con la opción `--permito-google`.

## Instalar en la estación (una vez)

Abre el terminal en la carpeta de XULIA 2.

1. Python y dependencias:

   ```
   py -3.12 -m venv piloto_ia\.venv
   piloto_ia\.venv\Scripts\python.exe -m pip install -r piloto_ia\requirements.txt
   ```

2. llama-server, el programa que ejecuta los modelos. En https://github.com/ggml-org/llama.cpp/releases, descarga los dos archivos de la misma versión CUDA 13 para `x64`: el que lleva `bin-win-cuda` en el nombre y el que empieza por `cudart`. Descomprime los dos en `%LOCALAPPDATA%\Xulia2\piloto\llama`, con todos los archivos en la misma carpeta.

3. Comprobación. Cada línea debe decir `BIEN`:

   ```
   piloto_ia\.venv\Scripts\python.exe piloto_ia\revisar.py
   ```

## Primera prueba, sin grabar nada

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --texto --modelos gemma-4-12b
```

Usa 90 frases de ejemplo escritas en cada lengua. La primera vez descarga el modelo (7 GB). Sirve para ver si todo funciona y cuánto tarda en la placa. No muestra si XULIA entiende a personas reales.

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

## Comparar

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\transcribir.py --motores whisper parakeet
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --modelos gemma-4-12b qwen3.5-9b gpt-oss-20b gemma-4-26b
```

Los cuatro modelos suman unos 39 GB de descarga. El informe dice, para cada combinación, si cumple las marcas del plan: 54 de 60 pedidos bien, como mucho 1 acción equivocada, ningún disparo con la conversación y la mitad de las respuestas en 1,5 s o menos. También lista cada frase que falló.

## Cuántas personas aguanta la estación

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\carga.py --modelo gemma-4-12b
```

Simula de 1 a 15 usuarios y tarda unos 20 minutos. Cumple la marca el grupo que recibe el 95 % de las respuestas en 3 segundos o menos. Con `--con-whisper grabacion.wav`, la voz también pasa por la placa.

## Borrar los datos de una persona

Borra su carpeta en `%LOCALAPPDATA%\Xulia2\piloto\grabaciones` y los informes de `resultados`, que contienen las frases transcritas.
