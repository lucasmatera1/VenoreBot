"""Pure state machine and navigation. No desktop access."""
from dataclasses import dataclass
import re, unicodedata, math
from enum import Enum

def norm(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold()) if not unicodedata.combining(c)).split())

ANY_VOCATION = ("", "auto", "qualquer", "qualquer (ativa)")
_PROMOTION_PREFIXES = ("master ", "elder ", "royal ", "elite ", "exalted ")

def vocation_base(name):
    v = norm(name or "")
    for prefix in _PROMOTION_PREFIXES:
        if v.startswith(prefix):
            return v[len(prefix):]
    return v

def is_any_vocation(vocation):
    return norm(vocation or "") in ANY_VOCATION

def parse_temple_vocation(text):
    """Extract the vocation name from '<Vocation> nível <N>[: ...]' or '<Vocation> nivel'."""
    m = re.match(r"^([a-z]+(?:\s+[a-z]+){0,2})\s+nivel(?:\s+\d+)?(?:\s*[:\-–].*)?$", norm(text))
    return m.group(1) if m else None

class State(str, Enum):
    UNKNOWN="DESCONHECIDO"; MAIN="MENU"; TEMPLE="TEMPLO"; HUNTS="HUNTS"
    LEVEL="LEVEL_UP"; DEATH="MORTE"; WIN="VITORIA"; HUNT="CACADA"; REWARD="RECOMPENSA"; NOTICE="AVISO"

@dataclass(frozen=True)
class Line:
    text: str
    x: float
    y: float
    w: float=0
    h: float=0
    @property
    def center(self): return (self.x+self.w/2,self.y+self.h/2)

class Screen:
    def __init__(self, lines):
        self.lines=list(lines)
        self.text=" ".join(norm(l.text) for l in self.lines)
    def has(self,s): return norm(s) in self.text
    def find(self,s,region=None,exact=False):
        target=norm(s)
        for l in self.lines:
            x,y=l.center
            if region and not (region[0]<=x<=region[2] and region[1]<=y<=region[3]): continue
            v=norm(l.text)
            if (v==target if exact else target in v): return l
        return None
    def state(self):
        center=(.21,.04,.79,.91)
        if self.find("voce morreu",center): return State.DEATH
        if self.find("cacada concluida",center): return State.WIN
        if self.find("subiu de nivel",center) and self.has("escolher por mim"): return State.LEVEL
        if self.find("templo de thais",center) and self.has("bencaos"): return State.TEMPLE
        if self.find("porto de venore",center) and self.has("comecar cacada"): return State.HUNTS
        if self.find("escolha sua recompensa",center) or self.find("escolha uma recompensa",center): return State.REWARD
        if self.find("notas da atualizacao",center): return State.NOTICE
        if self.find("entrar no jogo",(0,.65,1,1)) and self.has("templo"): return State.MAIN
        if self.has("hunt analyser") and self.has("impact analyser") and self.find("pausar",(.8,.05,1,.6)): return State.HUNT
        return State.UNKNOWN

@dataclass
class Action:
    kind: str
    target: tuple|None=None
    reason: str=""

class Controller:
    def __init__(self,hunt="Rookgaard",max_runs=3,max_deaths=1,vocation="Master Sorcerer",resume_active=False,bestiary_campaign=None,auto_buy_blessings=False,renew_bless_and_pause_on_death=False,auto_forge_dust=False,party_role="solo",self_heal=False):
        self.bestiary_campaign=bestiary_campaign
        self.hunt=(bestiary_campaign.current_hunt or hunt) if bestiary_campaign else hunt
        self.max_runs=max_runs; self.max_deaths=max_deaths
        self.vocation=vocation; self.verified_vocation=None
        self.resume_active=bool(resume_active); self._resumed_run=False
        self.auto_buy_blessings=bool(auto_buy_blessings)
        self.renew_bless_and_pause_on_death=bool(renew_bless_and_pause_on_death)
        self.auto_forge_dust=bool(auto_forge_dust)
        self.self_heal=bool(self_heal)
        self.party_role=party_role if party_role in ("solo","leader","member") else "solo"
        self.party_ready=(self.party_role=="solo")
        self.pause_after_temple=False
        self.forge_pending=False
        self.stop_after_forge=False
        self.stop_after_forge_reason=""
        self.protected=False; self.runs=0; self.deaths=0; self.in_run=False
        self.last_result=None; self.phase=""; self.vocation_selected=False
        self.level_checked=False; self.level_attempts=0; self.level_waits=0; self.level_ok_waits=0; self.hunt_waits=0
        self.blessing_buys=0; self.blessing_waits=0; self.voc_waits=0
    @property
    def sorcerer_selected(self): return self.vocation_selected
    @sorcerer_selected.setter
    def sorcerer_selected(self,value): self.vocation_selected=bool(value)
    def decide(self,screen):
        st=screen.state()
        def wait(reason): return Action("wait",reason=reason)
        def stop(reason): return Action("stop",reason=reason)
        def pause(reason): return Action("pause",reason=reason)
        def click(l,reason): return Action("click",l.center,reason) if l else wait("Nao reconheci: "+reason)
        if st in (State.DEATH,State.WIN):
            fresh_result=self.last_result!=st or self.in_run
            was_valid=self.protected and self.vocation_selected
            was_resumed=self._resumed_run
            if fresh_result:
                self.last_result=st; self.runs+=1; self.deaths+=st==State.DEATH
                self.in_run=False; self.phase=""
            if st==State.WIN:
                if (not self.auto_forge_dust) and self.party_role=="solo":
                    again=screen.find("cacar de novo",(.12,.55,.58,1))
                    same_hunt_repeat=(
                        (self.bestiary_campaign is not None and not self.bestiary_campaign.hunt_complete())
                        or (self.bestiary_campaign is None and self.runs<self.max_runs)
                    )
                    if again and same_hunt_repeat and (was_valid or was_resumed):
                        if self.phase=="starting" and not fresh_result:
                            return wait("Aguardando inicio da nova cacada")
                        # Victory preserves all five regular blessings; replay same hunt directly.
                        self.protected=was_valid; self.vocation_selected=was_valid; self._resumed_run=was_resumed
                        self.phase="starting"; self.last_result=st; self.level_checked=False
                        return click(again,f"Cacar de Novo: {self.hunt}")
                elif self.auto_forge_dust:
                    self.forge_pending=True
            # Result-screen repetition or death must never resurrect a safety proof.
            self.protected=False; self.vocation_selected=False; self.verified_vocation=None; self._resumed_run=False
            if st==State.DEATH and self.renew_bless_and_pause_on_death:
                self.pause_after_temple=True
                if self.auto_forge_dust:
                    self.forge_pending=True
                return click(screen.find("ok",(.50,.5,.85,1.0),True),"Morte detectada; fechar resultado e renovar blessings no templo")
            if self.deaths>=self.max_deaths and st==State.DEATH:
                return stop("Limite de resultados/mortes atingido. Revise o personagem.")
            if self.bestiary_campaign is not None:
                if fresh_result and self.bestiary_campaign.hunt_complete():
                    nxt=self.bestiary_campaign.advance()
                    if nxt is None:
                        if self.auto_forge_dust and self.forge_pending:
                            self.stop_after_forge=True
                            self.stop_after_forge_reason="Zerando Bestiario concluido em todas as hunts!"
                            return click(screen.find("ok",(.50,.5,.85,1.0),True),"Fechar resultado; executar Forge e encerrar")
                        return stop("Zerando Bestiario concluido em todas as hunts!")
                    self.hunt=nxt
                return click(screen.find("ok",(.50,.5,.85,1.0),True),f"Fechar resultado; bestiario -> {self.hunt}")
            if self.runs>=self.max_runs:
                if self.auto_forge_dust and self.forge_pending:
                    self.stop_after_forge=True
                    self.stop_after_forge_reason="Limite de partidas atingido."
                    return click(screen.find("ok",(.50,.5,.85,1.0),True),"Fechar resultado; executar Forge e pausar")
                return stop("Limite de resultados/mortes atingido. Revise o personagem.")
            return click(screen.find("ok",(.50,.5,.85,1.0),True),"Fechar resultado; revalidar templo")
        if st==State.NOTICE:
            if self.in_run:
                return stop("Aviso inesperado durante cacada.")
            close=screen.find("fechar",(.40,.50,.85,.95),True)
            if close:
                return click(close,"Fechar notas da atualizacao")
            return wait("Aguardando botao Fechar nas notas da atualizacao")
        if st==State.MAIN:
            if self.in_run or self.phase=="starting" or self._resumed_run:
                self.protected=False; self.vocation_selected=False; self.verified_vocation=None
                self.in_run=False; self._resumed_run=False; self.phase=""; self.level_checked=False
            if not self.protected:
                return click(screen.find("templo",(0,0,.20,.65)),"Abrir templo")
            if self.forge_pending:
                return Action("forge",reason="Exaltation Forge: Conversion -> Aumentar limite de dust")
            if self.pause_after_temple:
                self.pause_after_temple=False
                return pause("Morte detectada: 5 blessings regulares renovadas. Bot pausado com navegador aberto.")
            if self.stop_after_forge:
                self.stop_after_forge=False
                reason=self.stop_after_forge_reason or "Sessao finalizada."
                self.stop_after_forge_reason=""
                return pause(reason + " Forge concluida; bot pausado com navegador aberto.")
            if self.party_role=="member":
                return Action("party_wait",reason="Membro pronto (5/5 bless + Forge): aguardando convite/inicio do Lider")
            if self.party_role=="leader" and not self.party_ready:
                return Action("party_wait",reason="Lider pronto (5/5 bless + Forge): sincronizando contas da party")
            return click(screen.find("entrar no jogo",(0,.65,1,1)),"Abrir hunts")
        if st==State.TEMPLE:
            from safety import regular_blessings_received, find_regular_blessing_purchase
            self.protected=False
            self.vocation_selected=False
            self.verified_vocation=None
            header=None; detected_vocation=None
            if is_any_vocation(self.vocation):
                for line in screen.lines:
                    x,y=line.center
                    if not (.19<=x<=.8 and .15<=y<=.59): continue
                    voc=parse_temple_vocation(line.text)
                    if voc:
                        header=line; detected_vocation=voc; break
                if not header:
                    return wait("Aguardando vocacao ativa no templo")
            else:
                target_voc=norm(self.vocation)
                for line in screen.lines:
                    x,y=line.center
                    if not (.19<=x<=.8 and .15<=y<=.59): continue
                    if parse_temple_vocation(line.text)==target_voc:
                        header=line; detected_vocation=target_voc; break
                if not header:
                    base_title=vocation_base(self.vocation).title()
                    tab=screen.find(base_title,(.22,.12,.67,.55),True)
                    if self.phase=="temple_vocation":
                        if not self.self_heal or self.voc_waits<3:
                            self.voc_waits+=1
                            return wait(f"Aguardando {base_title} no templo")
                        self.phase=""; self.voc_waits=0
                    if tab: self.phase="temple_vocation"; self.voc_waits=0
                    return click(tab,f"Selecionar {base_title} no templo")
            self.voc_waits=0
            safe=screen.find("seu equipamento e sua backpack estao protegidos",(.19,.15,.82,.62))
            safe_ok=bool(safe and -.015 <= safe.center[1]-header.center[1] < .085)
            five_ok=regular_blessings_received(screen)
            if not (safe_ok and five_ok):
                halt=pause if self.pause_after_temple else stop
                if self.auto_buy_blessings:
                    if self.blessing_buys>=7:
                        return halt("Limite de compras de blessings atingido sem confirmar 5/5. Verifique ouro/templo.")
                    btn,blabel=find_regular_blessing_purchase(screen)
                    if btn:
                        self.blessing_buys+=1; self.blessing_waits=0
                        return click(btn,f"Comprar blessing regular (ouro): {blabel}")
                    if self.blessing_waits<2:
                        self.blessing_waits+=1
                        return wait("Procurando botao de blessing regular (ouro) no templo")
                    return halt(f"Blessings regulares de {detected_vocation.title()} incompletas e botao em ouro nao encontrado.")
                if not safe_ok:
                    return halt(f"Protecao de {detected_vocation.title()} nao confirmada. Confira as blessings no templo.")
                return halt("Cinco blessings regulares recebidas nao confirmadas. Nenhuma compra permitida.")
            close=screen.find("fechar",(.45,.5,.95,1.0),True)
            if not close: return wait("Aguardando botao Fechar no templo")
            self.protected=True
            self.verified_vocation=detected_vocation
            self.blessing_buys=0; self.blessing_waits=0; self.voc_waits=0
            self.phase=""
            return click(close,"Protecao confirmada; fechar templo")
        if st==State.HUNTS:
            if not self.protected:
                if self.self_heal:
                    return Action("recover_menu",reason="Hunts abertas sem verificacao de blessings; fechando modal para ir ao templo")
                return stop("Hunts abertas sem verificacao de blessings. Volte ao menu.")
            active_voc=self.verified_vocation or (None if is_any_vocation(self.vocation) else norm(self.vocation))
            if not active_voc:
                if self.self_heal:
                    return Action("recover_menu",reason="Vocacao verificada ausente; fechando modal para revalidar no templo")
                return stop("Vocacao verificada ausente. Revalide no templo.")
            base=vocation_base(active_voc)
            base_title=base.title()
            footer=screen.find(f"({base})",(0,.65,.58,1)) or screen.find(f"({active_voc})",(0,.65,.58,1))
            if not footer:
                self.vocation_selected=False
                if self.phase=="hunt_vocation":
                    if not self.self_heal or self.voc_waits<3:
                        self.voc_waits+=1
                        return wait(f"Aguardando confirmacao {base_title} no rodape")
                    self.phase=""; self.voc_waits=0
                tab=screen.find(active_voc,(0,.02,.44,.82),True) or screen.find(base,(0,.02,.44,.82),True)
                if not tab:
                    for line in screen.lines:
                        lx,ly=line.center
                        if not (0<=lx<=.44 and .06<=ly<=.82): continue
                        ln=norm(line.text)
                        if "(" in ln: continue
                        if any(re.match(rf"^{re.escape(v)}(?:\s+(?:nivel|lv\.?|lvl\.?)\s*\d+|\s+\d+)?$", ln) for v in (active_voc, base) if v):
                            tab=line; break
                if tab: self.phase="hunt_vocation"; self.voc_waits=0
                return click(tab,f"Selecionar {base_title}")
            self.voc_waits=0
            self.vocation_selected=True
            # Require exact hunt name in list AND title in detail pane before start.
            detail=screen.find(self.hunt,(.48,.10,.81,.62),True)
            if not detail:
                row=screen.find(self.hunt,(.12,.08,.55,.88))
                if self.phase=="hunt_chosen":
                    if self.hunt_waits<3:
                        self.hunt_waits+=1
                        return wait("Aguardando titulo da hunt nos detalhes")
                    self.phase=""; self.hunt_waits=0
                if not row:
                    return wait(f"Hunt {self.hunt} nao localizada na lista; aguardando rolagem/leitura")
                self.phase="hunt_chosen"; self.hunt_waits=0
                return click(row,"Selecionar "+self.hunt)
            self.hunt_waits=0
            if self.phase=="starting": return wait("Aguardando inicio da cacada")
            # The start is only permitted with exact screen and verified target.
            start=screen.find("comecar cacada",(.48,.65,.88,1))
            if start:
                self.phase="starting"; self.level_checked=False; self.last_result=None
                return click(start,"Iniciar hunt normal: "+self.hunt)
            return wait("Botao de inicio nao encontrado")
        if st==State.LEVEL:
            if (self.protected or self._resumed_run) and (self.in_run or self.phase=="starting" or self.party_role=="member"):
                if not self.in_run:
                    self.in_run=True; self.phase=""
            elif self.resume_active and self.runs==0 and self.last_result is None:
                self.in_run=True; self._resumed_run=True
            else:
                return stop("Level up em partida nao validada")
            if screen.find("auto marcada",exact=True):
                self.level_waits=0
                if self.phase=="level_ok" and self.level_ok_waits<3:
                    self.level_ok_waits+=1
                    return wait("Aguardando fim da janela de nivel")
                ok=screen.find("ok",exact=True)
                if ok:
                    self.phase="level_ok"; self.level_ok_waits=0
                return click(ok,"Confirmar selecao nativa")
            box=screen.find("auto livre",exact=True)
            if box and self.level_attempts<3:
                self.level_waits=0
                self.level_attempts+=1; self.level_checked=True
                return click(box,"Marcar escolha automatica de habilidades")
            if self.level_waits<4:
                self.level_waits+=1
                return wait("Aguardando janela de nivel estabilizar")
            return stop("Confira a escolha de habilidades manualmente.")
        if st==State.REWARD: return stop("Recompensa de bau ainda nao calibrada. Escolha manualmente.")
        if st==State.HUNT:
            validated=(self.protected and self.vocation_selected and (self.phase=="starting" or self.in_run)) or (self.party_role=="member" and self.protected)
            resumed=self._resumed_run or (self.resume_active and (self.self_heal or (self.runs==0 and self.last_result is None)))
            if not (validated or resumed):
                return stop("Cacada aberta fora do ciclo validado. Nenhum comando enviado.")
            if not validated:
                self._resumed_run=True
            self.in_run=True; self.phase=""
            self.level_checked=False; self.level_attempts=0; self.level_waits=0; self.level_ok_waits=0; self.hunt_waits=0
            return Action("move",reason="Retomando cacada em andamento" if self._resumed_run else "Motor experimental de combate")
        if self.protected or self.in_run:
            self.protected=False; self.vocation_selected=False; self.verified_vocation=None
            self.in_run=False; self._resumed_run=False; self.phase=""; self.level_checked=False
            if self.self_heal:
                return Action("recover_menu",reason="Tela inesperada; tentando fechar modal e revalidar no templo")
            return stop("Tela desconhecida; confirmação de blessings invalidada. Recomece pelo templo.")
        return wait("Tela desconhecida; nenhum comando enviado")

@dataclass(frozen=True)
class Object:
    kind:str
    x:float  # relative tiles
    y:float

def choose_move(
    objects,
    previous=None,
    blocked=(),
    recent=(),
    allow_diagonals=False,
    *,
    enemy_weight=1.0,
    return_vector=None,
    return_weight=1.0,
    prefer_emptier_side=False,
):
    """Scores 4 cardinal or 8 omnidirectional moves over a short horizon."""
    dirs={"w":(0.0,-1.0),"a":(-1.0,0.0),"s":(0.0,1.0),"d":(1.0,0.0)}
    if allow_diagonals:
        s2=0.70710678
        dirs.update({"wa":(-s2,-s2),"wd":(s2,-s2),"sa":(-s2,s2),"sd":(s2,s2)})
    opp={"w":"s","s":"w","a":"d","d":"a","wa":"sd","sd":"wa","wd":"sa","sa":"wd"}
    orb_weights={"blue":1.0,"green":2.0,"red":3.4}
    monsters=[o for o in objects if o.kind=="enemy"]
    orbs=[o for o in objects if o.kind in orb_weights]
    chests=[o for o in objects if o.kind=="chest"]
    threats=[o for o in objects if o.kind=="danger"]
    allies=[o for o in objects if o.kind=="ally"]
    # Immediate risk is a separate selection tier: arbitrarily many rewards
    # must never purchase entry into a worse immediate danger category.
    tiers={}
    for key,(dx,dy) in dirs.items():
        if key in blocked or any(ch in blocked for ch in key): continue
        hazard=any(math.hypot(dx-o.x,dy-o.y)<1.5 for o in threats)
        contact=any(math.hypot(dx-o.x,dy-o.y)<1.3 for o in monsters)
        tiers[key]=2 if hazard else 1 if contact else 0
    best_tier=min(tiers.values(),default=0)
    # Adaptive priority curve: only throttle loot when monsters are genuinely closing in
    # (< 3.2 tiles) or swarming nearby, never at comfortable 3.5-5 tile combat distance.
    min_m_dist=min((math.hypot(m.x,m.y) for m in monsters),default=99.0)
    close_monsters=sum(1 for m in monsters if math.hypot(m.x,m.y)<3.3)
    dist_pressure=max(0.0,min(1.0,(3.2-min_m_dist)/2.0))
    crowd_pressure=min(1.0,close_monsters/5.5)
    pressure=max(dist_pressure,crowd_pressure)
    loot_scale=1.0-0.75*(pressure**1.6)
    chest_scale=max(0.75,loot_scale)
    # Commit to the single nearest chest/bag so opposite chests never cancel out.
    nearest_chest=min(chests,key=lambda o:math.hypot(o.x,o.y),default=None)
    ret_unit=None
    if return_vector is not None:
        rmag=math.hypot(return_vector[0],return_vector[1])
        if rmag>=0.4:
            ret_unit=(return_vector[0]/rmag,return_vector[1]/rmag)
    scores={}
    for key,(dx,dy) in dirs.items():
        if key not in tiers or tiers[key]!=best_tier: continue
        score=0
        ew=float(enemy_weight)
        cone_mobs=0.0
        for m in monsters:
            # Step 1 (immediate landing tile): strong avoidance of actual close contact (< 2.0 tiles)
            d1=math.hypot(dx-m.x,dy-m.y)
            score -= ew*(16.0 if d1<1.3 else 3.5 if d1<2.0 else 0.70/(d1+.3))
            # Step 2 (short lookahead): moderate avoidance so bot curves around packs without fleeing distant mobs
            d2=math.hypot(dx*2-m.x,dy*2-m.y)
            score -= ew*(4.5 if d2<1.2 else 1.2 if d2<1.9 else 0.35/(d2+.3))
            # Step 3 (macro awareness): gentle crowd gradient only, no 4-tile fear bubble
            d3=math.hypot(dx*3-m.x,dy*3-m.y)
            score -= ew*(0.40/(d3+.4))
            if prefer_emptier_side:
                md=math.hypot(m.x,m.y)
                if 0.2<md<=7.5:
                    align=(dx*m.x+dy*m.y)/md
                    if align>0.25:
                        cone_mobs+=align/(1.0+md*0.25)
        if prefer_emptier_side and cone_mobs>0:
            # Slow-kite macro steering: explicitly prefer the quadrant with the fewest monsters.
            score -= min(4.2, 0.95*cone_mobs)
        # Multi-step escape gradient out of Boss SQM AoEs and incoming projectiles.
        for k in (1,2,3,4):
            px,py=dx*k,dy*k
            for m in threats:
                d=math.hypot(px-m.x,py-m.y)
                score -= (100 if d<1.1 else 40 if d<1.6 else 6/(d+.3))/k
        orb_reward=0.0
        sweep_bonus=0.0
        for o in orbs:
            d0=math.hypot(o.x,o.y)
            if d0<12:
                d1=math.hypot(o.x-dx*2,o.y-dy*2)
                orb_clear=min((math.hypot(o.x-m.x,o.y-m.y) for m in monsters),default=99.0)
                orb_safety=min(1.0,max(0.25,(orb_clear-0.8)/1.8))
                w_val=orb_weights[o.kind]
                gain=max(-1,min(1,(d0-d1)/2))*orb_safety/(1+(d0**1.25)*.25)
                orb_reward+=gain*w_val
                # Magnet pickup sweep: orbs within ~1.65 tiles of the next 1-3 steps get vacuumed
                # automatically without needing to walk directly onto every orb center.
                if orb_safety>=0.4 and d0>=1.05:
                    best_pass=min(math.hypot(o.x-dx*k,o.y-dy*k) for k in (1,2,3))
                    if best_pass<=1.65 and best_pass<d0-0.15:
                        sweep_bonus+=w_val*orb_safety*(1.75-best_pass)
        chest_pull=0.0
        if nearest_chest is not None:
            d0=math.hypot(nearest_chest.x,nearest_chest.y)
            if d0<16:
                d1=math.hypot(nearest_chest.x-dx*2,nearest_chest.y-dy*2)
                c_clear=min((math.hypot(nearest_chest.x-m.x,nearest_chest.y-m.y) for m in monsters),default=99.0)
                c_safety=min(1.0,max(0.55,(c_clear-0.7)/1.6))
                gain=max(-1,min(1,(d0-d1)/2))*c_safety/(1+d0*.04)
                chest_pull=5.6*chest_scale*math.tanh((gain*5.5)/1.3)
        orb_pull=(2.4*math.tanh(orb_reward/2.2)+1.2*math.tanh(sweep_bonus/4.5)*loot_scale)*loot_scale
        if nearest_chest is not None:
            orb_pull*=0.20
        score+=max(-5.8,min(5.8,orb_pull+chest_pull))
        # Post-kite XP return pull: steer smoothly back toward where the pack died once safe.
        if ret_unit is not None and nearest_chest is None and not threats:
            score+=1.35*float(return_weight)*loot_scale*(dx*ret_unit[0]+dy*ret_unit[1])
        # Party Navigation cohesion: gently regroup if a party teammate drifts far (> 3.2 tiles)
        # so all 3 chars keep the party XP bonus, while spreading slightly (< 0.85 tiles) to avoid shared AoEs.
        if allies and nearest_chest is None:
            ally_pull=0.0
            for al in allies:
                d0=math.hypot(al.x,al.y)
                d1=math.hypot(dx-al.x,dy-al.y)
                if d0>3.2:
                    ally_pull+=(d0-d1)*min(2.4,0.75*(d0-2.6))*loot_scale
                elif d1<0.85:
                    ally_pull-=0.30
            score+=max(-1.0,min(3.0,ally_pull))
        if key==previous:
            score+=.28
        elif previous and (set(key) & set(previous)):
            score+=.12
        # Prevent aimless ping-ponging while sweeping XP when no immediate threat/chest demands reversal.
        if previous and key==opp.get(previous) and pressure<0.35 and not threats and nearest_chest is None:
            score-=.35 if recent and previous in recent[-2:] else .18
        scores[key]=score
    return (max(scores,key=scores.get),scores) if scores else (None,scores)
