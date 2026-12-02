#!/usr/bin/env python3
"""CPM Strike — Minimal Online Launcher"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import webbrowser

import customtkinter as ctk

# ── Branding ──────────────────────────────────────────────────────────────────
GAME_TITLE   = "CPM STRIKE"
GAME_VERSION = "v1.6.0"

# ── Paths ─────────────────────────────────────────────────────────────────────
# When frozen by PyInstaller, __file__ is inside the extracted temp bundle.
# We need the real project root where the game files live.
if getattr(sys, 'frozen', False):
    # Exe lives at project root — one level up from nothing (it IS the root)
    PROJECT_DIR = os.path.dirname(sys.executable)
else:
    PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCRIPT_DIR  = os.path.join(PROJECT_DIR, "scripts")
CLIENT_DIR  = os.path.join(PROJECT_DIR, "targets", "district-187", "client-rebirth")
THE_RAW_EXE = os.path.join(CLIENT_DIR,  "TheRaw.exe")
SERVER_EXE  = os.path.join(CLIENT_DIR,  "TheRawServer.exe")
MOCK_SCRIPT = os.path.join(SCRIPT_DIR,  "d187-mock-server.py")
CFG_PATH    = os.path.join(PROJECT_DIR, "cpm_server.cfg")


def _find_python() -> str:
    """Return a working python.exe — handles PyInstaller bundles and Windows Store Python."""
    if not getattr(sys, 'frozen', False):
        return sys.executable
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    for name in ('pythonw.exe', 'python.exe', 'python3.exe'):
        p = shutil.which(name)
        if not p:
            continue
        try:
            r = subprocess.run([p, '--version'], capture_output=True,
                               creationflags=flags, timeout=4)
            if r.returncode == 0:
                return p
        except Exception:
            pass
    return ''


def _load_cfg() -> dict:
    try:
        if os.path.exists(CFG_PATH):
            with open(CFG_PATH, encoding='utf-8') as f:
                return json.load(f)
    except Exception:
        pass
    return {}


def _get_tailscale_ip() -> str:
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
    for cmd in (['tailscale', 'ip', '-4'], ['tailscale.exe', 'ip', '-4']):
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL,
                                          creationflags=flags, timeout=4)
            ip = out.decode().strip().splitlines()[0].strip()
            if re.match(r'^100\.\d+\.\d+\.\d+$', ip):
                return ip
        except Exception:
            pass
    return ''


def _tcp_up(host: str = '127.0.0.1', port: int = 12000) -> bool:
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except Exception:
        return False


def _exe_running(name: str) -> bool:
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        out = subprocess.check_output(['tasklist', '/FI', f'IMAGENAME eq {name}', '/NH'],
                                      creationflags=flags)
        return name.lower() in out.decode('utf-8', errors='ignore').lower()
    except Exception:
        return False


class Launcher(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode('dark')
        ctk.set_default_color_theme('dark-blue')

        self.title(f'{GAME_TITLE} — Launcher')
        self.geometry('480x300')
        self.resizable(False, False)

        self._cfg      = _load_cfg()
        self._online_ip = self._cfg.get('server_host', '')
        self._online_port = self._cfg.get('server_port', 12000)
        self._children: list[subprocess.Popen] = []
        self._closing  = False

        self._build_ui()
        self.protocol('WM_DELETE_WINDOW', self._on_close)
        threading.Thread(target=self._status_loop, daemon=True).start()

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.configure(fg_color='#0a0b0f')

        # Title
        ctk.CTkLabel(self, text=GAME_TITLE,
                     font=ctk.CTkFont('Segoe UI', 36, 'bold'),
                     text_color='#F59E0B').pack(pady=(36, 2))
        ctk.CTkLabel(self, text='Online Multiplayer',
                     font=ctk.CTkFont('Segoe UI', 11),
                     text_color='#52525B').pack()

        # Status
        self._status_lbl = ctk.CTkLabel(self, text='● Verificando...',
                                        font=ctk.CTkFont('Segoe UI', 10, 'bold'),
                                        text_color='#71717A')
        self._status_lbl.pack(pady=(12, 0))

        # Main button
        configured = bool(self._online_ip and
                          self._cfg.get('tunnel_provider') == 'tailscale')

        if configured:
            self._main_btn = ctk.CTkButton(
                self, text='JOGAR AGORA', height=52, width=320,
                font=ctk.CTkFont('Segoe UI', 18, 'bold'),
                fg_color='#F59E0B', hover_color='#D97706',
                text_color='#000000', corner_radius=8,
                command=self._launch)
        else:
            self._main_btn = ctk.CTkButton(
                self, text='CONFIGURAR TAILSCALE', height=52, width=320,
                font=ctk.CTkFont('Segoe UI', 14, 'bold'),
                fg_color='#1f2937', hover_color='#374151',
                text_color='#F59E0B', corner_radius=8,
                command=lambda: TailscaleSetupWizard(self))

        self._main_btn.pack(pady=(16, 8))

        self._feedback_lbl = ctk.CTkLabel(
            self, text='Entre com qualquer usuário/senha na tela de login do jogo.',
            font=ctk.CTkFont('Segoe UI', 9), text_color='#52525B')
        self._feedback_lbl.pack()

        # Settings link
        ctk.CTkButton(self, text='⚙ Configurações', height=24, width=120,
                      fg_color='transparent', hover_color='#1f2937',
                      text_color='#52525B', font=ctk.CTkFont('Segoe UI', 9),
                      command=self._open_settings).pack(pady=(10, 0))

    def _set_feedback(self, text: str, color: str = '#71717A'):
        if not self._closing:
            self.after(0, lambda: self._feedback_lbl.configure(
                text=text, text_color=color))

    def _set_btn(self, text: str, enabled: bool = True):
        if not self._closing:
            self.after(0, lambda: self._main_btn.configure(
                text=text, state='normal' if enabled else 'disabled'))

    # ── Status loop ───────────────────────────────────────────────────────────

    def _status_loop(self):
        while not self._closing:
            hermit = _tcp_up()
            ded    = _exe_running('TheRawServer.exe')
            if hermit and ded:
                color, text = '#10B981', '● Servidores online'
            elif hermit:
                color, text = '#F59E0B', '● Hermit online'
            else:
                color, text = '#6B7280', '● Servidores parados'
            try:
                self.after(0, lambda c=color, t=text:
                           self._status_lbl.configure(text=t, text_color=c))
            except Exception:
                break
            time.sleep(3)

    # ── Launch ────────────────────────────────────────────────────────────────

    def _spawn_no_window(self, args: list) -> subprocess.Popen:
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        p = subprocess.Popen(args, cwd=PROJECT_DIR, creationflags=flags)
        self._children.append(p)
        return p

    def _launch(self):
        self._main_btn.configure(state='disabled', text='Iniciando...')
        threading.Thread(target=self._launch_worker, daemon=True).start()

    def _launch_worker(self):
        try:
            ip   = self._online_ip
            port = str(self._online_port)

            # Detect if we are the host (local Tailscale IP == configured IP)
            local_ts = _get_tailscale_ip()
            is_host  = (ip in ('127.0.0.1', 'localhost') or
                        (local_ts and ip == local_ts))

            if is_host:
                self._set_feedback('Subindo servidores...', '#F59E0B')
                self._start_hermit(online_ip=ip if local_ts and ip == local_ts else '')
                self._start_dedicated()

            # Kill any stale game process
            flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
            subprocess.run(['taskkill', '/F', '/IM', 'TheRaw.exe'],
                           capture_output=True, creationflags=flags)
            time.sleep(0.3)

            cfg = _load_cfg()
            res = cfg.get('resolution', '1920x1080')
            try:
                w, h = res.split('x')
            except Exception:
                w, h = '1920', '1080'
            windowed = '1' if cfg.get('display_mode', 'Borderless') != 'Fullscreen' else '0'

            env = os.environ.copy()
            env['__COMPAT_LAYER'] = 'RunAsInvoker'

            # Host connects to local server directly; friends use Tailscale IP
            game_ip = '127.0.0.1' if is_host else ip

            self._set_feedback('Lançando jogo...', '#10B981')
            subprocess.Popen(
                [THE_RAW_EXE, '-arch', 'game', '-archcfg', 'Default.archcfg',
                 '-windowtitle', 'CPM Strike',
                 '+gs_ip', game_ip, '+gs_port', port,
                 '+windowed', windowed,
                 '+ScreenWidth', w, '+ScreenHeight', h],
                cwd=CLIENT_DIR, env=env,
            )
            self._set_feedback('Jogo iniciado. Faça login na tela do jogo.', '#10B981')
        except Exception as e:
            self._set_feedback(f'Erro: {e}', '#EF4444')
        finally:
            self._set_btn('JOGAR AGORA')

    def _start_hermit(self, online_ip: str = ''):
        if _tcp_up():
            return
        args = ['python', '-u', MOCK_SCRIPT]
        if online_ip:
            args += ['--online-ip', online_ip]
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        if getattr(sys, 'frozen', False):
            # Windows Store Python needs shell=True for UWP alias resolution
            cmd = subprocess.list2cmdline(args)
            p = subprocess.Popen(cmd, cwd=PROJECT_DIR,
                                 creationflags=flags, shell=True)
        else:
            p = subprocess.Popen(args, cwd=PROJECT_DIR, creationflags=flags)
        self._children.append(p)
        for _ in range(80):
            if _tcp_up():
                return
            time.sleep(0.25)

    def _start_dedicated(self):
        if not os.path.exists(SERVER_EXE) or _exe_running('TheRawServer.exe'):
            return
        flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0
        p = subprocess.Popen(
            [SERVER_EXE, '--world', 'Worlds\\Arrival.World00p', '--port', '27888'],
            cwd=CLIENT_DIR, creationflags=flags)
        self._children.append(p)

    # ── Settings popup ────────────────────────────────────────────────────────

    def _open_settings(self):
        SettingsWindow(self)

    # ── Close ─────────────────────────────────────────────────────────────────

    def _on_close(self):
        self._closing = True
        for p in self._children:
            try:
                if p.poll() is None:
                    p.terminate()
            except Exception:
                pass
        self.destroy()


# ── Settings window ───────────────────────────────────────────────────────────

class SettingsWindow(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title('Configurações')
        self.geometry('340x220')
        self.resizable(False, False)
        self.grab_set()

        cfg = _load_cfg()

        ctk.CTkLabel(self, text='CONFIGURAÇÕES',
                     font=ctk.CTkFont('Segoe UI', 13, 'bold'),
                     text_color='#F59E0B').pack(padx=24, pady=(20, 16), anchor='w')

        grid = ctk.CTkFrame(self, fg_color='transparent')
        grid.pack(fill='x', padx=24)

        ctk.CTkLabel(grid, text='Resolução', font=ctk.CTkFont('Segoe UI', 10),
                     text_color='#A1A1AA').grid(row=0, column=0, sticky='w', pady=(0, 4))
        self._res = ctk.StringVar(value=cfg.get('resolution', '1920x1080'))
        ctk.CTkOptionMenu(grid, variable=self._res,
                          values=['1920x1080', '2560x1440', '1280x720'],
                          width=140, fg_color='#1E2030', button_color='#2D3147',
                          dropdown_fg_color='#1E2030'
                          ).grid(row=1, column=0, sticky='w', pady=(0, 16))

        ctk.CTkLabel(grid, text='Modo', font=ctk.CTkFont('Segoe UI', 10),
                     text_color='#A1A1AA').grid(row=0, column=1, sticky='w',
                                                padx=(16, 0), pady=(0, 4))
        self._mode = ctk.StringVar(value=cfg.get('display_mode', 'Borderless'))
        ctk.CTkOptionMenu(grid, variable=self._mode,
                          values=['Borderless', 'Windowed', 'Fullscreen'],
                          width=140, fg_color='#1E2030', button_color='#2D3147',
                          dropdown_fg_color='#1E2030'
                          ).grid(row=1, column=1, sticky='w', padx=(16, 0), pady=(0, 16))

        ctk.CTkButton(self, text='Salvar', height=36, width=140,
                      fg_color='#F59E0B', hover_color='#D97706',
                      text_color='#000000', font=ctk.CTkFont('Segoe UI', 12, 'bold'),
                      command=self._save).pack(pady=(4, 0))

    def _save(self):
        cfg = _load_cfg()
        cfg['resolution']   = self._res.get()
        cfg['display_mode'] = self._mode.get()
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2)
        self.destroy()


# ── Tailscale setup wizard ────────────────────────────────────────────────────

def _get_tailscale_ip_wizard() -> str:
    return _get_tailscale_ip()


class TailscaleSetupWizard(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)
        self.title('Configurar Tailscale')
        self.geometry('500x280')
        self.resizable(False, False)
        self.grab_set()

        ctk.CTkLabel(self, text='CONFIGURAR MULTIPLAYER',
                     font=ctk.CTkFont('Segoe UI', 13, 'bold'),
                     text_color='#F59E0B').pack(padx=24, pady=(20, 4), anchor='w')

        self._log = ctk.CTkTextbox(self, height=140,
                                   font=ctk.CTkFont('Consolas', 10),
                                   fg_color='#0f1117', text_color='#D4D4D8',
                                   state='disabled')
        self._log.pack(fill='x', padx=24, pady=(8, 12))

        self._btn = ctk.CTkButton(self, text='Aguarde...', height=40, width=440,
                                  font=ctk.CTkFont('Segoe UI', 13, 'bold'),
                                  fg_color='#F59E0B', hover_color='#D97706',
                                  text_color='#000000', state='disabled',
                                  command=self._on_btn)
        self._btn.pack(padx=24, pady=(0, 16))

        self._step = 0
        threading.Thread(target=self._check, daemon=True).start()

    def _write(self, text):
        def _do():
            self._log.configure(state='normal')
            self._log.insert('end', text + '\n')
            self._log.see('end')
            self._log.configure(state='disabled')
        self.after(0, _do)

    def _set_btn(self, label, enabled=True):
        self.after(0, lambda: self._btn.configure(
            text=label, state='normal' if enabled else 'disabled'))

    def _check(self):
        self._write('→ Detectando Tailscale...')
        ip = _get_tailscale_ip_wizard()
        if ip:
            self._write(f'✓ Tailscale ativo. Seu IP: {ip}')
            self._save(ip)
        else:
            self._write('✗ Tailscale não encontrado ou desconectado.')
            self._write('→ Abrindo download...')
            webbrowser.open('https://tailscale.com/download/windows')
            self._write('')
            self._write('1. Instale e faça login com Google')
            self._write('2. Volte aqui e clique no botão abaixo')
            self._step = 1
            self._set_btn('Já instalei — Detectar IP')

    def _save(self, ip):
        cfg = _load_cfg()
        cfg.update({'server_host': ip, 'server_port': 12000,
                    'udp_host': ip, 'udp_port': 27888,
                    'tunnel_provider': 'tailscale'})
        with open(CFG_PATH, 'w', encoding='utf-8') as f:
            json.dump(cfg, f, indent=2)
        self._write(f'✓ Salvo! IP: {ip}')
        self._write('Passe esse IP para seus amigos.')
        self._write('Reinicie o launcher.')
        self._step = 99
        self._set_btn('Fechar')

    def _on_btn(self):
        if self._step == 1:
            self._set_btn('Detectando...', False)
            threading.Thread(target=self._check, daemon=True).start()
        elif self._step == 99:
            self.destroy()


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    app = Launcher()
    app.mainloop()


if __name__ == '__main__':
    main()
