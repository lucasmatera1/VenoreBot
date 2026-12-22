"""Local cardinal/diagonal steps, conservative terrain hints, projectile velocity and camera feedback."""
import math
import cv2, numpy as np
from core import Object, choose_move

KEYS={"w":(0,-1),"a":(-1,0),"s":(0,1),"d":(1,0)}
_S2=0.70710678
KEYS_8={**KEYS,"wa":(-_S2,-_S2),"wd":(_S2,-_S2),"sa":(-_S2,_S2),"sd":(_S2,_S2)}


class ProjectileTracker:
    """Tracks moving danger sprites across 2 frames to project incoming spear/spell flight paths."""
    def __init__(self):
        self._prev = []
        self._prev_ts = 0.0

    def reset(self):
        self._prev = []
        self._prev_ts = 0.0

    def augment(self, objects, now=None):
        """Return objects + projected future danger points along incoming projectile vectors."""
        cur = [(o.x, o.y) for o in objects if o.kind == "danger"]
        projected = []
        # Skip velocity projection when a large static Boss SQM grid (>= 10 tiles) dominates.
        if self._prev and cur and len(cur) <= 10 and (now is None or (now - self._prev_ts) <= 0.8):
            for x, y in cur:
                best = None
                best_d = 3.2
                for px, py in self._prev:
                    d = math.hypot(x - px, y - py)
                    if 0.35 <= d < best_d:
                        best_d = d
                        best = (px, py)
                if best is not None:
                    vx, vy = x - best[0], y - best[1]
                    # Only project if moving toward the player at (0, 0).
                    if (vx * (-x) + vy * (-y)) > 0.15:
                        for mult in (0.75, 1.5, 2.3):
                            projected.append(Object("danger", x + vx * mult, y + vy * mult))
        self._prev = cur if len(cur) <= 10 else []
        self._prev_ts = float(now) if now is not None else 0.0
        return list(objects) + projected

def obstacles(field):
    hsv=cv2.cvtColor(field,cv2.COLOR_RGB2HSV)
    # Water (closed so lily-pads inside swamp ponds are solid), dark vegetation, grey & desert boulders.
    water=cv2.inRange(hsv,(105,125,80),(125,255,225))
    wk=max(5,round(25*field.shape[1]/986))
    water=cv2.morphologyEx(water,cv2.MORPH_CLOSE,np.ones((wk,wk),np.uint8))
    foliage=cv2.inRange(hsv,(40,165,12),(91,255,87))
    stone=cv2.inRange(hsv,(0,0,81),(179,48,185))
    # Never treat gray stone/snow floors (Calassa, Mines, Glacier) as solid walls when stone covers the map.
    if float(np.mean(stone>0))>0.22:
        stone=np.zeros_like(stone)
    pale_rock=cv2.inRange(hsv,(8,15,190),(30,68,255))
    # Require contiguous pale rock bodies (>=3x3) so pebbled cave floors (Dragon Lair) never expand into solid walls.
    pale_solid=cv2.erode(pale_rock,np.ones((3,3),np.uint8))
    if float(np.mean(pale_rock>0))>0.25 or float(np.mean(pale_solid>0))==0.0:
        boulder_zone=np.zeros_like(pale_rock)
    else:
        dark_out=cv2.inRange(hsv,(0,0,0),(179,255,45))
        dk=max(5,round(19*field.shape[1]/986))
        boulder_zone=cv2.bitwise_and(
            cv2.dilate(pale_solid,np.ones((dk,dk),np.uint8)),
            cv2.dilate(dark_out,np.ones((dk,dk),np.uint8)),
        )
        if float(np.mean(boulder_zone>0))>0.22:
            boulder_zone=np.zeros_like(pale_rock)
    solid=cv2.bitwise_or(cv2.bitwise_or(water,foliage),cv2.bitwise_or(stone,boulder_zone))
    kernel=max(3,round(39*field.shape[1]/986))
    return cv2.blur(solid,(kernel,kernel))>93


def choose_dash(field,marks,objects,*,key=None,dash_tiles=6.0):
    """Return a playfield (x, y) mouse target for emergency Space dash (6 SQM) only when walking cannot escape."""
    player=next(((x,y) for k,x,y in marks if k=="player"),None)
    if not player or not objects:
        return None
    dangers=[o for o in objects if o.kind=="danger"]
    enemies=[o for o in objects if o.kind=="enemy"]
    min_d_now=min((math.hypot(d.x,d.y) for d in dangers),default=99.0)
    min_e_now=min((math.hypot(e.x,e.y) for e in enemies),default=99.0)

    emergency_needed=False
    if min_d_now<1.05:
        if key is None or key not in KEYS_8:
            emergency_needed=True
        else:
            dx,dy=KEYS_8[key]
            min_d_step=min((math.hypot(d.x-dx,d.y-dy) for d in dangers),default=99.0)
            if min_d_step<1.20:
                emergency_needed=True
    elif key is None and min_e_now<1.65:
        emergency_needed=True
    if not emergency_needed:
        return None

    tile=field.shape[1]/15.0
    px,py=player
    h,w=field.shape[:2]
    terrain=obstacles(field)
    best_pt=None
    best_score=-1e9
    for step_idx in range(16):
        ang=step_idx*(2.0*math.pi/16.0)
        ux,uy=math.cos(ang),math.sin(ang)
        # Prefer full 6 SQM landing; fall back slightly only to stay inside playfield borders.
        for r_t in (dash_tiles, max(4.0, dash_tiles-1.0)):
            lx=round(px+ux*r_t*tile)
            ly=round(py+uy*r_t*tile)
            if not (42<=lx<w-42 and 74<=ly<h-42):
                continue
            if terrain[ly,lx]:
                continue
            tx,ty=ux*r_t,uy*r_t
            d_land=min((math.hypot(d.x-tx,d.y-ty) for d in dangers),default=99.0)
            e_land=min((math.hypot(e.x-tx,e.y-ty) for e in enemies),default=99.0)
            if d_land<1.45 or e_land<1.25:
                continue
            # Also check landing area has free neighboring tiles (avoid jumping into a dead-end pocket).
            free_n=0
            for ax,ay in KEYS.values():
                nx,ny=round(lx+ax*tile),round(ly+ay*tile)
                if 20<=nx<w-20 and 60<=ny<h-20 and not terrain[ny,nx]:
                    free_n+=1
            sc=min(5.0,d_land)*3.0+min(4.0,e_land)*1.6+free_n*0.5+(0.4 if r_t==dash_tiles else 0.0)
            if sc>best_score:
                best_score=sc
                best_pt=(int(lx),int(ly))
            break
    return best_pt

def options(
    field,
    marks,
    objects,
    previous=None,
    banned=(),
    recent=(),
    allow_diagonals=False,
    *,
    enemy_weight=1.0,
    return_vector=None,
    return_weight=1.0,
    prefer_emptier_side=False,
    allow_stay=False,
):
    player=next(((x,y) for k,x,y in marks if k=="player"),None)
    if not player or not objects: return None,{},[]
    if allow_stay:
        stay_hazard=any(o.kind=="danger" and math.hypot(o.x,o.y)<1.6 for o in objects)
        stay_contact=any(o.kind=="enemy" and math.hypot(o.x,o.y)<1.4 for o in objects)
        if not stay_hazard and not stay_contact:
            return None,{},[]
    tile=field.shape[1]/15.
    x,y=player
    h,w=field.shape[:2]
    terrain=obstacles(field)
    # If terrain alone claims all 4 cardinal neighbors are solid walls, the floor texture was misclassified.
    if all(
        (0<=round(y+dy*tile)<h and 0<=round(x+dx*tile)<w and terrain[round(y+dy*tile),round(x+dx*tile)])
        for dx,dy in KEYS.values()
    ):
        terrain=np.zeros_like(terrain,dtype=bool)
    blocked=set(banned)
    hints=[]
    for k,(dx,dy) in KEYS.items():
        xx,yy=round(x+dx*tile),round(y+dy*tile)
        if min(xx,yy,w-xx,h-yy)<16 or terrain[yy,xx]:
            blocked.add(k)
        if any(t.kind=="enemy" and max(abs(t.x-dx),abs(t.y-dy))<.70 for t in objects):
            blocked.add(k)
        if k in blocked: hints.append((xx,yy))
    if allow_diagonals:
        for dk in ("wa","wd","sa","sd"):
            if any(c in blocked for c in dk):
                blocked.add(dk); continue
            dx,dy=KEYS_8[dk]
            xx,yy=round(x+dx*tile),round(y+dy*tile)
            if min(xx,yy,w-xx,h-yy)<16 or terrain[yy,xx]:
                blocked.add(dk)
            elif any(t.kind=="enemy" and max(abs(t.x-dx),abs(t.y-dy))<.70 for t in objects):
                blocked.add(dk)
    _,score=choose_move(
        objects,
        previous,
        blocked,
        recent=recent,
        allow_diagonals=allow_diagonals,
        enemy_weight=enemy_weight,
        return_vector=return_vector,
        return_weight=return_weight,
        prefer_emptier_side=prefer_emptier_side,
    )
    for k in score:
        dx,dy=KEYS_8[k]
        # Discourage corridors with no exit and prefer space away from danger.
        free=0
        for ax,ay in KEYS.values():
            tx=dx+ax; ty=dy+ay
            if abs(tx)<.1 and abs(ty)<.1: continue
            xx,yy=round(x+tx*tile),round(y+ty*tile)
            if not(0<=xx<w and 0<=yy<h) or terrain[yy,xx]: continue
            if any(o.kind=="enemy" and max(abs(o.x-tx),abs(o.y-ty))<.88 for o in objects): continue
            free+=1
        if free<2: score[k]-=(2-free)*2.4
        if any(item.kind=="chest" and math.hypot(item.x-dx,item.y-dy)<.85 for item in objects):
            score[k]+=4.5
        for item in objects:
            if item.kind=="enemy":
                dist=max(abs(item.x-dx),abs(item.y-dy))
                if dist<1.15: score[k]-=6.0
    return (max(score,key=score.get) if score else None),score,hints

class Feedback:
    """Only count failures after an actual movement command; uses FFT phaseCorrelate so mobs/spells never mask a stuck rock."""
    def __init__(self):
        self.previous=None
        self.blocked={}
        self.failures={}
        self.recent=[]
        self.last=None
    def sample(self,field):
        # Reduced luminance excludes the HUD and player sprite.
        h,w=field.shape[:2]
        gray=cv2.cvtColor(field[58:h-30,35:w-35],cv2.COLOR_RGB2GRAY)
        small=cv2.resize(gray,(160,100),interpolation=cv2.INTER_AREA)
        small[30:70,60:100]=0
        return small
    def observe(self,field):
        self.blocked={k:n-1 for k,n in self.blocked.items() if n>1}
        if self.last is None: return
        key,before=self.last
        self.last=None
        after=self.sample(field)
        delta=cv2.absdiff(before,after)
        stationary=bool(np.mean(delta<4)>.84)
        if not stationary:
            # Immune to moving monsters/orbs/spells: check true background camera translation via 2D FFT.
            (dx,dy),resp=cv2.phaseCorrelate(before.astype(np.float32),after.astype(np.float32))
            if resp>=0.14 and math.hypot(dx,dy)<1.6:
                stationary=True
        if stationary:
            self.failures[key]=self.failures.get(key,0)+1
            if self.failures[key]>=2:
                self.blocked[key]=12
                self.failures[key]=0
                self.previous=None
        else:
            self.failures.pop(key,None)
    def issued(self,key,field):
        self.previous=key
        self.recent=(self.recent+[key])[-6:]
        self.last=(key,self.sample(field))

def draw(frame,marks,key,hints,dash_target=None):
    player=next(((x,y) for k,x,y in marks if k=="player"),None)
    if not player:return frame
    for pt in hints:
        cv2.drawMarker(frame,pt,(255,118,36),cv2.MARKER_TILTED_CROSS,23,3)
    if dash_target is not None:
        cv2.line(frame,player,dash_target,(0,0,0),5,cv2.LINE_AA)
        cv2.line(frame,player,dash_target,(255,220,40),2,cv2.LINE_AA)
        cv2.drawMarker(frame,dash_target,(255,220,40),cv2.MARKER_STAR,22,2)
    if key and key in KEYS_8:
        dx,dy=KEYS_8[key]
        x,y=player
        t=frame.shape[1]/15
        dest=(round(x+t*dx),round(y+t*dy))
        for col,line in [((0,0,0),7),((60,245,235),3)]:
            cv2.arrowedLine(frame,player,dest,col,line,cv2.LINE_AA,tipLength=.29)
    return frame
