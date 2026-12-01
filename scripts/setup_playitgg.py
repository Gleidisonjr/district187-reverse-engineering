#!/usr/bin/env python3
"""
CPM Strike — Setup Wizard playit.gg
Baixa o agente, abre o claim no browser, cria os túneis e salva o endereço em cpm_server.cfg.

Uso:  python scripts/setup_playitgg.py
"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG  = os.path.join(ROOT, "cpm_server.cfg")
BIN  = os.path.join(ROOT, "tools", "playit.exe")

AGENT_URL = (
    "https://github.com/playit-cloud/playit-agent/releases/download/"
    "v2.1.0/playit-windows-x86_64.exe"
)

# ── ANSI helpers ──────────────────────────────────────────────────────────────
def _c(code: str, text: str) -> str:
    return f"\033[{code}m{text}\033[0m"

def gold(t):  return _c("93", t)
def green(t): return _c("92", t)
def red(t):   return _c("91", t)
def gray(t):  return _c("90", t)
def bold(t):  return _c("1",  t)

def title(t):
    w = 60
    print()
    print(gold("─" * w))
    print(gold("  " + t))
    print(gold("─" * w))

def step(n, t):
    print(f"\n{gold(f'[{n}]')} {bold(t)}")

def ok(t):    print(f"  {green('✓')} {t}")
def warn(t):  print(f"  {_c('93','!')} {t}")
def err(t):   print(f"  {red('✗')} {t}")
def info(t):  print(f"  {gray('→')} {t}")


# ── Download ──────────────────────────────────────────────────────────────────

def download_agent():
    os.makedirs(os.path.dirname(BIN), exist_ok=True)
    if os.path.exists(BIN):
        ok(f"Agente já baixado: {BIN}")
        return
    info(f"Baixando playit-agent v2.1.0...")
    def _progress(count, block, total):
        pct = min(100, int(count * block * 100 / total))
        print(f"\r  {gray('↓')} {pct}%  ", end="", flush=True)
    urllib.request.urlretrieve(AGENT_URL, BIN, _progress)
    print()
    ok("Download concluído.")


# ── Claim flow ────────────────────────────────────────────────────────────────

def run_claim_flow() -> bool:
    """Roda o agente, captura a URL de claim e abre no browser."""
    claim_url = None
    found     = threading.Event()
    proc      = None

    def reader(p):
        nonlocal claim_url
        for line in iter(p.stdout.readline, b""):
            text = line.decode("utf-8", errors="replace").strip()
            if text:
                info(gray(text))
            match = re.search(r"https://playit\.gg/claim/\S+", text)
            if match:
                claim_url = match.group(0)
                found.set()

    info("Iniciando agente playit...")
    proc = subprocess.Popen(
        [BIN],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        cwd=ROOT,
    )

    t = threading.Thread(target=reader, args=(proc,), daemon=True)
    t.start()

    # Aguarda URL de claim (máx 30s)
    if not found.wait(timeout=30):
        # Se o agente já estiver configurado, não emite claim URL
        warn("Nenhuma URL de claim detectada — agente pode já estar configurado.")
        proc.terminate()
        return True

    proc.terminate()

    print()
    ok(f"URL de claim detectada!")
    info(gold(claim_url))
    print()
    warn("Abrindo no browser. Faça login com Google e clique em 'Claim' (1 clique).")
    input(f"  {gray('Pressione ENTER para abrir o browser...')}")
    webbrowser.open(claim_url)

    print()
    input(f"  {gray('Após concluir o claim no browser, pressione ENTER para continuar...')}")
    return True


# ── Tunnel setup guidance ─────────────────────────────────────────────────────

def guide_tunnel_setup():
    print()
    title("Configurar os túneis no painel playit.gg")
    print(f"""
  Agora você precisa criar {bold('2 túneis')} no painel web:

  {gold('1.')} Acesse: {bold('https://playit.gg/account/tunnels')}

  {gold('2.')} Clique em {bold('"Add Tunnel"')} e crie:
     • Protocolo: {bold('TCP')}  |  Porta local: {bold('12000')}
     • Protocolo: {bold('UDP')}  |  Porta local: {bold('27888')}

  {gold('3.')} Após criar, cada túnel mostra um endereço como:
     {gray('tcp →')}  {bold('xyz123.at.ply.gg:12345')}
     {gray('udp →')}  {bold('xyz123.at.ply.gg:54321')}

  {gold('4.')} Copie o endereço do túnel {bold('TCP (porta 12000)')} e cole abaixo.
""")
    input(f"  {gray('Pressione ENTER quando tiver aberto o painel...')}")
    webbrowser.open("https://playit.gg/account/tunnels")
    print()


# ── Collect addresses ─────────────────────────────────────────────────────────

def collect_addresses() -> tuple[str, str]:
    print()
    warn("Cole os endereços dos túneis criados no painel.")
    print()

    while True:
        tcp_raw = input(f"  {gold('Endereço TCP')} (ex: xyz.at.ply.gg:12345): ").strip()
        if re.match(r"^[\w.\-]+:\d+$", tcp_raw):
            break
        err("Formato inválido. Use host:porta")

    while True:
        udp_raw = input(f"  {gold('Endereço UDP')} (ex: xyz.at.ply.gg:54321): ").strip()
        if re.match(r"^[\w.\-]+:\d+$", udp_raw):
            break
        err("Formato inválido. Use host:porta")

    return tcp_raw, udp_raw


# ── Save config ───────────────────────────────────────────────────────────────

def save_config(tcp: str, udp: str):
    host, port = tcp.rsplit(":", 1)
    udp_host, udp_port = udp.rsplit(":", 1)

    cfg = {}
    if os.path.exists(CFG):
        try:
            with open(CFG, encoding="utf-8") as f:
                cfg = json.load(f)
        except Exception:
            pass

    cfg.update({
        "server_host":    host,
        "server_port":    int(port),
        "udp_host":       udp_host,
        "udp_port":       int(udp_port),
        "tunnel_tcp":     tcp,
        "tunnel_udp":     udp,
        "tunnel_provider":"playit.gg",
    })

    with open(CFG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)

    ok(f"cpm_server.cfg atualizado.")
    ok(f"TCP  → {gold(tcp)}")
    ok(f"UDP  → {gold(udp)}")


# ── Create startup script ─────────────────────────────────────────────────────

def write_start_bat():
    bat = os.path.join(ROOT, "CPM_Start_Server.bat")
    content = (
        "@echo off\r\n"
        "setlocal\r\n"
        "title CPM Strike - Servidor\r\n"
        "echo Iniciando playit.gg tunnel...\r\n"
        f'start \"playit\" /min \"{BIN}\"\r\n'
        "timeout /t 3 /nobreak >nul\r\n"
        "echo Iniciando Hermit Server (TCP 12000)...\r\n"
        f'start \"Hermit\" /min python \"{os.path.join(ROOT, "scripts", "d187-mock-server.py")}\"\r\n'
        "echo Iniciando LithTech Dedicated (UDP 27888)...\r\n"
        f'start \"LithTech\" /min \"{os.path.join(ROOT, "targets", "district-187", "client-rebirth", "TheRawServer.exe")}\" --world Worlds\\Arrival.World00p --port 27888\r\n'
        "echo.\r\n"
        "echo [+] Servidores subindo. Amigos podem entrar agora.\r\n"
        "pause\r\n"
    )
    with open(bat, "w", encoding="ascii", errors="replace", newline="") as f:
        f.write(content)
    ok(f"Criado: {bold('CPM_Start_Server.bat')} — clique duplo para hospedar uma sessão.")


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    # Enable ANSI on Windows
    if sys.platform == "win32":
        os.system("color")

    title("CPM Strike — Setup playit.gg")
    print(f"""
  Este wizard vai:
  {gray('1.')} Baixar o agente playit.gg
  {gray('2.')} Abrir a tela de login (1 clique com Google)
  {gray('3.')} Guiar criação dos 2 túneis no painel
  {gray('4.')} Salvar os endereços automaticamente
  {gray('5.')} Criar CPM_Start_Server.bat para hospedar com 1 clique

  Seus amigos não precisam fazer nada disso —
  só baixar o launcher e clicar JOGAR AGORA.
""")
    input(f"  {gray('Pressione ENTER para começar...')}")

    step(1, "Baixar agente playit.gg")
    download_agent()

    step(2, "Vincular agente à sua conta playit.gg")
    run_claim_flow()

    step(3, "Criar túneis TCP e UDP no painel")
    guide_tunnel_setup()

    step(4, "Informar endereços dos túneis")
    tcp, udp = collect_addresses()

    step(5, "Salvar configuração")
    save_config(tcp, udp)
    write_start_bat()

    title("Setup concluído!")
    print(f"""
  Para hospedar uma sessão:
  → Clique duplo em {bold('CPM_Start_Server.bat')}  (sobe tudo em background)

  Para seus amigos jogarem:
  → Manda o link do site, eles baixam o launcher e clicam JOGAR AGORA

  Endereço permanente: {gold(tcp)}
  (muda só se você recriar os túneis no painel)
""")


if __name__ == "__main__":
    main()
