# Pendências

Atualizado em 02/01/2027. Regras e aprendizados estão em [CLAUDE.md](CLAUDE.md).

## Em andamento

1. **Cartão de correção e proteção do texto inteiro (02/01).** Prontos e testados sem voz. Falta ensaiar com voz real:
   o cartão ao selecionar e apagar, "número 2", "vírgula" com uma palavra marcada, e "selecionar tudo" seguido de ditado.
2. **Comandos no modo comando depois de "selecionar tudo".** "Colar" e "enter" ainda apagam o texto inteiro sem perguntar.
   No ditado já há proteção. Decidir se vale também aqui: quem quer mesmo colar por cima teria de confirmar.
3. **PRs.** As de número 1 a 14 estão abertas no repositório original. Mais 15 recursos estão prontos em seus ramos, sem PR.
4. **Juntar com a estação,** que estava em `aa4eeea` com mudanças locais na IA e na edição de texto. Ao atualizar lá:
   - guardar as mudanças locais num commit antes do merge; não descartar nada;
   - instalar `onnxruntime==1.32.0` e copiar o modelo de pontuação, que não está no repositório. Sem eles o programa
     funciona, só não pontua sozinho;
   - ler [CLAUDE.md](CLAUDE.md) e rodar os testes.

## Falta testar com voz real

- O cartão de correção e a proteção do texto inteiro (item 1).
- Siglas e nomes estrangeiros: só medidos com voz sintética.
- Microfone que emudece: ao voltar da suspensão e ao trocar de fone.
- Word, Outlook, WhatsApp e Google Docs.
- Espanhol.
- Um computador mais fraco, com pouca memória.

## Falta fazer

- Avisar no painel quando chega som forte e nenhuma voz é reconhecida por muito tempo.
- Cerca de um terço das perguntas ainda sai sem "?".
- Palavra trocada por outra que existe: o corretor não percebe. Ao selecionar, o cartão já propõe as que soam igual.
- Siglas que soam como palavra ("PIX", "SUS", "CEP", "ONU", "USB") ainda erram com voz sintética: 21 de 26 certas.
- E-mail falado ("arroba") e "www".
- Nomes estrangeiros saem errados sem internet.
- Mostrar o texto enquanto a pessoa fala: hoje ele aparece cerca de 0,9 s depois.
- Aprender com as correções feitas pela pessoa: nomes próprios primeiro. Precisa de um jeito, por voz, de apagar o que aprendeu.
- Editar no Google Docs, usando o "Localizar".
- Lições para quem começa e "salvar diagnóstico".
- Instalador, em que o tamanho conta.
- `tests/test_piloto.py`, `test_cuenta_por_que_se_cerro`: falha ao apagar a pasta temporária, porque um processo do próprio
  teste ainda usa o arquivo. É do teste, não do programa.

## Licenças, antes de distribuir

- O modelo de voz local em uso (FastConformer, da NVIDIA) é CC BY-NC. O pedido de autorização está em
  https://github.com/NVIDIA-NeMo/Speech/discussions/17000, ainda sem resposta da NVIDIA.
- O modelo de pontuação em português é CC BY 4.0: exige o crédito ao autor.
- Conferir as condições do Microsoft Speech Platform 11.
