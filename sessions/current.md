# Session Handoff

## Estado atual (2026-12-01 22:37)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (CPM Strike — Motor Nativo LithTech Jupiter EX)
- **Último commit:** `df4eb37` — fix SN_HostConnect sempre usa 127.0.0.1 para jogo local
- **Branch:** `main`

---

## 🎯 O que foi feito hoje

### Bugs resolvidos (commits desta sessão)

| Commit | Fix |
|---|---|
| `ae479d6` | `+gs_ip 127.0.0.1` quando host — jogo conectava via Tailscale em si mesmo |
| `ba9dad5` | Bots desativados (comentados com marcação `# [BOTS DISABLED]`) |
| `456ff98` | Prewarm verifica `tasklist` — stale log dava falso "Arrival running" |
| `80e8b39` | `wait_for_raw_server_udp` não bloqueia 8s quando `server_host.log` inexiste |
| `df4eb37` | `get_raw_server_bound_ip()` sempre retorna `127.0.0.1` — stale log tinha `172.24.16.1` (WSL2) |

### Causa raiz do "please wait" (diagnosticada via log ao vivo)
```
[+] Server bound on 172.24.16.1:27888 (WSL2/vEthernet) — using real IP in SN_HostConnect
```
`get_raw_server_bound_ip()` lia `sessions/server_host.log` antigo com IP da interface WSL2.
O jogo recebia `SN_HostConnect` com `172.24.16.1:27888` — a conexão UDP nunca chegava.

**Fix aplicado:** a função agora retorna sempre `127.0.0.1` quando não há `--online-ip` (Tailscale).

### Status de confirmação
- ✅ Login → Lobby → Create Room → Prewarm → TheRawServer start → UDP 27888 bind: **CONFIRMADO no log**
- ❓ F5 → `SN_HostConnect 127.0.0.1` → UDP world entry: **fix aplicado mas NÃO testado ainda** (usuário encerrou a sessão antes)

---

## 🔥 TAREFA PARA A PRÓXIMA SESSÃO — Automação Sem Interação

**O usuário pediu explicitamente:** ao retomar, analisar o histórico de commits e resolver automaticamente sem pedir input. O jogo foi automatizado antes (`d187_autotest.py` com 13/13 PASS na Fase 16/17). Reproduzir isso.

### Plano de execução autônoma (ordem exata)

**Passo 1 — Verificar o último estado funcional**
```bash
git log --oneline | head -40
# Identificar commit onde d187_autotest.py passava (Fase 16/17 — ~a2c4589)
git show a2c4589 --stat
```

**Passo 2 — Rodar autotest existente**
```bash
# Matar servidores antigos primeiro
taskkill /F /IM python3.13.exe /FI "WINDOWTITLE eq d187*"
taskkill /F /IM TheRaw.exe
taskkill /F /IM TheRawServer.exe

# Subir servidor com log
python -u scripts/d187-mock-server.py > sessions/mock_live.log 2>&1 &

# Rodar autotest
python scripts/d187_autotest.py
```

O autotest (`d187_autotest.py`) abre `TheRaw.exe`, faz login, entra no lobby, cria sala, pressiona F5 e verifica entry UDP — tudo automatizado sem mouse/teclado do usuário.

**Passo 3 — Se autotest falhar, diagnosticar pelo log**
Verificar em `sessions/mock_live.log`:
- `SN_HostConnect` enviado com `127.0.0.1` ← agora corrigido
- `TheRawServer.exe reiniciado com --map X (PID Y)` ← prewarm ok
- `UDP 27888 confirmed ready` ← servidor pronto

**Passo 4 — Se UDP não conectar (ainda stuck)**
Verificar se TheRaw.exe está realmente tentando UDP 27888:
```powershell
netstat -ano | Select-String "27888"
# Deve aparecer UDP SYN do PID do TheRaw.exe
```

Se não aparecer: o cliente nem tenta UDP → `CMissionMgr::StartGameAsClient` não foi chamado.
Checar se `SN_HostConnect` chegou ao cliente (via `d187_proxy_sniffer.py`).

**Passo 5 — Regra de firewall (se UDP bloqueado)**
```
netsh advfirewall firewall add rule name="CPMStrike UDP 27888" protocol=UDP dir=in localport=27888 action=allow
```

---

## Estado da Stack

| Componente | Estado |
|---|---|
| `TheRaw.exe` + DXVK v3.1.1 | ✅ Funcional |
| `TheRawServer.exe` (MSVC x86) | ✅ Inicia, UDP 27888 bind confirmado |
| `scripts/d187-mock-server.py` | ✅ Login→Lobby→Room funciona, F5 fix pendente teste |
| `scripts/d187_autotest.py` | ❓ Precisa rodar — era 13/13 PASS na Fase 16 |
| Bots | 🔇 Comentados com `# [BOTS DISABLED]` — retornar depois |
| Tailscale online | ✅ Config salva em `cpm_server.cfg` |
| `CPMStrikeLauncher.exe` | ✅ Raiz do projeto, v1.8.0 |

---

## Regra de Ouro ao Iniciar
1. **NÃO perguntar para o usuário** — rodar `d187_autotest.py` e diagnosticar pelo log.
2. `git log --oneline -15` para confirmar ponto de partida.
3. Matar todos os processos antigos antes de subir servidores.
4. O fix do `SN_HostConnect` (`df4eb37`) ainda não foi testado em jogo — esse é o primeiro passo.
