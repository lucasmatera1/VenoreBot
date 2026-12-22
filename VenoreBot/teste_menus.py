"""Rookgaard only. No calls to the gameplay controller or the Start Hunt control."""
from dataclasses import dataclass
import re
from core import State, norm, is_any_vocation, parse_temple_vocation, vocation_base
from painel import analyze
from safety import regular_blessings_received

_ANY_FOOTER_RE = re.compile(r"\([a-z]+(?:\s+[a-z]+)?\)")

@dataclass(frozen=True)
class Step:
    kind: str
    message: str
    next_stage: int = 0
    xy: tuple = ()
    vocation: str = ""

def _find_temple_vocation(screen):
    for line in screen.lines:
        voc = parse_temple_vocation(line.text)
        if voc:
            return voc
    return None

def _footer_matches(screen, vocation):
    if is_any_vocation(vocation):
        return any(_ANY_FOOTER_RE.search(norm(line.text)) for line in screen.lines)
    target = norm(vocation)
    base = vocation_base(target)
    return bool(screen.find(f"({base})") or screen.find(f"({target})"))

def plan(stage, screen, width, height, vocation="auto"):
    def end(msg):
        return Step("stop",msg)
    def find(t):
        return screen.find(t,exact=True)
    def target(t,nxt,msg,voc=""):
        line=find(t)
        if not line: return end("Controle não reconhecido • "+t)
        x,y=line.center
        if not (0<x<1 and 0<y<1): return end("Coordenadas inválidas")
        return Step("click",msg,nxt,(round(width*x),round(height*y)),voc)
    expected=(State.MAIN,State.TEMPLE,State.MAIN,State.HUNTS,State.HUNTS)
    if stage not in range(len(expected)) or screen.state()!=expected[stage]:
        return end("Tela inesperada • "+screen.state().value)
    if stage==0:
        return target("Templo",1,"Abrir o templo")
    if stage==1:
        detected=_find_temple_vocation(screen)
        if not detected:
            return end("Nenhuma vocação confirmada no templo. Selecione o personagem e repita.")
        if not is_any_vocation(vocation) and detected!=norm(vocation):
            return end(f"Selecione {vocation} no templo e repita a partir do menu.")
        if not find("Seu equipamento e sua backpack estao protegidos"):
            return end("Proteção não confirmada. Confira o templo.")
        if not regular_blessings_received(screen):
            return end("Cinco blessings regulares recebidas não confirmadas. Confira o templo.")
        return target("Fechar",2,f"{detected.title()} protegido • 5 blessings regulares • fechar templo",detected)
    if stage==2:
        return target("Entrar no Jogo",3,"Abrir a seleção de hunts")
    if not _footer_matches(screen,vocation):
        expected_label="a vocação verificada" if is_any_vocation(vocation) else vocation_base(vocation).title()
        return end(f"Vocação ({expected_label}) não confirmada no rodapé. Confira o personagem.")
    if find("Rookgaard"):
        return Step("success","TESTE OK | Rookgaard selecionada | sem iniciar cacada")
    if stage==4:
        return end("Não consegui confirmar Rookgaard. Confira a seleção.")
    rook=find("Lista Rookgaard")
    start=find("Comecar Cacada")
    if not rook or not start:
        return end("Não reconheci a primeira linha de The Known World.")
    dx=(start.center[0]-rook.center[0])*width
    dy=(start.center[1]-rook.center[1])*height
    if not (605<dx<710 and 455<dy<530):
        return end("A posição da linha de Rookgaard mudou.")
    return target("Lista Rookgaard",4,"Selecionar Rookgaard na lista")

def execute(grab,click,ready,wait,report,preview,read_text=None,vocation="auto"):
    reader=read_text or (lambda _image: [])
    active_vocation=vocation
    stage=0
    # A stage is consumed once only, even when the game still shows its old screen.
    for _ in range(5):
        last=None
        for _ in range(18):
            if not ready(): return "Teste interrompido por F8, Parar ou perda de foco."
            image=grab()
            frame=analyze(image,reader)
            h,w=image.shape[:2]
            step=plan(stage,frame,w,h,active_vocation)
            if last==step and step.kind!="stop":
                break
            last=step
            if wait(.16): return "Teste interrompido."
        else:
            preview(image,frame)
            return "PAROU | "+step.message
        preview(image,frame)
        if step.kind=="success": return step.message
        if step.kind!="click" or not ready(): return "Teste interrompido."
        # Verify once more after the preview and immediately before the click.
        fresh=grab()
        if fresh.shape!=image.shape or plan(stage,analyze(fresh,reader),w,h,active_vocation)!=step:
            return "Tela mudou antes do clique. Teste interrompido."
        if not ready(): return "Teste interrompido."
        click(*step.xy)
        report(step.message)
        if stage==1 and step.vocation:
            active_vocation=step.vocation
        stage=step.next_stage
        if wait(.55): return "Teste interrompido."
    return "Teste encerrado."
