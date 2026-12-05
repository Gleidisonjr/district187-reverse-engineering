# District 187 — PT-BR String Repack & Tier Icons HUD Integration (Plan)

**Alvo:** `targets/district-187/client-rebirth/Game/*.Strdb00p` + `Ingame.gfx`
**Ferramentas:** `scripts/inspect_strdb00e.py`, `scripts/pack_lithtech_res.py`, FFDec v26.6.0
**Status:** PLANO — deferido para próxima sessão. CLIK radio fix já entregue (commit `35886f1`).

## O que foi descoberto

### Fonte de dados PT-BR
`targets/district-187/data/localization_map_tr_pt_en.json` — 2.651 strings com estrutura:
```json
{"source": "<TR>", "pt": "<PT-BR>", "en": "<EN>",
 "origin": "SKDB:DB_MSG_ERROR_-XXX" | "GADB:..." | "AS2:...",
 "key": "DB_MSG_ERROR_-XXX"}
```
Origem: `SKDB:...` → vem de `TheRaw.Strdb00p` (compilado de `source/turkey.Strdb00e`).

### Formato Strdb00e (do `pack_lithtech_res.py`)
```
header  : "STDB" + ver(1=u32) + count(u32)
entries : [key_len(u32), val_len(u32), key_bytes_cstr, val_bytes_utf16le_nullterm] * count
```
Para RE do formato real do `.Strdb00p` (versão 2 com hash table), ver `scripts/inspect_strdb00e.py`.

## Passos para empacotar PT-BR

1. **Parse original** com `scripts/inspect_strdb00e.py` → dict `{key: value_tr}`.
2. **Merge com JSON PT-BR**: para cada `key` presente, substituir `value_tr` por `value_pt`.
3. **Reserialize** no mesmo formato binário (versão 2, com hash table — usar o layout exato que o engine espera).
4. **Produzir `CustomMod_PTBR_Full.Res00` + `.ResDt`** via `HBEKCompiler` contendo o novo `.Strdb00p` no caminho virtual `StringDatabase\English\Game.Strdb00p` (a slot english para sobrepor por último).
5. **Adicionar ao `Default.archcfg`** como última entrada (archives carregados por último vencem):
   ```
   Game\CustomMod_PTBR_Full.Res00
   ```
6. **Testar in-game** — menu principal deve aparecer em PT-BR.

**Bloqueio atual:** Parser `inspect_strdb00e.py` precisa confirmar o formato exato do `.Strdb00p` (versão 2 tem hash table que precisa ser reconstruída). Risk: engine pode crashar se hash table não bater.

**Fallback mais seguro:** empacotar só para o arquivo `TheRaw.StrDb00e` (sem o hash table complexo).

## Tier icons HUD (12 SVGs → in-game)

### Estado atual
- 12 SVGs em `targets/district-187/assets/tier_icons/` (`tier_01_ferro.svg` .. `tier_09_fenix.svg` + `badge_top01/02/03.svg`).
- `preview_all.html` renderiza todos.

### Pipeline necessário
1. **SVG → PNG** (256×256) via `cairosvg` ou `inkscape --export-type=png --export-width=256`.
2. **PNG → DDS (DXT5)** via `texconv.exe` da DirectXTex (Microsoft):
   ```
   texconv -f BC3_UNORM -w 256 -h 256 -o out tier_*.png
   ```
3. **Deploy DDS** em `targets/district-187/client-rebirth/Interface/Flash/Library/TierIcons/`.
4. **Patch `Ingame.gfx`** — identificar o `ScoreboardRow.as` (ou equivalente) e adicionar `loadMovie("Library/TierIcons/tier_" + tierId + ".dds", this.iconMC)` baseado no `rank_level` do player.
5. **Atualizar `d187-mock-server.py`** `SN_UserInfo`/`SN_Record` para enviar um campo `tier_key` extra (ou mapear a partir de `rank_level`).

### Bloqueio atual
- `Ingame.gfx` não foi decompilado nesta sessão — precisa de `ffdec -export script` separado + análise do scoreboard.
- DDS runtime loading: verificar se Scaleform GFx no LithTech Jupiter EX suporta `.dds` runtime (geralmente sim via `loadMovie`, mas pode exigir CTX).

## Prioridade

**MÉDIO** — não bloqueia jogar; só melhora UX. PT-BR dá mais ROI que tier icons (interface inteira traduzida vs bling visual).

Mover para `sessions/task-queue.md` como `[OPEN]` para pegar após conclusão do Agente A (bots 3D).
