# Changelog

## 0.8 — 20/12/2026
- **Dashboard Dark Mode (V0.8)** em `app.py`: tema escuro completo em todos os
  controles, barra superior com badge de estado ao vivo, 5 cards de KPI
  (`Estado`, `Blessings`, `Bestiário` com barra de progresso, `Sessão` e
  `Desempenho`), layout em 2 colunas com preview grande, log colorido por tipo
  de evento e aba separada para *Ferramentas & Diagnóstico*.
- **Modos claros e auto-save:** substituição dos 5 checkboxes por seletor de
  modo (`Diagnóstico` | `Caçada Autônoma` | `Zerando Bestiário`) + switches
  limpos e persistência automática das preferências em `config.json`, além de
  alerta sonoro opcional ao finalizar/parar.
- **Fluxo Zerando Bestiário** (`bestiary.py` + leitura DOM/OCR do Bestiary
  Tracker) com proteção contra leitura parcial no início da hunt e clique direto
  em *Caçar de Novo* após vitória (nunca em morte).
- **Coleta e sobrevivência:** detecção de indicadores de baú na borda, baús
  de madeira em piso marrom, baús cobertos por moedas/orbs e bag preta com
  brilho dourado; curva adaptativa de prioridade de XP por pressão de monstros
  e prioridade separada para baús/bags.
- **Captura 2º plano rápida:** `PrintWindow` RGB sem perdas em `browser_backend.py`
  (~83–102 ms, zero congelamento do Chrome).
- 87 testes unitários passaram no Windows.

## 0.7 — em desenvolvimento — 20/12/2026
- Modo **Segundo plano (Chrome dedicado)** implementado via Playwright em
  `browser_backend.py`, com perfil persistente `.chrome_profile`, viewport
  1920x1080, flags anti-throttling e janela fora da tela (`--window-position=-2400,0`),
  capturando PNG RGB sem perdas e enviando cliques/WASD direto à aba sem ocupar
  mouse, teclado nem monitor do Windows. Botão `Login 2º plano` adicionado na UI.
- Detecção e confirmação de `LEVEL_UP` (`Escolher por mim até o fim desta caçada`
  + `Ok`) reforçadas em `painel.py` e `core.py` para suportar abertura do modal
  sem parada prematura.
- 74 testes unitários passaram no Windows.
- Execução autônoma ponta a ponta habilitada na interface (`Execução automática`
  + `Movimento automático (WASD)`): verifica as 5 blessings regulares no templo,
  confirma a vocação ativa (multi-vocação), entra na hunt, movimenta com WASD
  e feedback anti-travamento, marca escolha automática em level up e revalida o
  templo entre partidas. F8, foco na janela do jogo e proibição de compras
  continuam obrigatórios.
- Suporte multi-vocação em `core.py`, `painel.py`, `teste_menus.py`, `app.py` e
  `config.json`, incluindo modo `"Qualquer (ativa)"` com trava da vocação
  confirmada no templo até o rodapé de hunts.
- OCR real do templo calibrado e validado em 5/5 blessings regulares
  (`reports/temple_ocr_sample.json`) com ampliação 2x no recorte do templo.
- 69 testes unitários passaram no Windows.
- Leitura das cinco blessings regulares no templo atualizada para o formato real
  em cinco linhas individuais marcadas como "Recebida" (mesma linha ou coluna
  pareada à direita), mantendo rejeição de bênçãos melhoradas, duplicatas,
  textos fora do diálogo, itens de compra e confirmações parciais.
- `painel.py` repassa linhas de blessings/status do recorte do templo sem
  permitir spoofing de controles visuais e exibe a contagem `X/5` no diagnóstico.
- `teste_menus.py` e `app.py` passam a exigir as cinco blessings regulares via
  OCR no estágio do templo antes de clicar em Fechar.
- Script somente leitura `work/inspecionar_templo.py` adicionado para inspecionar
  o OCR real do templo no Chrome focado ou em screenshot local.
- 64 testes unitários passaram no Windows (10 novos testes em `tests/test_temple_blessings.py`).
- Autorização específica informada pelo usuário registrada; menus liberados,
  mantendo confirmação obrigatória antes do primeiro movimento.
- Teste de menus passa a capturar a janela autorizada, aplicar deslocamento
  correto nos cliques e abortar se foco/geometria mudarem.
- Interface 0.7 inspecionada no Windows com replay offline; revisão visual parcial
  devido a sobreposição externa. Auditoria integral registra requisitos pendentes.
- Confirmação de blessings invalidada ao voltar inesperadamente ao menu,
  cancelar início ou encontrar tela desconhecida. Cabeçalho exige Master Sorcerer.
- Quatro regressões novas do controlador; 52 testes passaram no Windows.
- Teste integrado do loop passivo com fonte BGRA controlada confirma igualdade
  com replay, ausência de captura sem foco, F8 antes da captura e bloqueio de execução.
- Corrigida mensagem antiga que podia sobrescrever o encerramento da interface.
- FPS agora considera intervalo entre frames, incluindo espera do ciclo.
- 48 testes passaram; fonte de captura e eventos de foco/F8 são simulados nesses testes.
- Avaliador de corpus anotado rejeita inflação por duplicatas e conta erro
  de localização, negativos e anotações conflitantes. 43 testes passaram.
- Duas referências iniciais anotadas; relatório declara explicitamente que
  a meta de 100 frames e representatividade ainda não estão validadas.
- Corrigida inversão de prioridade: densidade arbitrária de recompensas não
  pode superar a categoria de risco imediato de uma direção.
- Bônus de baú aplicado uma vez por direção; kernel de terreno acompanha escala.
- Testes de perigo/contato, recompensas densas, XP verde e feedback de imobilidade:
  suíte de 38 testes aprovada. Sem execução de comandos no jogo.
- GUIA_ATUAL documenta arquitetura e limitações; documentos antigos marcados históricos.
- Normalização com área/linear resolveu os dois casos sintéticos restantes:
  presença do jogador 24/24; 32 testes passaram. Sem mudança nas duas referências.
- Comparador de relatórios por hash dos pixels distingue mudanças de corpus,
  mudanças nas detecções e ganhos/perdas nas transformações sintéticas.
- Auditoria local, backup verificável e ROADMAP com evidências e bloqueios.
- Nenhum comando de movimento ou início de caçada enviado nesta sessão.
- Processamento RGB centralizado; replay PNG confere pixels e decisões.
- DPI configurado antes do Tk; captura limitada ao cliente Chrome em foco,
  com confirmação de título e executável. Captura de caçada ainda não validada.
- Jogador exige mana, vida e indício de contorno; posição não é presumida.
- Normalização experimental de escala, com falhas explicitadas no relatório.
- Cinco blessings regulares positivas obrigatórias, além da proteção de equipamento.
- Execução e teste automático de menus bloqueados pelas regras verificadas.
- Telemetria de tempos, FPS do processamento e resultados observados; eventos
  críticos não são mais descartados quando previews saturam a fila.
- Atualizador antigo impede sobrescrever a instalação 0.7 com payload 0.6.
- Novos testes de replay, RGB/BGRA, referências reais e bloqueios de segurança.
- Investigada perda da borda escura por reamostragem: tolerância específica para
  imagens normalizadas elevou a presença do jogador de 16/24 para 22/24 casos
  sintéticos. Acrescentados negativos sem sprite e apenas mana, e erro de posição.

## Base 0.6
Instalação recebida com dois frames, reconhecimento por cores/templates,
controlador de menus, planejamento cardinal e 20 testes do núcleo.
