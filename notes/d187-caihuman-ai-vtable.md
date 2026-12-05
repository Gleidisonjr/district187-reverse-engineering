# District 187 — CAIHuman VTable: Investigação & Conclusão (Plano B Oficial)

**Data:** 2026-11-30
**Alvo:** `targets/district-187/client-rebirth/Game/GameServer.dll` (x86 PE, ImageBase=`0x10000000`, 522 RTTI)
**Binários auxiliares verificados:** `GameClient.dll`, `Engine_Server.dll`, `TheRaw.exe`
**Scripts relacionados:** [`scripts/map_gameserver_internals.py`](../scripts/map_gameserver_internals.py), [`targets/district-187/data/gameserver_internals.json`](../targets/district-187/data/gameserver_internals.json), [`targets/district-187/server_host/d187_server_host.cpp`](../targets/district-187/server_host/d187_server_host.cpp), [`scripts/d187_dedicated_gateway.py`](../scripts/d187_dedicated_gateway.py)

---

## 1. Conclusão Direta

**`CAIHuman` NÃO existe no District 187.** Nenhuma classe RTTI com prefixo `CAI*`, `CBot*` ou equivalente foi compilada em qualquer DLL do jogo. O motor LithTech Jupiter EX original tinha um subsistema AI (`AINavMeshCarver`, `AIStimulusType`, `AIAlarmLevel`, `AISoundSet` etc), mas **o build turco S2 Rebirth strippou todo o código AI** mantendo apenas tipos de propriedade de WorldModel (metadata de brush), não código executável.

Portanto: **não existe vtable, não existe layout de campos, não existe função `SpawnAI`, não existe banco GADB de AI.** O jogo foi desenhado como PvP puro.

---

## 2. Evidência Empírica (Varredura Completa)

### 2.1 RTTI de GameServer.dll — 488 descritores `.?AV` únicos
Varredura regex `(CAI|AIHuman|AIBot|AIMgr|SpawnAI|AIBrain|CBot|SpawnBot|BotMgr)` em todos os descritores RTTI:

```
Resultado: 0 matches
```

As 522 classes catalogadas em [`gameserver_internals.json`](../targets/district-187/data/gameserver_internals.json) estão distribuídas em 6 categorias (`MissionMgr_GameModes`, `Bomb_Objectives`, `Player_Character`, `Weapons_Projectiles`, `World_Triggers_Spawners`, `ServerShell_Network`) e nenhuma pertence a família AI.

### 2.2 Strings ASCII — todas as 4 DLLs/EXE
Varredura em `GameServer.dll`, `GameClient.dll`, `Engine_Server.dll`, `TheRaw.exe`:

| Binário | Strings AI/Bot | Contexto |
|---|---|---|
| GameServer.dll | `AINavMeshCarver`, `AIStimulusType`, `CAI_VIP` | Propriedades de brush + nome de objetivo de missão Rescue |
| GameClient.dll | `AIStimulusType`, `.?AVCAimMagnetFX` | Propriedade de brush + FX de mira (aim magnet de armas) |
| Engine_Server.dll | `dummy == 0` | Assert não relacionado |
| TheRaw.exe | `dummy == 0` | Assert não relacionado |

`CAI_VIP` aparece em `GameServer.dll @ 0x19CEC4` ao lado de `"Endround"` dentro de uma tabela de nomes de **entidade de missão** (modo Rescue/VIP), não uma classe C++ (não tem descritor RTTI associado).

### 2.3 Bancos GADB/SKDB
- `targets/district-187/data/gamdb00p_catalog.json`: única ocorrência é `AimRedline` (recoil pattern de arma, não AI).
- `targets/district-187/data/strdb00e_catalog.json`: `AIN_*` são códigos de localização de kill-feed (`AIN_ALLKILL_SUCCESS`, `AIN_DEATH`, `AIN_KILL` — mensagens de HUD), **não** AI.
- Nenhum arquivo em `client-rebirth/Database/Character/` ou `Attributes/AI/` (pasta `Attributes/` não existe).

### 2.4 `.?AVCAimMagnetFX@@` (GameClient-only)
Este é o único "CAI*" real no jogo — mas é `CAimMagnetFX`, **efeito visual de aim magnet** (atração de mira), não AI humano. Fica no cliente, não no servidor.

---

## 3. Mapa das Classes RTTI Reais de "Combate" em GameServer.dll (para Plano B)

Como `CAIHuman` não existe, o Plano B precisará **simular** um `CPlayerObj` server-side. As classes-chave que já temos mapeadas são:

| Classe | VTable (RVA) | Papel | Fonte |
|---|---|---|---|
| `CPlayerObj` | em `key_vtables` do json | Representa jogador (já usada como placeholder de bot em `d187_server_host.cpp:921`) | `gameserver_internals.json` |
| `CCharacter` | base de `CPlayerObj` | Hitbox, dano, animação | idem |
| `CArsenal` | em `Weapons_Projectiles` | Inventário de armas do personagem | idem |
| `CWeapon` / `CProjectile` | idem | Disparo e balística | idem |
| `GameStartPointMgr` | em `World_Triggers_Spawners` | Spawn points já usados em §4 do d187_server_host.cpp | idem |

**O caminho de spawn já funciona:** `pLTServer->vtable[0xDC/4]` (`CreateObject` slot 55) + `FindClass("CPlayerObj")` em `d187_server_host.cpp:915-924` já cria bots-placeholder sem AI.

---

## 4. Plano B Oficial: IA Server-Side em Python/C++ sem Hookar o Motor

Como não há código AI para patchar, a única via realista é **simular o bot externamente** e emitir os pacotes autoritativos que o cliente já consome. Isso já está parcialmente implementado em [`scripts/d187_dedicated_gateway.py`](../scripts/d187_dedicated_gateway.py) via `NavMeshBotDirector` (Fase 12).

### 4.1 Arquitetura

```
┌──────────────────┐     UDP 27888      ┌──────────────────┐
│ Python Bot Brain │ ─────────────────► │  Cliente (TheRaw)│
│ (NavMesh A* +    │   SN_Spawn/Move/   │  GameClient.dll  │
│  Aim/Fire logic) │   Fire/Hit/Kill    │                  │
└──────────────────┘                    └──────────────────┘
        ▲                                        │
        │ SQLite loadout                         │ CQ_Move do player
        │ (armas por tier)                       ▼
        └─────── s2rebirth.db ◄─── stats de kills/deaths
```

Pacotes UDP já conhecidos (ver [`notes/district-187-full-network-protocol-specification.md`](district-187-full-network-protocol-specification.md)):
- `SN_Spawn` (coord x/y/z + costume + weapon id)
- `SN_Move` (coord + yaw/pitch, a 20Hz)
- `SN_Fire` (origem + direção + weapon id)
- `SN_Hit` (victim + hitbox + damage)
- `SN_Kill` (killer + victim + weapon)

### 4.2 Modulação de Skill (8 tiers Ferro → Radiante)

Como não há float `m_fAimAccuracy` para patchar, os parâmetros ficam **em Python**, numa dataclass por tier:

```python
# scripts/d187_bot_skill_tiers.py (novo arquivo a criar)
TIERS = {
    "Ferro":      dict(aim_cone_deg=15.0, reaction_ms=600, ttk_mult=2.5, headshot_prob=0.02),
    "Bronze":     dict(aim_cone_deg=10.0, reaction_ms=450, ttk_mult=2.0, headshot_prob=0.05),
    "Prata":      dict(aim_cone_deg=7.0,  reaction_ms=350, ttk_mult=1.6, headshot_prob=0.10),
    "Ouro":       dict(aim_cone_deg=5.0,  reaction_ms=250, ttk_mult=1.3, headshot_prob=0.18),
    "Platina":    dict(aim_cone_deg=3.5,  reaction_ms=180, ttk_mult=1.1, headshot_prob=0.28),
    "Diamante":   dict(aim_cone_deg=2.0,  reaction_ms=130, ttk_mult=1.0, headshot_prob=0.40),
    "Imortal":    dict(aim_cone_deg=1.2,  reaction_ms=90,  ttk_mult=0.9, headshot_prob=0.55),
    "Radiante":   dict(aim_cone_deg=0.5,  reaction_ms=60,  ttk_mult=0.8, headshot_prob=0.72),
}
```

**Loop por bot (60Hz)**:
1. A* no NavMesh de `targets/district-187/data/navmeshes/<map>_navmesh.json` → próximo waypoint
2. Se jogador humano visível (LoS via navmesh raycast) e `t_visto > reaction_ms`:
   - Aim com ruído gaussiano `σ = aim_cone_deg`
   - Headshot com prob `headshot_prob`
   - Cadência de tiro = `weapon.rpm / 60 * (1/ttk_mult)`
3. Emitir `SN_Move` + `SN_Fire`/`SN_Hit`/`SN_Kill` via socket UDP 27888

Isso **não requer nenhum hook adicional** além do já existente em `d187_server_host.cpp` (que apenas garante `CPlayerObj` server-side autoritativo visível).

### 4.3 Vantagens do Plano B
- **Zero risco**: nenhuma modificação binária nova; iteração em Python puro.
- **Observabilidade total**: toda decisão de bot é logada e persistível em `match_kills` (ver `generate_match_heatmap.py`).
- **Balanceamento ao vivo**: `/map`, `/bots N`, `/tier Diamante` (adicionar em [`scripts/d187_lobby_extensions.py`](../scripts/d187_lobby_extensions.py) seguindo padrão dos comandos existentes).
- **Compatível com MMR**: tier do bot mapeia direto no Elo do adversário em `d187_mmr_engine.py`.

### 4.4 Limitações assumidas
- Bots **não são clientes de rede reais**: o servidor fabrica pacotes como se fossem. Isso significa que anti-cheat / replay system (`match_replay.html`) precisa reconhecê-los como `is_bot=1` (coluna já existe em `match_kills`).
- Colisão com geometria depende do NavMesh pré-calculado — sem pathfinding dinâmico contra obstáculos destruíveis. Aceitável para FPS tático.

---

## 5. Próximos Passos Acionáveis

1. Criar `scripts/d187_bot_skill_tiers.py` com as 8 configs acima.
2. Estender `NavMeshBotDirector` em `d187_dedicated_gateway.py` para aceitar parâmetro `--tier <nome>` por bot.
3. Adicionar comando `/tier <N> <nome>` em `d187_lobby_extensions.py`.
4. Validar E2E em `d187_autotest.py` com matriz `bots=[2,4,8] x tiers=[Ferro, Ouro, Radiante]` → `targets/district-187/data/bot_skill_matrix.json`.

Fica arquivada como **decisão de arquitetura**: não perder tempo procurando vtable AI em `GameServer.dll` — não existe. Toda inteligência vai para Python/UDP autoritativo.
