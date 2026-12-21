# VenoreBot 0.7 — estado atual

Atualização de autorização: o usuário informou permissão específica do responsável
e autorizou desenvolvimento/validação. Consulte AUTORIZACAO.md. Teste de menus
liberado; início de caçada e movimento permanecem bloqueados até apresentar
resultados e obter confirmação do usuário. As referências abaixo à proibição
geral descrevem o estado anterior à autorização específica.

Abra pelo `ABRIR.bat`. Uma instância 0.6 já aberta não recebe alterações de
arquivos: feche-a normalmente e abra novamente. Não use o atualizador 0.6;
ele foi bloqueado para impedir a restauração do payload antigo.

## Modo disponível
Diagnóstico passivo e revisão de screenshots. Não inicia caçadas, clica em menus,
compra itens nem movimenta o personagem. Execução está bloqueada pelas regras
verificadas do serviço. F8/Parar encerram a captura; não pausam o jogo.

Captura exige Chrome com o título exato do jogo em primeiro plano. A captura é
limitada à janela; somente o campo delimitado é persistido. Se bordas ou jogador
não forem reconhecidos, a posição não é inventada. Não use uma sugestão como
garantia de caminho seguro: terreno, inimigos e recompensas são heurísticos.

## Arquitetura
- `windows_capture.py`: DPI antes do Tk, identidade do processo e retângulo.
- `painel.py`: estados por templates e leitura OCR localizada.
- `vision.py`: delimitação, normalização e candidatos por evidência visual.
- `diagnostics.py`: processamento RGB comum, resultado, identidade e replay PNG.
- `core.py`: máquina de estados e avaliação pura de direções.
- `route.py`: terreno heurístico, saídas e feedback de comandos simulados.
- `safety.py`: bloqueio de execução e confirmação explícita de cinco blessings.
- `app.py`: interface, captura passiva, preview, métricas e eventos.

## Verificação
Execute `.venv\Scripts\python.exe -m unittest discover -s tests -v`.
Execute `.venv\Scripts\python.exe diagnose.py` para `reports/diagnostic.json`.
Compare relatórios com `.venv\Scripts\python.exe compare_reports.py ANTES.json DEPOIS.json`.
Comparações usam os pixels, não apenas o nome dos arquivos.

Execute `.venv\Scripts\python.exe evaluate_dataset.py` para avaliar `annotations.json`.
O resultado fica em `reports/dataset_evaluation.json`. Cada anotação informa a
posição real aproximada no campo recortado, antes da normalização. `player: null`
representa um negativo válido. Erros de posição acima da tolerância contam como
falhas, mesmo que exista um candidato. Duplicatas são excluídas por pixels;
anotações conflitantes, amostras declaradas sintéticas e erros impedem aprovação.
O corpus atual foi usado no desenvolvimento e não constitui avaliação independente.
Não ampliar a tolerância para acomodar o resultado do detector.

Novas capturas possuem JSON com resultado, versões, tempos e igualdade do replay.
Falhas reconhecidas dentro de campo confirmado são salvas em `capturas/falhas`,
com intervalo mínimo de dez segundos. O botão Salvar campo exporta a última
observação disponível. Nenhuma imagem nova de caçada real foi validada nesta sessão.

## Limites demonstrados
64 testes de software passaram no Windows (incluindo leitura de cinco blessings
regulares em linhas individuais, rejeição de bênçãos melhoradas/duplicatas e
exigência das cinco blessings em `teste_menus.py`). As duas capturas originais
preservam seus resultados. O jogador é encontrado em 24 transformações sintéticas
dessas imagens, o que não equivale a 24 cenas independentes nem valida a meta de
100 frames. Ainda faltam confirmação ao vivo do OCR no diálogo real do templo
no desktop interativo (`work/inspecionar_templo.py`), validação de HP/mana
esgotadas, bosses/elites, orbs verdes, ataques, trajetórias, variantes de terreno
e baús. Auto dodge e caçada completa não estão validados. O objetivo integral
permanece aberto até validação real e confirmação do usuário antes do primeiro movimento.
