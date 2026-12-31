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
| ligar sugestões | quando não entende um comando, ele mostra o que a IA faria e **só faz se você disser «sim»** |
| ligar fala natural | a IA passa a executar; ações difíceis de desfazer pedem um "sim" |
| desligar sugestões, ou desligar fala natural | volta ao normal |

A fala natural só executa depois que a sua voz for aprovada no teste abaixo, na mesma língua e com o mesmo reconhecedor que o XULIA usa, o do Google. Antes disso, ela só sugere. Se a IA não responder em 4 segundos, o XULIA avisa e segue com os comandos de sempre.

### Pedidos com palavras suas

Com as sugestões ou a fala natural ligadas, dá para pedir com frases comuns. O XULIA mostra o que entendeu e só faz depois do «sim»:

| Exemplo | O que faz |
|---|---|
| pesquisa sobre energia solar | abre a busca no Google |
| manda uma mensagem pra Maria dizendo que vou atrasar | abre o WhatsApp Web com a mensagem escrita, **sem enviar** |
| escreve um e-mail pra Carla pedindo o relatório | abre o Gmail com o e-mail escrito, **sem enviar** |
| apaga a palavra casa; seleciona a palavra casa | mostra o trecho e mexe só na palavra mais perto do cursor |
| troca casa por carro | troca essa palavra |
| apaga as três últimas palavras; apaga duas linhas | apaga essa quantidade |

Apagar, selecionar ou trocar pelo nome não funciona no Google Docs nem onde o programa não deixa ler o texto; aí ele avisa e não mexe em nada.

O XULIA procura a pessoa no próprio WhatsApp Web ou no Gmail, abre a conversa, confere o nome e deixa o texto escrito. Se houver mais de uma pessoa com esse nome, ele deixa a lista aberta: diga «botões» e o número (no WhatsApp, em até um minuto). Diga «cancelar» para parar.

Para ir direto, sem procurar, os contatos podem ficar em `contatos.json`, na pasta privada do piloto (`%LOCALAPPDATA%\Xulia2\piloto`), nunca no repositório: `{"Maria Silva": {"telefone": "11 98765-4321", "email": "maria@exemplo.com"}}`.

### Mensagens e e-mails sem pressa

Explique em poucas palavras e a IA escreve o texto completo. Ela o mostra antes, e nada é enviado. Para falar com calma, peça só «mandar mensagem para Maria» e diga «sim»: daí em diante não há limite de tempo entre as frases.

| Diga | Para |
|---|---|
| pronto | terminar de falar; a IA escreve |
| risca isso | tirar a última parte falada |
| mais curta, mais carinhosa, acrescenta que... | mudar o texto |
| quero ditar | falar mais um pouco |
| voltar | desfazer a última mudança |
| do jeito que eu falei | usar as suas palavras, sem a IA |
| sim | deixar escrito no WhatsApp ou no Gmail |
| cancelar | sair; «recuperar mensagem» traz de volta |

Enquanto você conta a mensagem, os outros comandos não valem, só «desativar». Confira o texto antes do «sim»: a IA pode entender ou completar algo errado.

### Diário

Com `"diario": true` em `ia.json`, na mesma pasta, o XULIA guarda por uma semana, só neste computador, a frase, a sugestão e o resultado (`diario\AAAA-MM-DD.jsonl`). Não guarda o que é ditado ou soletrado, nem o que se diz com ele desativado. Frases longas que não são pedidos ficam sem o texto. Atenção: a sugestão de mensagem ou e-mail guarda o texto dela. Para apagar, apague a pasta `diario`.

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
