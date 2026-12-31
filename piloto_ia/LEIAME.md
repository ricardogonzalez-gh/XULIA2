# Piloto de IA local: programa de teste

Grava frases ditas do jeito de cada pessoa e compara os reconhecedores de voz e os modelos com essas mesmas frases, em português e espanhol. Traz também a preparação da estação e a ligação da IA ao XULIA 2, que vem desligada. [Versión en español](LEEME.md).

**Privacidade.** As gravações, as transcrições e os resultados ficam em `%LOCALAPPDATA%\Xulia2\piloto`, fora do repositório, que é público. O programa se recusa a gravar dentro dele. Só o reconhecedor do Google envia áudio para fora, e apenas com a opção `--permito-google`.

## Preparar a estação (um único início)

Abra `preparar_estacao.bat`. Ele não pergunta nada e não precisa de clique:

1. instala o Python, se faltar, e os programas da IA e do XULIA 2;
2. baixa o motor da IA e o modelo Gemma 12B (cerca de 10 GB no total);
3. espera o driver da placa de vídeo. **Pode ser aberto antes de instalar o driver:** quando ele entrar, a preparação continua sozinha. Se o Windows reiniciar, ela se abre de novo uma vez;
4. testa 90 frases em cada língua e mostra o resultado em linguagem simples;
5. abre o XULIA 2 completo, com a IA em modo de sugestão. Se houver outro XULIA aberto, da versão 1.5 ou 2.0, espera que você o feche: dois programas ouvindo ao mesmo tempo fariam tudo em dobro. Ele nunca fecha o outro sozinho.

Esse arquivo pode ficar solto, por exemplo em Downloads. Ele guarda o programa em `%LOCALAPPDATA%\Xulia2\programa` e não toca em nenhuma outra pasta do XULIA. Abra o mesmo arquivo sempre que quiser usar o XULIA com IA: ele traz a versão nova, se houver, e aproveita o que já foi baixado e testado. Ele não instala drivers nem BIOS: só avisa se o Windows aponta algum dispositivo com problema.

O Windows pode mostrar um aviso de segurança ao abrir o arquivo ou ao instalar o Python.

Sem internet, `abrir_xulia.bat`, dentro da pasta do programa, abre o XULIA 2 direto.

## Ligar a IA no XULIA 2

No programa ela vem **desligada**, e assim o XULIA funciona como sempre. O `preparar_estacao.bat` liga as sugestões na primeira vez. Para mudar, diga ao XULIA:

| Diga | O que acontece |
|---|---|
| ligar sugestões | quando não entende um comando, ele mostra o que a IA faria, **sem fazer** |
| ligar fala natural | a IA passa a executar; ações difíceis de desfazer pedem um "sim" |
| desligar sugestões, ou desligar fala natural | volta ao normal |

A fala natural só executa depois que a sua voz for aprovada no teste abaixo, na mesma língua e com o mesmo reconhecedor que o XULIA usa, o do Google. Antes disso, ela só sugere. Se a IA não responder em 4 segundos, o XULIA avisa e segue com os comandos de sempre.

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

## Avaliar a sua voz

- `avaliar_voz.bat` usa só reconhecedores da própria estação. Nada sai dela.
- `avaliar_voz_com_google.bat` **envia as gravações ao Google**, que é o reconhecedor do XULIA hoje. É este que pode liberar a fala natural. Abrir o arquivo é autorizar o envio, então só o use com o acordo de quem gravou.
- `avaliar_candidatos.bat` compara o reconhecedor local de hoje com os candidatos a substituí-lo: Cohere 2 Nano, Parakeet Ultra (com e sem a lista de comandos), GigaAM, TinyASR e Cohere 2 completo. Na primeira vez baixa cerca de 4,5 GB. Nada sai da estação, e o XULIA continua com o reconhecedor de sempre.

O relatório diz se cada combinação cumpre as marcas do plano: 54 de 60 pedidos certos, no máximo 1 ação errada, nenhum disparo com conversa e metade das respostas em até 1,5 s. Também lista cada frase que falhou.

Para comparar os quatro modelos (cerca de 39 GB de download), com o XULIA fechado:

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\comparar.py --modelos gemma-4-12b qwen3.5-9b gpt-oss-20b gemma-4-26b
```

## Quantas pessoas a estação aguenta

```
piloto_ia\.venv\Scripts\python.exe piloto_ia\carga.py --modelo gemma-4-12b
```

Simula de 1 a 15 usuários e leva uns 20 minutos. Cumpre a marca o grupo que recebe 95% das respostas em até 3 segundos. Com `--con-whisper gravacao.wav`, a voz também passa pela placa.

## Apagar os dados de uma pessoa

Apague a pasta dela em `%LOCALAPPDATA%\Xulia2\piloto\grabaciones` e os relatórios em `resultados`, que contêm as frases transcritas.
