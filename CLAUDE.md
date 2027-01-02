# Orientações para trabalhar neste repositório

XULIA 2: controle do Windows por voz para pessoas tetraplégicas, em português e em espanhol. Para muitas delas é o
**único** meio de usar o computador. O que falta e o que já foi testado está em [PENDENCIAS.md](PENDENCIAS.md).

## Regras do projeto

- **Nada pode exigir um clique.** Sem diálogo modal e sem espera que trave. Toda saída de emergência existe por voz.
- **A pessoa sempre sabe onde está e o que pode dizer.** O que falhou aparece no painel; nada falha calado.
- **Poucos comandos, fáceis de lembrar,** com os mesmos nomes da versão 1.5.
- **Comando é a fala inteira,** nunca uma palavra no meio de uma conversa. Regra nova precisa passar por frases comuns.
- **O método tem de valer para a língua,** não para as frases de quem testou. O português vem primeiro; depois, o espanhol.
- **Não calibrar por um microfone.** Muda de pessoa para pessoa e de máquina para máquina.
- **Privacidade:** nenhum diário guarda texto ditado, e áudio só fica na memória. Nada de dado pessoal no repositório.

## Ramos

- `main`: espelho do repositório original. Não recebe commits daqui.
- `recurso/<nome>` e `fix/<nome>`: um por recurso, cada um com sua PR.
- `integracion`: todos os recursos das PRs juntos.
- `version-unica` e `ricardo`: a versão de uso, com tudo, mais a IA local (`ia.py`, `piloto_ia/`), que ainda não tem PR.

Uma correção entra no ramo do recurso onde o código nasceu e sobe por merge até a versão de uso.
Ordem da pilha: frase-entera, escucha-rapida, comandos-diarios, dictado-puntuacion, que-puedo-decir, panel-azul,
comandos-locales, dictado-local, puntuacion-natural, corregir-dictando, editar-dictando. `vigia-microfono` nasce de
puntuacion-natural; `cambiar-aplicacion` e `cerrar-menu`, de comandos-diarios; `voz-grabada`, de integracion.

Comentários de código, commits dos recursos e PRs são em espanhol, em tom técnico e impessoal.

## Testes

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests
```

- Os testes não usam microfone, rede, mouse nem teclado de verdade.
- Um teste se prova estragando o código: se a versão estragada passa, o teste não serve.
- Comportamento se confere executando, não procurando texto no código.
- `motor_comandos`, `motor_dictado` e `idioma` ficam em `%APPDATA%\Xulia2\config.ini`; os modelos, em
  `%LOCALAPPDATA%\Xulia2\modelos`. Nenhum modelo de voz ou de pontuação vai para o repositório.

## Aprendizados

- **O detector de voz pode ficar surdo.** A rede (Silero) guarda memória do que ouve. Com um zumbido forte e constante ela
  deixa de reconhecer qualquer voz, sem erro, e não volta sozinha. Por isso são duas, reiniciadas em turnos, e sem os graves.
  Reiniciar uma só, a cada segundo de silêncio, piora: a recém-iniciada demora a ouvir bem.
  Confirmado em 02/01/2027 com voz real: seis minutos e meio de ditado com ruído, sem ficar surdo.
- **Siglas e nomes estrangeiros** o modelo local não conhece: escreve o que soa. O que denuncia o erro é a forma da palavra
  (sem vogais, ou curta e terminada em "p", "b", "t"...), não uma lista. Ao Google vai só o pedaço de áudio da palavra
  duvidosa: mandar a frase inteira era a causa da demora nas frases longas.
- **O corretor do Windows cala quando a palavra existe,** e esse é o erro mais comum do ditado. As sugestões que soam igual
  saem de trocar letras e acentos e conferir se a palavra existe.
- **Texto ditado por cima de uma seleção grande apaga tudo.** Acima de 200 letras o programa pergunta. Toda proteção tem
  saída: quem continua ditando solta a seleção e não perde nenhuma frase.
- **O cartão de correção** segue o da 1.5: palavra grande, trocar por, onde aparece, e cada comando com o efeito ao lado.
  Só mostra o que vale naquele momento; um teste confere que toda frase ensinada é mesmo um comando.
- **Microfone aberto não quer dizer microfone que ouve.** Há três falhas diferentes: a leitura trava, chegam só zeros, ou
  chega som e o detector não reconhece voz. As duas primeiras têm vigia; a terceira ainda não avisa no painel.
- **Medir em textos e gravações que não entraram no ajuste.** Nos mesmos textos o resultado sempre parece melhor.
- **Frases longas não provam nada sobre comandos curtos.** Uma lista de tarefas ("apagar a luz") se confunde com ordens,
  e isso não aparece num conjunto de frases comuns.
- **A pontuação automática** acerta mais com um modelo treinado em português, somado à pausa e à entonação, do que com
  listas de palavras.
- **Selecionar texto** só por UI Automation, conferindo depois o que ficou marcado. Shift+seta falha com o bloqueio
  numérico ligado. O Google Docs desenha o texto: não dá para ler.
- **Um Alt+Tab solto** só alterna entre duas janelas.
- **Um clique pelo padrão da UI Automation** num botão que abre diálogo só volta quando o diálogo fecha: usar o mouse.
- **`mediapipe` fica em 0.10.21:** a partir da 0.10.30 o ARGOS perde a detecção dos olhos, sem erro.
