#!/usr/bin/env python3
"""
CPM Strike — Launcher
CustomTkinter GUI, packagable as standalone .exe via PyInstaller.
"""
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

import customtkinter as ctk

# ── Branding ──────────────────────────────────────────────────────────────────
GAME_TITLE   = "CPM STRIKE"
GAME_SUBTITLE= "Online Multiplayer — Standalone Edition"
GAME_VERSION = "v1.0.0"
WINDOW_TITLE = f"{GAME_TITLE} Launcher"

# ── Paths ─────────────────────────────────────────────────────────────────────
SCRIPT_DIR   = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR  = os.path.dirname(SCRIPT_DIR)
CLIENT_DIR   = os.path.join(PROJECT_DIR, "targets", "district-187", "client-rebirth")
WORLDS_DIR   = os.path.join(CLIENT_DIR,  "Game", "Worlds")
THE_RAW_EXE  = os.path.join(CLIENT_DIR,  "TheRaw.exe")
SERVER_EXE   = os.path.join(CLIENT_DIR,  "TheRawServer.exe")
MOCK_SCRIPT  = os.path.join(SCRIPT_DIR,  "d187-mock-server.py")
PORTAL_SCRIPT= os.path.join(SCRIPT_DIR,  "d187_web_portal.py")
CFG_PATH     = os.path.join(PROJECT_DIR, "cpm_server.cfg")
PLAYIT_EXE   = os.path.join(PROJECT_DIR, "tools", "playit.exe")

# ── Server config (cpm_server.cfg) ────────────────────────────────────────────
def _load_server_cfg() -> dict:
    try:
        if os.path.exists(CFG_PATH):
            with open(CFG_PATH, encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

_CFG          = _load_server_cfg()
ONLINE_HOST   = _CFG.get("server_host", "")
ONLINE_PORT   = str(_CFG.get("server_port", 12000))
_TUNNEL_TCP   = _CFG.get("tunnel_tcp", "")
_CONFIGURED   = bool(ONLINE_HOST and ONLINE_HOST != "cpmstrike.duckdns.org")

# ── Map catalogue ─────────────────────────────────────────────────────────────
_MAP_CATALOGUE = [
    ("Arrival",        "Arrival.World00p"),
    ("Two Way",        "twoway.World00p"),
    ("Two Way Night",  "twoway_night.World00p"),
    ("The Bank",       "thebank.World00p"),
    ("Old Town",       "oldtown.World00p"),
    ("Kill Port",      "Kill_Port.World00p"),
    ("Ghost Ship",     "Ghost_Ship.World00p"),
    ("Ghost City",     "ghostcity.World00p"),
    ("Heaven",         "10025_Heaven.World00p"),
    ("Hospital",       "10031_Hospital.World00p"),
    ("Grand Bazaar",   "10023_GrandBazar.World00p"),
    ("Deadwood",       "DeadWood1.World00p"),
    ("Blackout",       "10033_BlackOut.World00p"),
    ("The Metro",      "10034_TheMetro.World00p"),
    ("Head Hunting",   "10035_HeadHunting.World00p"),
    ("White Night",    "10036_WhiteNight.World00p"),
    ("Under Siege",    "10039_UnderSiege.World00p"),
    ("Underground",    "10026_UnderGround.World00p"),
    ("Underworld",     "10016_underworld.World00p"),
    ("Moon Night",     "10018_moonnight.World00p"),
    ("Wolf and Duck",  "10030_wolfandduck.World00p"),
    ("Dummy House",    "10029_DummyHouse.World00p"),
    ("Hunting Hill",   "huntinghill.World00p"),
    ("Lost Land",      "lostland.World00p"),
    ("AWM Lego 2",     "awm_lego_2.World00p"),
    ("Aim Redline",    "aim_redline.World00p"),
]

# ── Difficulty tiers ──────────────────────────────────────────────────────────
_DIFFICULTIES = [
    ("Recruit   (Easy)",   "recruit"),
    ("Veteran   (Medium)", "veteran"),
    ("Elite 187 (Hard)",   "elite"),
]

# ── Team sizes ────────────────────────────────────────────────────────────────
_TEAM_SIZES = ["8 vs 8 — Full Battle", "4 vs 4 — Competitive", "2 vs 2 — Duo", "1 vs 1 — Duel"]

# ── Announcements (edit / fetch from web later) ───────────────────────────────
_NEWS = [
    ("Server Update", "Dedicated 3D server now running native LithTech Jupiter EX engine on UDP 27888."),
    ("HD Textures",   "HD1–HD6 texture packs (2K/4K) are mounted automatically at startup."),
    ("Audio",         "FMOD SoundBanks extracted — full weapon audio from the native engine."),
    ("Modding",       "26 maps unlocked. Use /map, /bots, /give commands in chat during a match."),
]


def _discover_maps() -> list[tuple[str, str]]:
    seen: set[str] = set()
    result: list[tuple[str, str]] = []
    for label, fname in _MAP_CATALOGUE:
        full = os.path.join(WORLDS_DIR, fname)
        if os.path.exists(full) and os.path.getsize(full) > 20_000:
            result.append((label, fname))
            seen.add(fname.lower())
    if os.path.isdir(WORLDS_DIR):
        for fn in sorted(os.listdir(WORLDS_DIR)):
            if fn.lower().endswith(".world00p") and fn.lower() not in seen:
                full = os.path.join(WORLDS_DIR, fn)
                if os.path.getsize(full) > 20_000:
                    stem = fn[: -len(".World00p")]
                    result.append((stem, fn))
                    seen.add(fn.lower())
    return result or [("Arrival", "Arrival.World00p")]


def _tcp_up(host: str = "127.0.0.1", port: int = 12000) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.4):
            return True
    except Exception:
        return False


def _exe_running(name: str) -> bool:
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.check_output(["tasklist", "/FI", f"IMAGENAME eq {name}", "/NH"], creationflags=flags)
        return name.lower() in out.decode("utf-8", errors="ignore").lower()
    except Exception:
        return False


class D187LauncherV2(ctk.CTk):
    """Modern CustomTkinter launcher for District 187."""

    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("dark-blue")

        self.title(WINDOW_TITLE)
        self.geometry("900x620")
        self.resizable(False, False)

        self._maps     = _discover_maps()
        self._children: list[subprocess.Popen] = []
        self._closing  = False

        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._start_status_thread()

    # ── UI construction ────────────────────────────────────────────────────────

    def _build_ui(self):
        # ── Left sidebar ──────────────────────────────────────────────────────
        sidebar = ctk.CTkFrame(self, width=220, corner_radius=0, fg_color="#0f1117")
        sidebar.pack(side="left", fill="y")
        sidebar.pack_propagate(False)

        ctk.CTkLabel(
            sidebar, text=GAME_TITLE, font=ctk.CTkFont("Segoe UI", 20, "bold"),
            text_color="#F59E0B",
        ).pack(padx=20, pady=(28, 2), anchor="w")

        ctk.CTkLabel(
            sidebar, text=GAME_SUBTITLE, font=ctk.CTkFont("Segoe UI", 10),
            text_color="#71717A",
        ).pack(padx=20, pady=(0, 4), anchor="w")

        ctk.CTkLabel(
            sidebar, text=GAME_VERSION, font=ctk.CTkFont("Segoe UI", 9),
            text_color="#52525B",
        ).pack(padx=20, pady=(0, 24), anchor="w")

        ctk.CTkFrame(sidebar, height=1, fg_color="#1f2937").pack(fill="x", padx=16, pady=(0, 16))

        # Nav buttons
        self._nav_btns: dict[str, ctk.CTkButton] = {}
        for label, tab in [("Play", "play"), ("Online", "online"), ("News", "news"), ("Settings", "settings")]:
            btn = ctk.CTkButton(
                sidebar, text=label, anchor="w", height=38,
                fg_color="transparent", hover_color="#1f2937",
                text_color="#D4D4D8", font=ctk.CTkFont("Segoe UI", 12),
                command=lambda t=tab: self._switch_tab(t),
                corner_radius=6,
            )
            btn.pack(fill="x", padx=12, pady=2)
            self._nav_btns[tab] = btn

        # Server status at bottom of sidebar
        ctk.CTkFrame(sidebar, height=1, fg_color="#1f2937").pack(fill="x", padx=16, pady=(16, 12), side="bottom")
        self._status_lbl = ctk.CTkLabel(
            sidebar, text="● Offline", font=ctk.CTkFont("Segoe UI", 10, "bold"),
            text_color="#EF4444",
        )
        self._status_lbl.pack(padx=20, pady=(0, 20), anchor="w", side="bottom")

        self._server_btn = ctk.CTkButton(
            sidebar, text="Restart Server", height=30,
            fg_color="#1f2937", hover_color="#374151", text_color="#9CA3AF",
            font=ctk.CTkFont("Segoe UI", 10), command=self._restart_server,
        )
        self._server_btn.pack(fill="x", padx=12, pady=(0, 6), side="bottom")

        # ── Main content area ─────────────────────────────────────────────────
        self._content = ctk.CTkFrame(self, corner_radius=0, fg_color="#12141c")
        self._content.pack(side="left", fill="both", expand=True)

        self._tabs: dict[str, ctk.CTkFrame] = {}
        for tab in ("play", "online", "news", "settings"):
            frame = ctk.CTkFrame(self._content, corner_radius=0, fg_color="#12141c")
            self._tabs[tab] = frame

        self._build_play_tab()
        self._build_online_tab()
        self._build_news_tab()
        self._build_settings_tab()

        self._switch_tab("play")

    # ── Tab builders ──────────────────────────────────────────────────────────

    def _build_play_tab(self):
        f = self._tabs["play"]

        ctk.CTkLabel(
            f, text="SOLO MATCH — VS BOTS",
            font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color="#F59E0B",
        ).pack(padx=28, pady=(28, 4), anchor="w")

        ctk.CTkLabel(
            f, text="Configure your match and click Launch Game below.",
            font=ctk.CTkFont("Segoe UI", 10), text_color="#71717A",
        ).pack(padx=28, pady=(0, 20), anchor="w")

        grid = ctk.CTkFrame(f, fg_color="#12141c")
        grid.pack(fill="x", padx=28)

        # Map
        ctk.CTkLabel(grid, text="MAP", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._map_var = ctk.StringVar(value=self._maps[0][0])
        ctk.CTkOptionMenu(
            grid, variable=self._map_var, values=[m[0] for m in self._maps],
            width=260, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=1, column=0, sticky="w", pady=(0, 20))

        # Difficulty
        ctk.CTkLabel(grid, text="DIFFICULTY", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=0, column=1, sticky="w", padx=(24, 0), pady=(0, 4))
        self._diff_var = ctk.StringVar(value=_DIFFICULTIES[1][0])
        ctk.CTkOptionMenu(
            grid, variable=self._diff_var, values=[d[0] for d in _DIFFICULTIES],
            width=200, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=1, column=1, sticky="w", padx=(24, 0), pady=(0, 20))

        # Team size
        ctk.CTkLabel(grid, text="TEAM SIZE", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=2, column=0, sticky="w", pady=(0, 4))
        self._team_var = ctk.StringVar(value=_TEAM_SIZES[0])
        ctk.CTkOptionMenu(
            grid, variable=self._team_var, values=_TEAM_SIZES,
            width=260, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=3, column=0, sticky="w", pady=(0, 20))

        # Perks
        ctk.CTkLabel(grid, text="PROGRESSION", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=2, column=1, sticky="w", padx=(24, 0), pady=(0, 4))
        ctk.CTkLabel(
            grid, text="✓ EXP & Rank active (saved to DB)\n✓ VIP Weapons auto-equipped",
            font=ctk.CTkFont("Segoe UI", 10), text_color="#10B981", justify="left",
        ).grid(row=3, column=1, sticky="w", padx=(24, 0), pady=(0, 20))

        ctk.CTkFrame(f, height=1, fg_color="#1f2937").pack(fill="x", padx=28, pady=(8, 20))

        self._launch_btn = ctk.CTkButton(
            f, text="LAUNCH GAME", height=48,
            font=ctk.CTkFont("Segoe UI", 16, "bold"),
            fg_color="#F59E0B", hover_color="#D97706", text_color="#000000",
            corner_radius=8,
            command=self._launch_game,
        )
        self._launch_btn.pack(fill="x", padx=28, pady=(0, 12))

        self._feedback_lbl = ctk.CTkLabel(
            f, text="Ready. Enter your username on the in-game login screen.",
            font=ctk.CTkFont("Segoe UI", 9), text_color="#71717A",
        )
        self._feedback_lbl.pack(padx=28, anchor="w")

    def _build_online_tab(self):
        f = self._tabs["online"]

        ctk.CTkLabel(
            f, text="JOGAR ONLINE COM AMIGOS",
            font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color="#F59E0B",
        ).pack(padx=28, pady=(28, 4), anchor="w")

        subtitle = "Conecta automaticamente ao servidor CPM Strike. Sem configurar nada." \
                   if _CONFIGURED else \
                   "Configure o tunnel uma vez para que seus amigos entrem sem digitar IP."
        ctk.CTkLabel(
            f, text=subtitle,
            font=ctk.CTkFont("Segoe UI", 10), text_color="#71717A",
        ).pack(padx=28, pady=(0, 24), anchor="w")

        # Server status card
        card = ctk.CTkFrame(f, fg_color="#1a1d2e", corner_radius=10)
        card.pack(fill="x", padx=28, pady=(0, 20))

        row = ctk.CTkFrame(card, fg_color="#1a1d2e")
        row.pack(fill="x", padx=20, pady=16)

        ctk.CTkLabel(row, text="SERVIDOR", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#71717A").pack(anchor="w")
        addr_text = _TUNNEL_TCP or (f"{ONLINE_HOST}:{ONLINE_PORT}" if ONLINE_HOST else "Não configurado — rode setup_playitgg.py")
        self._online_server_lbl = ctk.CTkLabel(
            row, text=addr_text,
            font=ctk.CTkFont("Consolas", 13), text_color="#E5E7EB" if _CONFIGURED else "#EF4444",
        )
        self._online_server_lbl.pack(anchor="w", pady=(2, 8))

        self._online_status_lbl = ctk.CTkLabel(
            row, text="● Verificando...",
            font=ctk.CTkFont("Segoe UI", 11, "bold"), text_color="#71717A",
        )
        self._online_status_lbl.pack(anchor="w")

        ctk.CTkFrame(f, height=1, fg_color="#1f2937").pack(fill="x", padx=28, pady=(0, 20))

        if _CONFIGURED:
            ctk.CTkButton(
                f, text="JOGAR AGORA", height=52,
                font=ctk.CTkFont("Segoe UI", 17, "bold"),
                fg_color="#F59E0B", hover_color="#D97706", text_color="#000000",
                corner_radius=8, command=self._launch_online,
            ).pack(fill="x", padx=28)
        else:
            ctk.CTkButton(
                f, text="CONFIGURAR SERVIDOR ONLINE (1x)", height=48,
                font=ctk.CTkFont("Segoe UI", 14, "bold"),
                fg_color="#1f2937", hover_color="#374151", text_color="#F59E0B",
                corner_radius=8, command=self._run_playit_setup,
            ).pack(fill="x", padx=28)
            ctk.CTkLabel(
                f, text="Roda uma vez só. Depois seus amigos entram sem configurar nada.",
                font=ctk.CTkFont("Segoe UI", 10), text_color="#71717A",
            ).pack(padx=28, pady=(8, 0), anchor="w")

        ctk.CTkLabel(
            f,
            text="Primeira vez? Na tela de login escolha um nome e qualquer senha — conta criada automaticamente.",
            font=ctk.CTkFont("Segoe UI", 10), text_color="#71717A",
            wraplength=580, justify="left",
        ).pack(padx=28, pady=(14, 0), anchor="w")

        if _CONFIGURED:
            threading.Thread(target=self._ping_online_server, daemon=True).start()

    def _build_news_tab(self):
        f = self._tabs["news"]

        ctk.CTkLabel(
            f, text="NEWS & UPDATES",
            font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color="#F59E0B",
        ).pack(padx=28, pady=(28, 20), anchor="w")

        for title, body in _NEWS:
            card = ctk.CTkFrame(f, fg_color="#1a1d2e", corner_radius=8)
            card.pack(fill="x", padx=28, pady=6)

            ctk.CTkLabel(card, text=title, font=ctk.CTkFont("Segoe UI", 12, "bold"), text_color="#E5E7EB").pack(padx=16, pady=(12, 2), anchor="w")
            ctk.CTkLabel(card, text=body, font=ctk.CTkFont("Segoe UI", 10), text_color="#9CA3AF", wraplength=580, justify="left").pack(padx=16, pady=(0, 12), anchor="w")

        ctk.CTkButton(
            f, text="Open Web Portal (Leaderboard & Armory)", height=36,
            fg_color="#1f2937", hover_color="#374151", text_color="#A78BFA",
            font=ctk.CTkFont("Segoe UI", 11), corner_radius=6,
            command=self._open_portal,
        ).pack(padx=28, pady=(16, 0), anchor="w")

    def _build_settings_tab(self):
        f = self._tabs["settings"]

        ctk.CTkLabel(
            f, text="SETTINGS",
            font=ctk.CTkFont("Segoe UI", 15, "bold"), text_color="#F59E0B",
        ).pack(padx=28, pady=(28, 20), anchor="w")

        grid = ctk.CTkFrame(f, fg_color="#12141c")
        grid.pack(fill="x", padx=28)

        ctk.CTkLabel(grid, text="RESOLUTION", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self._res_var = ctk.StringVar(value="1920x1080")
        ctk.CTkOptionMenu(
            grid, variable=self._res_var, values=["1920x1080", "2560x1440", "1280x720"],
            width=180, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=1, column=0, sticky="w", pady=(0, 20))

        ctk.CTkLabel(grid, text="DISPLAY MODE", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=0, column=1, sticky="w", padx=(24, 0), pady=(0, 4))
        self._window_var = ctk.StringVar(value="Borderless Window")
        ctk.CTkOptionMenu(
            grid, variable=self._window_var, values=["Borderless Window", "Windowed", "Fullscreen"],
            width=180, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=1, column=1, sticky="w", padx=(24, 0), pady=(0, 20))

        ctk.CTkLabel(grid, text="TEXTURES", font=ctk.CTkFont("Segoe UI", 10, "bold"), text_color="#A1A1AA").grid(row=2, column=0, sticky="w", pady=(0, 4))
        self._tex_var = ctk.StringVar(value="Ultra HD (HD1–HD6)")
        ctk.CTkOptionMenu(
            grid, variable=self._tex_var, values=["Ultra HD (HD1–HD6)", "High (HD1–HD3)", "Standard"],
            width=180, font=ctk.CTkFont("Segoe UI", 11),
            fg_color="#1E2030", button_color="#2D3147", dropdown_fg_color="#1E2030",
        ).grid(row=3, column=0, sticky="w", pady=(0, 20))

        ctk.CTkFrame(f, height=1, fg_color="#1f2937").pack(fill="x", padx=28, pady=(8, 20))

        row_misc = ctk.CTkFrame(f, fg_color="#12141c")
        row_misc.pack(fill="x", padx=28)

        ctk.CTkButton(row_misc, text="Open Client Folder", width=160, height=32, fg_color="#1f2937", hover_color="#374151", text_color="#D4D4D8", font=ctk.CTkFont("Segoe UI", 10), command=lambda: os.startfile(CLIENT_DIR) if os.name == "nt" else None).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row_misc, text="Dev Panel (8081)", width=160, height=32, fg_color="#1f2937", hover_color="#374151", text_color="#D4D4D8", font=ctk.CTkFont("Segoe UI", 10), command=lambda: webbrowser.open("http://localhost:8081")).pack(side="left", padx=(0, 8))
        ctk.CTkButton(row_misc, text="Replay Viewer", width=160, height=32, fg_color="#1f2937", hover_color="#374151", text_color="#D4D4D8", font=ctk.CTkFont("Segoe UI", 10), command=self._open_replay).pack(side="left")

    # ── Tab switching ──────────────────────────────────────────────────────────

    def _switch_tab(self, name: str):
        for key, btn in self._nav_btns.items():
            if key == name:
                btn.configure(fg_color="#1f2937", text_color="#F59E0B")
            else:
                btn.configure(fg_color="transparent", text_color="#D4D4D8")
        for key, frame in self._tabs.items():
            if key == name:
                frame.pack(fill="both", expand=True)
            else:
                frame.pack_forget()

    # ── Feedback helper ────────────────────────────────────────────────────────

    def _feedback(self, text: str, color: str = "#71717A"):
        if not self._closing:
            self.after(0, lambda: self._feedback_lbl.configure(text=text, text_color=color))

    # ── Server helpers ─────────────────────────────────────────────────────────

    def _spawn(self, args: list) -> subprocess.Popen:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        p = subprocess.Popen(args, cwd=PROJECT_DIR, creationflags=flags)
        self._children.append(p)
        return p

    def _ensure_hermit(self, server_map: str = "Arrival.World00p"):
        if not _tcp_up():
            self._spawn([sys.executable, "-u", MOCK_SCRIPT, "--map", server_map])
            for _ in range(60):
                if _tcp_up():
                    break
                time.sleep(0.25)

    def _ensure_dedicated(self, server_map: str = "Arrival.World00p"):
        if not os.path.exists(SERVER_EXE) or _exe_running("TheRawServer.exe"):
            return
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        world_arg = server_map if server_map.lower().startswith("worlds\\") else f"Worlds\\{server_map}"
        p = subprocess.Popen([SERVER_EXE, "--world", world_arg, "--port", "27888"], cwd=CLIENT_DIR, creationflags=flags)
        self._children.append(p)

    def _restart_server(self):
        self._server_btn.configure(state="disabled")
        def worker():
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            subprocess.run(["powershell", "-Command",
                "Get-NetTCPConnection -LocalPort 12000 -EA SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -EA SilentlyContinue }"],
                capture_output=True, creationflags=flags)
            subprocess.run(["taskkill", "/F", "/IM", "TheRawServer.exe"], capture_output=True, creationflags=flags)
            time.sleep(0.4)
            self._ensure_hermit()
            self._ensure_dedicated()
            self.after(0, lambda: self._server_btn.configure(state="normal"))
        threading.Thread(target=worker, daemon=True).start()

    # ── Status thread ──────────────────────────────────────────────────────────

    def _start_status_thread(self):
        def worker():
            while not self._closing:
                hermit = _tcp_up()
                ded    = _exe_running("TheRawServer.exe")
                if hermit and ded:
                    color, text = "#10B981", "● Online (Hermit + LithTech)"
                elif hermit:
                    color, text = "#F59E0B", "● Hermit Online (12000)"
                else:
                    color, text = "#EF4444", "● Servers Offline"
                try:
                    self.after(0, lambda c=color, t=text: self._status_lbl.configure(text=t, text_color=c))
                except Exception:
                    break
                time.sleep(2)
        threading.Thread(target=worker, daemon=True).start()

    # ── Launch actions ─────────────────────────────────────────────────────────

    def _selected_map_file(self) -> str:
        name = self._map_var.get()
        for label, fname in self._maps:
            if label == name:
                return fname
        return "Arrival.World00p"

    def _do_launch(self, ip: str, port: str):
        self._launch_btn.configure(state="disabled")
        self._feedback("Preparing engine...", "#F59E0B")

        server_map = self._selected_map_file()

        def worker():
            try:
                # FMOD check
                fmod_fev = os.path.join(CLIENT_DIR, "Game", "FMOD", "Data", "TotalSound.fev")
                fmod_fsb = os.path.join(CLIENT_DIR, "Game", "FMOD", "Data", "MainWeapon.fsb")
                if not (os.path.exists(fmod_fev) and os.path.exists(fmod_fsb)):
                    self._feedback("Extracting FMOD audio banks...", "#F59E0B")
                    try:
                        sys.path.insert(0, SCRIPT_DIR)
                        from extract_fmod_runtime import extract_fmod_assets
                        extract_fmod_assets()
                    except Exception:
                        pass

                if ip in ("127.0.0.1", "localhost"):
                    self._feedback("Iniciando servidores locais...", "#F59E0B")
                    self._ensure_hermit(server_map)
                    self._ensure_dedicated(server_map)
                else:
                    # Online: garante que o tunnel playit está rodando
                    self._ensure_playit_agent()

                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                subprocess.run(["taskkill", "/F", "/IM", "TheRaw.exe"], capture_output=True, creationflags=flags)
                time.sleep(0.3)

                res_str = self._res_var.get() if hasattr(self, "_res_var") else "1920x1080"
                try:
                    w, h = res_str.split("x")
                except Exception:
                    w, h = "1920", "1080"

                windowed_mode = self._window_var.get() if hasattr(self, "_window_var") else "Borderless Window"
                is_windowed = "1" if windowed_mode in ("Borderless Window", "Windowed") else "0"

                env = os.environ.copy()
                env["__COMPAT_LAYER"] = "RunAsInvoker"

                subprocess.Popen(
                    [THE_RAW_EXE, "-arch", "game", "-archcfg", "Default.archcfg",
                     "-windowtitle", "CPM Strike", "+gs_ip", ip, "+gs_port", port,
                     "+windowed", is_windowed, "+ScreenWidth", w, "+ScreenHeight", h],
                    cwd=CLIENT_DIR, env=env,
                )
                self._feedback("Game launched. Enter your username on the login screen.", "#10B981")
            except Exception as exc:
                self._feedback(f"Error: {exc}", "#EF4444")
            finally:
                if not self._closing:
                    self.after(0, lambda: self._launch_btn.configure(state="normal"))

        threading.Thread(target=worker, daemon=True).start()

    def _run_playit_setup(self):
        PlayitSetupWizard(self)

    def _ensure_playit_agent(self):
        if os.path.exists(PLAYIT_EXE) and not _exe_running("playit.exe"):
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            p = subprocess.Popen([PLAYIT_EXE], cwd=PROJECT_DIR, creationflags=flags)
            self._children.append(p)
            time.sleep(2)

    def _ping_online_server(self):
        try:
            ip = socket.gethostbyname(ONLINE_HOST)
            with socket.create_connection((ip, int(ONLINE_PORT)), timeout=3):
                self.after(0, lambda: self._online_status_lbl.configure(
                    text="● Online — pronto para jogar", text_color="#10B981"))
                return
        except Exception:
            pass
        self.after(0, lambda: self._online_status_lbl.configure(
            text="● Offline — servidor indisponível no momento", text_color="#EF4444"))

    def _launch_game(self):
        self._do_launch("127.0.0.1", "12000")

    def _launch_online(self):
        self._do_launch(ONLINE_HOST, ONLINE_PORT)

    # ── Web helpers ────────────────────────────────────────────────────────────

    def _open_portal(self):
        def worker():
            if not _tcp_up(port=8080):
                self._spawn([sys.executable, "-u", PORTAL_SCRIPT])
                for _ in range(40):
                    if _tcp_up(port=8080):
                        break
                    time.sleep(0.25)
            webbrowser.open("http://localhost:8080")
        threading.Thread(target=worker, daemon=True).start()

    def _open_replay(self):
        rp = os.path.join(PROJECT_DIR, "targets", "district-187", "analytics", "match_replay.html")
        if os.path.exists(rp):
            webbrowser.open(f"file:///{rp.replace(os.sep, '/')}")
        else:
            self._open_portal()

    # ── Close ──────────────────────────────────────────────────────────────────

    def _on_close(self):
        self._closing = True
        for p in self._children:
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        self.destroy()


class PlayitSetupWizard(ctk.CTkToplevel):
    """In-process playit.gg setup — no terminal, no extra windows."""

    AGENT_URL = (
        "https://github.com/playit-cloud/playit-agent/releases/download/"
        "v2.1.0/playit-windows-x86_64.exe"
    )

    def __init__(self, parent):
        super().__init__(parent)
        self.title("CPM Strike — Configurar Online (1x)")
        self.geometry("560x420")
        self.resizable(False, False)
        self.grab_set()

        self._proc = None
        self._claim_url = None

        ctk.CTkLabel(self, text="CONFIGURAR SERVIDOR ONLINE",
                     font=ctk.CTkFont("Segoe UI", 14, "bold"),
                     text_color="#F59E0B").pack(padx=28, pady=(24, 4), anchor="w")

        self._log = ctk.CTkTextbox(self, height=140, font=ctk.CTkFont("Consolas", 10),
                                   fg_color="#0f1117", text_color="#D4D4D8", state="disabled")
        self._log.pack(fill="x", padx=28, pady=(8, 12))

        # Tunnel input fields (shown at step 3)
        self._fields_frame = ctk.CTkFrame(self, fg_color="transparent")
        ctk.CTkLabel(self._fields_frame, text="Endereço TCP (ex: xyz.at.ply.gg:12345)",
                     font=ctk.CTkFont("Segoe UI", 10), text_color="#A1A1AA").pack(anchor="w")
        self._tcp_entry = ctk.CTkEntry(self._fields_frame, width=500,
                                       placeholder_text="xyz.at.ply.gg:12345",
                                       font=ctk.CTkFont("Consolas", 11))
        self._tcp_entry.pack(pady=(2, 10))
        ctk.CTkLabel(self._fields_frame, text="Endereço UDP (ex: xyz.at.ply.gg:54321)",
                     font=ctk.CTkFont("Segoe UI", 10), text_color="#A1A1AA").pack(anchor="w")
        self._udp_entry = ctk.CTkEntry(self._fields_frame, width=500,
                                       placeholder_text="xyz.at.ply.gg:54321",
                                       font=ctk.CTkFont("Consolas", 11))
        self._udp_entry.pack(pady=(2, 0))

        self._btn = ctk.CTkButton(self, text="Iniciando...", height=40,
                                  font=ctk.CTkFont("Segoe UI", 13, "bold"),
                                  fg_color="#F59E0B", hover_color="#D97706",
                                  text_color="#000000", state="disabled",
                                  command=self._on_btn)
        self._btn.pack(fill="x", padx=28, pady=(12, 20))

        self._step = 0
        threading.Thread(target=self._run_step1_download, daemon=True).start()

    def _log_write(self, text: str):
        def _do():
            self._log.configure(state="normal")
            self._log.insert("end", text + "\n")
            self._log.see("end")
            self._log.configure(state="disabled")
        self.after(0, _do)

    def _set_btn(self, label: str, enabled: bool = True):
        self.after(0, lambda: self._btn.configure(text=label,
                   state="normal" if enabled else "disabled"))

    # ── Step 1: Download agent ────────────────────────────────────────────────

    def _run_step1_download(self):
        self._log_write("→ Verificando agente playit.gg...")
        os.makedirs(os.path.join(PROJECT_DIR, "tools"), exist_ok=True)
        if os.path.exists(PLAYIT_EXE):
            self._log_write("✓ Agente já baixado.")
        else:
            self._log_write("↓ Baixando playit-agent v2.1.0 (~8 MB)...")
            try:
                def _prog(count, block, total):
                    pct = min(100, int(count * block * 100 / max(total, 1)))
                    self.after(0, lambda p=pct: self._btn.configure(text=f"Baixando... {p}%"))
                urllib.request.urlretrieve(self.AGENT_URL, PLAYIT_EXE, _prog)
                self._log_write("✓ Download concluído.")
            except Exception as e:
                self._log_write(f"✗ Erro no download: {e}")
                self._set_btn("Fechar")
                self._step = 99
                return

        self._run_step2_claim()

    # ── Step 2: Run agent → capture claim URL ────────────────────────────────

    def _run_step2_claim(self):
        self._log_write("→ Iniciando agente para vincular à sua conta...")
        found = threading.Event()

        def reader():
            try:
                flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
                self._proc = subprocess.Popen(
                    [PLAYIT_EXE], stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    cwd=PROJECT_DIR, creationflags=flags,
                )
                for line in iter(self._proc.stdout.readline, b""):
                    text = line.decode("utf-8", errors="replace").strip()
                    if text:
                        self._log_write(f"  {text}")
                    m = re.search(r"https://playit\.gg/claim/\S+", text)
                    if m:
                        self._claim_url = m.group(0)
                        found.set()
                        break
            except Exception as e:
                self._log_write(f"✗ {e}")
                found.set()

        threading.Thread(target=reader, daemon=True).start()

        if found.wait(timeout=30):
            if self._proc:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            if self._claim_url:
                self._log_write(f"✓ URL de claim: {self._claim_url}")
                self._log_write("→ Abrindo no browser. Faça login com Google e clique Claim.")
                webbrowser.open(self._claim_url)
                self._step = 2
                self._set_btn("Concluí o login no browser — Continuar")
            else:
                self._log_write("→ Agente já configurado (sem URL de claim). Continuando...")
                self._step = 2
                self._set_btn("Continuar")
        else:
            if self._proc:
                try:
                    self._proc.terminate()
                except Exception:
                    pass
            self._log_write("→ Agente já configurado. Continuando...")
            self._step = 2
            self._set_btn("Continuar")

    # ── Step 3: Guide tunnel creation ────────────────────────────────────────

    def _show_step3(self):
        self._log_write("─────────────────────────────────")
        self._log_write("Crie 2 túneis em playit.gg/account/tunnels:")
        self._log_write("  Túnel 1 → Protocolo: TCP  | Porta local: 12000")
        self._log_write("  Túnel 2 → Protocolo: UDP  | Porta local: 27888")
        self._log_write("Copie os endereços e cole abaixo.")
        webbrowser.open("https://playit.gg/account/tunnels")
        self._fields_frame.pack(fill="x", padx=28, pady=(0, 4))
        self._step = 3
        self._set_btn("Salvar e Fechar")

    # ── Step 4: Save config ───────────────────────────────────────────────────

    def _save_and_close(self):
        tcp = self._tcp_entry.get().strip()
        udp = self._udp_entry.get().strip()
        pat = r"^[\w.\-]+:\d+$"
        if not re.match(pat, tcp) or not re.match(pat, udp):
            self._log_write("✗ Formato inválido. Use host:porta (ex: xyz.at.ply.gg:12345)")
            return

        host, port = tcp.rsplit(":", 1)
        udp_host, udp_port = udp.rsplit(":", 1)

        cfg: dict = {}
        if os.path.exists(CFG_PATH):
            try:
                with open(CFG_PATH, encoding="utf-8") as f:
                    cfg = json.load(f)
            except Exception:
                pass

        cfg.update({
            "server_host": host, "server_port": int(port),
            "udp_host": udp_host, "udp_port": int(udp_port),
            "tunnel_tcp": tcp, "tunnel_udp": udp,
            "tunnel_provider": "playit.gg",
        })
        with open(CFG_PATH, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)

        self._log_write(f"✓ Salvo! TCP → {tcp}  UDP → {udp}")
        self._log_write("Reinicie o launcher para ativar o modo online.")
        self._set_btn("Fechar")
        self._step = 99

    # ── Button dispatcher ─────────────────────────────────────────────────────

    def _on_btn(self):
        if self._step == 2:
            self._show_step3()
        elif self._step == 3:
            self._save_and_close()
        elif self._step == 99:
            self.destroy()


def main():
    app = D187LauncherV2()
    app.mainloop()


if __name__ == "__main__":
    main()
