import sys, os, gc, time, threading, queue, json, datetime, contextlib, shutil, subprocess
from windows_capture import enable_dpi_awareness, game_bounds
DPI_MODE = enable_dpi_awareness()
from pathlib import Path
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk
import numpy as np
from core import Controller, Line, Screen, State, choose_move
from vision import ocr, detect, overlay, campo, resumo, measure, field_from_file
from route import options, draw, Feedback, ProjectileTracker
from painel import analyze
from teste_menus import execute
from diagnostics import VERSION, process_field, process_file, save_observation, rgb_from_mss, build_info
from safety import EXECUTION_BLOCK_REASON, inspect_regular_blessings, require_execution_allowed, require_menu_validation_allowed
from browser_backend import BrowserBackend
from bestiary import BestiaryCampaign, parse_bestiary_texts, read_bestiary_ocr
from study_recorder import BossBurstRecorder, StudyRecorder, estimate_player_hp, summarize_study
from hunt_profiles import (
    COMBAT_PROFILES,
    PROFILE_LABELS,
    CombatTactics,
    HuntTelemetryCollector,
    get_profile,
    resolve_profile_key,
    summarize_telemetry,
)
from profiles import (
    DEFAULT_PROFILE,
    ProfilePaths,
    existing_profiles,
    next_profile_name,
    sanitize_profile_name,
)
from party_nav import PartyBus
from party_hub_ui import PartyHubView
from updater import DEFAULT_REPO, check_for_update, download_and_apply_update

ROOT = Path(__file__).resolve().parent


def _parse_cli_profile(argv):
    for i, arg in enumerate(argv):
        if arg == "--profile" and i + 1 < len(argv):
            return sanitize_profile_name(argv[i + 1])
        if arg.startswith("--profile="):
            return sanitize_profile_name(arg.split("=", 1)[1])
    return DEFAULT_PROFILE


ACTIVE_PROFILE = ProfilePaths(_parse_cli_profile(sys.argv[1:]), ROOT).ensure_ready()
CFG_PATH = ACTIVE_PROFILE.cfg_path
CFG = ACTIVE_PROFILE.load_cfg()

KNOWN_WORLD_HUNTS = [
    "Rookgaard", "Shadowthorn", "Amazon Camp", "Orc Fortress", "Formorgar Glacier",
    "Kazordoon Mines", "Venore Swamp", "Ankrahmun Tombs", "Nargor", "Calassa",
    "Dragon Lair", "Tiquanda Jungle", "Drefia", "Pits of Inferno", "Zao",
    "The Inquisition", "Asura Palace", "Deeper Banuta",
]
FAR_LANDS_HUNTS = [
    "Buried Cathedral", "Forest of Life", "Oskayaat", "Salt Caves",
    "Iksupan", "Lower Roshamuul", "Court of Summer", "Court of Winter",
]
HUNTS = KNOWN_WORLD_HUNTS + FAR_LANDS_HUNTS
HUNT_REALM = {
    **{h: "The Known World" for h in KNOWN_WORLD_HUNTS},
    **{h: "The Far Lands" for h in FAR_LANDS_HUNTS},
}
VOCATIONS = [
    "Qualquer (ativa)", "Master Sorcerer", "Sorcerer", "Elder Druid", "Druid",
    "Royal Paladin", "Paladin", "Elite Knight", "Knight", "Assassin", "Monk",
]
MODES = [
    ("diagnostico", "Diagnóstico (sem comandos)"),
    ("cacada", "Caçada Autônoma"),
    ("bestiario", "Zerando Bestiário"),
]

# VenoreBot V2.0 Studio Palette (Obsidian + Tibia Gold + Emerald + Cyan)
PALETTE = {
    "bg": "#080c12",
    "chrome": "#0b1019",
    "tab_active": "#131b27",
    "tab_hover": "#101722",
    "card": "#111822",
    "card_alt": "#1a2332",
    "border": "#222f42",
    "text": "#e8eef6",
    "muted": "#8b98ab",
    "accent": "#22c55e",
    "accent_hover": "#16a34a",
    "danger": "#ef4444",
    "danger_hover": "#dc2626",
    "gold": "#f5c542",
    "cyan": "#38bdf8",
    "preview_bg": "#06090e",
}


def save_cfg(updates, profile=None):
    """Persist user preferences to the target profile's config.json atomically."""
    if profile is None:
        CFG.update(updates)
        tmp = CFG_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(CFG, ensure_ascii=False, indent=2), encoding="utf8")
        tmp.replace(CFG_PATH)
        return
    cur = profile.load_cfg()
    cur.update(updates)
    profile.save_cfg(cur)


def foreground_ok():
    return game_bounds() is not None


def emergency():
    if sys.platform != "win32":
        return False
    import ctypes
    return bool(ctypes.windll.user32.GetAsyncKeyState(0x77) & 0x8000)


def play_alert():
    if sys.platform == "win32":
        try:
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception:
            pass


def check_tesseract(cfg):
    import pytesseract
    import urllib.request
    from vision import local_tessdata_dir

    candidates = [
        cfg.get("tesseract_path", ""),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
        str(Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Tesseract-OCR" / "tesseract.exe"),
        shutil.which("tesseract") or "",
    ]
    for cand in candidates:
        if cand and Path(cand).is_file():
            pytesseract.pytesseract.tesseract_cmd = str(cand)
            break
    local_td = local_tessdata_dir()
    if local_td:
        langs = pytesseract.get_languages(config=f'--tessdata-dir "{local_td}"')
        if "por" in langs:
            return
    langs = pytesseract.get_languages(config="")
    if "por" in langs:
        return
    # Auto-heal: download official por.traineddata into local VenoreBot/tessdata/ (no Admin required!)
    td_dir = ROOT / "tessdata"
    td_file = td_dir / "por.traineddata"
    try:
        td_dir.mkdir(parents=True, exist_ok=True)
        url = "https://github.com/tesseract-ocr/tessdata_fast/raw/main/por.traineddata"
        req = urllib.request.Request(url, headers={"User-Agent": f"VenoreBot/{VERSION}"})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = resp.read()
        if len(data) > 100_000:
            tmp = td_file.with_suffix(".tmp")
            tmp.write_bytes(data)
            os.replace(tmp, td_file)
            langs2 = pytesseract.get_languages(config=f'--tessdata-dir "{td_dir}"')
            if "por" in langs2:
                return
    except Exception:
        pass
    raise RuntimeError("Tesseract sem idioma por. Execute INSTALAR.bat ou instale por.traineddata.")


def ready_for_step(before, mon, cap, stop):
    if stop.is_set() or emergency() or not foreground_ok():
        return False
    current = rgb_from_mss(cap.grab(mon))
    if analyze(current, lambda _: []).state() != State.HUNT:
        return False
    if campo(before) != campo(current):
        return False
    return not stop.is_set() and not emergency() and foreground_ok()


_BAD_CHAR_NAMES = {
    "magic level", "shielding", "skills", "fist fighting", "club fighting",
    "sword fighting", "axe fighting", "distance fighting", "personagem",
    "character", "party", "grupo", "conta", "nivel", "level",
}
_BAD_CHAR_SUBSTRINGS = (
    "discord", "wiki", "atualiz", "bem-vindo", "concluida", "conectado",
    "leilao", "anuncie", "entre no", "casa de", "boosted", "pressagio",
)


def _clean_char_name(raw):
    if not isinstance(raw, str):
        return ""
    name = raw.strip()
    if len(name) < 2 or len(name) > 26:
        return ""
    low = name.lower()
    if low in _BAD_CHAR_NAMES or any(b in low for b in _BAD_CHAR_SUBSTRINGS):
        return ""
    if len(name.split()) > 3:
        return ""
    if any(ch in name for ch in "/:%!?"):
        return ""
    return name


class AccountPane(tk.Frame):
    """Self-contained account workspace inside one top-level tab (isolated Chrome, config, logs, worker)."""

    def __init__(self, parent, studio, profile: ProfilePaths, index: int):
        super().__init__(parent, bg=PALETTE["bg"])
        self.studio = studio
        self.profile = profile.ensure_ready()
        self.index = index
        self.cfg = self.profile.load_cfg()

        self.q = queue.Queue()
        self.stop = threading.Event()
        self.paused = threading.Event()
        self.worker = None
        self.visual_lock = threading.Lock()
        self.latest_visual = {}
        self.last_hunt = None
        self.boss_rec = BossBurstRecorder(ROOT / "capturas" / "boss")

        self.hunt = tk.StringVar(value=self.cfg.get("hunt", "Rookgaard"))
        self.vocation = tk.StringVar(value=self.cfg.get("vocation", "Qualquer (ativa)"))
        _init_prof = get_profile(self.cfg.get("combat_profile", "equilibrado"), self.cfg.get("mob_trigger"))
        self.combat_profile = tk.StringVar(value=_init_prof["label"])
        self.mob_trigger = tk.IntVar(value=int(_init_prof["mob_trigger"]))
        self.mode = tk.StringVar(value=self.cfg.get("mode", "bestiario"))
        self.runs = tk.IntVar(value=int(self.cfg.get("max_runs", 10)))
        self.deaths = tk.IntVar(value=int(self.cfg.get("max_deaths", 1)))
        self.bg_mode = tk.BooleanVar(value=bool(self.cfg.get("background", True)))
        self.resume = tk.BooleanVar(value=bool(self.cfg.get("resume_active", False)))
        self.sound_alert = tk.BooleanVar(value=bool(self.cfg.get("sound_alert", True)))
        self.auto_study = tk.BooleanVar(value=bool(self.cfg.get("auto_study", True)))
        self.auto_buy_blessings = tk.BooleanVar(value=bool(self.cfg.get("auto_buy_blessings", True)))
        self.auto_forge_dust = tk.BooleanVar(value=bool(self.cfg.get("auto_forge_dust", True)))
        self.party_role = tk.StringVar(value=self.cfg.get("party_role", "solo"))
        self.party_size = tk.IntVar(value=int(self.cfg.get("party_size", 3)))
        self.char_name = tk.StringVar(value=_clean_char_name(self.cfg.get("char_name", "")))
        self.party_members = tk.StringVar(value=self.cfg.get("party_members", ""))

        # Backward-compatible flags
        self.live = tk.BooleanVar(value=self.mode.get() != "diagnostico")
        self.move = tk.BooleanVar(value=self.mode.get() != "diagnostico")
        self.bestiary_mode = tk.BooleanVar(value=self.mode.get() == "bestiario")

        self.status = tk.StringVar(value="Pronto • escolha o modo e clique em Iniciar")
        self.metrics = tk.StringVar(value="FPS — | 0 ms | Sessão 0 s")
        self.kpi_state = tk.StringVar(value="PRONTO")
        self.kpi_bless = tk.StringVar(value="Aguardando")
        self.kpi_bestiary = tk.StringVar(value="—")
        self.kpi_session = tk.StringVar(value="0 partidas · 0 vit · 0 mortes")
        self.kpi_perf = tk.StringVar(value="FPS — · 0 ms")

        # Thread-safe live config snapshot so changing Hunt, Mode, Vocation or checkboxes
        # applies immediately while running (no need to Stop & Restart Chrome).
        self._prefs_lock = threading.Lock()
        self._live_prefs = {}
        self._snapshot_live_prefs()
        for _var in (
            self.hunt,
            self.vocation,
            self.combat_profile,
            self.mob_trigger,
            self.mode,
            self.runs,
            self.deaths,
            self.resume,
            self.auto_buy_blessings,
            self.auto_forge_dust,
        ):
            _var.trace_add("write", lambda *_a: self._snapshot_live_prefs())

        self._build_ui()

    def _on_profile_selected(self, _evt=None):
        prof = get_profile(self.combat_profile.get())
        self.mob_trigger.set(int(prof["default_mob_trigger"]))
        self._snapshot_live_prefs()

    def _snapshot_live_prefs(self):
        try:
            runs_val = max(1, int(self.runs.get()))
        except Exception:
            runs_val = 10
        try:
            deaths_val = max(1, int(self.deaths.get()))
        except Exception:
            deaths_val = 1
        try:
            mob_val = max(1, min(40, int(self.mob_trigger.get())))
        except Exception:
            mob_val = get_profile(self.combat_profile.get())["default_mob_trigger"]
        snap = {
            "hunt": str(self.hunt.get()),
            "vocation": str(self.vocation.get()),
            "combat_profile": resolve_profile_key(self.combat_profile.get()),
            "mob_trigger": mob_val,
            "mode": str(self.mode.get()),
            "max_runs": runs_val,
            "max_deaths": deaths_val,
            "resume_active": bool(self.resume.get()),
            "auto_buy_blessings": bool(self.auto_buy_blessings.get()),
            "auto_forge_dust": bool(self.auto_forge_dust.get()),
        }
        with self._prefs_lock:
            self._live_prefs = snap

    def _read_live_prefs(self):
        lock = getattr(self, "_prefs_lock", None)
        if lock is not None:
            with lock:
                return dict(getattr(self, "_live_prefs", {}))
        return {}

    def display_name(self):
        name = self.char_name.get().strip()
        if name:
            return name
        if self.profile.is_default:
            return "Perfil 1"
        raw = self.profile.name
        if raw.startswith("perfil") and raw[6:].isdigit():
            return f"Perfil {raw[6:]}"
        return raw.replace("_", " ").title()

    def status_dot_color(self):
        p = PALETTE
        st = self.kpi_state.get()
        if st in ("CACADA", "VITORIA"):
            return p["accent"]
        if st in ("TEMPLO", "PAUSADO", "FORGE"):
            return p["gold"]
        if st in ("MENU", "HUNTS", "LEVEL_UP"):
            return p["cyan"]
        if st in ("MORTE", "PAROU", "ERRO"):
            return p["danger"]
        return "#475569"

    def _card(self, parent, **pack_kw):
        outer = tk.Frame(parent, bg=PALETTE["border"], padx=1, pady=1)
        outer.pack(**pack_kw)
        inner = ttk.Frame(outer, style="Card.TFrame", padding=(11, 9))
        inner.pack(fill="both", expand=True)
        return outer, inner

    def _build_ui(self):
        p = PALETTE
        pad = ttk.Frame(self, padding=(12, 10))
        pad.pack(fill="both", expand=True)

        # --- KPI Ribbon (5 sleek cards) ---
        kpis = ttk.Frame(pad)
        kpis.pack(fill="x", pady=(0, 10))
        for i, (label, var, has_bar) in enumerate([
            ("ESTADO", self.kpi_state, False),
            ("BLESSINGS", self.kpi_bless, False),
            ("BESTIÁRIO", self.kpi_bestiary, True),
            ("SESSÃO", self.kpi_session, False),
            ("DESEMPENHO", self.kpi_perf, False),
        ]):
            outer = tk.Frame(kpis, bg=p["border"], padx=1, pady=1)
            outer.pack(side="left", fill="both", expand=True, padx=(0 if i == 0 else 8, 0))
            card = ttk.Frame(outer, style="Card.TFrame", padding=(10, 7))
            card.pack(fill="both", expand=True)
            ttk.Label(card, text=label, style="KpiTitle.TLabel").pack(anchor="w")
            ttk.Label(card, textvariable=var, style="KpiVal.TLabel").pack(anchor="w", pady=(2, 0))
            if has_bar:
                self.bestiary_bar = ttk.Progressbar(card, style="Gold.Horizontal.TProgressbar", maximum=100, value=0)
                self.bestiary_bar.pack(fill="x", pady=(4, 0))

        # --- Main 2-Column Workspace ---
        body = ttk.Frame(pad)
        body.pack(fill="both", expand=True)

        sidebar = ttk.Frame(body, width=314)
        sidebar.pack(side="left", fill="y", padx=(0, 10))
        sidebar.pack_propagate(False)

        # Card 1: Mode selector
        _, c_mode = self._card(sidebar, fill="x", pady=(0, 8))
        ttk.Label(c_mode, text="MODO DE OPERAÇÃO", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        for val, text in MODES:
            ttk.Radiobutton(c_mode, text=text, value=val, variable=self.mode, style="Card.TRadiobutton").pack(anchor="w", pady=1)

        # Card 2: Session settings
        _, c_cfg = self._card(sidebar, fill="x", pady=(0, 8))
        ttk.Label(c_cfg, text="CONFIGURAÇÃO DA CONTA", style="Section.TLabel").pack(anchor="w", pady=(0, 5))
        ttk.Label(c_cfg, text="Hunt inicial", style="Muted.TLabel").pack(anchor="w")
        ttk.Combobox(c_cfg, values=HUNTS, textvariable=self.hunt, state="readonly").pack(fill="x", pady=(2, 5))
        ttk.Label(c_cfg, text="Vocação", style="Muted.TLabel").pack(anchor="w")
        ttk.Combobox(c_cfg, values=VOCATIONS, textvariable=self.vocation, state="readonly").pack(fill="x", pady=(2, 5))

        prof_row = ttk.Frame(c_cfg, style="Card.TFrame")
        prof_row.pack(fill="x", pady=(0, 6))
        prof_row.columnconfigure(0, weight=3)
        prof_row.columnconfigure(1, weight=1)
        ttk.Label(prof_row, text="Perfil de caçada", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(prof_row, text="Kite ≥ mobs", style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(6, 0))
        prof_cb = ttk.Combobox(prof_row, values=PROFILE_LABELS, textvariable=self.combat_profile, state="readonly")
        prof_cb.grid(row=1, column=0, sticky="ew", pady=(2, 0))
        prof_cb.bind("<<ComboboxSelected>>", self._on_profile_selected)
        ttk.Spinbox(prof_row, from_=2, to=30, textvariable=self.mob_trigger, width=5).grid(row=1, column=1, sticky="ew", padx=(6, 0), pady=(2, 0))

        lims = ttk.Frame(c_cfg, style="Card.TFrame")
        lims.pack(fill="x", pady=(0, 6))
        lims.columnconfigure(0, weight=1)
        lims.columnconfigure(1, weight=1)
        ttk.Label(lims, text="Max. partidas", style="Muted.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(lims, text="Max. mortes", style="Muted.TLabel").grid(row=0, column=1, sticky="w", padx=(8, 0))
        ttk.Spinbox(lims, from_=1, to=200, textvariable=self.runs, width=8).grid(row=1, column=0, sticky="ew", pady=(2, 0))
        ttk.Spinbox(lims, from_=1, to=20, textvariable=self.deaths, width=8).grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=(2, 0))

        ttk.Checkbutton(c_cfg, text="2º Plano (Chrome dedicado)", variable=self.bg_mode, style="Card.TCheckbutton").pack(anchor="w", pady=1)
        ttk.Checkbutton(c_cfg, text="Retomar caçada em andamento", variable=self.resume, style="Card.TCheckbutton").pack(anchor="w", pady=1)
        ttk.Checkbutton(c_cfg, text="Comprar blessings regulares (ouro)", variable=self.auto_buy_blessings, style="Card.TCheckbutton").pack(anchor="w", pady=1)
        ttk.Checkbutton(c_cfg, text="Forge: aumentar dust após caçada", variable=self.auto_forge_dust, style="Card.TCheckbutton").pack(anchor="w", pady=1)
        ttk.Checkbutton(c_cfg, text="Auto-estudo em combate", variable=self.auto_study, style="Card.TCheckbutton").pack(anchor="w", pady=1)
        ttk.Checkbutton(c_cfg, text="Alerta sonoro ao pausar/parar", variable=self.sound_alert, style="Card.TCheckbutton").pack(anchor="w", pady=1)

        # Card 3: Actions
        _, c_act = self._card(sidebar, fill="x", pady=(0, 4))
        ttk.Label(c_act, text="CONTROLE", style="Section.TLabel").pack(anchor="w", pady=(0, 6))
        self.start_btn = ttk.Button(c_act, text="▶   Iniciar", style="Primary.TButton", command=self.start)
        self.start_btn.pack(fill="x", pady=(0, 5))
        self.pause_btn = ttk.Button(c_act, text="⏸   Pausar", style="Warn.TButton", command=self.toggle_pause, state="disabled")
        self.pause_btn.pack(fill="x", pady=(0, 5))
        ttk.Button(c_act, text="■   Parar  (F8)", style="Danger.TButton", command=self.stop.set).pack(fill="x", pady=(0, 6))
        self.login_btn = ttk.Button(c_act, text="🔑  Login 2º plano (auto-detecta char)", command=self.open_bg_login)
        self.login_btn.pack(fill="x")

        # --- Right Column: Preview + Drawer Tabs ---
        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True)

        _, c_prev = self._card(right, fill="both", expand=True, pady=(0, 8))
        prev_head = ttk.Frame(c_prev, style="Card.TFrame")
        prev_head.pack(fill="x", pady=(0, 6))
        ttk.Label(prev_head, text="PREVIEW AO VIVO", style="Section.TLabel").pack(side="left")
        ttk.Label(prev_head, textvariable=self.status, style="Muted.TLabel").pack(side="right")

        self.preview_box = tk.Frame(c_prev, bg=p["preview_bg"])
        self.preview_box.pack(fill="both", expand=True)
        self.preview = tk.Label(
            self.preview_box,
            bg=p["preview_bg"],
            fg=p["muted"],
            text="Aguardando captura...\n\nCruz branca = jogador · Ciano = aliado · Vermelho = inimigo · Dourado = baú/bag · Magenta = perigo",
            font=("Segoe UI", 10),
        )
        self.preview.pack(fill="both", expand=True)

        # Bottom Notebook: Live Log | Tools & Replay
        nb = ttk.Notebook(right, style="Dark.TNotebook", height=178)
        nb.pack(fill="x")

        tab_log = ttk.Frame(nb, style="Card.TFrame", padding=6)
        nb.add(tab_log, text="  Log em tempo real  ")
        log_scroll = ttk.Scrollbar(tab_log)
        log_scroll.pack(side="right", fill="y")
        self.log = tk.Text(
            tab_log,
            height=8,
            wrap="word",
            font=("Consolas", 9),
            bg="#080b11",
            fg=p["text"],
            insertbackground=p["text"],
            relief="flat",
            borderwidth=0,
            yscrollcommand=log_scroll.set,
        )
        self.log.pack(fill="both", expand=True)
        log_scroll.config(command=self.log.yview)
        self.log.tag_configure("click", foreground=p["cyan"])
        self.log.tag_configure("bestiary", foreground=p["gold"])
        self.log.tag_configure("stop", foreground=p["danger"])
        self.log.tag_configure("hunt", foreground=p["accent"])
        self.log.tag_configure("muted", foreground=p["muted"])
        self._append_log(f"VenoreBot V{VERSION} [{self.display_name()}] pronto. F8 interrompe todas as abas.")

        tab_tools = ttk.Frame(nb, style="Card.TFrame", padding=10)
        nb.add(tab_tools, text="  Ferramentas & Diagnóstico  ")
        row1 = ttk.Frame(tab_tools, style="Card.TFrame")
        row1.pack(fill="x", pady=(0, 8))
        self.test_btn = ttk.Button(row1, text="Testar menus • Rookgaard", command=self.test_start)
        self.test_btn.pack(side="left", padx=(0, 6))
        ttk.Button(row1, text="Analisar screenshot", command=self.offline).pack(side="left", padx=(0, 6))
        self.save_btn = ttk.Button(row1, text="Salvar campo", command=self.save_field, state="disabled")
        self.save_btn.pack(side="left", padx=(0, 6))
        self.burst_btn = ttk.Button(row1, text="Capturar 5s", command=self.trigger_burst)
        self.burst_btn.pack(side="left", padx=(0, 6))
        self.boss_burst_btn = ttk.Button(row1, text="Gravar Boss (30s)", command=self.trigger_boss_burst)
        self.boss_burst_btn.pack(side="left", padx=(0, 6))
        ttk.Button(row1, text="Rever último campo", command=self.replay).pack(side="left")

        row2 = ttk.Frame(tab_tools, style="Card.TFrame")
        row2.pack(fill="x")
        ttk.Button(row2, text="Abrir pasta logs", command=lambda: self._open_dir(self.profile.log_path.parent)).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Abrir pasta capturas", command=lambda: self._open_dir(ROOT / "capturas")).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Resumo Auto-estudo", command=self.show_study_summary).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Relatório de perfis", command=self.show_profile_telemetry).pack(side="left", padx=(0, 6))
        ttk.Button(row2, text="Limpar log", command=lambda: self.log.delete("1.0", "end")).pack(side="left")

    def _open_dir(self, path):
        path.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(path))

    def trigger_burst(self):
        if not (self.worker and self.worker.is_alive()):
            return messagebox.showinfo("Captura de combate", "Inicie esta conta durante uma caçada para gravar 5 segundos.")
        self.burst_until = time.monotonic() + 5.0
        self.burst_last = 0.0
        self.burst_saved = 0
        self.send("log", "ESTUDO | Gravando 5s de frames de combate em capturas/estudo/...")

    def trigger_boss_burst(self):
        if not (self.worker and self.worker.is_alive()):
            return messagebox.showinfo(
                "Gravar Boss (30s)",
                "Inicie esta conta primeiro (ex.: Diagnóstico sem comandos) e clique aqui durante a luta.",
            )
        if self.boss_rec.active:
            session_dir = self.boss_rec.session_dir
            count = len(self.boss_rec.frames)
            self.boss_rec.stop()
            rel = session_dir.relative_to(ROOT) if session_dir else "capturas/boss"
            self.send("log", f"BOSS | Gravação encerrada manualmente: {count} frames salvos em {rel}")
            return
        session_dir = self.boss_rec.start()
        self.send("log", f"BOSS | Gravando 30s (3 FPS, independente do HUD) em {session_dir.relative_to(ROOT)}...")

    def show_study_summary(self):
        summary = summarize_study(ROOT / "capturas" / "estudo", ROOT / "reports" / "study_summary.json")
        self._append_log(
            f"ESTUDO | {summary['total_frames']} frames | gatilhos={summary['by_trigger']} | "
            f"hunts={summary['by_hunt']} | danos={len(summary['recent_damage_events'])}"
        )

    def show_profile_telemetry(self):
        summary = summarize_telemetry(ROOT / "reports" / "hunt_telemetry.jsonl", ROOT / "reports" / "profile_tuning.json")
        if summary["total_runs"] == 0:
            self._append_log("TELEMETRIA | Nenhuma hunt registrada ainda. Os dados são salvos automaticamente ao fim de cada caçada.")
            return
        self._append_log(f"TELEMETRIA | {summary['total_runs']} caçadas registradas em reports/profile_tuning.json:")
        for key, st in summary["by_hunt_profile"].items():
            self._append_log(
                f"  • {key}: {st['wins']}V/{st['deaths']}M | Âncora {st['avg_anchor_pct']}% · Kite {st['avg_kite_pct']}% · "
                f"Retorno XP {st['avg_return_xp_pct']}% | Mobs méd {st['avg_mobs']} · Orbs méd {st['avg_orbs']} · "
                f"Danos {st['avg_damage_events']} · Baús {st['chests_collected_est']} | {st['last_suggestion']}"
            )

    def _persist_ui_prefs(self):
        try:
            updates = {
                "hunt": self.hunt.get(),
                "vocation": self.vocation.get(),
                "combat_profile": resolve_profile_key(self.combat_profile.get()),
                "mob_trigger": max(1, min(40, int(self.mob_trigger.get()))),
                "mode": self.mode.get(),
                "background": bool(self.bg_mode.get()),
                "resume_active": bool(self.resume.get()),
                "sound_alert": bool(self.sound_alert.get()),
                "auto_study": bool(self.auto_study.get()),
                "auto_buy_blessings": bool(self.auto_buy_blessings.get()),
                "auto_forge_dust": bool(self.auto_forge_dust.get()),
                "party_role": self.party_role.get(),
                "party_size": max(2, int(self.party_size.get())),
                "char_name": self.char_name.get().strip(),
                "party_members": self.party_members.get().strip(),
                "max_runs": max(1, int(self.runs.get())),
                "max_deaths": max(1, int(self.deaths.get())),
            }
            self.cfg.update(updates)
            save_cfg(updates, profile=self.profile)
        except Exception:
            pass

    def _append_log(self, msg):
        tag = None
        if msg.startswith(("CLICK |", "DASH |", "FORGE |", "PARTY |")):
            tag = "click"
        elif msg.startswith("BESTIARIO |"):
            tag = "bestiary"
        elif msg.startswith("PAROU |") or msg.startswith("Erro"):
            tag = "stop"
        elif msg.startswith("CACADA |"):
            tag = "hunt"
        elif msg.startswith("BUILD |") or msg.startswith("DPI |") or msg.startswith("FRAME |"):
            tag = "muted"
        line = datetime.datetime.now().strftime("%H:%M:%S ") + msg + "\n"
        self.log.insert("end", line, tag)
        # Bound UI log widget to 400 lines so multi-hour 3-tab runs never bloat Tcl RAM.
        try:
            line_count = int(self.log.index("end-1c").split(".")[0])
            if line_count > 400:
                self.log.delete("1.0", f"{line_count - 300}.0")
        except Exception:
            pass
        self.log.see("end")

    def save_field(self):
        last = self.last_hunt
        if last is None:
            return
        try:
            path = save_observation(last, ROOT / "capturas", origin="passive-live")
            self.send("log", "QUADRO SALVO | replay idêntico | " + resumo(last.marks, last.key))
            self.send("log", f"Último campo salvo em {path}")
        except (OSError, ValueError, RuntimeError) as e:
            messagebox.showerror("Erro ao salvar", str(e))

    def send(self, kind, payload):
        # Coalesce previews, but never drop errors or completion events.
        if kind == "done":
            with self.visual_lock:
                self.latest_visual.pop("status", None)
        if kind in ("frame", "field", "status", "metrics", "kpi", "bestiary"):
            with self.visual_lock:
                self.latest_visual[kind] = payload
        else:
            self.q.put_nowait((kind, payload))

    def drain_events(self, is_visible=True):
        """Process queued worker events; skips thumbnail rendering when tab is hidden to save CPU."""
        with self.visual_lock:
            visual = list(self.latest_visual.items())
            self.latest_visual.clear()
        for item in visual:
            self.q.put_nowait(item)
        changed_tab = False
        try:
            while True:
                kind, p = self.q.get_nowait()
                if kind == "frame":
                    if is_visible:
                        im = Image.fromarray(p)
                        bw = max(520, self.preview_box.winfo_width() - 8)
                        bh = max(320, self.preview_box.winfo_height() - 8)
                        im.thumbnail((bw, bh))
                        photo = ImageTk.PhotoImage(im)
                        self.preview.configure(image=photo, text="")
                        self.preview.image = photo
                elif kind == "field":
                    self.last_hunt = p
                    self.save_btn.configure(state="normal" if p is not None else "disabled")
                elif kind == "char_name":
                    if p and p != self.char_name.get().strip():
                        self.char_name.set(p)
                        self._persist_ui_prefs()
                        changed_tab = True
                        self._append_log(f"PERFIL | Personagem reconhecido automaticamente: {p}")
                elif kind == "log":
                    self._append_log(p)
                    self.profile.log_path.parent.mkdir(parents=True, exist_ok=True)
                    with self.profile.log_path.open("a", encoding="utf8") as f:
                        f.write(datetime.datetime.now().isoformat() + " " + p + "\n")
                    if p.startswith(("PARTY |", "PAUSADO |", "FORGE |")) and hasattr(self.studio, "party_hub"):
                        self.studio.party_hub.append_event(
                            f"{datetime.datetime.now().strftime('%H:%M:%S')} [{self.display_name()}] {p}"
                        )
                elif kind == "status":
                    self.status.set(p)
                elif kind == "metrics":
                    self.metrics.set(p)
                elif kind == "kpi":
                    st = p.get("state", "PRONTO")
                    if st != self.kpi_state.get():
                        changed_tab = True
                    self.kpi_state.set(st)
                    self.kpi_bless.set(p.get("blessings", "Aguardando"))
                    self.kpi_session.set(p.get("session", ""))
                    self.kpi_perf.set(p.get("perf", ""))
                elif kind == "bestiary":
                    self.kpi_bestiary.set(p.get("label", "—"))
                    self.bestiary_bar["value"] = p.get("pct", 0)
                elif kind == "hunt":
                    self.hunt.set(p)
                elif kind == "paused":
                    self.paused.set()
                    self.pause_btn.configure(state="normal", text="▶   Retomar")
                    self.kpi_state.set("PAUSADO")
                    self.status.set(p)
                    changed_tab = True
                    if self.sound_alert.get():
                        play_alert()
                elif kind == "done":
                    self.paused.clear()
                    self.start_btn.configure(state="normal")
                    self.pause_btn.configure(state="disabled", text="⏸   Pausar")
                    self.test_btn.configure(state="normal")
                    self.login_btn.configure(state="normal")
                    self.status.set(p)
                    self.kpi_state.set("PARADO")
                    changed_tab = True
                    if self.sound_alert.get() and p.startswith(("Parou", "Erro", "Zerando")):
                        play_alert()
        except queue.Empty:
            pass
        return changed_tab

    def toggle_pause(self):
        if not (self.worker and self.worker.is_alive()):
            return
        if self.paused.is_set():
            self.paused.clear()
            self.pause_btn.configure(text="⏸   Pausar")
            self.send("log", "RETOMADO | Execução retomada.")
        else:
            self.paused.set()
            self.pause_btn.configure(text="▶   Retomar")
            self.kpi_state.set("PAUSADO")
            self.status.set("Pausado • navegador mantido aberto. Clique em Retomar para continuar.")
            self.send("log", "PAUSADO | Bot pausado (navegador mantido aberto).")

    def open_bg_login(self):
        if self.worker and self.worker.is_alive():
            return
        self.stop.clear()
        self.paused.clear()
        self.start_btn.configure(state="disabled")
        self.pause_btn.configure(state="disabled", text="⏸   Pausar")
        self.test_btn.configure(state="disabled")
        self.login_btn.configure(state="disabled")

        def run_login():
            msg = f"Perfil [{self.display_name()}] salvo. Pode iniciar."
            try:
                self.send("status", "Abrindo Chrome dedicado para login (feche ao entrar no menu)...")
                self.send("log", f"2º PLANO | Abrindo Chrome dedicado em {self.profile.chrome_profile} para login.")
                last_check = 0.0
                with BrowserBackend(self.profile.chrome_profile, offscreen=False) as browser:
                    while browser.is_open() and not self.stop.is_set() and not emergency():
                        now_t = time.monotonic()
                        if now_t - last_check >= 1.5:
                            last_check = now_t
                            detected = browser.read_char_name_dom()
                            if detected:
                                self.send("char_name", detected)
                        if self.stop.wait(0.3):
                            break
            except Exception as exc:
                msg = "Erro no login 2º plano: " + str(exc)
                self.send("log", msg)
            finally:
                self.send("done", msg)

        self.worker = threading.Thread(target=run_login, daemon=True)
        self.worker.start()

    def start(self):
        if self.worker and self.worker.is_alive():
            return
        if sys.platform != "win32":
            return messagebox.showerror("Windows necessários", "Captura real disponível no Windows. Use screenshot para diagnosticar.")
        mode = self.mode.get()
        live = mode in ("cacada", "bestiario")
        move = live
        bestiary_on = mode == "bestiario"
        bg = self.bg_mode.get()
        self.live.set(live)
        self.move.set(move)
        self.bestiary_mode.set(bestiary_on)
        if live or move:
            try:
                require_execution_allowed()
            except RuntimeError as exc:
                return messagebox.showwarning("Execução bloqueada", str(exc))
        self._persist_ui_prefs()
        try:
            campaign = BestiaryCampaign(HUNTS, self.hunt.get(), confirmations=2, min_hunt_seconds=360.0) if bestiary_on else None
            ctrl = Controller(
                self.hunt.get(),
                max(1, self.runs.get()),
                max(1, self.deaths.get()),
                vocation=self.vocation.get(),
                resume_active=self.resume.get(),
                bestiary_campaign=campaign,
                auto_buy_blessings=bool(self.auto_buy_blessings.get()),
                renew_bless_and_pause_on_death=True,
                auto_forge_dust=bool(self.auto_forge_dust.get()),
                party_role=self.party_role.get(),
                self_heal=bg,
            )
        except Exception as e:
            return messagebox.showerror("Configuração", str(e))
        self.stop.clear()
        self.paused.clear()
        self.start_btn.configure(state="disabled")
        self.pause_btn.configure(state="normal", text="⏸   Pausar")
        self.test_btn.configure(state="disabled")
        self.login_btn.configure(state="disabled")
        self.last_hunt = None
        self.save_btn.configure(state="disabled")
        self.worker = threading.Thread(target=self.loop, args=(ctrl, live, move, bg), daemon=True)
        self.worker.start()

    def test_start(self):
        try:
            require_menu_validation_allowed()
        except RuntimeError as exc:
            return messagebox.showwarning("Validação bloqueada", str(exc))
        if self.worker and self.worker.is_alive():
            return
        if sys.platform != "win32":
            return messagebox.showerror("Windows necessários", "Teste real disponível no Windows.")
        self.stop.clear()
        self.paused.clear()
        self.start_btn.configure(state="disabled")
        self.pause_btn.configure(state="disabled")
        self.test_btn.configure(state="disabled")
        self.login_btn.configure(state="disabled")
        self.worker = threading.Thread(target=self.test_menus, daemon=True)
        self.worker.start()

    def test_menus(self):
        result = "Teste interrompido."
        try:
            import mss, pyautogui as pag
            pag.FAILSAFE = True
            pag.PAUSE = 0
            check_tesseract(self.cfg)
            self.send("log", "BUILD | " + json.dumps(build_info(), ensure_ascii=False))
            self.send("log", "DPI | " + DPI_MODE + " | teste controlado de menus")
            for n in range(5, 0, -1):
                self.send("status", f"Volte ao Chrome para teste de menus: {n}")
                if self.stop.wait(1):
                    return
            mon = game_bounds()
            if mon is None:
                result = "Teste interrompido • janela Chrome do jogo fora de foco."
                return
            with mss.mss() as cap:
                def ready():
                    return not self.stop.is_set() and not emergency() and game_bounds() == mon

                def grab():
                    if not ready():
                        raise RuntimeError("Foco ou geometria mudou; captura interrompida.")
                    rgb = rgb_from_mss(cap.grab(mon))
                    if not ready():
                        raise RuntimeError("Foco mudou durante captura.")
                    return rgb

                def click(x, y):
                    if not ready():
                        raise RuntimeError("Foco mudou antes do clique.")
                    pag.click(mon["left"] + x, mon["top"] + y)

                def preview(image, frame):
                    self.send("frame", overlay(image, [], frame.lines, frame.state().value + " | " + frame.source, self.cfg, frame.hits))

                result = execute(grab, click, ready, self.stop.wait, lambda msg: self.send("log", msg), preview, read_text=ocr, vocation=self.vocation.get())
        except Exception as exc:
            result = "Teste interrompido • " + str(exc)
        finally:
            self.send("log", result)
            self.send("done", result)

    def replay(self):
        files = list((ROOT / "capturas").glob("Campo_*.png"))
        if not files:
            return self.offline()
        self.offline(str(max(files, key=lambda f: f.stat().st_mtime_ns)))

    def offline(self, path=None):
        if self.worker and self.worker.is_alive():
            return messagebox.showinfo("Revisão", "Pare a captura desta aba para rever uma imagem.")
        path = path or filedialog.askopenfilename(filetypes=[("Imagens", "*.png *.jpg *.jpeg *.webp")])
        if not path:
            return

        def run():
            try:
                image = np.asarray(Image.open(path).convert("RGB"))
                saved = Path(path).name.lower().startswith("campo_")
                if not saved:
                    check_tesseract(self.cfg)
                screen = None if saved else analyze(image, ocr)
                if saved or screen.state() == State.HUNT:
                    field = field_from_file(image)
                    observation = process_field(field)
                    objs, marks = observation.objects, observation.marks
                    key, scores, hints = observation.key, observation.scores, observation.hints
                    self.send("frame", draw(overlay(field, marks, [], "", self.cfg), marks, key, hints, observation.dash_target))
                    self.send("log", f"Mapa {field.shape[1]}x{field.shape[0]} | " + resumo(marks, key))
                    self.send("status", Path(path).name + "   •   " + resumo(marks, key))
                    return
                lines = screen.lines
                self.send("frame", overlay(image, [], lines, screen.state().value + " | " + screen.source, self.cfg, screen.hits))
                self.send("log", screen.state().value + " | " + screen.source)
                if screen.state() == State.UNKNOWN:
                    self.send("log", "Sem correspondência. Confira a escala do Windows e o zoom do Chrome.")
            except Exception as e:
                self.send("log", "Erro OCR: " + str(e))

        threading.Thread(target=run, daemon=True).start()

    def loop(self, ctrl, live, move, background=False):
        """Windows diagnostic or live hunt loop; supports foreground or dedicated background Chrome."""
        done_msg = "Execução encerrada." if (live or move) else "Diagnóstico encerrado. Nenhum comando de jogo enviado."
        cfg = getattr(self, "cfg", CFG)
        try:
            if live or move:
                require_execution_allowed()
            mss_mod = None
            pag = None
            if not background:
                import mss as mss_mod
                if live or move:
                    import pyautogui as pag
                    pag.FAILSAFE = True
                    pag.PAUSE = 0
            check_tesseract(cfg)
            self.send("log", "BUILD | " + json.dumps(build_info(), ensure_ascii=False))
            source_desc = "Chrome dedicado em 2º plano (sem mouse/teclado globais)" if background else "captura RGB da janela Chrome autorizada"
            self.send("log", "DPI | " + DPI_MODE + " | " + source_desc)
            mode_label = ("execução em 2º plano" if live else "diagnóstico em 2º plano") if background else ("execução autônoma" if live else "diagnóstico")
            if not background:
                for n in range(5, 0, -1):
                    self.send("status", f"Volte ao Chrome para {mode_label}: {n}")
                    if self.stop.wait(1):
                        return
            else:
                self.send("status", "Iniciando Chrome dedicado em segundo plano...")
            feedback = Feedback()
            proj_tracker = ProjectileTracker()
            auto_study_var = getattr(self, "auto_study", None)
            study_rec = StudyRecorder(ROOT / "capturas" / "estudo") if (auto_study_var is not None and bool(auto_study_var.get())) else None
            profile = getattr(self, "profile", ACTIVE_PROFILE)
            party_role = getattr(ctrl, "party_role", "solo")
            party_bus = PartyBus(profile.party_bus_path, profile.name) if party_role in ("leader", "member") else None
            party_size_var = getattr(self, "party_size", None)
            party_expected = max(2, int(party_size_var.get())) if party_size_var is not None else 3
            char_name_var = getattr(self, "char_name", None)
            my_char_name = char_name_var.get().strip() if char_name_var is not None else ""
            party_members_var = getattr(self, "party_members", None)
            configured_nicks = [n.strip() for n in (party_members_var.get() if party_members_var is not None else "").split(",") if n.strip()]
            last_party_sync = 0.0
            last_party_action = 0.0
            last_char_probe = 0.0
            party_pause_seen = party_bus.pause_all_timestamp() if party_bus is not None else 0.0
            last = ""
            last_report = 0.0
            last_failure = 0.0
            last_bestiary = 0.0
            last_bestiary_summary = ""
            last_unknown_ocr = 0.0
            last_wait_log = ""
            last_wait_at = 0.0
            init_prefs = self._read_live_prefs() if hasattr(self, "_read_live_prefs") else {}
            last_ui_vocation = init_prefs.get("vocation", ctrl.vocation)
            last_ui_hunt = init_prefs.get("hunt", ctrl.hunt)
            last_ui_profile = init_prefs.get("combat_profile")
            last_ui_mob_trigger = init_prefs.get("mob_trigger")
            tactics = (
                CombatTactics(last_ui_profile, last_ui_mob_trigger)
                if last_ui_profile
                else None
            )
            telemetry = HuntTelemetryCollector(
                ROOT / "reports" / "hunt_telemetry.jsonl",
                ROOT / "reports" / "profile_tuning.json",
            )
            last_ui_mode = init_prefs.get("mode", "bestiario" if ctrl.bestiary_campaign is not None else ("cacada" if live else "diagnostico"))
            last_ui_runs = init_prefs.get("max_runs", ctrl.max_runs)
            last_ui_deaths = init_prefs.get("max_deaths", ctrl.max_deaths)
            last_ui_resume = init_prefs.get("resume_active", ctrl.resume_active)
            last_ui_bless = init_prefs.get("auto_buy_blessings", ctrl.auto_buy_blessings)
            last_ui_forge = init_prefs.get("auto_forge_dust", ctrl.auto_forge_dust)
            last_dash_at = -100.0
            DASH_COOLDOWN_S = 8.0
            hunt_started_at = None
            started = time.monotonic()
            frames = 0
            last_state = None
            previous_frame_start = None
            observed_runs = observed_wins = observed_deaths = 0
            unknown_streak = 0
            last_hunt_name = ctrl.hunt
            with contextlib.ExitStack() as stack:
                if background:
                    browser = stack.enter_context(BrowserBackend(profile.chrome_profile, offscreen=False))
                    cap = None
                else:
                    browser = None
                    cap = stack.enter_context(mss_mod.mss())

                pause_ev = getattr(self, "paused", None)
                def is_paused():
                    return bool(pause_ev is not None and pause_ev.is_set())

                def release_bg_keys():
                    if browser is not None:
                        browser.release_keys()

                def do_click(target, mon):
                    if self.stop.is_set() or emergency() or is_paused():
                        return False
                    if browser is not None:
                        return browser.click_norm(target)
                    if not pag or game_bounds() != mon:
                        return False
                    tx, ty = target
                    if not (0 < tx < 1 and 0 < ty < 1):
                        return False
                    pag.click(mon["left"] + round(mon["width"] * tx), mon["top"] + round(mon["height"] * ty))
                    return True

                def do_dash(target, mon):
                    if self.stop.is_set() or emergency() or is_paused() or not target:
                        return False
                    if browser is not None:
                        return browser.dash_toward(target)
                    if not pag or game_bounds() != mon:
                        return False
                    tx, ty = target
                    if not (0 < tx < 1 and 0 < ty < 1):
                        return False
                    pag.moveTo(mon["left"] + round(mon["width"] * tx), mon["top"] + round(mon["height"] * ty))
                    pag.press("space")
                    return True

                def hold_key(key, mon, hold_scale=1.0, step_pause_s=0.0):
                    if not key or len(key) > 2 or any(c not in ("w", "a", "s", "d") for c in key):
                        return False
                    if self.stop.is_set() or emergency() or is_paused():
                        return False
                    hold_s = max(0.05, float(cfg.get("movement_hold", 0.18)) * max(0.35, min(1.2, float(hold_scale))))
                    if browser is not None:
                        ok = browser.hold_key(
                            key,
                            hold_s,
                            stop_check=lambda: self.stop.is_set() or emergency() or is_paused(),
                            wait_fn=self.stop.wait,
                            keep_held=(step_pause_s <= 0.0),
                        )
                        if ok and step_pause_s > 0.0:
                            self.stop.wait(min(0.25, float(step_pause_s)))
                        return ok
                    if not pag or game_bounds() != mon:
                        return False
                    for ch in key:
                        pag.keyDown(ch)
                    try:
                        deadline = time.monotonic() + hold_s
                        while time.monotonic() < deadline:
                            if self.stop.is_set() or emergency() or is_paused() or game_bounds() != mon:
                                return False
                            if self.stop.wait(min(0.02, max(0.0, deadline - time.monotonic()))):
                                return False
                    finally:
                        for ch in key:
                            pag.keyUp(ch)
                    if step_pause_s > 0.0:
                        self.stop.wait(min(0.25, float(step_pause_s)))
                    return True

                try:
                    while not self.stop.is_set() and not emergency():
                        if party_bus is not None:
                            pts = party_bus.pause_all_timestamp()
                            if pts > party_pause_seen:
                                party_pause_seen = pts
                                if pause_ev is not None and not pause_ev.is_set():
                                    pause_ev.set()
                                    self.send("paused", "Pausa global da Party recebida.")
                                    self.send("log", "PARTY | Pausa global acionada.")
                        if is_paused():
                            release_bg_keys()
                            if party_bus is not None and (time.monotonic() - last_party_sync) >= 0.8:
                                party_bus.publish(
                                    role=party_role,
                                    char_name=my_char_name,
                                    state="PAUSADO",
                                    protected=ctrl.protected,
                                    forge_done=not ctrl.forge_pending,
                                    ready_for_hunt=False,
                                    in_hunt=False,
                                    paused=True,
                                    dead=ctrl.pause_after_temple,
                                    hunt=ctrl.hunt,
                                    expected_size=party_expected,
                                )
                                last_party_sync = time.monotonic()
                            self.send("status", "Pausado • navegador mantido aberto. Clique em Retomar para continuar.")
                            self.send("kpi", {
                                "state": "PAUSADO",
                                "blessings": "5/5 OK" if ctrl.protected else ("Retomada" if ctrl._resumed_run else "Aguardando"),
                                "session": f"{observed_runs} partidas · {observed_wins} vit · {observed_deaths} mortes",
                                "perf": "PAUSADO",
                            })
                            if self.stop.wait(0.2):
                                break
                            continue
                        begin = time.perf_counter()
                        mon = None
                        try:
                            if browser is not None:
                                if not browser.is_open():
                                    done_msg = "Navegador em segundo plano fechado."
                                    break
                                captured = time.perf_counter()
                                image = browser.grab_rgb()
                                capture_ms = (time.perf_counter() - captured) * 1000
                            else:
                                mon = game_bounds()
                                if mon is None:
                                    self.send("status", "Em espera: jogo fora de foco. Nenhum comando enviado.")
                                    self.send("field", None)
                                    if self.stop.wait(0.3):
                                        break
                                    continue
                                captured = time.perf_counter()
                                image = rgb_from_mss(cap.grab(mon))
                                capture_ms = (time.perf_counter() - captured) * 1000
                                if game_bounds() != mon:
                                    continue
                        except MemoryError:
                            release_bg_keys()
                            gc.collect()
                            self.send("log", "MEMORIA | Pico de RAM na captura; liberando memória e continuando...")
                            if self.stop.wait(0.6):
                                break
                            continue

                        # Auto-detect logged-in character name via DOM to rename the top tab cleanly.
                        now_probe = time.monotonic()
                        if browser is not None and (not my_char_name or (now_probe - last_char_probe) >= 15.0) and (now_probe - last_char_probe) >= 2.0:
                            last_char_probe = now_probe
                            detected_name = _clean_char_name(browser.read_char_name_dom())
                            if detected_name and detected_name != my_char_name:
                                my_char_name = detected_name
                                self.send("char_name", detected_name)

                        # Hot-reload Hunt, Mode, Vocation & toggles live without closing Chrome or restarting.
                        cur_prefs = self._read_live_prefs() if hasattr(self, "_read_live_prefs") else {}
                        if cur_prefs:
                            prefs_changed = False
                            cur_ui_voc = cur_prefs.get("vocation", last_ui_vocation)
                            if cur_ui_voc != last_ui_vocation:
                                last_ui_vocation = cur_ui_voc
                                ctrl.vocation = cur_ui_voc
                                ctrl.phase = ""
                                ctrl.voc_waits = 0
                                if not ctrl.in_run:
                                    ctrl.verified_vocation = None
                                    ctrl.vocation_selected = False
                                    ctrl.protected = False
                                prefs_changed = True
                                self.send("log", f"CONFIG | Vocação atualizada ao vivo para: {cur_ui_voc}")

                            cur_ui_hunt = cur_prefs.get("hunt", last_ui_hunt)
                            if cur_ui_hunt and cur_ui_hunt != last_ui_hunt:
                                last_ui_hunt = cur_ui_hunt
                                ctrl.hunt = cur_ui_hunt
                                last_hunt_name = cur_ui_hunt
                                last_bestiary_summary = ""
                                if ctrl.bestiary_campaign is not None:
                                    ctrl.bestiary_campaign = BestiaryCampaign(HUNTS, cur_ui_hunt, confirmations=2, min_hunt_seconds=360.0)
                                if not ctrl.in_run:
                                    ctrl.phase = ""
                                    ctrl.hunt_waits = 0
                                prefs_changed = True
                                self.send("log", f"CONFIG | Hunt atualizada ao vivo para: {cur_ui_hunt}")

                            cur_ui_mode = cur_prefs.get("mode", last_ui_mode)
                            if cur_ui_mode != last_ui_mode:
                                last_ui_mode = cur_ui_mode
                                live = cur_ui_mode in ("cacada", "bestiario")
                                move = live
                                if cur_ui_mode == "bestiario":
                                    ctrl.bestiary_campaign = BestiaryCampaign(HUNTS, ctrl.hunt, confirmations=2, min_hunt_seconds=360.0)
                                else:
                                    ctrl.bestiary_campaign = None
                                    last_bestiary_summary = ""
                                    self.send("bestiary", {"label": "—", "pct": 0})
                                if not live:
                                    release_bg_keys()
                                prefs_changed = True
                                mode_labels = {"diagnostico": "Diagnóstico", "cacada": "Caçada Autônoma", "bestiario": "Zerando Bestiário"}
                                self.send("log", f"CONFIG | Modo atualizado ao vivo para: {mode_labels.get(cur_ui_mode, cur_ui_mode)}")

                            cur_ui_profile = cur_prefs.get("combat_profile", last_ui_profile)
                            cur_ui_mob = cur_prefs.get("mob_trigger", last_ui_mob_trigger)
                            if cur_ui_profile != last_ui_profile or cur_ui_mob != last_ui_mob_trigger:
                                last_ui_profile = cur_ui_profile
                                last_ui_mob_trigger = cur_ui_mob
                                if cur_ui_profile:
                                    if tactics is None:
                                        tactics = CombatTactics(cur_ui_profile, cur_ui_mob)
                                    else:
                                        tactics.configure(cur_ui_profile, cur_ui_mob)
                                prefs_changed = True
                                plabel = COMBAT_PROFILES.get(cur_ui_profile, {}).get("label", cur_ui_profile)
                                self.send("log", f"CONFIG | Perfil de caçada ao vivo: {plabel} (kite ≥ {cur_ui_mob} mobs)")

                            if cur_prefs.get("max_runs", last_ui_runs) != last_ui_runs:
                                last_ui_runs = cur_prefs["max_runs"]
                                ctrl.max_runs = last_ui_runs
                                prefs_changed = True
                            if cur_prefs.get("max_deaths", last_ui_deaths) != last_ui_deaths:
                                last_ui_deaths = cur_prefs["max_deaths"]
                                ctrl.max_deaths = last_ui_deaths
                                prefs_changed = True
                            if cur_prefs.get("resume_active", last_ui_resume) != last_ui_resume:
                                last_ui_resume = cur_prefs["resume_active"]
                                ctrl.resume_active = last_ui_resume
                                prefs_changed = True
                            if cur_prefs.get("auto_buy_blessings", last_ui_bless) != last_ui_bless:
                                last_ui_bless = cur_prefs["auto_buy_blessings"]
                                ctrl.auto_buy_blessings = last_ui_bless
                                prefs_changed = True
                            if cur_prefs.get("auto_forge_dust", last_ui_forge) != last_ui_forge:
                                last_ui_forge = cur_prefs["auto_forge_dust"]
                                ctrl.auto_forge_dust = last_ui_forge
                                prefs_changed = True
                            if prefs_changed:
                                save_cfg({
                                    "hunt": last_ui_hunt,
                                    "vocation": last_ui_vocation,
                                    "combat_profile": last_ui_profile or "equilibrado",
                                    "mob_trigger": last_ui_mob_trigger or 6,
                                    "mode": last_ui_mode,
                                    "max_runs": last_ui_runs,
                                    "max_deaths": last_ui_deaths,
                                    "resume_active": last_ui_resume,
                                    "auto_buy_blessings": last_ui_bless,
                                    "auto_forge_dust": last_ui_forge,
                                }, profile=profile)

                        boss_rec = getattr(self, "boss_rec", None)
                        boss_recording = bool(boss_rec is not None and boss_rec.active)
                        # In 2nd-plane mode, read Temple & Hunts directly from DOM (<2ms) instead of slow 2x Tesseract (~4s/frame).
                        if browser is not None:
                            allow_ocr = (not boss_recording) and (last_state == State.UNKNOWN and (time.monotonic() - last_unknown_ocr >= 2.5))
                            use_live_ocr = False
                        else:
                            allow_ocr = (not boss_recording) and (last_state != State.UNKNOWN or (time.monotonic() - last_unknown_ocr >= 2.5))
                            use_live_ocr = live
                        screen = analyze(image, ocr if allow_ocr else (lambda _: []), use_live_ocr)
                        state = screen.state()
                        if state == State.TEMPLE and live and browser is not None:
                            dom_temple = browser.read_temple_dom()
                            if isinstance(dom_temple, (list, tuple)) and dom_temple:
                                screen.lines = list(screen.lines) + [Line(t, x, y, w, h) for t, x, y, w, h in dom_temple]
                                b_info = inspect_regular_blessings(screen)
                                screen.source = "DOM | " + ("5/5 blessings regulares" if b_info["confirmed"] else f"blessings {b_info['count']}/5")
                            elif not allow_ocr:
                                screen = analyze(image, ocr, True)
                                state = screen.state()
                        if state == State.HUNTS and live and browser is not None:
                            dom_hunts = browser.read_hunts_dom(HUNTS)
                            dom_footer = browser.read_hunts_footer_dom()
                            dom_combined = (list(dom_hunts) if isinstance(dom_hunts, (list, tuple)) else []) + (
                                list(dom_footer) if isinstance(dom_footer, (list, tuple)) else []
                            )
                            if dom_combined:
                                screen.lines = list(screen.lines) + [Line(t, x, y, w, h) for t, x, y, w, h in dom_combined]
                                screen.source = "DOM | hunts + rodape"
                            elif not allow_ocr:
                                screen = analyze(image, ocr, True)
                                state = screen.state()
                        if state != State.HUNT:
                            release_bg_keys()
                        if state == State.UNKNOWN and allow_ocr:
                            last_unknown_ocr = time.monotonic()
                        if state == State.UNKNOWN:
                            unknown_streak += 1
                        else:
                            unknown_streak = 0
                        if state == State.HUNT and hunt_started_at is None:
                            hunt_started_at = time.monotonic()
                            if tactics is not None:
                                tactics.reset()
                            pcfg_now = get_profile(last_ui_profile, last_ui_mob_trigger)
                            telemetry.start_hunt(
                                ctrl.hunt,
                                ctrl.verified_vocation or ctrl.vocation,
                                pcfg_now["key"],
                                pcfg_now["mob_trigger"],
                                hunt_started_at,
                            )
                        elif state in (State.WIN, State.DEATH, State.MAIN):
                            if telemetry.active:
                                rec_t = telemetry.flush(state.value, time.monotonic())
                                if rec_t:
                                    self.send(
                                        "log",
                                        f"TELEMETRIA | {rec_t['hunt']} ({rec_t['profile']}, X={rec_t['mob_trigger']}): "
                                        f"Âncora {rec_t['phase_pct'].get('ancora', 0)}% · Kite {rec_t['phase_pct'].get('kite_devagar', 0)}% · "
                                        f"Retorno XP {rec_t['phase_pct'].get('retornar_xp', 0)}% | "
                                        f"Mobs {rec_t['avg_mobs']} (pico {rec_t['mob_peak']}) · Orbs {rec_t['avg_orbs']} · "
                                        f"Danos {rec_t['damage_events']} | {rec_t['suggestion']}",
                                    )
                            if state == State.WIN and ctrl.bestiary_campaign is not None and browser is not None and state != last_state:
                                texts = browser.read_bestiary_tracker()
                                if texts:
                                    snap = parse_bestiary_texts(texts)
                                    ctrl.bestiary_campaign.observe(snap, victory=True)
                                    ctrl.bestiary_campaign.observe(snap, victory=True)
                            hunt_started_at = None
                            if tactics is not None:
                                tactics.reset()
                            if study_rec is not None:
                                study_rec.reset_hunt()
                        if state in (State.WIN, State.DEATH) and state != last_state:
                            observed_runs += 1
                            observed_wins += state == State.WIN
                            observed_deaths += state == State.DEATH
                        last_state = state
                        rect = campo(image) if state == State.HUNT else None
                        result = None
                        observation = None
                        if rect:
                            x0, y0, x1, y1 = rect
                            crop = image[y0:y1, x0:x1]
                            if live and move:
                                feedback.observe(crop)
                            observation = process_field(
                                crop,
                                feedback.previous,
                                tuple(feedback.blocked),
                                tuple(feedback.recent),
                                allow_diagonals=bool(live and move),
                                projectile_tracker=proj_tracker if (live and move) else None,
                                now=time.monotonic(),
                                tactics=tactics if (live and move) else None,
                            )
                            result = observation.result()
                            # If resumed mid-hunt without visiting MAIN yet, read the player's nameplate directly above the HP bar once.
                            if not my_char_name and result.get("player") is not None and (time.monotonic() - last_char_probe) >= 1.5:
                                try:
                                    import cv2 as _cv2
                                    px_p, py_p = result["player"]
                                    ch, cw = crop.shape[:2]
                                    ny0, ny1 = max(0, py_p - 68), max(0, py_p - 46)
                                    nx0, nx1 = max(0, px_p - 75), min(cw, px_p + 75)
                                    if ny1 - ny0 >= 10 and nx1 - nx0 >= 30:
                                        ncrop = _cv2.resize(crop[ny0:ny1, nx0:nx1], None, fx=3, fy=3, interpolation=_cv2.INTER_CUBIC)
                                        for item in ocr(ncrop):
                                            cand = _clean_char_name(item.text)
                                            if cand and not any(w in cand.lower() for w in ("exori", "exevo", "utamo", "utevo", "exura", "nivel", "voce")):
                                                my_char_name = cand
                                                self.send("char_name", cand)
                                                break
                                except Exception:
                                    pass
                            self.send("field", observation)
                            tag = "2º Plano" if background else ("Execução" if live else "Diagnóstico")
                            msg = f"CACADA | {tag} | " + resumo(observation.marks, observation.key)
                            now_m = time.monotonic()
                            burst_until = getattr(self, "burst_until", 0.0)
                            if burst_until and now_m <= burst_until and (now_m - getattr(self, "burst_last", 0.0)) >= 0.48:
                                path = save_observation(observation, ROOT / "capturas" / "estudo", origin="study-burst", capture_ms=capture_ms)
                                self.burst_last = now_m
                                self.burst_saved = getattr(self, "burst_saved", 0) + 1
                                if self.burst_saved >= 10 or now_m + 0.48 > burst_until:
                                    self.burst_until = 0.0
                                    self.send("log", f"ESTUDO | Burst concluído: {self.burst_saved} frames salvos em capturas/estudo/ ({path.name})")
                            elif study_rec is not None:
                                rec = study_rec.maybe_record(
                                    observation,
                                    hunt_name=ctrl.hunt,
                                    capture_ms=capture_ms,
                                    processing_ms=observation.elapsed_ms,
                                    now=now_m,
                                )
                                if rec is not None:
                                    r_path, r_tag, r_drop = rec
                                    extra = f" (-{round(r_drop * 100)}% HP)" if r_drop else ""
                                    self.send("log", f"ESTUDO | Auto-captura [{r_tag}]{extra}: {r_path.name}")
                            if ctrl.bestiary_campaign is not None and now_m - last_bestiary >= 8.0:
                                texts = browser.read_bestiary_tracker() if browser is not None else []
                                snap = parse_bestiary_texts(texts) if texts else read_bestiary_ocr(image, ocr)
                                hunt_elapsed = 0.0 if hunt_started_at is None else (now_m - hunt_started_at)
                                done_now = ctrl.bestiary_campaign.observe(snap, elapsed_s=hunt_elapsed)
                                pct = round(100 * snap.completed / snap.total) if snap.total else 0
                                self.send("bestiary", {"label": f"{ctrl.hunt} · {snap.summary()}", "pct": pct})
                                summary = f"{ctrl.hunt} | {snap.summary()}" + (" | COMPLETO" if done_now else "")
                                if summary != last_bestiary_summary:
                                    self.send("log", "BESTIARIO | " + summary)
                                    last_bestiary_summary = summary
                                last_bestiary = now_m
                            studio_ref = getattr(self, "studio", None)
                            tab_visible = (studio_ref is None) or (getattr(studio_ref, "active_tab", None) == profile.name)
                            if tab_visible:
                                self.send("frame", draw(overlay(observation.field, observation.marks, [], "", cfg), observation.marks, observation.key, observation.hints, observation.dash_target))
                            if result["player"] is None and now_m - last_failure >= 10:
                                path = save_observation(observation, ROOT / "capturas" / "falhas", origin="live-failure" if live else "passive-live-failure", capture_ms=capture_ms)
                                self.send("log", "FALHA SALVA | " + path.name)
                                last_failure = now_m
                            msg += " | " + result["reason"]
                        else:
                            feedback = Feedback()
                            proj_tracker.reset()
                            release_bg_keys()
                            self.send("field", None)
                            tag = "2º Plano" if background else ("Execução" if live else "Diagnóstico")
                            msg = f"{state.value} | {tag} | {screen.source}"
                            if state == State.UNKNOWN:
                                msg += f" | {image.shape[1]}x{image.shape[0]}"
                            if state == State.HUNT:
                                msg += " | Bordas não confirmadas; sem sugestão"
                            studio_ref = getattr(self, "studio", None)
                            tab_visible = (studio_ref is None) or (getattr(studio_ref, "active_tab", None) == profile.name)
                            if tab_visible:
                                self.send("frame", overlay(image, [], screen.lines, msg, cfg, screen.hits))
                        if boss_recording:
                            boss_rect = rect if rect is not None else campo(image)
                            b_res = boss_rec.record_frame(
                                image,
                                field_rect=boss_rect,
                                state=state.value,
                                source=screen.source,
                                observation=observation,
                                capture_ms=capture_ms,
                                now=time.monotonic(),
                            )
                            if b_res is not None:
                                b_done, b_dir, b_cnt = b_res
                                if b_done:
                                    self.send("log", f"BOSS | Gravação concluída: {b_cnt} frames salvos em {b_dir.relative_to(ROOT)}")
                                else:
                                    msg = f"GRAVANDO BOSS ({b_cnt}/{boss_rec.max_frames}) | " + msg
                        if live:
                            click_wait = 0.34 if browser is not None else 0.45
                            if browser is not None and state == State.UNKNOWN and not ctrl.in_run and ctrl.phase != "starting":
                                if browser.dismiss_patch_notes():
                                    self.send("log", "CLICK | Fechar notas da atualizacao (DOM)")
                                    if self.stop.wait(click_wait):
                                        break
                                    continue
                                if unknown_streak >= 3 and unknown_streak % 3 == 0:
                                    if browser.close_any_modal_dom():
                                        self.send("log", "RECUPERAR | Tela inesperada; fechando modal para voltar ao menu")
                                        if self.stop.wait(0.25):
                                            break
                                        continue
                            unknown_limit = 24 if ctrl.phase == "starting" else (12 if ctrl.in_run else 4)
                            if state == State.UNKNOWN and (ctrl.in_run or ctrl.protected or ctrl._resumed_run or ctrl.phase == "starting") and unknown_streak < unknown_limit:
                                if self.stop.wait(0.25 if ctrl.phase == "starting" else 0.16):
                                    break
                                continue
                            if party_bus is not None and (time.monotonic() - last_party_sync) >= 0.45:
                                ready_now = (
                                    state == State.MAIN
                                    and ctrl.protected
                                    and not ctrl.forge_pending
                                    and not ctrl.pause_after_temple
                                    and not is_paused()
                                )
                                party_bus.publish(
                                    role=party_role,
                                    char_name=my_char_name,
                                    state=state.value,
                                    protected=ctrl.protected,
                                    forge_done=not ctrl.forge_pending,
                                    ready_for_hunt=ready_now,
                                    in_hunt=(state == State.HUNT),
                                    paused=is_paused(),
                                    dead=(state == State.DEATH or ctrl.pause_after_temple),
                                    hunt=ctrl.hunt,
                                    expected_size=party_expected,
                                )
                                barrier = party_bus.evaluate_barrier(party_expected)
                                if party_role == "leader":
                                    ctrl.party_ready = bool(barrier["ready"])
                                last_party_sync = time.monotonic()
                            action = ctrl.decide(screen)
                            if ctrl.hunt != last_hunt_name:
                                last_ui_hunt = ctrl.hunt
                                self.send("hunt", ctrl.hunt)
                                self.send("log", f"BESTIARIO | Avançando para próxima hunt: {ctrl.hunt}")
                                last_hunt_name = ctrl.hunt
                                last_bestiary_summary = ""
                            if action.kind == "recover_menu":
                                release_bg_keys()
                                if browser is not None:
                                    browser.close_any_modal_dom()
                                self.send("log", "RECUPERAR | " + action.reason)
                                if self.stop.wait(0.25):
                                    break
                                continue
                            if action.kind == "stop":
                                release_bg_keys()
                                if browser is not None and pause_ev is not None:
                                    pause_ev.set()
                                    self.send("paused", action.reason + " (navegador mantido aberto)")
                                    self.send("log", "PAUSADO | " + action.reason + " (navegador mantido aberto)")
                                    continue
                                self.send("log", "PAROU | " + action.reason)
                                done_msg = "Parou | " + action.reason
                                break
                            if action.kind == "pause":
                                release_bg_keys()
                                if pause_ev is not None:
                                    pause_ev.set()
                                self.send("paused", action.reason)
                                self.send("log", "PAUSADO | " + action.reason)
                                continue
                            if action.kind == "party_wait":
                                release_bg_keys()
                                now_p = time.monotonic()
                                if browser is not None and party_bus is not None:
                                    if party_role == "member" and (now_p - last_party_action) >= 1.5:
                                        last_party_action = now_p
                                        if browser.accept_party_invite_dom():
                                            self.send("log", "PARTY | Convite de party aceito automaticamente (DOM).")
                                    elif party_role == "leader" and (now_p - last_party_action) >= 3.5:
                                        last_party_action = now_p
                                        barrier = party_bus.evaluate_barrier(party_expected)
                                        nicks = list(dict.fromkeys(configured_nicks + barrier.get("member_nicks", [])))
                                        for nick in nicks:
                                            inv = browser.invite_party_member_dom(nick)
                                            if inv.get("status") == "invited":
                                                self.send("log", f"PARTY | Convite enviado para {nick} (DOM).")
                                continue
                            if action.kind == "forge":
                                release_bg_keys()
                                if browser is not None:
                                    self.send("log", "FORGE | Abrindo Exaltation Forge -> Conversion -> Aumentar limite de dust...")
                                    fres = browser.run_forge_dust_limit_dom(
                                        stop_check=lambda: self.stop.is_set() or emergency() or is_paused(),
                                        wait_fn=self.stop.wait,
                                    )
                                    self.send("log", f"FORGE | {fres.get('status')} | {fres.get('detail')}")
                                else:
                                    self.send("log", "FORGE | Exaltation Forge automática requer modo 2º Plano (DOM); pulando.")
                                ctrl.forge_pending = False
                                if self.stop.wait(0.25):
                                    break
                                continue
                            handled_wait = False
                            if action.kind == "click" and action.target:
                                if do_click(action.target, mon):
                                    self.send("log", "CLICK | " + action.reason)
                                    if self.stop.wait(click_wait):
                                        break
                                    continue
                            elif action.kind == "move" and move and observation is not None:
                                now_dash = time.monotonic()
                                dashed = False
                                if observation.dash_target is not None and rect is not None and (now_dash - last_dash_at) >= DASH_COOLDOWN_S:
                                    x0r, y0r, _, _ = rect
                                    ih, iw = image.shape[:2]
                                    dx_px, dy_px = observation.dash_target
                                    norm_dash = ((x0r + dx_px) / max(1, iw), (y0r + dy_px) / max(1, ih))
                                    if do_dash(norm_dash, mon):
                                        last_dash_at = now_dash
                                        dashed = True
                                        feedback.previous = None
                                        self.send("log", f"DASH | Esquiva de emergência (Espaço 6 SQM -> {dx_px},{dy_px})")
                                if not dashed and observation.key:
                                    if hold_key(
                                        observation.key,
                                        mon,
                                        hold_scale=observation.hold_scale,
                                        step_pause_s=observation.step_pause_s,
                                    ):
                                        feedback.issued(observation.key, observation.field)
                                        if tactics is not None:
                                            tactics.record_step(observation.key, observation.tactical_phase, observation.hold_scale)
                                elif not dashed and observation.key is None:
                                    # Anchor / Hold position: release WASD cleanly so character stands still for max DPS!
                                    release_bg_keys()
                                    feedback.previous = None
                                if telemetry.active:
                                    p_pt = next(((x, y) for k, x, y in observation.marks if k == "player"), None)
                                    hp_r = estimate_player_hp(observation.field, p_pt) if p_pt else None
                                    pcfg_now = get_profile(last_ui_profile, last_ui_mob_trigger)
                                    telemetry.observe(
                                        marks=observation.marks,
                                        phase=observation.tactical_phase or "equilibrado",
                                        profile=pcfg_now["key"],
                                        mob_trigger=pcfg_now["mob_trigger"],
                                        dashed=dashed,
                                        hp_ratio=hp_r,
                                    )
                            else:
                                release_bg_keys()
                                if action.kind == "wait" and browser is not None:
                                    if state in (State.WIN, State.DEATH) and "fechar resultado" in action.reason.lower():
                                        if browser.click_result_ok_dom():
                                            self.send("log", "CLICK | Fechar resultado via OK (DOM)")
                                            handled_wait = True
                                            if self.stop.wait(click_wait):
                                                break
                                            continue
                                    elif state == State.TEMPLE and ctrl.auto_buy_blessings and "blessing regular" in action.reason:
                                        dom_buy = browser.buy_regular_blessing_dom()
                                        if dom_buy.get("status") == "clicked":
                                            ctrl.blessing_buys += 1
                                            ctrl.blessing_waits = 0
                                            self.send("log", f"CLICK | Comprar blessing regular (ouro/DOM): {dom_buy.get('label')}")
                                            handled_wait = True
                                            if self.stop.wait(click_wait):
                                                break
                                            continue
                                        if dom_buy.get("status") == "insufficient_gold":
                                            reason = f"Ouro insuficiente para comprar blessing regular ({dom_buy.get('label')})."
                                            if pause_ev is not None:
                                                ctrl.pause_after_temple = False
                                                pause_ev.set()
                                                self.send("paused", reason + " Navegador mantido aberto.")
                                                self.send("log", "PAUSADO | " + reason)
                                                continue
                                            self.send("log", "PAROU | " + reason)
                                            done_msg = "Parou | " + reason
                                            break
                                    elif state == State.HUNTS and "selecionar " in action.reason.lower():
                                        target_voc = ctrl.verified_vocation or ctrl.vocation
                                        if browser.select_hunts_vocation_dom(target_voc):
                                            ctrl.phase = "hunt_vocation"
                                            ctrl.voc_waits = 0
                                            self.send("log", f"CLICK | Selecionar {target_voc} em Personagens (DOM)")
                                            handled_wait = True
                                            if self.stop.wait(click_wait):
                                                break
                                            continue
                                    elif state == State.HUNTS and "nao localizada" in action.reason:
                                        if browser.scroll_hunt_into_view(ctrl.hunt, preferred_realm=HUNT_REALM.get(ctrl.hunt)):
                                            self.send("log", f"HUNTS | Rolando/alternando aba para exibir {ctrl.hunt}")
                                            handled_wait = True
                                            if self.stop.wait(0.25):
                                                break
                                            continue
                                if not handled_wait and action.kind == "wait" and action.reason:
                                    now_w = time.monotonic()
                                    if action.reason != last_wait_log or (now_w - last_wait_at) >= 2.5:
                                        self.send("log", "AGUARDANDO | " + action.reason)
                                        last_wait_log = action.reason
                                        last_wait_at = now_w
                        frames += 1
                        if frames % 300 == 0:
                            gc.collect()
                        elapsed = time.monotonic() - started
                        processing_ms = (time.perf_counter() - begin) * 1000 - capture_ms
                        fps = 0.0 if previous_frame_start is None else 1 / max(0.001, begin - previous_frame_start)
                        previous_frame_start = begin
                        bless_label = "5/5 OK" if ctrl.protected else ("Retomada" if ctrl._resumed_run else "Aguardando")
                        self.send("kpi", {
                            "state": state.value,
                            "blessings": bless_label,
                            "session": f"{observed_runs} partidas · {observed_wins} vit · {observed_deaths} mortes",
                            "perf": f"FPS {fps:.1f} · {capture_ms:.0f} ms · {elapsed:.0f} s",
                        })
                        self.send("metrics", f"Captura {capture_ms:.1f} ms | Processamento {processing_ms:.1f} ms | FPS {fps:.1f} | Sessão {elapsed:.0f} s | Partidas {observed_runs} | Vitórias {observed_wins} | Mortes {observed_deaths}")
                        self.send("status", msg)
                        now = time.monotonic()
                        if msg != last or now - last_report >= 2:
                            if state != State.HUNT or now - last_report >= 2:
                                self.send("log", msg)
                                if result:
                                    self.send("log", "FRAME | " + json.dumps({"result": result, "capture_ms": capture_ms, "processing_ms": processing_ms}, ensure_ascii=False))
                                last = msg
                                last_report = now
                        loop_delay = 0.015 if (rect or boss_recording) else (0.18 if browser is not None else cfg["ocr_interval"])
                        if self.stop.wait(loop_delay):
                            break
                finally:
                    release_bg_keys()
                    if party_bus is not None:
                        party_bus.remove()
                    boss_rec = getattr(self, "boss_rec", None)
                    if boss_rec is not None and boss_rec.active:
                        boss_rec.stop()
                    if telemetry.active:
                        telemetry.flush("INTERROMPIDA", time.monotonic())
                    if study_rec is not None and study_rec.saved_count > 0:
                        summarize_study(ROOT / "capturas" / "estudo", ROOT / "reports" / "study_summary.json")
        except Exception as e:
            self.send("log", "Erro: " + str(e))
            done_msg = "Erro | " + str(e)
        finally:
            self.send("done", done_msg)


class App:
    """VenoreBot V2.0 Studio: sleek top tab bar ([Perfil1] | [+ Adicionar perfil] | ... | [⚔ Party])."""

    HUNTS = HUNTS
    loop = AccountPane.loop
    send = AccountPane.send

    def __init__(self, root):
        self.root = root
        root.title(f"VenoreBot Studio • V{VERSION}")
        root.geometry("1280x860")
        root.minsize(1060, 740)
        root.configure(bg=PALETTE["bg"])

        self.panes = {}
        self._tab_widgets = {}
        self.active_tab = None
        self._update_info = None
        self._updating = False

        self._configure_theme()
        self._build_shell()

        # Load all existing created profiles into top tabs cleanly
        names = existing_profiles(ROOT)
        for idx, pname in enumerate(names, start=1):
            self._mount_profile(pname, idx)

        self.party_hub = PartyHubView(self.stage, self, PALETTE)
        self.party_hub.rebuild_roster()

        initial = ACTIVE_PROFILE.name if ACTIVE_PROFILE.name in self.panes else DEFAULT_PROFILE
        self.select_tab(initial)

        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(100, self.poll)
        root.after(1200, lambda: self.check_updates(silent=True))

    def _configure_theme(self):
        p = PALETTE
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure(".", background=p["bg"], foreground=p["text"], font=("Segoe UI", 9))
        style.configure("TFrame", background=p["bg"])
        style.configure("Card.TFrame", background=p["card"])
        style.configure("TLabel", background=p["bg"], foreground=p["text"])
        style.configure("Card.TLabel", background=p["card"], foreground=p["text"])
        style.configure("Muted.TLabel", background=p["card"], foreground=p["muted"], font=("Segoe UI", 8))
        style.configure("Section.TLabel", background=p["card"], foreground=p["gold"], font=("Segoe UI", 9, "bold"))
        style.configure("KpiTitle.TLabel", background=p["card"], foreground=p["muted"], font=("Segoe UI", 8, "bold"))
        style.configure("KpiVal.TLabel", background=p["card"], foreground=p["text"], font=("Segoe UI", 11, "bold"))
        style.configure("Card.TRadiobutton", background=p["card"], foreground=p["text"], font=("Segoe UI", 9))
        style.map("Card.TRadiobutton", background=[("active", p["card"])], foreground=[("active", p["gold"])])
        style.configure("Card.TCheckbutton", background=p["card"], foreground=p["text"], font=("Segoe UI", 9))
        style.map("Card.TCheckbutton", background=[("active", p["card"])], foreground=[("active", p["text"])])
        style.configure("TButton", background=p["card_alt"], foreground=p["text"], borderwidth=0, padding=(10, 6), font=("Segoe UI", 9))
        style.map("TButton", background=[("active", "#263348"), ("disabled", "#121822")], foreground=[("disabled", "#4b5563")])
        style.configure("Primary.TButton", background=p["accent"], foreground="#04120a", font=("Segoe UI", 10, "bold"), padding=(12, 8))
        style.map("Primary.TButton", background=[("active", p["accent_hover"]), ("disabled", "#153622")], foreground=[("disabled", "#4d7c5e")])
        style.configure("Warn.TButton", background=p["gold"], foreground="#1a1400", font=("Segoe UI", 10, "bold"), padding=(12, 7))
        style.map("Warn.TButton", background=[("active", "#d9a928"), ("disabled", "#2e2610")], foreground=[("disabled", "#73632e")])
        style.configure("Danger.TButton", background=p["danger"], foreground="#ffffff", font=("Segoe UI", 10, "bold"), padding=(12, 7))
        style.map("Danger.TButton", background=[("active", p["danger_hover"]), ("disabled", "#3a1b1b")])
        style.configure("TCombobox", fieldbackground=p["card_alt"], background=p["card_alt"], foreground=p["text"], arrowcolor=p["gold"], borderwidth=0)
        style.map("TCombobox", fieldbackground=[("readonly", p["card_alt"])], foreground=[("readonly", p["text"])])
        style.configure("TSpinbox", fieldbackground=p["card_alt"], background=p["card_alt"], foreground=p["text"], arrowcolor=p["gold"], borderwidth=0)
        style.configure("Gold.Horizontal.TProgressbar", troughcolor="#0a0e14", background=p["gold"], bordercolor=p["border"], lightcolor=p["gold"], darkcolor=p["gold"])
        style.configure("Dark.TNotebook", background=p["bg"], borderwidth=0)
        style.configure("Dark.TNotebook.Tab", background=p["card_alt"], foreground=p["muted"], padding=(14, 6), font=("Segoe UI", 9, "bold"), borderwidth=0)
        style.map("Dark.TNotebook.Tab", background=[("selected", p["card"])], foreground=[("selected", p["gold"])])

    def _build_shell(self):
        p = PALETTE
        # --- Sleek Top Chrome Bar: Brand | [Profile Tabs...] [+ Adicionar perfil]   ...   [⚔ Party] [F8] ---
        chrome = tk.Frame(self.root, bg=p["chrome"], height=52)
        chrome.pack(fill="x", side="top")
        chrome.pack_propagate(False)

        # Brand lockup on far left
        brand = tk.Frame(chrome, bg=p["chrome"], padx=14)
        brand.pack(side="left", fill="y")
        tk.Label(brand, text="⚔  VENORE BOT", bg=p["chrome"], fg=p["text"], font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Label(brand, text=f"V{VERSION}", bg="#2e240c", fg=p["gold"], font=("Segoe UI", 8, "bold"), padx=6, pady=2).pack(side="left", padx=(8, 4))

        # Subtle vertical divider
        tk.Frame(chrome, bg=p["border"], width=1).pack(side="left", fill="y", pady=10, padx=(4, 8))

        # Left-to-right dynamic profile tabs strip
        self.tabs_strip = tk.Frame(chrome, bg=p["chrome"])
        self.tabs_strip.pack(side="left", fill="y")

        # '+ Adicionar perfil' sleek button immediately after account tabs
        add_wrap = tk.Frame(chrome, bg=p["chrome"], padx=6)
        add_wrap.pack(side="left", fill="y")
        self.add_btn = tk.Label(
            add_wrap,
            text="+ Adicionar perfil",
            bg="#121a26",
            fg=p["cyan"],
            font=("Segoe UI", 9, "bold"),
            padx=11,
            pady=6,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground="#22324a",
        )
        self.add_btn.pack(side="left", pady=10)
        self.add_btn.bind("<Button-1>", lambda _e: self.add_new_profile())
        self.add_btn.bind("<Enter>", lambda _e: self.add_btn.configure(bg="#192538", fg="#7dd3fc"))
        self.add_btn.bind("<Leave>", lambda _e: self.add_btn.configure(bg="#121a26", fg=p["cyan"]))

        # --- Far Right: Emergency F8 chip + Pinned '⚔ Party' Tab ---
        right_chrome = tk.Frame(chrome, bg=p["chrome"], padx=12)
        right_chrome.pack(side="right", fill="y")

        tk.Label(
            right_chrome,
            text="F8",
            bg="#2b1414",
            fg=p["danger"],
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=4,
        ).pack(side="right", pady=12, padx=(8, 0))

        self.update_btn = tk.Label(
            right_chrome,
            text="↻ Atualizar",
            bg="#121a26",
            fg=p["muted"],
            font=("Segoe UI", 8, "bold"),
            padx=9,
            pady=4,
            cursor="hand2",
            highlightthickness=1,
            highlightbackground=p["border"],
        )
        self.update_btn.pack(side="right", pady=12, padx=(8, 0))
        self.update_btn.bind("<Button-1>", lambda _e: self.on_update_click())

        self.party_tab_outer = tk.Frame(right_chrome, bg=p["chrome"])
        self.party_tab_outer.pack(side="right", fill="y")
        self.party_accent = tk.Frame(self.party_tab_outer, bg=p["chrome"], height=3)
        self.party_accent.pack(fill="x", side="top")
        self.party_tab_inner = tk.Frame(self.party_tab_outer, bg=p["chrome"], padx=14, cursor="hand2")
        self.party_tab_inner.pack(fill="both", expand=True)
        self.party_tab_lbl = tk.Label(
            self.party_tab_inner,
            text="⚔  Party",
            bg=p["chrome"],
            fg=p["text"],
            font=("Segoe UI", 10, "bold"),
            cursor="hand2",
        )
        self.party_tab_lbl.pack(side="left")
        self.party_tab_pill = tk.Label(
            self.party_tab_inner,
            text="Solo",
            bg=p["card_alt"],
            fg=p["muted"],
            font=("Segoe UI", 8, "bold"),
            padx=7,
            pady=2,
            cursor="hand2",
        )
        self.party_tab_pill.pack(side="left", padx=(8, 0))
        for w in (self.party_tab_outer, self.party_tab_inner, self.party_tab_lbl, self.party_tab_pill):
            w.bind("<Button-1>", lambda _e: self.select_tab("__party__"))

        # Crisp bottom hairline under top chrome
        tk.Frame(self.root, bg=p["border"], height=1).pack(fill="x", side="top")

        # Main workspace stage
        self.stage = tk.Frame(self.root, bg=p["bg"])
        self.stage.pack(fill="both", expand=True)

    def _mount_profile(self, pname, index):
        prof = ProfilePaths(pname, ROOT).ensure_ready()
        pane = AccountPane(self.stage, self, prof, index)
        self.panes[pname] = pane
        self._create_tab_button(pname, pane)
        return pane

    def _create_tab_button(self, pname, pane: AccountPane):
        p = PALETTE
        outer = tk.Frame(self.tabs_strip, bg=p["chrome"])
        outer.pack(side="left", fill="y", padx=(0, 3))
        accent = tk.Frame(outer, bg=p["chrome"], height=3)
        accent.pack(fill="x", side="top")
        inner = tk.Frame(outer, bg=p["chrome"], padx=12, cursor="hand2")
        inner.pack(fill="both", expand=True)

        dot = tk.Label(inner, text="●", bg=p["chrome"], fg=pane.status_dot_color(), font=("Segoe UI", 9), cursor="hand2")
        dot.pack(side="left", padx=(0, 6))
        lbl = tk.Label(inner, text=pane.display_name(), bg=p["chrome"], fg=p["muted"], font=("Segoe UI", 9, "bold"), cursor="hand2")
        lbl.pack(side="left")

        close_lbl = None
        if not pane.profile.is_default:
            close_lbl = tk.Label(inner, text="×", bg=p["chrome"], fg="#566376", font=("Segoe UI", 10, "bold"), padx=4, cursor="hand2")
            close_lbl.pack(side="left", padx=(6, 0))
            close_lbl.bind("<Button-1>", lambda _e, n=pname: self.remove_profile(n))
            close_lbl.bind("<Enter>", lambda _e, c=close_lbl: c.configure(fg=p["danger"]))
            close_lbl.bind("<Leave>", lambda _e, c=close_lbl: c.configure(fg="#566376"))

        for w in (outer, inner, dot, lbl):
            w.bind("<Button-1>", lambda _e, n=pname: self.select_tab(n))

        self._tab_widgets[pname] = {
            "outer": outer,
            "accent": accent,
            "inner": inner,
            "dot": dot,
            "lbl": lbl,
            "close": close_lbl,
        }

    def add_new_profile(self):
        if len(self.panes) >= 6:
            return messagebox.showinfo("Limite de abas", "Máximo de 6 perfis simultâneos na barra superior.")
        pname = next_profile_name(ROOT)
        self._mount_profile(pname, len(self.panes) + 1)
        self.party_hub.rebuild_roster()
        self.select_tab(pname)

    def remove_profile(self, pname):
        pane = self.panes.get(pname)
        if pane is None or pane.profile.is_default:
            return
        if pane.worker and pane.worker.is_alive():
            return messagebox.showwarning("Perfil em execução", f"Pare a execução de '{pane.display_name()}' antes de remover a aba.")
        if not messagebox.askyesno("Remover perfil", f"Remover a aba '{pane.display_name()}' ({pname}) e suas configurações?"):
            return
        pane.destroy()
        del self.panes[pname]
        tw = self._tab_widgets.pop(pname, None)
        if tw:
            tw["outer"].destroy()
        try:
            shutil.rmtree(pane.profile.base_dir, ignore_errors=True)
        except OSError:
            pass
        self.party_hub.rebuild_roster()
        if self.active_tab == pname:
            self.select_tab(DEFAULT_PROFILE)

    def select_tab(self, tab_key):
        p = PALETTE
        # Hide previous view without stopping any workers
        for pane in self.panes.values():
            pane.pack_forget()
        self.party_hub.pack_forget()

        self.active_tab = tab_key
        if tab_key == "__party__":
            self.party_hub.pack(fill="both", expand=True)
            self.party_hub.refresh_live()
        elif tab_key in self.panes:
            self.panes[tab_key].pack(fill="both", expand=True)

        self._style_top_tabs()

    def _style_top_tabs(self):
        p = PALETTE
        for pname, tw in self._tab_widgets.items():
            pane = self.panes[pname]
            active = (self.active_tab == pname)
            bg = p["tab_active"] if active else p["chrome"]
            fg = p["text"] if active else p["muted"]
            acc = p["gold"] if active else p["chrome"]
            tw["outer"].configure(bg=bg)
            tw["accent"].configure(bg=acc)
            tw["inner"].configure(bg=bg)
            tw["dot"].configure(bg=bg, fg=pane.status_dot_color())
            tw["lbl"].configure(bg=bg, fg=fg, text=pane.display_name())
            if tw["close"] is not None:
                tw["close"].configure(bg=bg)

        p_active = (self.active_tab == "__party__")
        p_bg = p["tab_active"] if p_active else p["chrome"]
        self.party_tab_outer.configure(bg=p_bg)
        self.party_accent.configure(bg=p["cyan"] if p_active else p["chrome"])
        self.party_tab_inner.configure(bg=p_bg)
        self.party_tab_lbl.configure(bg=p_bg, fg=p["cyan"] if p_active else p["text"])

    def update_party_tab_badge(self, text, fg_color):
        self.party_tab_pill.configure(text=text, fg=fg_color)

    def pause_all_profiles(self):
        bus = PartyBus(ACTIVE_PROFILE.party_bus_path, DEFAULT_PROFILE)
        bus.broadcast_pause_all()
        for pane in self.panes.values():
            if pane.worker and pane.worker.is_alive() and not pane.paused.is_set():
                pane.toggle_pause()
        self.party_hub.append_event("⏸ Pausa global enviada para todas as abas (navegadores mantidos abertos).")

    def stop_all_profiles(self):
        for pane in self.panes.values():
            pane.stop.set()
        self.party_hub.append_event("■ Comando Parar enviado para todas as abas.")

    def check_updates(self, silent=True):
        if self._updating:
            return
        repo = str(CFG.get("update_repo") or DEFAULT_REPO)
        token = str(CFG.get("update_token") or "")
        if not silent:
            self.update_btn.configure(text="↻ Checando...", fg=PALETTE["cyan"])

        def _worker():
            info = check_for_update(VERSION, repo=repo, token=token, timeout=5.0)
            try:
                self.root.after(0, lambda: self._on_update_checked(info, silent))
            except tk.TclError:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _on_update_checked(self, info, silent):
        p = PALETTE
        if info.get("available"):
            self._update_info = info
            self.update_btn.configure(
                text=f"⬆ Atualizar V{info['latest']}",
                bg="#13331e",
                fg=p["accent"],
                highlightbackground=p["accent"],
            )
            if not silent:
                self._prompt_and_apply_update(info)
        else:
            self._update_info = None
            self.update_btn.configure(
                text="↻ Atualizar",
                bg="#121a26",
                fg=p["muted"],
                highlightbackground=p["border"],
            )
            if not silent:
                if info.get("ok"):
                    messagebox.showinfo("Atualização", f"Você já está na versão mais recente (V{VERSION}).")
                else:
                    messagebox.showwarning("Atualização", f"Não foi possível checar atualizações agora:\n{info.get('error')}")

    def on_update_click(self):
        if self._updating:
            return
        if self._update_info and self._update_info.get("available"):
            self._prompt_and_apply_update(self._update_info)
        else:
            self.check_updates(silent=False)

    def _prompt_and_apply_update(self, info):
        notes = info.get("notes") or "Correções e melhorias de desempenho."
        msg = (
            f"Nova versão disponível: V{info['latest']} (sua versão: V{VERSION})\n\n"
            f"Novidades:\n{notes[:500]}\n\n"
            "Seus logins, perfis e config.json serão preservados.\n"
            "Deseja atualizar e reiniciar o VenoreBot agora?"
        )
        if not messagebox.askyesno("Atualização do VenoreBot", msg):
            return
        self._updating = True
        self.update_btn.configure(text="⬇ Baixando...", bg="#2e240c", fg=PALETTE["gold"], highlightbackground=PALETTE["gold"])
        self.stop_all_profiles()
        token = str(CFG.get("update_token") or "")

        def _do_apply():
            try:
                res = download_and_apply_update(ROOT, info, token=token)
                self.root.after(0, lambda: self._on_update_applied(res))
            except Exception as exc:
                self.root.after(0, lambda: self._on_update_failed(exc))

        threading.Thread(target=_do_apply, daemon=True).start()

    def _on_update_applied(self, res):
        self._updating = False
        messagebox.showinfo(
            "Atualização concluída",
            f"VenoreBot atualizado para V{res.get('latest', VERSION)} ({len(res.get('updated_files', []))} arquivos).\n"
            "O aplicativo será reiniciado agora.",
        )
        try:
            subprocess.Popen([sys.executable, str(ROOT / "app.py")], cwd=str(ROOT))
        except Exception:
            pass
        self.close()

    def _on_update_failed(self, exc):
        self._updating = False
        self.update_btn.configure(text="↻ Atualizar", bg="#121a26", fg=PALETTE["muted"], highlightbackground=PALETTE["border"])
        messagebox.showerror("Erro ao atualizar", f"A atualização falhou (seus arquivos foram preservados):\n{exc}")

    def poll(self):
        any_change = False
        for pname, pane in list(self.panes.items()):
            if pane.drain_events(is_visible=(self.active_tab == pname)):
                any_change = True
        if any_change:
            self._style_top_tabs()
            self.party_hub.refresh_live()
        elif self.active_tab == "__party__":
            self.party_hub.refresh_live()
        self.root.after(100, self.poll)

    def close(self):
        for pane in self.panes.values():
            pane._persist_ui_prefs()
            pane.stop.set()
            pane.profile.release_lock()
        self.root.destroy()


if __name__ == "__main__":
    if sys.platform == "win32":
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    root = tk.Tk()
    App(root)
    root.mainloop()
