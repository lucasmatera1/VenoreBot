"""Visual heuristics: calibration is required with real game frames."""
import os
from pathlib import Path
import cv2
import numpy as np
from core import Line, Object

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
_ALLY_TEMPLATES = None


def _load_ally_templates():
    global _ALLY_TEMPLATES
    if _ALLY_TEMPLATES is not None:
        return _ALLY_TEMPLATES
    tdir = Path(__file__).resolve().parent / "templates"
    loaded = {}
    for name in ("paladin", "druid", "bear"):
        p = tdir / f"ally_{name}.png"
        if p.is_file():
            img = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
            if img is not None and img.size:
                loaded[name] = img
    _ALLY_TEMPLATES = loaded
    return _ALLY_TEMPLATES


def _has_boss_bar(field):
    """Fast check for the wide crimson Boss HP bar near top-center (986x724 reference)."""
    h, w = field.shape[:2]
    roi = field[int(h * 0.04):int(h * 0.12), int(w * 0.28):int(w * 0.72)]
    if roi.size == 0:
        return False
    r, g, b = roi[:, :, 0].astype(np.int16), roi[:, :, 1].astype(np.int16), roi[:, :, 2].astype(np.int16)
    red_bar = (r >= 155) & (g <= 95) & (b <= 95) & ((r - g) >= 70)
    return bool(red_bar.size and int(np.max(np.sum(red_bar, axis=1))) >= 90)


def _match_ally_name(field, x, y, *, allow_bear=False):
    """Match 0.05ms bitmap nameplate glyphs directly above an HP bar for Boss Arena NPC allies."""
    tmpls = _load_ally_templates()
    if not tmpls or y < 16:
        return None
    h, w = field.shape[:2]
    roi = field[max(0, y - 16):max(0, y - 2), max(0, x - 6):min(w, x + 60)]
    if roi.shape[0] < 10 or roi.shape[1] < 32:
        return None
    r, g, b = roi[:, :, 0].astype(np.int16), roi[:, :, 1].astype(np.int16), roi[:, :, 2].astype(np.int16)
    txt = (
        ((g > 105) & (g > r + 35) & (g > b + 35))
        | ((r > 135) & (g > 120) & (b < 55))
        | ((r > 145) & (g < 55) & (b < 55))
    )
    mask = txt.astype(np.uint8) * 255
    if cv2.countNonZero(mask) < 40:
        return None
    keys = ("paladin", "druid", "bear") if allow_bear else ("paladin", "druid")
    for k in keys:
        t = tmpls.get(k)
        if t is None or mask.shape[0] < t.shape[0] or mask.shape[1] < t.shape[1]:
            continue
        score = float(cv2.matchTemplate(mask, t, cv2.TM_CCOEFF_NORMED).max())
        if score >= 0.64:
            return k
    return None


def _detect_universal_sqm_grids(field):
    """Half-res SIMD 5-family universal Boss SQM telegraph detector (~12ms, 0 terrain FPs).

    Covers Orange/Peach (fire/snow), Blue/Ice (frost), Green/Poison (earth/grass),
    Purple/Violet (death/energy), and Red/Crimson (lava/demon) SQM telegraph grids.
    """
    h, w = field.shape[:2]
    sw, sh = max(1, w // 2), max(1, h // 2)
    small_rgb = cv2.resize(field, (sw, sh), interpolation=cv2.INTER_AREA)
    tile = 32.0 * (sw / 493.0)
    k_len = max(11, int(round(tile * 0.48)))
    hk = cv2.getStructuringElement(cv2.MORPH_RECT, (k_len, 1))
    vk = cv2.getStructuringElement(cv2.MORPH_RECT, (1, k_len))
    top_cut = int(round(31 * (sh / 362.0)))

    r, g, b = cv2.split(small_rgb)
    r_b = cv2.subtract(r, b)
    r_g = cv2.subtract(r, g)
    g_b = cv2.subtract(g, b)
    b_r = cv2.subtract(b, r)
    b_g = cv2.subtract(b, g)
    g_r = cv2.subtract(g, r)

    def _max3_diff(a, c):
        d0, d1, d2 = cv2.split(cv2.absdiff(a, c))
        return cv2.max(cv2.max(d0, d1), d2)

    h_ridge = np.zeros((sh, sw), dtype=np.uint8)
    dh = cv2.max(_max3_diff(small_rgb[2:-2], small_rgb[:-4]), _max3_diff(small_rgb[2:-2], small_rgb[4:]))
    h_ridge[2:-2] = cv2.threshold(dh, 13, 255, cv2.THRESH_BINARY)[1]
    v_ridge = np.zeros((sh, sw), dtype=np.uint8)
    dv = cv2.max(_max3_diff(small_rgb[:, 2:-2], small_rgb[:, :-4]), _max3_diff(small_rgb[:, 2:-2], small_rgb[:, 4:]))
    v_ridge[:, 2:-2] = cv2.threshold(dv, 13, 255, cv2.THRESH_BINARY)[1]

    # 5 telegraph border color families with floor-hue exclusions (no yellow sand, no ocean water, no plain grass).
    families = (
        # Orange / peach (works on snow & grass; r_g >= g_b rejects yellow beach sand)
        ((r >= 165) & (r_b >= 34) & (r_g >= 14) & (r_g >= g_b) & (g <= 212)).astype(np.uint8) * 255,
        # Red / crimson fire/lava AoE
        ((r >= 185) & (r_g >= 65) & (r_b >= 75) & (g <= 125)).astype(np.uint8) * 255,
        # Blue / ice / cyan (r >= 100 & g >= 160 & b >= 195 strictly rejects dark ocean water ponds)
        ((b >= 195) & (g >= 160) & (b_r >= 40) & (r >= 100)).astype(np.uint8) * 255,
        # Green / poison (g_r >= 36 strictly rejects jungle/rook grass where g_r <= 24)
        ((g >= 142) & (g_r >= 36) & (g_b >= 45)).astype(np.uint8) * 255,
        # Purple / death / energy
        ((b >= 125) & (r >= 85) & (b_g >= 50) & (r_g >= 22)).astype(np.uint8) * 255,
    )

    pts = []
    q_w, q_h = max(1, sw // 2), max(1, sh // 2)
    qk = max(9, int(round((tile / 2.0) * 1.18)) | 1)
    q_kern = np.ones((qk, qk), np.uint8)
    d2 = np.ones((2, 2), np.uint8)
    d5 = np.ones((5, 5), np.uint8)

    for fam in families:
        if cv2.countNonZero(fam) < 40:
            continue
        hm = cv2.bitwise_and(fam, h_ridge)
        vm = cv2.bitwise_and(fam, v_ridge)
        hm[:top_cut, :] = 0
        vm[:top_cut, :] = 0
        h_lines = cv2.morphologyEx(cv2.dilate(hm, d2), cv2.MORPH_OPEN, hk)
        v_lines = cv2.morphologyEx(cv2.dilate(vm, d2), cv2.MORPH_OPEN, vk)
        if cv2.countNonZero(h_lines) < 16 or cv2.countNonZero(v_lines) < 16:
            continue
        corners = cv2.bitwise_and(cv2.dilate(h_lines, d5), cv2.dilate(v_lines, d5))
        if cv2.countNonZero(corners) < 6:
            continue
        comb = cv2.bitwise_or(h_lines, v_lines)
        q_comb = (cv2.resize(comb, (q_w, q_h), interpolation=cv2.INTER_AREA) > 0).astype(np.uint8) * 255
        filled_q = cv2.morphologyEx(q_comb, cv2.MORPH_CLOSE, q_kern)
        filled = cv2.resize(filled_q, (sw, sh), interpolation=cv2.INTER_NEAREST)
        n, lab, st, _ = cv2.connectedComponentsWithStats(filled, 8)
        for i in range(1, n):
            x, y, bw, bh, area = st[i]
            if bw < tile * 0.80 or bh < tile * 0.80 or area < tile * tile * 0.65:
                continue
            comp = (lab[y:y + bh, x:x + bw] == i).astype(np.uint8) * 255
            cn, _, _, _ = cv2.connectedComponentsWithStats(cv2.bitwise_and(corners[y:y + bh, x:x + bw], comp), 8)
            if cn - 1 < 2:
                continue
            nx = max(1, round(bw / tile))
            ny = max(1, round(bh / tile))
            cw, ch = bw / nx, bh / ny
            for iy in range(ny):
                for ix in range(nx):
                    x0c, y0c = int(x + ix * cw), int(y + iy * ch)
                    x1c, y1c = min(sw, int(x + (ix + 1) * cw)), min(sh, int(y + (iy + 1) * ch))
                    if x1c - x0c < tile * 0.45 or y1c - y0c < tile * 0.45:
                        continue
                    border_px = cv2.countNonZero(comb[max(0, y0c - 2):min(sh, y1c + 2), max(0, x0c - 2):min(sw, x1c + 2)])
                    if border_px >= max(16, int(tile * 0.65)):
                        cx = int(round((x0c + x1c) * (w / (2.0 * sw))))
                        cy = int(round((y0c + y1c) * (h / (2.0 * sh))))
                        if not any(abs(cx - a) < tile * 1.1 and abs(cy - b) < tile * 1.1 for a, b in pts):
                            pts.append((cx, cy))
    return pts

def local_tessdata_dir():
    """Return local VenoreBot/tessdata path if por.traineddata is bundled/downloaded there."""
    d = Path(__file__).resolve().parent / "tessdata"
    return str(d) if (d / "por.traineddata").is_file() else None


def ocr(image):
    import pytesseract
    from pytesseract import Output
    h,w=image.shape[:2]
    gray=cv2.cvtColor(image,cv2.COLOR_RGB2GRAY)
    # Sparse text works better for a desktop with many panels; hard timeout prevents CPU lockups.
    cfg_str="--psm 11"
    local_td=local_tessdata_dir()
    if local_td:
        cfg_str=f'--psm 11 --tessdata-dir "{local_td}"'
    try:
        data=pytesseract.image_to_data(gray,lang="por",config=cfg_str,output_type=Output.DICT,timeout=4)
    except RuntimeError:
        return []
    groups={}
    for i,t in enumerate(data["text"]):
        if not t.strip(): continue
        try:
            if float(data["conf"][i])<25: continue
        except ValueError: continue
        key=(data["block_num"][i],data["par_num"][i],data["line_num"][i])
        x,y,ww,hh=(data[k][i] for k in ("left","top","width","height"))
        groups.setdefault(key,[]).append((t,x,y,ww,hh))
    result=[]
    for words in groups.values():
        x=min(v[1] for v in words); y=min(v[2] for v in words)
        r=max(v[1]+v[3] for v in words); b=max(v[2]+v[4] for v in words)
        result.append(Line(" ".join(v[0] for v in words),x/w,y/h,(r-x)/w,(b-y)/h))
    return result

def components(mask):
    n,_,stats,centroids=cv2.connectedComponentsWithStats(mask)
    for i in range(1,n):
        x,y,w,h,a=stats[i]; cx,cy=centroids[i]
        yield x,y,w,h,a,cx,cy

def bands(mask,minimum):
    changes=np.flatnonzero(np.diff(np.r_[False,mask,False])).reshape(-1,2)
    return [(int(x),int(y)) for x,y in changes if y-x>=minimum]

def campo(image):
    """Return the inner map only when both vertical gutters agree."""
    h,w=image.shape[:2]
    if w<700 or h<450: return None
    black=cv2.inRange(image,(0,0,0),(5,5,5))
    strips=bands(cv2.reduce(black,0,cv2.REDUCE_AVG,dtype=cv2.CV_32F).ravel()>102,22)
    valid=[]
    for (a,b),(c,d) in zip(strips,strips[1:]):
        if not (b<w*.35 and c>w*.65 and c-b>=600 and abs(b+c-w)<46): continue
        # Require continuous black gutters on both sides of the same map.
        ls=cv2.reduce(black[:,a:b],1,cv2.REDUCE_AVG,dtype=cv2.CV_32F).ravel()
        rs=cv2.reduce(black[:,c:d],1,cv2.REDUCE_AVG,dtype=cv2.CV_32F).ravel()
        rows=(ls>138)&(rs>138)
        for top,end in bands(rows,440):
            if not 1.328<(c-b)/(end-top)<1.396: continue
            if np.mean(black[top:end:6,b:c:6])>60: continue
            valid.append((b,top,c,end))
    return valid[0] if len(valid)==1 else None

def field_from_file(image):
    rect=campo(image)
    if rect:
        a,b,c,d=rect
        return image[b:d,a:c]
    h,w=image.shape[:2]
    if h>=440 and 1.328<w/h<1.396: return image
    raise ValueError("Limites do mapa não confirmados. Confira zoom e bordas.")

REFERENCE_SIZE=(986,724)

def scan(field):
    """Normalize observed map scale, without inventing player coordinates."""
    h,w=field.shape[:2]
    if not (500<=w<=2400 and h>=360 and 1.328<w/h<1.396):
        return None,[]
    if (w,h)==REFERENCE_SIZE:
        return _scan_reference(field)
    # Area sampling preserves thin borders when reducing; linear sampling
    # avoids nearest-neighbour phase loss when enlarging a smaller capture.
    interpolation=cv2.INTER_AREA if w>REFERENCE_SIZE[0] else cv2.INTER_LINEAR
    normalized=cv2.resize(field,REFERENCE_SIZE,interpolation=interpolation)
    player,marks=_scan_reference(normalized,border_limit=165)
    sx,sy=w/REFERENCE_SIZE[0],h/REFERENCE_SIZE[1]
    scaled=[(kind,min(w-1,round(x*sx)),min(h-1,round(y*sy))) for kind,x,y in marks]
    actual=next(((x,y) for kind,x,y in scaled if kind=="player"),None)
    return actual,scaled

def _scan_reference(field,border_limit=90):
    h,w=field.shape[:2]
    mx,my=w/2,h/2
    # Mana strip immediately below the player health strip.
    # Supports normal blue mana, paralysis rune tint, pink/purple spell rings overlapping the bar,
    # nearly-empty mana (1-2px blue sliver), and merges fragments split by floating digits.
    mana=cv2.inRange(field,(45,58,215),(96,120,255))
    raw_mana=[]
    for x,y,bw,bh,area,_,_ in components(mana):
        if 1<=bw<=56 and 3<=bh<=8 and area>=.60*bw*bh and y>=9:
            if abs(x+27-mx)<=115 and abs(y+43-my)<=115:
                raw_mana.append([int(x),int(y),int(x+bw),int(y+bh),int(area)])
    raw_mana.sort(key=lambda c:(c[1],c[0]))
    merged_mana=[]
    for c in raw_mana:
        if merged_mana and abs(c[1]-merged_mana[-1][1])<=2 and c[0]-merged_mana[-1][2]<=26 and (c[2]-merged_mana[-1][0])<=58:
            m=merged_mana[-1]
            m[1]=min(m[1],c[1]); m[2]=max(m[2],c[2]); m[3]=max(m[3],c[3]); m[4]+=c[4]
        else:
            merged_mana.append(c)
    players=[]
    for x,y,x1,y1,area in merged_mana:
        bw,bh=x1-x,y1-y
        if not (1<=bw<=58 and 3<=bh<=8 and area>=.45*bw*bh): continue
        if abs(x+27-mx)>100 or abs(y+43-my)>112 or y<9: continue
        top=field[max(0,y-3):y,x:x+min(max(bw,14),40)]
        # Scaling can duplicate a row or blend the border into the bar.
        if top.size==0 or np.max(np.mean(np.max(top,axis=2)<border_limit,axis=1))<.55: continue
        # Mana alone can match an orb or effect. Require the paired HP strip
        # and a visible sprite below it (supports any vocation outfit, boss SQM tint, and paralysis tint).
        hp=field[max(0,y-10):y-1,x:min(w,x+54)].astype(np.int16)
        hp_color=((hp[:,:,1]>100)&(hp[:,:,1]>hp[:,:,0]+65)&(hp[:,:,1]>hp[:,:,2]+65)) | \
                 ((hp[:,:,0]>120)&(hp[:,:,2]<45))
        sprite=field[y+8:min(h,y+78),max(0,x-14):min(w,x+69)].astype(np.int16)
        smax=np.max(sprite,axis=2)
        white=(np.min(sprite,axis=2)>185)&(np.ptp(sprite,axis=2)<40)
        has_sprite=(np.count_nonzero(white)>=18) or (np.count_nonzero(smax>155)>=35 and np.count_nonzero((smax>0)&(smax<65))>=40)
        if np.count_nonzero(hp_color)<4 or not has_sprite: continue
        players.append((int(x+27),int(y+43)))
    # Zero-mana fallback: when Magic Shield breaks and mana hits 0% (all-black mana bar),
    # lock onto the center-camera player via HP bar + empty dark mana bar directly beneath it.
    if not players:
        hp_center=cv2.inRange(field,(0,100,0),(15,235,15))
        for low,hi in [((123,112,0),(224,224,15)),((147,0,0),(255,30,30))]:
            hp_center=cv2.bitwise_or(hp_center,cv2.inRange(field,low,hi))
        for x,y,bw,bh,area,_,_ in components(hp_center):
            if not (4<=bw<=56 and 4<=bh<=7 and area>=.60*bw*bh and y>=6 and y+bh+10<h): continue
            cx,cy=int(x+27),int(y+48)
            if abs(cx-mx)>75 or abs(cy-my)>85: continue
            # Player ALWAYS has a 52px-wide dark mana strip directly below the HP bar; enemies have open terrain there.
            mstrip=field[y+bh+1:y+bh+7,x:min(w,x+52)]
            if mstrip.shape[1]<44 or float(np.mean(np.max(mstrip,axis=2)<48))<0.78: continue
            sprite=field[y+14:min(h,y+84),max(0,x-14):min(w,x+69)].astype(np.int16)
            smax=np.max(sprite,axis=2)
            white=(np.min(sprite,axis=2)>185)&(np.ptp(sprite,axis=2)<40)
            if np.count_nonzero(white)>=14 or (np.count_nonzero(smax>155)>=35 and np.count_nonzero((smax>0)&(smax<65))>=40):
                players.append((cx,cy))
    # Critical low-HP + 0%-mana fallback: both stacked bars are empty black (52-62px x 8-15px) right at camera center.
    if not players:
        pure_black=cv2.inRange(field,(0,0,0),(22,22,22))
        for x,y,bw,bh,area,_,_ in components(pure_black):
            if not (48<=bw<=64 and 8<=bh<=16 and area>=.78*bw*bh and y>=12 and y+bh+70<h): continue
            cx,cy=int(x+bw/2),int(y+bh+35)
            if abs(cx-mx)>70 or abs(cy-my)>80: continue
            sprite=field[y+bh+2:min(h,y+bh+72),max(0,x-14):min(w,x+bw+14)].astype(np.int16)
            white=(np.min(sprite,axis=2)>185)&(np.ptp(sprite,axis=2)<40)
            if np.count_nonzero(white)>=18:
                players.append((cx,cy))
    # In multi-player Party hunts, multiple blue mana bars can appear near the center.
    # Always lock onto the candidate closest to exact camera center (your own character)
    # and mark all other players on screen as 'ally' so party cohesion tracks them cleanly.
    player=None
    if len(players)==1:
        player=players[0]
    elif len(players)>1:
        players.sort(key=lambda pt:(pt[0]-mx)**2+(pt[1]-my)**2)
        if abs(players[0][0]-mx)<=48 and abs(players[0][1]-my)<=52:
            player=players[0]
    marks=[]
    if player: marks.append(("player",*player))
    # Detect other human Party teammates anywhere on the playfield (paired HP + blue mana bar).
    if player:
        for x,y,bw,bh,area,_,_ in components(mana):
            if not (4<=bw<=56 and 3<=bh<=8 and area>=.55*bw*bh and y>=9): continue
            ax,ay=int(x+27),int(y+43)
            if abs(ax-player[0])<22 and abs(ay-player[1])<26: continue
            hp=field[max(0,y-10):y-1,x:min(w,x+54)].astype(np.int16)
            hp_color=((hp[:,:,1]>100)&(hp[:,:,1]>hp[:,:,0]+65)&(hp[:,:,1]>hp[:,:,2]+65)) | \
                     ((hp[:,:,0]>120)&(hp[:,:,2]<45))
            if np.count_nonzero(hp_color)<4: continue
            if any(k=="ally" and abs(ax-xx)<24 and abs(ay-yy)<28 for k,xx,yy in marks): continue
            marks.append(("ally",ax,ay))
    # Health strips. Track depleted bars by their left edge, not by their
    # shrinking centre. Reject the player's double strip, floating text, and Boss Arena NPC allies.
    # Allow 1-2px border shift and bilinear blending when normalizing non-986x724 captures.
    eb_limit=43 if border_limit<=90 else 125
    boss_bar_present=_has_boss_bar(field)
    health=cv2.inRange(field,(0,100,0),(15,235,15))
    for low,hi in [((123,112,0),(224,224,15)),((147,0,0),(255,18,18))]:
        health=cv2.bitwise_or(health,cv2.inRange(field,low,hi))
    raw_bars=[]
    for x,y,bw,bh,area,_,_ in components(health):
        if not (4<=bw<=56 and 5<=bh<=7 and area>=.66*bw*bh and y>=1 and y+bh<h): continue
        # Clip only where the actual rendered map ends. Text fragments near
        # a name also have green pixels but not the bar's black horizontal borders.
        end=min(w,x+53) if x>1 else x+bw
        if end-x<9: continue
        top_band=field[max(0,y-2):y,x:end] if border_limit>90 else field[y-1:y,x:end]
        bot_band=field[y+bh:min(h,y+bh+2),x:end] if border_limit>90 else field[y+bh:y+bh+1,x:end]
        if top_band.size==0 or float(np.max(np.mean(np.max(top_band,axis=2)<eb_limit,axis=1)))<.72: continue
        if bot_band.size==0 or float(np.max(np.mean(np.max(bot_band,axis=2)<eb_limit,axis=1)))<.60: continue
        if bw<46 and x+bw+2<end and np.mean(np.max(field[y:y+bh,x+bw+1:end],axis=2)<max(40,eb_limit-25))<.65: continue
        if np.count_nonzero(mana[y+bh+1:y+bh+8,x:x+54])>=10: continue
        cx=int(min(w-1,x+27) if x>1 else max(0,x+bw-27))
        cy=int(min(h-1,y+48))
        if player and abs(player[0]-cx)<18 and abs(player[1]-cy)<21: continue
        raw_bars.append((int(x),int(y),cx,cy))
    # First detect Paladin/Druid allies; if any ally or a Boss bar is active, also ignore Druid's Bear summon.
    ally_hits={}
    has_npc_party=boss_bar_present
    for idx,(bx,by,cx,cy) in enumerate(raw_bars):
        ally=_match_ally_name(field,bx,by,allow_bear=False)
        if ally:
            ally_hits[idx]=ally
            has_npc_party=True
    for idx,(bx,by,cx,cy) in enumerate(raw_bars):
        if idx in ally_hits: continue
        if has_npc_party and _match_ally_name(field,bx,by,allow_bear=True)=="bear":
            continue
        if any(k=="enemy" and abs(cx-xx)<18 and abs(cy-yy)<18 for k,xx,yy in marks):
            continue
        marks.append(("enemy",cx,cy))
    # Look for a bright centre, a coloured interior and an outer dark ring.
    # White pixels in the player's outline alone are insufficient.
    enemy_pts=[(xx,yy) for k,xx,yy in marks if k=="enemy"]
    for kind,low,high,rim1,rim2,min_core,min_rim in [
        ("blue",(76,140,240),(133,211,255),(11,30,67),(34,59,113),3,18),
        ("green",(76,242,87),(133,255,150),(10,56,14),(37,87,43),3,18),
        ("red",(220,45,45),(255,130,130),(65,8,8),(155,42,42),3,24)]:
        seed=cv2.inRange(field,low,high)
        rim=cv2.inRange(field,rim1,rim2)
        points=[]
        for x,y,bw,bh,area,cx,cy in components(seed):
            if area<6 or bw>16 or bh>16: continue
            px,py=int(cx+2),int(cy+2)
            if not (7<=px<w-7 and 7<=py<h-7): continue
            if player and abs(px-player[0])<22 and abs(py-player[1])<26: continue
            if abs(px-mx)<185 and py<39: continue
            if kind=="red":
                if abs(px-mx)<235 and py<74: continue
                if any(abs(px-ex)<34 and abs(py-ey)<42 for ex,ey in enemy_pts): continue
            patch=field[py-9 if py>=9 else 0:py+10,max(0,px-9):px+10]
            core_thr=218 if kind=="red" else 204
            if np.count_nonzero(np.min(patch,axis=2)>core_thr)<min_core: continue
            if kind=="red":
                # Real red XP orbs have a compact dark circular border; blood splatters and damage numbers do not.
                if np.count_nonzero(np.max(patch,axis=2)<55)<14: continue
            r=rim[max(0,py-10):py+11,max(0,px-10):px+11]
            if np.count_nonzero(r)<min_rim: continue
            if any((px-a)**2+(py-b)**2<100 for a,b in points): continue
            points.append((px,py))
            marks.append((kind,px,py))
    # Detect Boss SQM telegraph grids BEFORE chests so translucent orange grids never trigger false chests.
    danger_pts=[]
    sqm_pts=_detect_universal_sqm_grids(field)
    for cx,cy in sqm_pts:
        danger_pts.append((cx,cy))
        marks.append(("danger",cx,cy))
    # Both chest variants share a dark frame with a centred bright lock.
    def _near_player(cx,cy):
        return bool(player and abs(cx-player[0])<34 and abs(cy-player[1])<42)
    def _near_enemy(cx,cy):
        return any(k=="enemy" and abs(cx-xx)<42 and abs(cy-yy)<48 for k,xx,yy in marks)
    def _in_sqm_grid(cx,cy):
        return any(abs(cx-dx)<40 and abs(cy-dy)<40 for dx,dy in sqm_pts)
    def _gold_px(patch):
        if patch.size==0: return 0
        r,g,b=patch[:,:,0].astype(np.int16),patch[:,:,1].astype(np.int16),patch[:,:,2].astype(np.int16)
        return int(np.count_nonzero((r>=190)&(g>=135)&(b<=115)&((r-b)>=90)))
    border=cv2.inRange(field,(18,14,10),(26,22,18))
    for x,y,bw,bh,area,cx,cy in components(border):
        if not (52<=bw<=66 and 40<=bh<=56 and area>=530): continue
        cx,cy=int(x+bw/2),int(y+bh/2)
        if _near_player(cx,cy) or _in_sqm_grid(cx,cy): continue
        patch=field[y:y+bh,x:x+bw]
        intense=cv2.inRange(patch,(120,76,25),(230,174,60))
        if np.count_nonzero(intense)<830: continue
        lock=patch[bh//2-4:bh//2+9,bw//2-7:bw//2+7]
        if np.count_nonzero(cv2.inRange(lock,(219,175,38),(255,255,255)))>=22:
            marks.append(("chest",cx,cy))
    # Off-screen chest indicators pinned to the playfield borders (brown/gold chest + pointer arrow)
    # and framed wooden chests on any terrain (including brown cobblestone), excluding pale desert boulders.
    hsv=cv2.cvtColor(field,cv2.COLOR_RGB2HSV)
    wood_full=cv2.inRange(hsv,(10,115,75),(25,255,240))
    dark_border=cv2.dilate(cv2.inRange(field,(0,0,0),(45,40,35)),np.ones((3,3),np.uint8))
    for x,y,bw,bh,area,_,_ in components(dark_border):
        if not (44<=bw<=76 and 30<=bh<=56 and bw>=bh*1.12 and area>=240): continue
        if np.count_nonzero(wood_full[y:y+bh,x:x+bw])<650: continue
        lock=field[y+bh//4:y+3*bh//4,x+bw//4:x+3*bw//4]
        if _gold_px(lock)<16: continue
        dm=np.max(field[y:y+bh,x:x+bw],axis=2)<48
        if int(np.max(np.sum(dm,axis=1)))<int(bw*0.65): continue
        cx,cy=int(x+bw/2),int(y+bh/2)
        if _near_player(cx,cy) or _near_enemy(cx,cy) or _in_sqm_grid(cx,cy): continue
        if any(k=="chest" and abs(cx-xx)<45 and abs(cy-yy)<45 for k,xx,yy in marks): continue
        marks.append(("chest",cx,cy))
    # Chests partially covered by gold coins or XP orbs still keep saturated wood, gold pixels, and a horizontal black seam.
    wood_closed=cv2.morphologyEx(cv2.inRange(hsv,(10,120,85),(26,255,245)),cv2.MORPH_CLOSE,np.ones((7,7),np.uint8))
    for x,y,bw,bh,area,_,_ in components(wood_closed):
        if not (38<=bw<=92 and 28<=bh<=66 and bw>=bh*1.05 and area>=950 and area/(bw*bh)>=.45): continue
        if _gold_px(field[y:y+bh,x:x+bw])<22: continue
        patch=field[max(0,y-4):min(h,y+bh+4),max(0,x-4):min(w,x+bw+4)]
        dark_mask=np.max(patch,axis=2)<48
        if np.count_nonzero(dark_mask)<220 or int(np.max(np.sum(dark_mask,axis=1)))<34: continue
        cx,cy=int(x+bw/2),int(y+bh/2)
        if _near_player(cx,cy) or _near_enemy(cx,cy) or _in_sqm_grid(cx,cy): continue
        if any(k=="chest" and abs(cx-xx)<45 and abs(cy-yy)<45 for k,xx,yy in marks): continue
        marks.append(("chest",cx,cy))
    edge=np.zeros((h,w),np.uint8)
    edge[:85,:]=255; edge[h-85:,:]=255; edge[:,:85]=255; edge[:,w-85:]=255
    wood=cv2.bitwise_and(wood_full,edge)
    wood=cv2.morphologyEx(wood,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    for x,y,bw,bh,area,_,_ in components(wood):
        if not (38<=bw<=75 and 26<=bh<=52 and bw>=bh*1.05 and area>=1000 and area/(bw*bh)>=.55): continue
        if _gold_px(field[y:y+bh,x:x+bw])<16: continue
        patch=field[max(0,y-4):min(h,y+bh+4),max(0,x-4):min(w,x+bw+4)]
        if np.count_nonzero(np.max(patch,axis=2)<48)<140: continue
        cx,cy=int(x+bw/2),int(y+bh/2)
        if _near_player(cx,cy) or _near_enemy(cx,cy) or _in_sqm_grid(cx,cy): continue
        if any(k=="chest" and abs(cx-xx)<45 and abs(cy-yy)<45 for k,xx,yy in marks): continue
        marks.append(("chest",cx,cy))
    # Black skull loot bag (Pirate Bag) with golden ground glow halo.
    # Strictly excludes dark mossy beach/seaweed rocks (which have green moss pixels and no bright halo delta).
    bag_dark=cv2.morphologyEx(cv2.inRange(hsv,(0,0,10),(179,52,115)),cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
    for x,y,bw,bh,area,_,_ in components(bag_dark):
        if not (26<=bw<=56 and 26<=bh<=56 and 0.70<=bw/bh<=1.25 and area>=420 and area/(bw*bh)>=.40): continue
        cx,cy=int(x+bw/2),int(y+bh/2)
        if _near_player(cx,cy) or _near_enemy(cx,cy) or _in_sqm_grid(cx,cy): continue
        # Reject mossy/seaweed beach rocks (real Pirate Bag has zero green seaweed pixels).
        sub_ext=field[y:min(h,y+bh+8),max(0,x-4):min(w,x+bw+4)].astype(np.int16)
        green_moss=int(np.count_nonzero((sub_ext[:,:,1]>sub_ext[:,:,0]+14)&(sub_ext[:,:,1]>sub_ext[:,:,2]+14)&(sub_ext[:,:,1]>45)))
        if green_moss>8: continue
        ring=hsv[max(0,y-14):min(h,y+bh+14),max(0,x-14):min(w,x+bw+14)]
        if np.count_nonzero(cv2.inRange(ring,(18,65,110),(38,255,255)))<240: continue
        # Require the golden halo around the bag to be genuinely brighter than the surrounding terrain (blocks yellow sand false hits).
        in_v=hsv[max(0,y-12):min(h,y+bh+12),max(0,x-12):min(w,x+bw+12),2]
        out_v=hsv[max(0,y-32):min(h,y+bh+32),max(0,x-32):min(w,x+bw+32),2]
        in_bright=in_v[in_v>105]
        if in_bright.size<110 or (float(np.mean(in_bright))-float(np.median(out_v)))<12.0: continue
        sub=field[y:y+bh,x:x+bw]
        if np.count_nonzero((np.min(sub,axis=2)>=25)&(np.max(sub,axis=2)<=135)&(np.ptp(sub,axis=2)<32))<200: continue
        if any(k=="chest" and abs(cx-xx)<45 and abs(cy-yy)<45 for k,xx,yy in marks): continue
        marks.append(("chest",cx,cy))
    # Off-screen yellow/gold chest pointer triangle at playfield edges (only used when no visible chest is on screen).
    if not any(k=="chest" for k,_,_ in marks):
        r16,g16,b16=field[:,:,0].astype(np.int16),field[:,:,1].astype(np.int16),field[:,:,2].astype(np.int16)
        tri_edge=np.zeros((h,w),dtype=bool)
        tri_edge[44:h-42,:42]=True; tri_edge[44:h-42,w-42:]=True
        tri_edge[44:86,:]=True; tri_edge[h-42:,:]=True
        # Bright gold-yellow triangle (G >= 165 separates it cleanly from orange elite/boss arrows where G <= 135).
        gold_tri=((r16>=210)&(g16>=165)&(b16<=85)&((r16-b16)>=135)&tri_edge).astype(np.uint8)*255
        for x,y,bw,bh,area,_,_ in components(gold_tri):
            if not (10<=bw<=28 and 10<=bh<=28 and 55<=area<=320 and 0.28<=area/(bw*bh)<=0.58): continue
            pad=field[max(0,y-4):min(h,y+bh+4),max(0,x-4):min(w,x+bw+4)]
            if np.count_nonzero(np.max(pad,axis=2)<42)<40: continue
            cx,cy=int(x+bw/2),int(y+bh/2)
            if _in_sqm_grid(cx,cy): continue
            marks.append(("chest",cx,cy))
            break
    # Enemy projectiles -> kind="danger" (exclude top Boss HP bar HUD zone y<74).
    def _in_boss_hud(px,py):
        return abs(px-mx)<235 and py<74
    # 1. Compact fiery projectiles (Dragon / Fire Elemental / Minotaur Mage / Apprentice Sheng firebolts)
    fire_ring=cv2.inRange(field,(205,30,0),(255,145,35))
    if np.count_nonzero(fire_ring)>=65:
        fire_core=cv2.inRange(field,(235,190,60),(255,255,255))
        fire_m=cv2.morphologyEx(fire_ring,cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
        for x,y,bw,bh,area,cx,cy in components(fire_m):
            if not (12<=bw<=62 and 12<=bh<=62 and 75<=area<=1800) or y<40: continue
            if np.count_nonzero(fire_core[y:y+bh,x:x+bw])<8: continue
            px,py=int(cx),int(cy)
            if _in_boss_hud(px,py): continue
            if player and abs(px-player[0])<20 and abs(py-player[1])<20: continue
            if any(abs(px-a)<28 and abs(py-b)<28 for a,b in danger_pts): continue
            danger_pts.append((px,py))
            marks.append(("danger",px,py))
    # 2. Ice Shard projectiles (The Many 360-degree frost rings: bright cyan/white crystal + navy-blue outline)
    r_ch,g_ch,b_ch=cv2.split(field)
    ice_core=cv2.bitwise_and(cv2.inRange(field,(150,200,220),(255,255,255)),(cv2.subtract(b_ch,r_ch)>=20).astype(np.uint8)*255)
    if cv2.countNonZero(ice_core)>=45:
        for x,y,bw,bh,area,cx,cy in components(ice_core):
            if not (10<=bw<=36 and 10<=bh<=36 and 45<=area<=220) or y<50: continue
            px,py=int(cx),int(cy)
            if _in_boss_hud(px,py): continue
            if player and abs(px-player[0])<22 and abs(py-player[1])<26: continue
            pad=field[max(0,y-4):min(h,y+bh+4),max(0,x-4):min(w,x+bw+4)].astype(np.int16)
            dark_blue=int(np.count_nonzero((pad[:,:,2]>pad[:,:,0]+15)&(pad[:,:,0]<60)&(pad[:,:,1]<100)))
            bright_w=int(np.count_nonzero((pad[:,:,0]>235)&(pad[:,:,1]>235)&(pad[:,:,2]>235)))
            if dark_blue<75 or bright_w<12: continue
            if any(abs(px-a)<28 and abs(py-b)<28 for a,b in danger_pts): continue
            danger_pts.append((px,py))
            marks.append(("danger",px,py))
    # 3. Sudden Death (SD) flying skulls (Arachir / Necro bosses: silver skull + black outline + red eyes)
    cmax=cv2.max(cv2.max(r_ch,g_ch),b_ch)
    cmin=cv2.min(cv2.min(r_ch,g_ch),b_ch)
    silver=((cmin>=165)&(cv2.subtract(cmax,cmin)<=28)).astype(np.uint8)*255
    if cv2.countNonZero(silver)>=35:
        for x,y,bw,bh,area,cx,cy in components(silver):
            if not (7<=bw<=20 and 7<=bh<=20 and 38<=area<=120) or y<65: continue
            px,py=int(cx),int(cy)
            if _in_boss_hud(px,py): continue
            if player and abs(px-player[0])<22 and abs(py-player[1])<26: continue
            pad=field[max(0,y-8):min(h,y+bh+8),max(0,x-8):min(w,x+bw+8)].astype(np.int16)
            black_ring=int(np.count_nonzero((pad[:,:,0]<25)&(pad[:,:,1]<25)&(pad[:,:,2]<25)))
            if black_ring<55: continue
            red_eye=int(np.count_nonzero((pad[:,:,0]>140)&(pad[:,:,1]<70)&(pad[:,:,2]<70)))
            if not (2<=red_eye<=16): continue
            if any(abs(px-a)<28 and abs(py-b)<28 for a,b in danger_pts): continue
            danger_pts.append((px,py))
            marks.append(("danger",px,py))
    # 4. 360-degree elongated spears / arrows (Morik the Gladiator / Orc Spearman / Elf Scout / Amazon)
    # Uses rotated minAreaRect so 45-degree diagonal spears are detected identically to cardinal ones.
    rg=cv2.subtract(field[:,:,0],field[:,:,1])
    shaft=cv2.bitwise_and(cv2.inRange(field,(145,70,35),(235,165,130)),(rg>=42).astype(np.uint8)*255)
    tip=cv2.inRange(hsv,(0,0,185),(179,42,255))
    if np.count_nonzero(shaft)>=25 and np.count_nonzero(tip)>=15:
        spear_m=cv2.morphologyEx(cv2.bitwise_or(shaft,tip),cv2.MORPH_CLOSE,np.ones((5,5),np.uint8))
        cnts,_=cv2.findContours(spear_m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_SIMPLE)
        for cnt in cnts:
            area=cv2.contourArea(cnt)
            if not (65<=area<=950): continue
            (cx,cy),(rw,rh),_=cv2.minAreaRect(cnt)
            long_s,short_s=max(rw,rh),min(rw,rh)
            if not (30<=long_s<=155 and 3.0<=short_s<=22.0) or cy<42 or cy>h-30: continue
            if long_s/max(1.0,short_s)<3.8: continue
            if (area/max(1.0,rw*rh))<0.24: continue
            x,y,bw,bh=cv2.boundingRect(cnt)
            if np.count_nonzero(shaft[y:y+bh,x:x+bw])<32: continue
            # Check tip pixels within a small 10px halo around the shaft bbox (bridges slight tip gaps)
            tx0,ty0=max(0,x-10),max(0,y-10)
            tx1,ty1=min(w,x+bw+10),min(h,y+bh+10)
            if np.count_nonzero(tip[ty0:ty1,tx0:tx1])<12: continue
            px,py=int(cx),int(cy)
            if _in_boss_hud(px,py): continue
            if player and abs(px-player[0])<24 and abs(py-player[1])<28: continue
            if any(abs(px-a)<28 and abs(py-b)<28 for a,b in danger_pts): continue
            danger_pts.append((px,py))
            marks.append(("danger",px,py))
    return player,marks

def measure(field):
    player,marks=scan(field)
    tile=field.shape[1]/15.
    objects=[]
    if player:
        objects=[Object(k,(x-player[0])/tile,(y-player[1])/tile)
                 for k,x,y in marks if k!="player"]
    return objects,marks

def detect(image,cfg):
    rect=campo(image)
    if not rect: return [],[]
    x0,y0,x1,y1=rect
    objects,marks=measure(image[y0:y1,x0:x1])
    return objects,[(k,x+x0,y+y0) for k,x,y in marks]

def resumo(marks,key=None):
    from collections import Counter
    counts=Counter(k for k,_,_ in marks)
    status="OK" if counts["player"] else "?"
    extra=f" | Perigos {counts['danger']}" if counts["danger"] else ""
    red_txt=f" | XP verm {counts['red']}" if counts["red"] else ""
    return (f"Player {status} | Mobs {counts['enemy']} | XP azul {counts['blue']} | "
            f"XP verde {counts['green']}{red_txt} | Baus {counts['chest']}{extra} | Tecla sugerida {(key or '-').upper()}")

def overlay(image,marks,lines,decision,cfg,hits=()):
    f=image.copy(); h,w=f.shape[:2]
    colors={"blue":(60,180,255),"green":(50,255,100),"red":(255,75,75),"enemy":(255,80,70),"chest":(255,204,65),"danger":(255,50,220),"ally":(56,235,205)}
    for kind,x,y in marks:
        if kind=="player":
            cv2.drawMarker(f,(x,y),(255,255,255),cv2.MARKER_CROSS,26,2)
            cv2.rectangle(f,(x-33,y-38),(x+33,y+34),(243,223,255),2)
        elif kind=="ally":
            cv2.drawMarker(f,(x,y),colors[kind],cv2.MARKER_TRIANGLE_UP,22,2)
            cv2.rectangle(f,(x-26,y-30),(x+26,y+30),colors[kind],2)
        elif kind=="danger":
            cv2.drawMarker(f,(x,y),colors[kind],cv2.MARKER_DIAMOND,26,2)
            cv2.rectangle(f,(x-26,y-26),(x+26,y+26),colors[kind],1)
        elif kind in ("enemy","chest"):
            cv2.rectangle(f,(x-28,y-28),(x+28,y+28),colors[kind],2)
        else:
            cv2.circle(f,(x,y),12,colors[kind],2)
    if decision:
        cv2.rectangle(f,(0,0),(min(w,1100),45),(20,20,20),-1)
        cv2.putText(f,decision[:110],(10,29),cv2.FONT_HERSHEY_SIMPLEX,.65,(255,255,255),2)
    for x,y,ww,hh,_ in hits:
        cv2.rectangle(f,(x-3,y-2),(x+ww+3,y+hh+2),(50,255,146),2)
    return f
