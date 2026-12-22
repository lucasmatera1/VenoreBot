"""Find visible UI labels. Vocation checks are relative to the active dialog."""
import json
import re
from pathlib import Path
import cv2
import numpy as np
from core import Screen, State, Line, norm, parse_temple_vocation
from safety import inspect_regular_blessings

_TEMPLE_CONTROL_TERMS = ("master sorcerer", "sorcerer", "fechar", "equipamento", "backpack", "estao protegidos")
_TEMPLE_BLESSING_TERMS = (
    "bencao", "bencaos", "blessing", "blessings", "regular",
    "melhorad", "enhanced", "oferend", "offering", "twist", "destino", "pvp",
    "solitude", "solidao", "phoenix", "fenix", "suns", "sois",
    "spiritual", "espiritual", "embrace", "abraco", "mountain", "montanha",
    "recebid", "protegido", "receber", "nao", "falt", "compr", "buy", "adquir", "custo",
    "indisponivel", "pendente", "gold", "ouro", "gp", "coin", "tod", "carga",
)
_FOOTER_VOCATION_RE = re.compile(r"\([a-z]+(?:\s+[a-z]+)?\)")

def is_temple_blessing_ocr_line(raw_text):
    """Allow temple blessing/status OCR lines while preventing control spoofing."""
    text = norm(raw_text)
    if not text:
        return False
    if any(term in text for term in _TEMPLE_CONTROL_TERMS):
        return False
    return any(term in text for term in _TEMPLE_BLESSING_TERMS)

def load_masks():
    raw=json.loads(Path(__file__).with_name("labels.json").read_text(encoding="utf-8"))
    return {k:np.unpackbits(np.frombuffer(bytes.fromhex(bits),np.uint8))[:h*w].reshape(h,w)*255
            for k,((h,w),bits) in raw.items()}

MASKS=load_masks()
class Frame(Screen):
    def __init__(self,state,lines=(),source="visual",hits=()):
        super().__init__(lines)
        self.verified_state=state
        self.source=source
        self.hits=hits
    def state(self): return self.verified_state

def analyze(image,read_text,live=False):
    gray=cv2.cvtColor(image,cv2.COLOR_RGB2GRAY)
    H,W=gray.shape
    def locate(name,box,brightness=157,threshold=.73):
        x,y,r,b=[int(t*d) for t,d in zip(box,(W,H,W,H))]
        area=gray[y:b,x:r]
        mask=MASKS[name]
        h,w=mask.shape
        if area.shape[0]<h or area.shape[1]<w: return None
        score,(a,c)=cv2.minMaxLoc(cv2.matchTemplate(area,mask,cv2.TM_CCOEFF_NORMED))[1::2]
        if score<threshold: return None
        patch=area[c:c+h,a:a+w]
        if float(np.mean(patch[mask>0])) < brightness: return None
        return (x+a,y+c,w,h,score)
    def pair(first,firstbox,second,secondbox):
        a=locate(first,firstbox)
        if a:
            b=locate(second,secondbox)
            if b: return (a,b)
    def near(name,anchor,dx,dy,tolerance=9,brightness=157,threshold=.78):
        x,y=anchor[:2]
        h,w=MASKS[name].shape
        a,b=x+dx,y+dy
        if a<0 or b<0 or a+w>W or b+h>H: return None
        return locate(name,(max(0,a-tolerance)/W,max(0,b-tolerance)/H,
                            min(W,a+w+tolerance)/W,min(H,b+h+tolerance)/H),brightness,threshold)
    def read_dialog(state,hits):
        anchor=hits[0]
        marks=list(hits)
        lines=[]
        def add(label,hit):
            if hit:
                x,y,w,h,_=hit
                marks.append(hit)
                lines.append(Line(label,x/W,y/H,w/W,h/H))
        if state==State.TEMPLE:
            ax,ay=anchor[:2]
            head=near("header_ms",anchor,-233,132)
            add("Sorcerer",near("sorc_tab",anchor,-128,108,brightness=100))
            close=near("close",anchor,296,551)
            if not close and ax+240<W and ay+460<H:
                close=locate("close",(max(0,ax+240)/W,max(0,ay+460)/H,min(W,ax+390)/W,min(H,ay+620)/H))
            add("Fechar",close)
            vocation_label=None
            if head:
                add("Master Sorcerer nivel",head)
                vocation_label="Master Sorcerer"
            else:
                # Multi-vocation fallback: read the active vocation header & protection strip inside the temple dialog
                # (generous vertical range covers 2-line and 3-line priest greetings on any level/vocation).
                h_left=max(0,ax-245); h_right=min(W,ax+240)
                h_top=max(0,ay+95); h_bot=min(H,ay+215)
                if h_right>h_left and h_bot>h_top:
                    h_scaled=cv2.resize(image[h_top:h_bot,h_left:h_right],None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
                    for item in read_text(h_scaled):
                        if not vocation_label:
                            voc=parse_temple_vocation(item.text)
                            if voc:
                                vocation_label=voc.title()
                                lines.append(Line(item.text,(h_left+item.x*(h_right-h_left))/W,
                                    (h_top+item.y*(h_bot-h_top))/H,item.w*(h_right-h_left)/W,item.h*(h_bot-h_top)/H))
                        elif "equipamento" in norm(item.text) and "protegid" in norm(item.text):
                            lines.append(Line(item.text,(h_left+item.x*(h_right-h_left))/W,
                                (h_top+item.y*(h_bot-h_top))/H,item.w*(h_right-h_left)/W,item.h*(h_bot-h_top)/H))
            safe=near("protected",anchor,-233,148,brightness=96,threshold=.81)
            if vocation_label and safe:
                x,y,w,h,_=safe
                region=image[y:y+h,x:x+w].astype(np.int16)
                green=(region[:,:,1]>150)&(region[:,:,1]>region[:,:,0]+60)&(region[:,:,1]>region[:,:,2]+60)
                if green[MASKS["protected"]>0].mean()>.65:
                    add("Seu equipamento e sua backpack estao protegidos",safe)
                    desc=f"{vocation_label} | protecao confirmada"
                else: desc=f"{vocation_label} | protecao nao confirmada"
            elif vocation_label: desc=f"{vocation_label} | protecao nao confirmada"
            else: desc="Vocacao nao confirmada"
            # Read only the active temple dialog whenever the vocation is confirmed
            # (also needed when protection is missing so auto-buy can locate regular gold buttons).
            if vocation_label:
                left=max(0,ax-250); right=min(W,ax+420)
                upper=max(0,ay+110); bottom=min(H,ay+595)
                if right>left and bottom>upper:
                    crop=image[upper:bottom,left:right]
                    # Upscale small temple badges (~9 px tall) so Tesseract reads all five rows reliably.
                    scaled=cv2.resize(crop,None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
                    for item in read_text(scaled):
                        if is_temple_blessing_ocr_line(item.text):
                            lines.append(Line(item.text,(left+item.x*(right-left))/W,
                                (upper+item.y*(bottom-upper))/H,item.w*(right-left)/W,item.h*(bottom-upper)/H))
                blessing=inspect_regular_blessings(Screen(lines))
                if blessing["confirmed"]:
                    desc+=" | 5/5 blessings regulares"
                else:
                    desc+=f" | blessings regulares {blessing['count']}/5"
        else:
            footer=near("sorc_footer",anchor,-262,612,brightness=94)
            if not footer:
                # The name preceding the class may have a different width.
                x,y=anchor[:2]
                if x>=310 and y+637<=H:
                    footer=locate("sorc_footer",((x-310)/W,(y+605)/H,(x-115)/W,(y+637)/H),94,.80)
            footer_text=None
            if footer:
                add("(Sorcerer)",footer)
                footer_text="Sorcerer"
            else:
                # Multi-vocation fallback: read only the active footer strip inside the hunts dialog.
                ax,ay=anchor[:2]
                f_left=max(0,ax-350); f_right=min(W,ax-30)
                f_top=max(0,ay+595); f_bot=min(H,ay+645)
                if f_right>f_left and f_bot>f_top:
                    f_scaled=cv2.resize(image[f_top:f_bot,f_left:f_right],None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
                    for item in read_text(f_scaled):
                        if _FOOTER_VOCATION_RE.search(norm(item.text)):
                            footer_text=item.text.strip()
                            lines.append(Line(footer_text,(f_left+item.x*(f_right-f_left))/W,
                                (f_top+item.y*(f_bot-f_top))/H,item.w*(f_right-f_left)/W,item.h*(f_bot-f_top)/H))
                            break
            add("Master Sorcerer",near("list_ms",anchor,-449,63,brightness=95))
            add("Rookgaard",near("rook_detail",anchor,98,163))
            row=near("rook_row",anchor,-305,118,brightness=127,threshold=.73)
            if row:
                marks.append(row)
                x,y,w,h,_=row
                lines.append(Line("Lista Rookgaard",x/W,y/H,w/W,h/H))
            add("Comecar Cacada",hits[1])
            desc=f"Vocacao confirmada no rodape ({footer_text})" if footer_text else "Vocacao nao confirmada no rodape"
            if live:
                # Read ONLY the two small hunt dialog regions (list + detail title), never full-screen 1920x889.
                x,y=anchor[:2]
                regions=(
                    (max(0,x-316),max(0,y+100),min(W,x-30),min(H,y+595),1.5),
                    (max(0,x+88),max(0,y+144),min(W,x+370),min(H,y+194),2.0),
                )
                for rx0,ry0,rx1,ry1,scale in regions:
                    if rx1<=rx0 or ry1<=ry0: continue
                    crop=image[ry0:ry1,rx0:rx1]
                    if scale!=1.0:
                        crop=cv2.resize(crop,None,fx=scale,fy=scale,interpolation=cv2.INTER_CUBIC)
                    for item in read_text(crop):
                        if "sorcerer" not in item.text.lower():
                            lines.append(Line(
                                item.text,
                                (rx0+item.x*(rx1-rx0))/W,
                                (ry0+item.y*(ry1-ry0))/H,
                                item.w*(rx1-rx0)/W,
                                item.h*(ry1-ry0)/H,
                            ))
        return Frame(state,lines,"visual | "+desc,tuple(marks))
    # Side menu is fixed in pixels at 100% zoom. Do not infer height from width.
    menu=pair("templo",(0,.04,.21,.56),"entrar",(.50,.80,1,1))
    if menu:
        lines=[Line(t,x/W,y/H,w/W,h/H) for t,(x,y,w,h,_) in zip(("Templo","Entrar no Jogo"),menu)]
        return Frame(State.MAIN,lines,"visual | Templo + Entrar no Jogo",menu)
    top=(.34,0,.66,.45)
    for state,first,box,second,box2 in (
        (State.TEMPLE,"temple_title",top,"temple_tab",(.14,.03,.54,.51)),
        (State.DEATH,"death",top,"again",(.12,.55,.52,1)),
        (State.WIN,"win",top,"again",(.12,.55,.52,1)),
        (State.LEVEL,"level_title",top,"choice",(.20,.3,.80,.85)),
        (State.HUNTS,"port",top,"start",(.44,.55,.98,1)),
        (State.HUNT,"hunt_bar",(0,0,.2,.55),"pause",(.77,.01,1,.63))):
        hits=pair(first,box,second,box2)
        if hits:
            if state in (State.TEMPLE, State.HUNTS): return read_dialog(state,hits)
            if state==State.LEVEL:
                # Check the small box and its framed OK button relative to text,
                # so a longer card description cannot shift the click elsewhere.
                choice=hits[1]
                x,y=choice[:2]
                ok=near("level_ok",choice,278,33,tolerance=16,brightness=125,threshold=.68)
                if not ok and x+360<=W and y+75<=H:
                    ok=locate("level_ok",(x/W,(y+12)/H,min(W,x+360)/W,min(H,y+75)/H),brightness=125,threshold=.68)
                lines=[]
                desc="visual | verificar selecao"
                if x>=16 and y+13<H and ok:
                    cx,cy=x-9,y+8
                    inside=gray[cy-4:cy+4,cx-4:cx+4]
                    patch=image[max(0,ok[1]-1):min(H,ok[1]+16),max(0,ok[0]-12):min(W,ok[0]+34)].astype(np.int16)
                    gold=(patch[:,:,0]>92)&(patch[:,:,1]>70)&(patch[:,:,0]>patch[:,:,2]+40)
                    if gold.size and gold.mean()>.40:
                        bright=int(np.count_nonzero(inside>148))
                        if bright>=4:
                            lines=[Line("auto marcada",cx/W,cy/H), Line("OK",ok[0]/W,ok[1]/H,ok[2]/W,ok[3]/H)]
                            desc="visual | auto marcada"
                        elif bright==0 and float(np.mean(inside))<95:
                            lines=[Line("auto livre",cx/W,cy/H)]
                            desc="visual | auto desmarcada"
                return Frame(state,lines,desc,hits+((ok,) if ok else ()))
            if state in (State.WIN, State.DEATH):
                again=hits[1]
                ax,ay,aw,ah,_=again
                lines=[Line("Cacar de Novo",ax/W,ay/H,aw/W,ah/H)]
                marks=list(hits)
                ok=None
                if ax+260<W and ay>=15 and ay+ah+20<=H:
                    ok=locate("level_ok",(min(W-1,ax+260)/W,max(0,ay-15)/H,min(W,ax+580)/W,min(H,ay+ah+20)/H),brightness=120,threshold=.65)
                if ok:
                    marks.append(ok)
                    lines.append(Line("OK",ok[0]/W,ok[1]/H,ok[2]/W,ok[3]/H))
                else:
                    # Fallback OCR only on the small bottom-right button area for OK
                    bx0,by0=max(0,ax+260),max(0,ay-12)
                    bx1,by1=min(W,ax+580),min(H,ay+ah+18)
                    if bx1>bx0 and by1>by0:
                        scaled=cv2.resize(image[by0:by1,bx0:bx1],None,fx=2,fy=2,interpolation=cv2.INTER_CUBIC)
                        for item in read_text(scaled):
                            if norm(item.text)=="ok":
                                lines.append(Line("OK",(bx0+item.x*(bx1-bx0))/W,(by0+item.y*(by1-by0))/H,
                                    item.w*(bx1-bx0)/W,item.h*(by1-by0)/H))
                                break
                return Frame(state,lines,"visual | "+state.value,tuple(marks))
            if not live or state==State.HUNT: return Frame(state,source="visual",hits=hits)
            # A positive visual screen identification never proves protection,
            # vocation, or the selected hunt. Keep controller checks separate.
            data=read_text(image)
            if Screen(data).state()!=state:
                return Frame(State.UNKNOWN,source="visual e OCR divergiram | "+state.value)
            return Frame(state,data,"visual + OCR",hits)
    # Fallback OCR only on the central modal region (avoids choking CPU on full-screen town maps).
    mx0, my0 = int(W * .28), int(H * .16)
    mx1, my1 = int(W * .72), int(H * .88)
    raw = read_text(image[my0:my1, mx0:mx1]) if (mx1 > mx0 and my1 > my0) else []
    data = [
        Line(l.text, (mx0 + l.x * (mx1 - mx0)) / W, (my0 + l.y * (my1 - my0)) / H,
             l.w * (mx1 - mx0) / W, l.h * (my1 - my0) / H)
        for l in raw
    ]
    state=Screen(data).state()
    if state in (State.TEMPLE,State.HUNTS,State.HUNT,State.LEVEL): return Frame(State.UNKNOWN,source="Janela sem confirmacao visual")
    if state==State.MAIN:
        return Frame(State.UNKNOWN,source="menu sem os dois botoes visiveis")
    return Frame(state,data,"OCR")
