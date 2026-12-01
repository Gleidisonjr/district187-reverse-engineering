#!/usr/bin/env python3
"""
CPM Strike — DuckDNS IP Updater
Mantém o domínio cpmstrike.duckdns.org apontando para o IP público atual.
Configurado via cpm_server.cfg na raiz do projeto.
"""
import json
import os
import socket
import time
import urllib.request

CFG_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "cpm_server.cfg")

def load_cfg() -> dict:
    if os.path.exists(CFG_PATH):
        with open(CFG_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {}

def get_public_ip() -> str:
    for url in ["https://api.ipify.org", "https://checkip.amazonaws.com", "https://icanhazip.com"]:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                return r.read().decode().strip()
        except Exception:
            continue
    return ""

def update_duckdns(token: str, domain: str, ip: str) -> bool:
    url = f"https://www.duckdns.org/update?domains={domain}&token={token}&ip={ip}"
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            result = r.read().decode().strip()
            return result == "OK"
    except Exception:
        return False

def run_once() -> str:
    cfg = load_cfg()
    token  = cfg.get("duckdns_token", "")
    domain = cfg.get("duckdns_domain", "cpmstrike")

    if not token:
        print("[!] cpm_server.cfg não tem 'duckdns_token' — configure antes de usar.")
        return ""

    ip = get_public_ip()
    if not ip:
        print("[!] Não foi possível obter IP público.")
        return ""

    ok = update_duckdns(token, domain, ip)
    status = "OK" if ok else "FALHOU"
    print(f"[DuckDNS] {domain}.duckdns.org -> {ip} [{status}]")
    return ip if ok else ""

def run_loop(interval: int = 300):
    print(f"[DuckDNS] Atualizando a cada {interval}s. Ctrl+C para parar.")
    while True:
        run_once()
        time.sleep(interval)

if __name__ == "__main__":
    import sys
    if "--loop" in sys.argv:
        run_loop()
    else:
        run_once()
