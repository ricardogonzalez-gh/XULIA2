# Pendências

Atualizado em 02/01/2027. Regras e aprendizados estão em [CLAUDE.md](CLAUDE.md).

## Em andamento

1. **Escuta em ambiente barulhento.** Num ensaio com voz real, o ditado parou de ouvir depois de uns dois minutos.
   Corrigido em 02/01 e provado com áudio sintético. Falta repetir com voz real. A causa é a mais provável, não certa:
   o som daquele ensaio não foi gravado.
2. **Comandos de edição no ditado: reduzir.** São muitos para lembrar, e uma nota curta ("apagar a luz") pode virar ordem:
   20 de 45 itens de uma lista de tarefas. Proposta, à espera de decisão: ensinar só cinco ("risca isso", "apagar palavra",
   "selecionar" e a palavra, "cancelar", "desfazer"), retirar os pouco usados e tratar como texto o que leva artigo.
3. **PRs.** As de número 1 a 14 estão abertas no repositório original. Mais 15 recursos estão prontos em seus ramos, sem PR.
4. **Juntar com a estação,** que estava em `aa4eeea` com mudanças locais na IA e na edição de texto. Ao atualizar lá:
   - guardar as mudanças locais num commit antes do merge; não descartar nada;
   - instalar `onnxruntime==1.32.0` e copiar o modelo de pontuação, que não está no repositório. Sem eles o programa
     funciona, só não pontua sozinho;
   - ler [CLAUDE.md](CLAUDE.md) e rodar os testes.

## Falta testar com voz real

- A escuta corrigida, com ruído forte, e um ditado longo.
- "Selecionar casa", "apagar casa" e "era texto".
- Microfone que emudece: ao voltar da suspensão e ao trocar de fone.
- Word, Outlook, WhatsApp e Google Docs.
- Espanhol.
- Um computador mais fraco, com pouca memória.

## Falta fazer

- Avisar no painel quando chega som forte e nenhuma voz é reconhecida por muito tempo.
- Cerca de um terço das perguntas ainda sai sem "?".
- Palavra trocada por outra que existe: o corretor não percebe.
- Nomes estrangeiros saem errados sem internet.
- Mostrar o texto enquanto a pessoa fala: hoje ele aparece cerca de 0,9 s depois.
- Aprender com as correções feitas pela pessoa.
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
