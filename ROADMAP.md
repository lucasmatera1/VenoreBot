# VenoreBot — acompanhamento

## Autorização atualizada
O usuário apresentou autorização específica do responsável e autorizou continuar
desenvolvimento e validação. Registro em AUTORIZACAO.md. O impedimento geral das
regras abaixo é histórico; primeiro movimento ainda exige resultados e confirmação.
Menus liberados sem iniciar caçada. Captura e clique do teste usam janela em foco
e interrompem se a geometria mudar, sem capturar o monitor inteiro.

## Objetivo e limites
Evoluir o diagnóstico e a arquitetura com evidências reproduzíveis. Nenhuma compra.
F8 e perda de foco interrompem qualquer execução. O primeiro teste de movimento
depende de autorização explícita do usuário e de permissão do jogo.

## Auditoria de 20/12/2026
- [x] Instalação identificada: V0.6; documentação Markdown ainda descrevia V0.1.
- [x] Lidos app.py, vision.py, core.py, painel.py, route.py, teste_menus.py,
  atualizar.py, configuração, scripts de inicialização e testes existentes.
- [x] Backup: `backup_auditoria_20261220_015414`, com manifest SHA-256.
- [x] 20 testes existentes passaram no Python 3.12 do Windows.
- [x] Chrome acessível; Multiply / Master Sorcerer no menu. Nenhuma hunt iniciada.
- [x] Regras consultadas no próprio jogo, seção Documentos Legais / Regras do Jogo.
  Atualização indicada: 18/12/2026. Seção 2 proíbe automação de terceiros.
  Fonte: https://www.venoresurvivors.com/play (modal Regras do Jogo).
- [x] Duas capturas originais: ambas reconhecem jogador offline, após recorte.
  Referência 01:21:05: 986x724, 12 inimigos candidatos, 16 orbs azuis, direção D.
  Referência 01:41:17: 986x724, 4 inimigos candidatos, 30 orbs azuis, 1 baú, direção W.
- [x] Mesmos bytes em array contíguo/recortado e thread principal/secundária:
  resultados idênticos. Isso não reproduziu a falha histórica ao vivo.

## Diagnóstico da falha
A causa histórica ainda não está confirmada. Logs de 01:41:15 reportam jogador
ausente, mas o campo exportado às 01:41:54 é reconhecido. Não existe registro
por frame com identidade, dimensões, versão carregada e resultado, logo não é
possível provar que o resultado divergente corresponde exatamente aos mesmos bytes.
Há limiares fixos em pixels (barras e sprites), DPI configurado após Tk/importações,
captura de monitor inteiro, e o atualizador pode restaurar o payload antigo.

## Trabalho local
- [x] Unificar processamento RGB e replay; registrar identidade do frame.
- [x] Testar regressão das duas referências e mudanças sintéticas de resolução.
  Resultado inicial: jogador presente em 16/24 transformações sintéticas.
  Após ajustar tolerância da borda interpolada somente em imagens normalizadas:
  22/24 transformações nessa etapa intermediária. Negativos sem sprite e com
  apenas mana também testados. Não equivale a validação de outros cenários.
  Resultado atual: 24/24 após reamostragem área/linear; não é precisão representativa.
- [x] Exigir cinco blessings regulares e proteção positiva no mesmo diálogo,
  suportando cinco linhas individuais ("Recebida" na mesma linha ou coluna
  pareada à direita), seção explícita "Bênçãos Regulares" e formato resumido.
  `teste_menus.py` e `app.py` validam as cinco blessings via OCR no templo.
  Validação ao vivo do OCR no Chrome requer execução no desktop interativo
  (`work/inspecionar_templo.py` ou botão "Testar menus • Rookgaard").
- [x] Tornar o bloqueio de execução explícito diante das regras verificadas.
- [x] Melhorar telemetria, motivo da decisão e preservação de eventos críticos.
- [x] Relatório automatizado e falhas salvas com replay verificado.
- [x] Comparador de relatórios entre versões por identidade dos pixels.
  `reports/scale_comparison.json`: duas melhorias sintéticas, nenhuma perda,
  nenhuma mudança nas detecções ou direções das duas imagens originais.
- [x] Documentar versão, arquitetura, validação e pendências em GUIA_ATUAL.md.

## Planejamento offline
Controlador reforçado: retorno inesperado ao menu, início cancelado e tela
desconhecida invalidam a prova de blessings. Sorcerer sem promoção não atende
ao cabeçalho Master Sorcerer. 52 testes passam; OCR real do templo ainda pendente.
Reproduzido defeito: 1.000 recompensas superavam o custo de um inimigo ou
perigo imediato e causavam sugestão D contra a ameaça. Risco imediato agora
é selecionado antes da pontuação de coleta; recompensa total é limitada.
Teste integrado confirma que o bônus de baú não restaura direções descartadas.
38 testes passam, incluindo preferência por XP verde e feedback de imobilidade.
Não constitui teste real de terreno, ataques, esquiva ou sobrevivência.

## Validação pendente / dependências externas
- [x] Avaliador de dataset anotado com exclusão de duplicatas, erro de posição
  e contagem separada de falsos positivos. Meta numérica não confunde
  representatividade com tamanho. Relatório atual: 2/2 posições corretas,
  zero negativos disponíveis, meta de 100 frames NÃO atingida.
- [ ] 100+ frames reais distintos e representativos, com jogador anotado.
- [ ] Captura MSS e replay do mesmo frame durante jogo manual autorizado.
- [ ] Vida/mana esgotadas, inimigos parcialmente cortados, elites e bosses.
- [ ] Orbs verdes, variantes de baú, terreno e ataques com referência anotada.
- [ ] Auto dodge: exige gravações representativas ou ataques reais; não validado.
- [ ] Ciclo de caçada real: BLOQUEADO pelas regras verificadas, além da autorização
  prévia solicitada pelo usuário. Não apresentar simulação como caçada concluída.

## Evidência
Auditoria integral em `AUDITORIA_REQUISITOS.md`. Interface 0.7 aberta no Windows
em replay offline, com jogador/objetos/seta visíveis; parte da janela obstruída
por sobreposição externa. Não houve captura de nova caçada nem comandos no jogo.
Testes de software e transformações sintéticas não comprovam precisão no jogo.
Dois frames não são amostra representativa nem equivalem a 100 frames distintos.
Loop passivo integrado validado com fonte BGRA simulada e o campo real salvo:
resultado idêntico ao replay. Foco ausente e F8 simulado impedem captura.
48 testes passam. Isso não substitui ensaio de MSS, foco e F8 reais no desktop.

## Comandos locais
` .venv\Scripts\python.exe -m unittest discover -s tests -v `

` .venv\Scripts\python.exe diagnose.py ` gera `reports/diagnostic.json`.
Os arquivos JSON ao lado de novas capturas incluem hash dos pixels, build,
resultado e verificação de replay PNG. Os PNGs originais foram preservados.

## Continuação: reamostragem
A redução por vizinho mais próximo descartava a borda estreita das barras em
escala 1,5. Normalização usa área ao reduzir e interpolação linear ao ampliar.
Resultado atual: jogador presente nas 24/24 transformações das duas imagens;
32 testes passam. Isso não valida outros inimigos, orbs, estados ou cenas reais.
Comparação: `.venv\Scripts\python.exe compare_reports.py reports\baseline_scale_22.json reports\diagnostic.json`.
