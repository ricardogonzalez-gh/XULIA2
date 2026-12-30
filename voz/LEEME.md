# Avisos grabados

Un WAV por aviso (`<idioma>/<evento>.wav`, 24 kHz, mono, 16 bits), con el texto de `EVENTS` en `speech.py`.
`avisos.json` guarda el texto con el que se grabó cada uno: si cambia un texto, hay que volver a grabarlo.

La voz es **sintética**, creada a partir de una descripción escrita; no imita a ninguna persona.
Modelos usados: VoxCPM2 (openbmb/VoxCPM2) para crearla y Pokka (bgub/pokka) para los avisos, ambos con
licencia Apache 2.0. Los modelos no van en el programa.

"Xulia" se pronuncia igual en los dos idiomas, con la X gallega (como la "ch" de "chuva" en portugués).
