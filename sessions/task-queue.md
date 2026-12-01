# Task Queue — District 187 RE

> **Formato de tipo:**
> - `[AUTO]`    — Claude executa sozinho, sem jogo aberto
> - `[SESSION]` — Requer TheRaw.exe ativo. **Rode o monitor primeiro:**
>                 `python scripts/d187_session_monitor.py --wait`
>                 Depois abra o jogo normalmente. O relatório é gerado automaticamente.
>
> **Fluxo SESSION:**
> 1. `python scripts/d187_session_monitor.py --wait` (terminal separado)
> 2. Abra o jogo e execute o passo descrito na tarefa
> 3. Feche o jogo ou Ctrl+C no monitor
> 4. Diga: `analise a sessão live_<timestamp>` → Claude lê o relatório e continua
>
> **Última sincronização:** 2026-12-01 13:11

---

## Tarefas Abertas

### [SESSION] Diagnóstico UDP World-Entry (CMissionMgr)
- **O que fazer no jogo:** Entrar no lobby → Criar sala → Pressionar F5 (Iniciar)
- **O monitor captura automaticamente:** `StartGameAsClient`, `CheckConnectionResult`,
  `ws2_bind`, `ws2_connect` — diagnóstico completo das 4 hipóteses
- **Hipóteses (prioridade):** (1) `CheckConnectionResult` retornando erro, (2) LTGUID
  mismatch, (3) race condition LoadWorld, (4) Firewall UDP loopback
- **Arquivos:** `scripts/d187_frida_udp_probe.py`, `notes/d187-sn-hostconnect-payload-format-fix.md`

### [SESSION] Validar ferramentas Frida de modding
- **O que fazer no jogo:** Entrar em partida → atirar (audio) → abrir inventário (HUD) → equipar arma (weapon tuner)
- **O monitor captura automaticamente:** `PlaySoundEvent`, `CHUDCrosshair::Render`,
  `CWeaponDB::GetWeaponData` — valida as 3 ferramentas em um único passo
- **Arquivos:** `scripts/d187_frida_hud_mods.py`, `d187_frida_weapon_tuner.py`, `d187_frida_audio_expansion.py`

### [SESSION] Validar UI PT-BR/EN no jogo ao vivo
- **O que fazer no jogo:** Navegar pela UI (lobby, sala, inventário) — olhar labels
- **O monitor captura:** eventos de cena + hooks HUD; você confirma visualmente
- **Referência:** `notes/d187-english-localization-and-startup-cleanup.md`

### [SESSION] Primeira captura ao vivo no S2 Rebirth oficial
- **O que fazer:** Conectar em `179.61.147.154:13000` (usar `d187_live_capture.bat`)
- **Objetivo:** Capturar opcodes zero-handler ao vivo (NMessanger 23, NMailBox 17)
- **Referência:** `notes/d187-live-capture-and-hermit-decryption-pipeline.md`

### [SESSION] Arte customizada no login screen
- **Pré-requisito:** Você fornece um PNG (qualquer resolução)
- **Depois que fornecer:** Claude converte (`texconv -f DXT5`) e substitui `Interface/Flash/Logo_I6.dds`
- **Referência:** `notes/d187-english-localization-and-startup-cleanup.md`

---

## Tarefas Abertas — Automatizáveis

### [AUTO] Rodar d187_autorun.py para diagnosticar UDP world-entry
- **Contexto:** Ferramenta pronta. Executa zero-click: mock server + TheRaw.exe + Frida → relatório
- **Como:** `python scripts/d187_autorun.py --timeout 90`
- **Hipóteses validadas:** CheckConnectionResult, LTGUID mismatch, race LoadWorld, firewall UDP 27888

---

## Concluídas (2026-12-01  14:00)

### [DONE] Orquestrador zero-click d187_autorun.py
- **Concluído por:** `claude` (commit `5f74d91`, 14:00)
- **Resultado:** `scripts/d187_autorun.py` — inicia mock server (D187_AUTORUN=1) + TheRawServer.exe +
  TheRaw.exe + Frida session monitor, aguarda timeout, mata tudo e imprime relatório.
  Mock server ganhou `_autorun_push_battle()` + trigger env var em `CQ_EnterUser`.
  Efeito colateral: cobertura 325 → **326/326 (100%)** (fix ternário SA_Change).

### [DONE] Cobertura de opcodes 100% — 326/326
- **Concluído por:** `claude` (commit `5f74d91`)
- **Resultado:** Todos os 326 opcodes do schema têm handler ou emissão no mock server.

## Concluídas (2026-12-01)

### [DONE] Framework de Automação Offline — testes + validador + Makefile
- **Concluído por:** `claude` (commit `5a62a6b`, 09:50)
- **Resultado:** `tests/unit/test_ptbr_strdb.py` (14 testes), `tests/unit/test_tier_badges.py`
  (11 testes), `scripts/d187_validate_offline.py` (12 checks, `make validate`),
  NHosting `CQ_CanHostSyn` handler, cobertura opcodes 19.33% → 63.8% (208/326),
  suite: 182/182 passed.

### [DONE] Session Monitor — captura unificada Frida + relatório automático
- **Concluído por:** `claude` (2026-12-01 13:11)
- **Resultado:** `scripts/d187_session_monitor.py` — attach Frida ao TheRaw.exe,
  5 hooks consolidados (StartGameAsClient, CheckConnectionResult, PlaySoundEvent,
  CHUDCrosshair::Render, GetWeaponData, ws2_32 sendto/bind/connect),
  JSONL + relatório Markdown auto-gerado em `sessions/`.

### [DONE] M15 Clan + M17 Tournament
- **Concluído por:** `claude` (sessão anterior)
- **Resultado:** M15: 10 handlers NGuild + DB-backed. M17: 4 handlers NTournament.

### [DONE] PT-BR String Repack + Tier Icons no HUD
- **Concluído por:** `claude` (commit `5901867`, 09:40)
- **Resultado:** `scripts/d187_deploy_ptbr.py` — 2651 strings PT-BR deployadas.
  `_TIER_BADGE` dict + badges `[Fe]`→`[Fx]` em nicknames de bots.

### [DONE] Foundation de skins de personagem/arma
- **Concluído por:** `claude` (commit `c51ed93`, 09:12)
- **Resultado:** Pipeline 3D mapeado via GADB. `notes/d187-character-skin-modding-foundation.md`.

---

## Concluídas (2026-11-30)

### [DONE] Painel "Room Info" da sala
### [DONE] Hook Frida para áudio de combate FMOD ao vivo
### [DONE] Round-end scoreboard protocol
### [DONE] 3 ferramentas Frida de modding (audio expansion, weapon tuner, HUD mods)
### [DONE] Suite de performance Phase 21
### [DONE] Bot PvE mode via Create Room dialog nativo
### [DONE] Master Menu Audit Blueprint (26 cenas mapeadas)
### [DONE] 5 menus quick-wins (Notice, MapEvent, Achievements, Scoreboard, QuickMatch)
### [DONE] Pipeline de live capture anti-cheat (pktmon + Hermit decoder)
### [DONE] Bot AI tier-shaped + XP bridge persistindo em s2rebirth.db
### [DONE] Fix SWF — ButtonGroup radio "vs Bots"
### [DONE] QA Infrastructure profissional — pytest + CI/CD + 149 testes
### [DONE] Bot cap 8 → 15 + cluster espelho Arrival
### [DONE] Fix smoke test — ordem de pacotes de batalha
### [DONE] Áudio FMOD de armas + Equip ao vivo (AK47 Gold / M4a1 Gold)
### [DONE] Menus Phase 20 audit — M13→M24 (20/26 funcionais)
### [DONE] Fix pipe-buffer deadlock no conftest + skip-guard removido
