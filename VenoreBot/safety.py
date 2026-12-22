"""Project-specific authorization and blessing safety checks."""
import re
from core import norm

EXECUTION_ALLOWED = True
OWNER_PERMISSION_REPORTED = True
MENU_VALIDATION_ALLOWED = True
EXECUTION_BLOCK_REASON = (
    "Execução bloqueada pela chave de segurança safety.EXECUTION_ALLOWED."
)

_TEMPLE_BOUNDS = (0.19, 0.15, 0.82, 0.85)
_ROW_Y_TOLERANCE = 0.018
_DISTINCT_ROW_MIN_DY = 0.015
_NEGATIVE_TERMS = (
    "nao",
    "falt",
    "compr",
    "custo",
    "receber",
    "indisponivel",
    "pendente",
    "gold",
    "ouro",
    "sun coin",
    "coin",
)
_EXCLUDED_TERMS = (
    "melhorad",
    "enhanced",
    "twist",
    "destino",
    "pvp",
    "heart of the mountain",
    "blood of the mountain",
    "coracao da montanha",
    "sangue da montanha",
    "oferend",
    "offering",
    "vip",
)
REGULAR_BLESSING_PATTERNS = (
    ("solitude", re.compile(r"\b(?:solitude|solidao)\b")),
    ("phoenix", re.compile(r"\b(?:phoenix|fenix)\b")),
    ("suns", re.compile(r"\b(?:suns|sois)\b")),
    ("spiritual", re.compile(r"\b(?:spiritual|espiritual|shielding)\b")),
    ("embrace", re.compile(r"\b(?:embrace|abraco)\b")),
)
_REGULAR_HEADER_RE = re.compile(
    r"\b(?:(?:bencaos|blessings)\s+regulares|regular\s+blessings)\b"
)
_SECTION_BOUNDARY_RE = re.compile(
    r"\b(?:melhorad\w*|enhanced|oferend\w*|offerings?|twist|destino|pvp)\b"
)
_RECEIVED_RE = re.compile(r"\b(?:recebida|protegid[oa])\b")
_BUY_BUTTON_RE = re.compile(r"\b(?:comprar|buy|adquirir)\b")
_GOLD_CURRENCY_RE = re.compile(r"\b(?:ouro|gold|gp)\b|\d[\d.,]*\s*k?\s*(?:gp|ouro|gold)\b")
_FORBIDDEN_PURCHASE_TERMS = (
    "sun coin",
    "suncoin",
    "coins",
    "coin",
    "enhanced",
    "melhorad",
    "mountain",
    "montanha",
    "twist",
    "destino",
    "pvp",
    "vip",
    "oferend",
    "offering",
    "carga",
    "charge",
)


def require_menu_validation_allowed():
    if not (OWNER_PERMISSION_REPORTED and MENU_VALIDATION_ALLOWED):
        raise RuntimeError("Validação de menus não autorizada")


def require_execution_allowed():
    if not EXECUTION_ALLOWED:
        raise RuntimeError(EXECUTION_BLOCK_REASON)


def _has_negative(text):
    return any(term in text for term in _NEGATIVE_TERMS)


def _has_excluded(text):
    return any(term in text for term in _EXCLUDED_TERMS)


def _in_temple_bounds(line):
    x, y = line.center
    return (
        _TEMPLE_BOUNDS[0] <= x <= _TEMPLE_BOUNDS[2]
        and _TEMPLE_BOUNDS[1] <= y <= _TEMPLE_BOUNDS[3]
    )


def inspect_regular_blessings(screen):
    """Return structured evidence for the five regular blessings in the temple dialog.

    Accepts only explicit, positive evidence of all five regular blessings:
    1. Five distinct canonical regular blessings positively marked "Recebida"
       (either on the same OCR line or paired with a right-hand "Recebida" line
       on the same horizontal row).
    2. Five distinct positive "Recebida" rows inside an explicit
       "Bênçãos Regulares" / "Regular Blessings" section (stopping before any
       enhanced/PvP/offering section).
    3. Legacy summary phrase ("5 bênçãos regulares recebidas" or "5/5 recebidas").

    Never infers protection from price, tab name, VIP, equipment protection alone,
    enhanced blessings, or blessings available for purchase.
    """
    dialog = [(line, norm(line.text)) for line in screen.lines if _in_temple_bounds(line)]

    # 1. Explicit summary format (legacy/unit compatibility)
    label = r"(?:bencaos|blessings) regulares"
    for _, text in dialog:
        if _has_negative(text) or _has_excluded(text):
            continue
        if re.search(rf"\b5\s+{label}\s+recebidas\b", text):
            return {"confirmed": True, "count": 5, "mode": "summary", "matched": ["summary_5_of_5"]}
        if re.search(rf"\b{label}\s*:?\s*5\s*/\s*5\s+recebidas\b", text):
            return {"confirmed": True, "count": 5, "mode": "summary", "matched": ["summary_5_of_5"]}

    # 2. Five individual canonical regular blessings marked "Recebida"
    matched_canonical = set()
    for line, text in dialog:
        if _has_excluded(text):
            continue
        keys = [name for name, pat in REGULAR_BLESSING_PATTERNS if pat.search(text)]
        if not keys:
            continue
        lx, ly = line.center
        row = [(other, otext) for other, otext in dialog if abs(other.center[1] - ly) <= _ROW_Y_TOLERANCE]
        if any(_has_negative(otext) or _has_excluded(otext) for _, otext in row):
            continue
        inline_ok = bool(_RECEIVED_RE.search(text))
        paired_ok = any(
            other is not line and other.center[0] > lx and _RECEIVED_RE.search(otext)
            for other, otext in row
        )
        if inline_ok or paired_ok:
            matched_canonical.update(keys)

    if len(matched_canonical) == len(REGULAR_BLESSING_PATTERNS):
        return {
            "confirmed": True,
            "count": len(matched_canonical),
            "mode": "canonical_lines",
            "matched": sorted(matched_canonical),
        }

    # 3. Five distinct positive "Recebida" rows scoped to an explicit Regular Blessings section
    regular_headers = [
        line.center[1]
        for line, text in dialog
        if _REGULAR_HEADER_RE.search(text) and not _has_excluded(text)
    ]
    section_rows = []
    if regular_headers:
        start_y = min(regular_headers)
        boundaries = [
            line.center[1]
            for line, text in dialog
            if line.center[1] > start_y + 0.01 and _SECTION_BOUNDARY_RE.search(text)
        ]
        end_y = min(boundaries) if boundaries else None
        scoped = [
            (line, text)
            for line, text in dialog
            if line.center[1] > start_y + 0.008
            and (end_y is None or line.center[1] < end_y - 0.008)
        ]
        scoped.sort(key=lambda item: (item[0].center[1], item[0].center[0]))
        clusters = []
        for line, text in scoped:
            y = line.center[1]
            if clusters and abs(y - clusters[-1][0]) < _DISTINCT_ROW_MIN_DY:
                clusters[-1][1].append((line, text))
            else:
                clusters.append((y, [(line, text)]))
        for y, row in clusters:
            if any(_has_negative(otext) or _has_excluded(otext) for _, otext in row):
                continue
            if any(_RECEIVED_RE.search(otext) for _, otext in row):
                section_rows.append(round(y, 4))

    if len(section_rows) >= 5:
        return {
            "confirmed": True,
            "count": 5,
            "mode": "regular_section_rows",
            "matched": [f"row@{y:.4f}" for y in section_rows[:5]],
        }

    best_count = max(len(matched_canonical), len(section_rows))
    return {
        "confirmed": False,
        "count": best_count,
        "mode": "canonical_lines" if len(matched_canonical) >= len(section_rows) else "regular_section_rows",
        "matched": sorted(matched_canonical) if len(matched_canonical) >= len(section_rows) else [f"row@{y:.4f}" for y in section_rows],
    }


def regular_blessings_received(screen):
    """Accept only explicit, positive evidence of all five regular blessings."""
    return inspect_regular_blessings(screen)["confirmed"]


def find_regular_blessing_purchase(screen):
    """Find a safe gold-only purchase button for a missing regular blessing inside the temple.

    Strictly forbids Sun Coins, Enhanced blessings, Mountain blessings, Twist/PvP, VIP,
    offerings, or blessing charges. Returns (Line, blessing_label) or (None, None).
    """
    dialog = [(line, norm(line.text)) for line in screen.lines if _in_temple_bounds(line)]
    if not dialog:
        return None, None

    # Never click anything at or below the Enhanced/Mountain/PvP section boundary.
    boundary_ys = [
        line.center[1]
        for line, text in dialog
        if _SECTION_BOUNDARY_RE.search(text) or "mountain" in text or "montanha" in text
    ]
    max_safe_y = (min(boundary_ys) - 0.012) if boundary_ys else 0.605

    def _is_forbidden(text):
        return any(term in text for term in _FORBIDDEN_PURCHASE_TERMS)

    # 1. Prefer a purchase button on the exact same row as one of the 5 canonical regular blessings.
    for line, text in dialog:
        if _has_excluded(text) or _is_forbidden(text):
            continue
        lx, ly = line.center
        if ly >= max_safe_y:
            continue
        keys = [name for name, pat in REGULAR_BLESSING_PATTERNS if pat.search(text)]
        if not keys:
            continue
        row = [(other, otext) for other, otext in dialog if abs(other.center[1] - ly) <= 0.024]
        if any(_RECEIVED_RE.search(otext) for _, otext in row):
            continue
        if any(_is_forbidden(otext) for _, otext in row):
            continue
        for other, otext in row:
            if other is line or other.center[0] <= lx:
                continue
            if _is_forbidden(otext):
                continue
            if _BUY_BUTTON_RE.search(otext) or _GOLD_CURRENCY_RE.search(otext):
                return other, keys[0]

    # 2. Fallback: explicit "Comprar todas" / regular-only gold button strictly above Enhanced section.
    for line, text in dialog:
        _, ly = line.center
        if ly >= max_safe_y or _is_forbidden(text) or _has_excluded(text):
            continue
        if _BUY_BUTTON_RE.search(text) and ("regular" in text or "tod" in text) and _GOLD_CURRENCY_RE.search(text):
            return line, "regulares"

    return None, None
