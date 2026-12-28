# Piloto de IA local: programa de teste

Grava frases ditas do jeito de cada pessoa e compara os reconhecedores de voz e os modelos com essas mesmas frases, em português e espanhol. Não executa nenhum comando no computador e não altera o XULIA 2. [Versión en español](LEEME.md).

**Privacidade.** As gravações, as transcrições e os resultados ficam em `%LOCALAPPDATA%\Xulia2\piloto`, fora do repositório, que é público. O programa se recusa a gravar dentro dele. Só o reconhecedor do Google envia áudio para fora, e apenas com a opção `--permito-google`.

## Instalar na estação (uma vez)

Abra o terminal na pasta do XULIA 2.

1. Python e dependências:

   ```
   py -3.12 -m venv piloto_ia\.venv
   piloto_ia\.venv\Scripts\python.exe -m pip install -r piloto_ia\requirements.txt
   ```

2. llama-server, o programa que roda os modelos. Em https://github.com/ggml-org/llama.cpp/releases, baixe os dois arquivos da mesma versão CUDA 13 para `x64`: o que tem `bin-win-cuda` no nome e o que começa com `cudart`. Descompacte os dois em `%LOCALAPPDATA%\Xulia2\piloto\llama`, com todos os arquivos na mesma pasta.

3. Conferência. Cada linha deve dizer `BIEN`:

   ```
   piloto_ia\.venv\Scripts\python.exe piloto_ia\revisar.py
   ```

## Primeiro teste, sem gravar nada

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --texto --modelos gemma-4-12b
```

Usa 90 frases de exemplo escritas em cada língua. A primeira vez baixa o modelo (7 GB). Serve para ver se tudo funciona e quanto demora na placa. Não mostra se o XULIA entende pessoas reais.

## Gravar

**Desative ou feche o XULIA antes**, porque ele também ouviria as frases e poderia executá-las.

Abra `gravar.bat` (português) ou `grabar.bat` (espanhol). Daí em diante, tudo é com a voz:

| Diga | Para |
|---|---|
| aceito | autorizar a gravação, só na primeira vez |
| continuar | começar ou voltar da pausa |
| repetir | gravar de novo a última frase |
| pular, ou próxima | deixar uma situação sem gravar |
| pausa | descansar |
| terminar | fechar, quando estiver em pausa |

Diga `repetir`, `pular` ou `pausa` até 3 segundos depois da frase. São 90 situações, com um descanso a cada 15. Ao abrir de novo, o programa continua de onde parou.

Para outra pessoa, use um código, e não o nome:

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\grabar.py --persona p02 --idioma pt
```

## Comparar

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\transcribir.py --motores whisper parakeet
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --modelos gemma-4-12b qwen3.5-9b gpt-oss-20b gemma-4-26b
```

Os quatro modelos somam cerca de 39 GB de download. O relatório diz, para cada combinação, se ela cumpre as marcas do plano: 54 de 60 pedidos certos, no máximo 1 ação errada, nenhum disparo com conversa e metade das respostas em até 1,5 s. Também lista cada frase que falhou.

## Quantas pessoas a estação aguenta

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\carga.py --modelo gemma-4-12b
```

Simula de 1 a 15 usuários e leva uns 20 minutos. Cumpre a marca o grupo que recebe 95% das respostas em até 3 segundos. Com `--con-whisper gravacao.wav`, a voz também passa pela placa.

## Apagar os dados de uma pessoa

Apague a pasta dela em `%LOCALAPPDATA%\Xulia2\piloto\grabaciones` e os relatórios em `resultados`, que contêm as frases transcritas.
