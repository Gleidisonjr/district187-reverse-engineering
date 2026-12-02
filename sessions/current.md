# Session Handoff

## Estado atual (2026-12-01 21:12)
- **Agente:** Claude Code
- **Alvo ativo:** `targets/district-187/` (CPM Strike / District 187 — Motor Nativo LithTech Jupiter EX)
- **Último commit alvo:** será feito agora (README simplificado + encerramento de sessão)
- **Branch:** `main`
- **Testes:** 149 passed / 0 failed

---

## 🎯 O que foi feito nesta sessão

### 1. Correção de RVA e Frida (sessão anterior)
- `d187_session_monitor.py`: RVA correto de `StartGameAsClient` identificado via disassembly do handler `SN_HostConnect @ 0x10138EE0` → `CALL @ offset +193` → **RVA `0x27DF0`** (não `0x242D0`).
- Hook `StartGameAsClient` reabilitado com o RVA correto; `CheckConnectionResult (0x24920)` permanece DESABILITADO até verificação Ghidra.
- ws2_32 hooks ajustados para Frida 17.x (`Process.findModuleByName().findExportByName()`).
- Todo `Interceptor.attach()` envolvido em try/catch com emissão de `hook_warn`.

### 2. Idioma do jogo → Inglês
- Causa: `GameClient.dll` carrega `Game/StringDatabase/Turkey/TheRaw.Strdb00p` por padrão (índice de idioma 3).
- Fix: `Turkey/TheRaw.Strdb00p` substituído pela cópia inglesa (`StringDatabase/English/TheRaw.Strdb00p`, `314092 B`).
- Backup `.bak` já existia desde trabalho anterior.

### 3. Pivot de servidor
- Rejeitado: `Jogar_Online.bat` apontando para `179.61.147.154:12000` (servidor oficial S2 Rebirth).
- Confirmado pelo usuário: o objetivo é o **nosso jogo próprio** (CPM Strike), não jogar no servidor de terceiros.
- Caminho futuro escolhido: **ZeroTier** (VPN virtual) para amigos conectarem ao servidor local hospedado pelo usuário.

### 4. README simplificado
- README anterior: 303 linhas, denso em RVAs, opcodes e endereços de assembly.
- README novo: ~95 linhas, foco em **o que é** / **como jogar** / **primeira instalação** / links para `notes/` e `docs/` para quem quer profundidade.
- Conteúdo técnico preservado nos commits e em `notes/` (50+ arquivos).

---

## 🔥 BUG ABERTO — F5 "aguarde infinito" (UDP World-Entry)

**Sintoma:** Usuário conecta, entra no lobby, cria sala com bots ouro. Ao apertar **F5 (start match)** o cliente mostra "Please wait..." para sempre.

**Status do crash:** RESOLVIDO (não crasha). **World entry:** não acontece.

**Causa provável:** Cliente fecha TCP Hermit mas não abre UDP para `TheRawServer.exe:27888`. Pode ser:
1. `StartGameAsClient` recebendo endereço errado (agora rastreável via Frida com RVA `0x27DF0`)
2. Firewall Windows bloqueando UDP 27888 loopback
3. LTGUID mismatch cliente ↔ servidor

**Diagnóstico pendente:** sessão manual com Frida ligado para capturar `StartGameAsClient_enter` e eventos `ws2_32:sendto/bind/connect`.

---

## Próximas tarefas (ordem)

1. **[TESTE LIVE — MANUAL] Sessão Frida com RVA corrigido**
   - `python scripts/d187_session_monitor.py --wait --timeout 300`
   - Lançar `launch_game.bat` manualmente, logar, criar sala, apertar F5
   - Verificar JSONL: `StartGameAsClient_enter` deve aparecer com `addr = "127.0.0.1:27888"`
   - Se aparecer mas sem `ws2_bind/connect` → código entre `StartGameAsClient` e UDP está travando
   - Se não aparecer → RVA ainda errado OU handler `SN_HostConnect` não está sendo chamado

2. **[FIREWALL] Regra UDP 27888 loopback** (admin shell, apenas 1x):
   ```
   netsh advfirewall firewall add rule name="D187 UDP 27888" protocol=UDP dir=in localport=27888 action=allow
   ```
   Já embutido em `launch_game.bat`, mas requer admin na primeira execução.

3. **[ZEROTIER] Online com amigos**
   - Depois do F5 resolvido, configurar ZeroTier Network no servidor do usuário
   - Criar `docs/ONLINE_WITH_FRIENDS.md` com passo a passo
   - Amigos: instalam ZeroTier, entram na rede, conectam em `<ip-zt-host>:12000`

4. **[RVA] Verificar `CheckConnectionResult`** no Ghidra antes de reabilitar hook

---

## Estado da Stack Local

| Componente | Estado |
|---|---|
| `TheRaw.exe` + DXVK v3.1.1 | Funcional, GPU AMD moderna OK |
| `TheRawServer.exe` | Build MSVC x86, bot cap 15, XP bridge |
| `scripts/d187-mock-server.py` | TCP 12000, 326/326 opcodes, 24 menus |
| `scripts/d187_session_monitor.py` | Frida 17.x OK, `StartGameAsClient` reabilitado |
| `StringDatabase/Turkey/` | Substituído pela versão English |
| `tests/` | 149 passed, 0 failed (~54s) |
| CI (`.github/workflows/`) | Lint + unit + integration + nightly E2E |

---

## Regra de Ouro ao Iniciar
1. Leia `sessions/task-queue.md` antes de qualquer trabalho.
2. `git log --oneline -10` para confirmar ponto de partida.
3. Nunca edite os mesmos arquivos de outro agente ativo em paralelo.
4. Port 12000 pode ter servidor vivo de outra janela — use `--no-restart-servers` em `d187_autotest.py` e teste mock em `12100`.
