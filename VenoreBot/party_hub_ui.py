"""Party Command Center view (far-right 'Party' tab in VenoreBot V2.0 Studio)."""
import tkinter as tk
from tkinter import ttk


class PartyHubView(tk.Frame):
    """Full-width Party Navigation command center orchestrating all profile tabs in one window."""

    def __init__(self, parent, studio, palette):
        super().__init__(parent, bg=palette["bg"])
        self.studio = studio
        self.p = palette
        self.leader_var = tk.StringVar(value="")
        self.party_hunt_var = tk.StringVar(value="Calassa")
        self.party_mode_var = tk.StringVar(value="cacada")
        self.barrier_var = tk.StringVar(value="Adicione 2 ou mais perfis no topo e selecione quem participa da Party.")
        self._member_vars = {}
        self._card_refs = {}

        self._build_ui()

    def _card(self, parent, **pack_kw):
        outer = tk.Frame(parent, bg=self.p["border"], padx=1, pady=1)
        outer.pack(**pack_kw)
        inner = tk.Frame(outer, bg=self.p["card"], padx=14, pady=12)
        inner.pack(fill="both", expand=True)
        return outer, inner

    def _build_ui(self):
        p = self.p
        pad = tk.Frame(self, bg=p["bg"], padx=14, pady=12)
        pad.pack(fill="both", expand=True)

        # --- Hero Header ---
        _, hero = self._card(pad, fill="x", pady=(0, 10))
        left_h = tk.Frame(hero, bg=p["card"])
        left_h.pack(side="left", fill="x", expand=True)
        title_row = tk.Frame(left_h, bg=p["card"])
        title_row.pack(anchor="w")
        tk.Label(
            title_row,
            text="⚔  PARTY NAVIGATION",
            bg=p["card"],
            fg=p["text"],
            font=("Segoe UI", 15, "bold"),
        ).pack(side="left")
        tk.Label(
            title_row,
            text="SINCRONIZADO",
            bg="#10293a",
            fg=p["cyan"],
            font=("Segoe UI", 8, "bold"),
            padx=8,
            pady=2,
        ).pack(side="left", padx=(10, 0))
        tk.Label(
            left_h,
            text="Barreira 5/5 blessings regulares + Exaltation Forge + convite/aceite DOM + coesão em combate",
            bg=p["card"],
            fg=p["muted"],
            font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(3, 0))

        btns = tk.Frame(hero, bg=p["card"])
        btns.pack(side="right")
        ttk.Button(btns, text="▶  Iniciar Party", style="Primary.TButton", command=self.start_party).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="⏸  Pausar Todas", style="Warn.TButton", command=self.studio.pause_all_profiles).pack(side="left", padx=(0, 8))
        ttk.Button(btns, text="■  Parar Todas (F8)", style="Danger.TButton", command=self.studio.stop_all_profiles).pack(side="left")

        # --- Configuration & Sync Barrier Strip ---
        _, cfg_bar = self._card(pad, fill="x", pady=(0, 10))
        top_cfg = tk.Frame(cfg_bar, bg=p["card"])
        top_cfg.pack(fill="x", pady=(0, 8))

        tk.Label(top_cfg, text="Líder da Party:", bg=p["card"], fg=p["muted"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.leader_cb = ttk.Combobox(top_cfg, textvariable=self.leader_var, state="readonly", width=24)
        self.leader_cb.pack(side="left", padx=(0, 16))
        self.leader_cb.bind("<<ComboboxSelected>>", lambda _e: self._apply_roles())

        tk.Label(top_cfg, text="Hunt da Party:", bg=p["card"], fg=p["muted"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        self.hunt_cb = ttk.Combobox(top_cfg, values=self.studio.HUNTS, textvariable=self.party_hunt_var, state="readonly", width=20)
        self.hunt_cb.pack(side="left", padx=(0, 16))
        self.hunt_cb.bind("<<ComboboxSelected>>", lambda _e: self._sync_party_hunt())

        tk.Label(top_cfg, text="Modo:", bg=p["card"], fg=p["muted"], font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 6))
        for val, lbl in (("cacada", "Caçada Autônoma"), ("bestiario", "Zerando Bestiário")):
            ttk.Radiobutton(
                top_cfg,
                text=lbl,
                value=val,
                variable=self.party_mode_var,
                style="Card.TRadiobutton",
                command=self._sync_party_hunt,
            ).pack(side="left", padx=(0, 10))

        ttk.Button(top_cfg, text="+ Novo Perfil", command=self.studio.add_new_profile).pack(side="right")

        # Sync Barrier Bar
        barrier_box = tk.Frame(cfg_bar, bg=p["card_alt"], padx=12, pady=8)
        barrier_box.pack(fill="x")
        self.barrier_dot = tk.Label(barrier_box, text="●", bg=p["card_alt"], fg=p["muted"], font=("Segoe UI", 11))
        self.barrier_dot.pack(side="left", padx=(0, 8))
        tk.Label(
            barrier_box,
            textvariable=self.barrier_var,
            bg=p["card_alt"],
            fg=p["text"],
            font=("Segoe UI", 9, "bold"),
        ).pack(side="left", fill="x", expand=True, anchor="w")
        self.barrier_prog = ttk.Progressbar(barrier_box, style="Gold.Horizontal.TProgressbar", maximum=100, value=0, length=180)
        self.barrier_prog.pack(side="right", padx=(10, 0))

        # --- Roster Cards Grid ---
        roster_wrap = tk.Frame(pad, bg=p["bg"])
        roster_wrap.pack(fill="both", expand=True, pady=(0, 10))
        tk.Label(
            roster_wrap,
            text="CONTAS & INTEGRANTES DA PARTY",
            bg=p["bg"],
            fg=p["gold"],
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(0, 6))
        self.cards_grid = tk.Frame(roster_wrap, bg=p["bg"])
        self.cards_grid.pack(fill="both", expand=True)

        # --- Unified Party Event Feed ---
        _, log_card = self._card(pad, fill="x")
        tk.Label(
            log_card,
            text="EVENTOS DA PARTY",
            bg=p["card"],
            fg=p["gold"],
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(0, 6))
        log_frame = tk.Frame(log_card, bg="#080b11")
        log_frame.pack(fill="x")
        scroll = ttk.Scrollbar(log_frame)
        scroll.pack(side="right", fill="y")
        self.party_log = tk.Text(
            log_frame,
            height=6,
            wrap="word",
            font=("Consolas", 9),
            bg="#080b11",
            fg=p["text"],
            relief="flat",
            borderwidth=0,
            yscrollcommand=scroll.set,
        )
        self.party_log.pack(fill="both", expand=True, padx=6, pady=4)
        scroll.config(command=self.party_log.yview)

    def append_event(self, text):
        self.party_log.insert("end", text + "\n")
        self.party_log.see("end")

    def rebuild_roster(self):
        """Rebuild the account cards whenever profiles are added, removed, or renamed."""
        for child in self.cards_grid.winfo_children():
            child.destroy()
        self._card_refs.clear()

        panes = list(self.studio.panes.values())
        leader_choices = [f"{pane.display_name()} ({pane.profile.name})" for pane in panes]
        self.leader_cb["values"] = leader_choices

        # Ensure leader selection stays valid
        current_leader = next((pane for pane in panes if pane.party_role.get() == "leader"), None)
        if current_leader is not None:
            self.leader_var.set(f"{current_leader.display_name()} ({current_leader.profile.name})")
        elif panes:
            self.leader_var.set(leader_choices[0])

        cols = min(3, max(1, len(panes)))
        for c in range(cols):
            self.cards_grid.columnconfigure(c, weight=1, uniform="party_col")

        p = self.p
        for idx, pane in enumerate(panes):
            pname = pane.profile.name
            if pname not in self._member_vars:
                self._member_vars[pname] = tk.BooleanVar(value=pane.party_role.get() in ("leader", "member"))
            else:
                self._member_vars[pname].set(pane.party_role.get() in ("leader", "member"))

            r, c = divmod(idx, cols)
            outer = tk.Frame(self.cards_grid, bg=p["border"], padx=1, pady=1)
            outer.grid(row=r, column=c, sticky="nsew", padx=(0 if c == 0 else 8, 0), pady=(0, 8))
            card = tk.Frame(outer, bg=p["card"], padx=12, pady=10)
            card.pack(fill="both", expand=True)

            # Card top row: status dot + char name + role badge
            head = tk.Frame(card, bg=p["card"])
            head.pack(fill="x", pady=(0, 8))
            dot = tk.Label(head, text="●", bg=p["card"], fg=p["muted"], font=("Segoe UI", 11))
            dot.pack(side="left", padx=(0, 6))
            name_lbl = tk.Label(head, text=pane.display_name(), bg=p["card"], fg=p["text"], font=("Segoe UI", 11, "bold"))
            name_lbl.pack(side="left")
            tk.Label(head, text=f"  [{pname}]", bg=p["card"], fg=p["muted"], font=("Segoe UI", 8)).pack(side="left")
            role_lbl = tk.Label(head, text="SOLO", bg=p["card_alt"], fg=p["muted"], font=("Segoe UI", 8, "bold"), padx=7, pady=2)
            role_lbl.pack(side="right")

            # Party participation toggle
            ttk.Checkbutton(
                card,
                text="Participar da Party",
                variable=self._member_vars[pname],
                style="Card.TCheckbutton",
                command=self._apply_roles,
            ).pack(anchor="w", pady=(0, 6))

            # Metrics rows
            info_lbl = tk.Label(
                card,
                text="Estado: PRONTO · Blessings: Aguardando",
                bg=p["card"],
                fg=p["muted"],
                font=("Segoe UI", 9),
                justify="left",
                anchor="w",
            )
            info_lbl.pack(fill="x", pady=(0, 4))
            perf_lbl = tk.Label(
                card,
                text="Sessão: 0 partidas · FPS —",
                bg=p["card"],
                fg=p["muted"],
                font=("Segoe UI", 8),
                anchor="w",
            )
            perf_lbl.pack(fill="x", pady=(0, 8))

            # Quick actions
            act = tk.Frame(card, bg=p["card"])
            act.pack(fill="x")
            ttk.Button(act, text="Ver aba →", command=lambda n=pname: self.studio.select_tab(n)).pack(side="left", padx=(0, 6))
            ttk.Button(act, text="Login", command=pane.open_bg_login).pack(side="left", padx=(0, 6))
            ttk.Button(act, text="Iniciar", command=pane.start).pack(side="left")

            self._card_refs[pname] = {
                "dot": dot,
                "name": name_lbl,
                "role": role_lbl,
                "info": info_lbl,
                "perf": perf_lbl,
            }
        self.refresh_live()

    def _selected_leader_name(self):
        raw = self.leader_var.get()
        if "(" in raw and raw.endswith(")"):
            return raw.rsplit("(", 1)[1][:-1].strip()
        panes = list(self.studio.panes.keys())
        return panes[0] if panes else "padrao"

    def _apply_roles(self):
        leader_key = self._selected_leader_name()
        active_members = [k for k, v in self._member_vars.items() if v.get() and k in self.studio.panes]
        if len(active_members) < 2:
            for pane in self.studio.panes.values():
                pane.party_role.set("solo")
                pane._persist_ui_prefs()
        else:
            if leader_key not in active_members:
                leader_key = active_members[0]
                lp = self.studio.panes[leader_key]
                self.leader_var.set(f"{lp.display_name()} ({leader_key})")
            member_nicks = []
            for pname, pane in self.studio.panes.items():
                if pname not in active_members:
                    pane.party_role.set("solo")
                elif pname == leader_key:
                    pane.party_role.set("leader")
                    pane.party_size.set(len(active_members))
                else:
                    pane.party_role.set("member")
                    pane.party_size.set(len(active_members))
                    nick = pane.char_name.get().strip()
                    if nick:
                        member_nicks.append(nick)
                pane._persist_ui_prefs()
            leader_pane = self.studio.panes.get(leader_key)
            if leader_pane is not None:
                leader_pane.party_members.set(", ".join(member_nicks))
                leader_pane._persist_ui_prefs()
        self.refresh_live()

    def _sync_party_hunt(self):
        hunt = self.party_hunt_var.get()
        mode = self.party_mode_var.get()
        for pane in self.studio.panes.values():
            if pane.party_role.get() in ("leader", "member"):
                pane.hunt.set(hunt)
                pane.mode.set(mode)
                pane._persist_ui_prefs()

    def start_party(self):
        self._apply_roles()
        self._sync_party_hunt()
        party_panes = [p for p in self.studio.panes.values() if p.party_role.get() in ("leader", "member")]
        if len(party_panes) < 2:
            self.barrier_var.set("Marque pelo menos 2 contas em 'Participar da Party' para iniciar em grupo.")
            return
        for pane in party_panes:
            pane.bg_mode.set(True)
            if not (pane.worker and pane.worker.is_alive()):
                pane.start()
        self.append_event(f"▶ Party iniciada com {len(party_panes)} contas ({', '.join(p.display_name() for p in party_panes)}).")

    def refresh_live(self):
        """Update roster cards and sync barrier bar from live AccountPane states."""
        p = self.p
        party_panes = [pane for pane in self.studio.panes.values() if pane.party_role.get() in ("leader", "member")]
        ready_cnt = 0
        for pname, pane in self.studio.panes.items():
            refs = self._card_refs.get(pname)
            if not refs:
                continue
            st = pane.kpi_state.get()
            bless = pane.kpi_bless.get()
            role = pane.party_role.get()
            dot_color = pane.status_dot_color()
            refs["dot"].configure(fg=dot_color)
            refs["name"].configure(text=pane.display_name())
            if role == "leader":
                refs["role"].configure(text="★ LÍDER", bg="#2e2610", fg=p["gold"])
            elif role == "member":
                refs["role"].configure(text="🛡 MEMBRO", bg="#10293a", fg=p["cyan"])
            else:
                refs["role"].configure(text="SOLO", bg=p["card_alt"], fg=p["muted"])
            refs["info"].configure(text=f"Estado: {st}   ·   Blessings: {bless}")
            refs["perf"].configure(text=f"{pane.kpi_session.get()}   ·   {pane.kpi_perf.get()}")
            if role in ("leader", "member") and bless == "5/5 OK" and st not in ("PAUSADO", "PARADO", "MORTE"):
                ready_cnt += 1

        total = len(party_panes)
        if total < 2:
            self.barrier_var.set("Modo Solo — marque 2+ contas em 'Participar da Party' para sincronizar.")
            self.barrier_dot.configure(fg=p["muted"])
            self.barrier_prog["value"] = 0
            self.studio.update_party_tab_badge("Solo", p["muted"])
        else:
            pct = round(100 * ready_cnt / total)
            self.barrier_prog["value"] = pct
            if ready_cnt == total:
                self.barrier_var.set(f"Party pronta e sincronizada ({ready_cnt}/{total} com 5/5 blessings)")
                self.barrier_dot.configure(fg=p["accent"])
                self.studio.update_party_tab_badge(f"{ready_cnt}/{total}", p["accent"])
            else:
                self.barrier_var.set(f"Sincronizando Party ({ready_cnt}/{total} prontas — aguardando Templo/Forge/início)")
                self.barrier_dot.configure(fg=p["gold"])
                self.studio.update_party_tab_badge(f"{ready_cnt}/{total}", p["gold"])
