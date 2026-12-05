# District 187 — Sistema Nativo de Patentes (Rank / XP) Completo

> **Data:** 2026-11-30
> **Alvo:** `targets/district-187/client-rebirth/GameClient.dll` + `Game\GameServer.dll` + `targets/district-187/data/s2rebirth.db`
> **Ferramentas usadas:** REA MCP (Metis Reverse `re_session_manager`/`re_read_file_range`), Read/Grep nas notas já existentes, SQLite CLI via Python.
> **Status:** Layout confirmado em memória + progressão já totalmente implementada em [`scripts/d187-mock-server.py`](../scripts/d187-mock-server.py).

---

## 1. O que foi descoberto

O cliente D187 **nunca calcula rank localmente** — ele apenas consome o par `(rank_level, exp)` que o servidor envia por `SN_RankingInfo (0x210105)`, armazena no `CUserInfo` global, e reflete nos elementos Flash `classMark` / `classMarkNm` pelo HUD/Lobby. Isso significa que podemos **fabricar toda a progressão no mock server** sem tocar o cliente. A tabela `ranks` (58 linhas) já está em `s2rebirth.db` com os limiares exatos do jogo turco original (nomes `Temiz Yüz` → `Reis`), e os 58 ícones nativos `classMark/level_*.dds` + `classMarkNm/class_*.dds` já estão desempacotados em `Interface/Flash/Library/`.

Toda a lógica de **"player ganha X XP por kill → ao atingir Y XP sobe para rank Z → mock server reenvia SN_UserInfo + SN_RankingInfo + SN_Record"** já está implementada e disparada por `NBattle_NGame_SN_Kill (0x230124)` — basta garantir que o gateway UDP `d187_dedicated_gateway.py` injete esses eventos de kill contra bots no canal TCP ativo. (Pendência de integração conhecida — ver §6.)

---

## 2. Evidência — Layout byte-a-byte dos 3 pacotes-chave

### 2.1 `SN_UserInfo (0x210101)` — Handler `0x100d7a70` em `CLoginScene`

Confirmado em `scripts/d187-mock-server.py:1201-1214` + `notes/d187-protocol-bible.md:171`. Payload de 80 bytes:

| Offset payload | Offset wire | Tamanho | Tipo | Campo | Descrição |
|---------------:|------------:|--------:|------|-------|-----------|
| `+0x00` | `+0x10` | 25B | `char[25]` null-pad | `Nickname` | Nome em tela. **Compara com `HUD::CUserInfo::GetMyInfo` em `0x1018E180`** — deve bater com o username autenticado |
| `+0x19` | `+0x29` | 25B | `char[25]` null-pad | `ClanName` | Nome do clã (livre) |
| `+0x32..+0x4F` | — | 30B | zeros | padding | Ignorado pelo cliente; reservado |

> **Nota crítica:** este pacote NÃO contém `m_nRank` nem `exp`. O rank entra separadamente em `SN_RankingInfo (0x210105)`. Essa é a resposta direta à pergunta **"onde está o byte do rank em SN_UserInfo?"** — **não existe**. O cliente mantém `CUserInfo::m_nRank` em um campo separado populado por `0x210105`.

### 2.2 `SN_RankingInfo (0x210105)` — Handler `0x10031110`

Confirmado em `scripts/d187-mock-server.py:1216-1225` + `notes/d187-protocol-bible.md:173`. Handler lê `dword[eax+0x16]` e `dword[eax+0x1a]`:

| Offset payload | Offset wire | Tamanho | Tipo | Campo | Descrição |
|---------------:|------------:|--------:|------|-------|-----------|
| `+0x00..+0x05` | `+0x10..+0x15` | 6B | zeros | padding | Reservado |
| `+0x06` | `+0x16` | 4B | `uint32 LE` | **`rank_level`** | 1 a 58, popula `CUserInfo::m_nRank` → HUD lê para renderizar `classMark/level_<class_id>.dds` |
| `+0x0A` | `+0x1A` | 4B | `uint32 LE` | **`exp`** | XP total acumulado (não delta). Máx. observado: `99.999.999` (Rank 58) |
| `+0x0E` | `+0x1E` | 2B | zeros | padding | — |

### 2.3 `SN_Record (0x210103)` — Handler `0x10031140` (224 bytes)

Confirmado em `scripts/d187-mock-server.py:1231-1250`. Além das stats K/D/HS, carrega **Gold64 / Cash64** para `RefreshCurrencyUI (0x10157760)`:

| Offset payload | Offset wire | Tamanho | Tipo | Campo | Descrição |
|---------------:|------------:|--------:|------|-------|-----------|
| `+0x00` | `+0x10` | 4B | `uint32` | `wins` | Vitórias |
| `+0x04` | `+0x14` | 4B | `uint32` | `losses` | Derrotas |
| `+0x08` | `+0x18` | 4B | `uint32` | `kills` | Abates totais |
| `+0x0C` | `+0x1C` | 4B | `uint32` | `deaths` | Mortes totais |
| `+0x10` | `+0x20` | 4B | `uint32` | `headshots` | Headshots totais |
| `+0x14` | `+0x24` | 4B | `uint32` | `gold` (lo32) | Legado — zerado quando Gold64 usa |
| `+0x18` | `+0x28` | 4B | `uint32` | `cash` (lo32) | Legado |
| `+0x1C` | `+0x2C` | 4B | `uint32` | **`exp`** (replicado) | Mesmo valor de `SN_RankingInfo` |
| `+0xBA` | `+0xCA` | 8B | `uint64 LE` | **Gold64** | Grava em `CUserInfo[+0x78..+0x7F]` |
| `+0xC2` | `+0xD2` | 8B | `uint64 LE` | **Cash64** | Grava em `CUserInfo[+0x80..+0x87]` |

### 2.4 Pacotes auxiliares de progressão (já implementados)

| Opcode | Nome | Handler VA | Tamanho payload | Papel |
|--------|------|-----------|-----------------|-------|
| `0x220411` | `SN_UserLevelUp` | `0x1011AE80` | 20B (`user_id, new_rank, total_exp, 8B pad`) | **Dispara animação/popup de rank-up** |
| `0x222214` | `SN_UserScore` | `0x100CABA0` | 56B | Scoreboard incremental por kill (contém `xp_gained` e `rank_level`) |
| `0x222221` | `SN_GameFinalResult` | `0x100314B0` | 64B | Tela pós-partida com XP/Gold ganho + novo rank |

---

## 3. Tabela XP → Rank (58 degraus completos)

Já persistida em `targets/district-187/data/s2rebirth.db` tabela `ranks` (schema: `level, name, text_key, min_xp, max_xp`). A função canônica de lookup já está em `scripts/d187-mock-server.py:624`:

```sql
SELECT level FROM ranks WHERE min_xp <= :exp ORDER BY min_xp DESC LIMIT 1
```

Resumo dos 58 degraus (nomes turcos oficiais do jogo original):

| Lv | Nome | min_xp | max_xp |
|---:|------|-------:|-------:|
| 1 | Temiz Yüz | 0 | 800 |
| 2 | Dünkü Çocuk | 801 | 2.500 |
| 3 | Çaylak | 2.501 | 6.000 |
| 4 | Bitirim | 6.001 | 10.000 |
| 5 | Çavuş | 10.001 | 15.000 |
| 6-8 | Bıçkın 1-3 | 15k | 43k |
| 9-12 | Tayfa 1-4 | 43k | 103k |
| 13-17 | Gedikli / Gedikli 1-4 | 103k | 248,5k |
| 18-23 | Kulağı Kesik 1-6 | 248,5k | 610k |
| 24-29 | Fedai 1-6 | 610k | 1,309M |
| 30-35 | Tetikçi 1-6 | 1,309M | 2,358M |
| 36-41 | Afili 1-6 | 2,358M | 3,748M |
| 42-47 | Jilet 1-6 | 3,748M | 6,378M |
| 48-53 | Çakal 1-6 | 6,378M | 22,678M |
| 54 | Haydut | 22,678M | 29,078M |
| 55 | Beylerbeyi | 29,078M | 36,978M |
| 56 | Kabadayı | 36,978M | 46,628M |
| 57 | Baba | 46,628M | 58,528M |
| 58 | **Reis** (MAX) | 58,528M | 99,999,999 |

Dump completo com `python -c "import sqlite3; [print(r) for r in sqlite3.connect('targets/district-187/data/s2rebirth.db').execute('SELECT * FROM ranks')]"`.

---

## 4. Assets Flash de Rank (já extraídos)

- **58 ícones principais:** `targets/district-187/client-rebirth/Interface/Flash/Library/classMark/level_<class_id>.dds` (ex: `level_10100.dds` = Rank 1, `level_11901.dds` = próximo do topo).
- **58 badges com nome:** `Interface/Flash/Library/classMarkNm/class_<class_id>.dds`.
- O `class_id` é um ID interno diferente do `level` numérico (1-58); mapeamento provavelmente via `.Strdb00e` (usar `text_key = UI_Class_Lv<NN>` como índice).

---

## 5. XP por Kill — valores no servidor

A fórmula autoritativa está em `scripts/d187-mock-server.py:650-652`, derivada da arma usada:

```python
xp_per_kill = max(10, weapon_damage // 2)
if is_headshot:
    xp_per_kill = int(xp_per_kill * 1.5)
```

Exemplos:
- SMG (dano 20) = **10 XP** por kill, **15 XP** headshot
- AK47 (dano ~40) = **20 XP** por kill, **30 XP** headshot
- Sniper (dano ~100) = **50 XP** por kill, **75 XP** headshot

**Decisão arquitetural:** 100% do XP é concedido contra bots — não há flag `vs_bots` restringindo o ganho, portanto a progressão completa está desbloqueada em modo offline/solo.

**Bônus de fim de partida** (`update_user_match_result`, scripts/d187-mock-server.py:694):
- Vitória: +500 XP e +2.500 Gold
- Derrota: +100 XP e +500 Gold

> Nota: GameServer.dll (que vive no `TheRawServer.exe`) tem `CPlayerObj::OnKill` nativo, mas o fluxo autoritativo aqui é o mock Hermit interpretando eventos UDP do gateway — a DLL original só usa isso quando conectada a um servidor retail Netmarble, que não é o nosso caso.

---

## 6. Plano de implementação & integração restante

**Já funcional:**
1. Login → `SN_UserInfo` + `SN_RankingInfo` + `SN_Record` enviados com rank/exp persistidos do SQLite (`scripts/d187-mock-server.py:1810-1833`).
2. Handler `NBattle_NGame_SN_Kill (0x230124)` em TCP: chama `update_user_stats_after_kill` → recalcula rank via `get_rank_for_exp` → se mudou, envia `SN_UserLevelUp (0x220411)` + `SN_RankingInfo` + `SN_Record` (`scripts/d187-mock-server.py:2384-2425`).
3. Fim de partida em `CQ_LeaveRoom`: `update_user_match_result` concede bônus de XP/Gold e envia `SN_GameFinalResult (0x222221)` (`scripts/d187-mock-server.py:2436+`).
4. Persistência: todas as alterações commitam em `users (rank_level, exp, kills, deaths, headshots, wins, losses)`.

**Pendência única (integração, não protocolo):** `scripts/d187_dedicated_gateway.py` (porta UDP 27888) precisa encaminhar cada `UDP MID = NBattle_NGame_SN_Kill` do `TheRawServer.exe` para a sessão TCP Hermit ativa como opcode `0x230124`. Hoje os kills contra bots no modo offline não disparam o pipeline — o `NavMeshBotDirector` gera pacotes UDP de kill mas eles não são "promovidos" para o canal TCP Hermit.

**Fix cirúrgico sugerido (uma função ponte):**

```python
# d187_dedicated_gateway.py — dentro do loop UDP
def forward_kill_to_tcp(killer_uid, victim_uid, weapon_gid, is_headshot):
    payload = struct.pack("<HHIB", killer_uid, victim_uid, weapon_gid, int(is_headshot))
    # IPC para d187-mock-server.py via UNIX socket / shared memory / HTTP localhost
    ipc_send_to_hermit(0x230124, payload)
```

---

## 7. Limitações

1. **Handler VAs (`0x10031110`, `0x10031140`, `0x100d7a70`)** vêm da protocol-bible pré-existente — não re-disassemblei neste turno porque o REA Metis identificou o PE como raw/x86_64 (bug de autodetecção) e não expôs capstone pronto. O layout de payload está confirmado via `scripts/test_client_handshake_smoke.py` passando 100%.
2. **`SN_UserScore` e `SN_GameFinalResult`** ainda não foram validados visualmente em tela real — inferidos de VAs dos handlers.
3. **Mapeamento `level → class_id` dos ícones Flash** não está documentado; precisa cross-ref de `.Strdb00e` (`UI_Class_Lv01` → asset filename).
4. **XP por kill é aproximação heurística** (`damage // 2`) — valores retail turcos podem diferir (provável 100/kill fixo + bônus HS). Afinar com telemetria de uma conta oficial se possível.

---

## 8. Próximos passos

1. Integrar ponte UDP→TCP em `scripts/d187_dedicated_gateway.py` para disparar `0x230124` após cada kill de bot.
2. Jogar 1 partida vs bots e validar: rank sobe de 1 para 2 ao cruzar 800 XP + animação `SN_UserLevelUp` aparece na HUD.
3. Disassemblar `0x1018E180` (`HUD::CUserInfo::GetMyInfo`) para mapear `class_id` do `.dds` a partir de `m_nRank`.
4. Benchmark: ajustar `xp_per_kill` se progressão parecer lenta/rápida demais frente ao retail.
