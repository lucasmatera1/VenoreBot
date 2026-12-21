# Auditoria do objetivo integral — 20/12/2026

O objetivo não foi concluído. A versão 0.7 é desenvolvimento local, não um bot
validado para caçada. Os impedimentos de execução e evidência reapareceram em
mais de três turnos consecutivos; testes sintéticos não os resolvem.

| Etapa solicitada | Evidência atual | Falta para concluir |
|---|---|---|
| Auditoria e backup | Fontes lidas, backup com manifest, logs e duas imagens revistos | Causa histórica ao vivo não reproduzida |
| Captura ao vivo | RGB comum, DPI antecipado, restrição de janela, loop testado com fonte simulada | MSS durante caçada, comparação dos mesmos bytes, zoom/DPI/F11 reais |
| Personagem e barras | Dois sprites localizados; 24 transformações sintéticas; mana/HP usados como pistas | 100+ frames diversos, vida/mana vazias, medição de níveis e identidade Multiply |
| Inimigos e recompensas | Candidatos por barras, XP azul e um baú nas referências | Validação de inimigos cortados, bosses, elites, XP verde e baús variantes |
| Terreno e movimento | Heurísticas de terreno; risco precede coleta; memória de comandos e imobilidade testadas | Caminhos, colisões e sobrevivência em sequências reais |
| Auto dodge | Planejador aceita ameaças sintéticas | Detector de ataques/projéteis, trajetória, colisão e ensaios representativos ausentes |
| Blessings | Cinco regulares e Master Sorcerer exigidos; invalidação em morte/vitória/interrupção testada | OCR calibrado em templo real; confirmação positiva do personagem e proteção |
| Ciclo de caçada | Máquina de estados testada com textos artificiais | Fluxo real completo, level up e escolha nativa confirmada, retorno e nova verificação |
| Presets futuros | Escolha nativa existente | Política extensível de presets ainda não implementada |
| Interface | Janela 0.7 aberta no Windows e replay com marcações observado; execução desabilitada | Parte da captura da janela estava obstruída por sobreposição; revisão visual integral e métricas em sessão real |
| Testes e relatórios | 52 testes; comparação por pixels; avaliador anotado; falhas persistidas | Corpus independente, negativos reais, estabilidade prolongada e meta representativa de 95% |
| Segurança | Sem compras ou movimento; regras verificadas proíbem automação externa | Ambiente explicitamente permitido pelo responsável do jogo e autorização do usuário antes do primeiro movimento |

## Dependências necessárias
1. Ambiente de teste autorizado pelo responsável do jogo para desenvolver e
   validar a execução. O consentimento do usuário para movimento continua pendente.
2. Evidências representativas de jogo manual: sequências de combate, ataques,
   templo, menus e resultados. Se o usuário jogar manualmente com diagnóstico
   autorizado, a captura pode ser feita pelas ferramentas, sem pedir screenshots.
3. Anotação e revisão independente do corpus. As duas imagens atuais foram usadas
   na calibração e não bastam para medir generalização.

Nenhuma dessas dependências é substituída por aumentar o número de testes,
duplicar imagens ou declarar um detector não observado como funcional.
