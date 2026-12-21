# Documento histórico V0.1

As instruções abaixo são históricas. Consulte `GUIA_ATUAL.md` para a instalação
0.7, bloqueios de execução, testes e limites. Não seguir o roteiro antigo de execução.

# VenoreBot V0.1 — laboratório Windows / Chrome

Protótipo independente para reconhecimento da tela e ensaio de automação por controles normais. Não é um bot validado em produção. Verifique as regras do jogo antes de permitir automação; não há técnicas de evasão de detecção, acesso à memória ou alteração do cliente.

## Instalação

1. Extraia o ZIP inteiro em uma pasta, por exemplo `C:\VenoreBot`.
2. Instale Python 3.11 ou 3.12 para Windows (python.org), com o launcher `py`.
3. Execute `INSTALAR.bat` com acesso à internet. Isso cria um ambiente virtual e instala as dependências.
4. Instale o Tesseract OCR para Windows, com dados de idioma português (`por.traineddata`). O caminho padrão deste pacote é `C:\Program Files\Tesseract-OCR\tesseract.exe`. Se diferente, edite `tesseract_path` no config.json. Confirme no terminal com `tesseract --list-langs` (ou caminho completo) que aparece `por`. Os modelos oficiais de idiomas estão em https://github.com/tesseract-ocr/tessdata.
5. Execute `ABRIR.bat`.

## Primeiro teste: diagnóstico (sem comandos)

- Chrome no monitor principal, zoom 100%, F11, mesma interface em português.
- Escolha a hunt.
- Deixe as duas caixas de execução **desmarcadas**.
- Clique Iniciar, volte ao Chrome em cinco segundos e navegue manualmente.
- O painel exibe a captura e candidatos detectados: blue, green, enemy e chest.
- Faça também testes com os seus prints usando "Analisar screenshot", sem abrir jogo.
- F8 no Windows encerra o loop; a opção Parar na interface também encerra. O jogo **não** é pausado automaticamente. Controle o personagem manualmente imediatamente.

## Antes de ativar ações reais

O protótipo NÃO foi executado no Windows nem no Venore Survivors. OCR e cores ainda precisam ser calibrados com prints integrais da sua máquina. Não use uma conta/personagem valioso nessa etapa. Teste apenas se as regras permitirem.

Só após validar todos os estados, habilite cliques reais. Há um segundo opt-in para movimentação. O controlador exige iniciar no menu e confirmar proteção do Assassin antes da hunt. Ele não compra blessings; caso faltem, para para reposição manual. Não compra moedas premium, cargas ou equipamentos. Seleciona somente modo normal, não alterna Blitz/Nightmare.

A identificação dos botões depende do texto OCR, resolução e layout. Se o texto não for reconhecido, interrompa manualmente. A caixa "Escolher por mim" ainda requer conferência visual após o primeiro clique. Não considere a prova de proteção definitiva sem validar a leitura do jogo; o estado é invalidado após resultado. Se o bot parar no meio da hunt, **a hunt continua**.

O movimento é uma heurística inicial de aproximação de orbs/baús e afastamento de barras verdes candidatas a inimigos, em quatro direções. A captura e OCR são síncronos: a latência provavelmente é alta para combate real. Não há reconhecimento validado de terreno, obstáculos, projéteis ou telegráficos de ataque. O sistema **não garante dodge ou sobrevivência**. O baú no chão é um candidato visual, não reconhecimento calibrado; a janela de escolha de recompensa permanece pendente.

## Calibração

Em config.json, viewport e center são proporções da janela inteira em tela cheia. Foram estimadas pelos prints de 1915×913; tile_at_1920 é estimativa de 64 px. A interface não faz calibração automática. Ajuste com uma captura real, observando o marcador branco central.

## Estados

MENU -> TEMPLO -> HUNTS -> CACADA -> LEVEL_UP -> CACADA -> VITORIA/MORTE -> MENU
A tela de recompensa não calibrada é motivo de parada quando reconhecida.
Limites de partidas/mortes são por sessão; reiniciar o programa reinicia contadores.
O diagnóstico é passivo e não simula compras nem envia entradas.

## Verificação local

Na pasta, execute:
```
.venv\Scripts\python.exe -m unittest discover -s tests -v
```
16 testes do núcleo passaram em ambiente Linux com OCR sintético (não teste real do jogo).

## Próximas etapas
- Calibrar os estados a partir de screenshots completos, incluindo Assassin protegido/desprotegido.
- Calibrar e verificar a seleção nativa de level up.
- Capturar vídeo de coleta, colisões, bosses, zonas telegráficas, projéteis e janela de baú.
- Separar OCR de captura em threads, aumentar taxa de percepção, implementar detecção de terreno e feedback.
- Implementar navegação multi-SQM, direção do baú, raio dos orbs, dodge temporal e testes.
- Compra de blessings com confirmação por personagem e limites de ouro; registrar resultados detalhados.
- Presets de habilidades, Blitz/Nightmare, embalagem EXE depois da calibração.
