# D187 Character Skin Modding Foundation

## Summary

The character skin pipeline is fully mapped via `TheRaw.Gamdb00p` (GADB v3). All 3D character assets are stored inside `Game.Res00`/`Game.ResDt` archives; UI icon DDS files are already extracted to `Interface/Flash/Library/inven/Avatar/`.

---

## Asset Hierarchy

```
Character/PlayerPiece/
  00_Police/Man/        → ItemGroup 2111xxx  (prefix P_M)
  00_Police/Woman/      → ItemGroup 2112xxx  (prefix P_W)
  Gangster/Man/         → ItemGroup 2113xxx  (prefix G_M)
  Gangster/Woman/       → ItemGroup 2114xxx  (prefix G_W)
```

### Per-character assets (example: Police Male 2111001 "Kim Yellow")

| Asset type | Path |
|---|---|
| Head model | `characters_m\head\models\Avatar_P_M_2111001.Model00p` |
| Head material | `characters_m\head\materials\Avatar_P_M_2111001.Mat00` |
| UI icon | `Interface\Flash\Library\inven\Avatar\Police\Man\Icon_Avatar_P_M_2111001.dds` |
| UI image | `Interface\Flash\Library\inven\Avatar\Police\Man\Img_Avatar_P_M_2111001.dds` |

The head model is unique per character (custom face mesh). Body/arms/legs models are shared per race:

```
characters_m\body\models\Body_B_M.Model00p     (all male body)
characters_m\arms\models\PV_Body_B_M.Model00p  (all male first-person arms)
characters_m\legs\models\Leg_B_M.Model00p
```

### Shared body materials by race

```
characters_m\body\materials\Body_Race_Asian_M.Mat00
characters_m\body\materials\Body_Race_Latin_M.Mat00
characters_m\body\materials\Body_Race_Black_M.Mat00
characters_m\body\materials\Body_Race_Russia_M.Mat00
characters_m\body\materials\Body_Race_Russia2_M.Mat00
```
Female equivalents under `characters_f\`.

### Skeleton animation base models (not per-skin)

```
animations\characters\base.Model00p         (male)
animations\characters_f\base_f.Model00p     (female)
animations\characters\base_select.Model00p  (character select)
```

---

## .Mat00 Format (LTMI)

Magic: `LTMI` (4 bytes) + uint32 version (1) + pascal-string shader path + property blocks.

Property block layout:
```
uint32  type_code
uint16  name_len
char[]  name
<value> (depends on type_code)
```

Type codes observed:
- `0x01` = texture path (string): used by `tDiffuseMap`, `tNormalMap`, `tSpecularMap`
- `0x05` = float
- `0x08` = shader reference string
- `0x0A` = uint32

The DDS texture path lives in `tDiffuseMap`. For a character head material like `Avatar_P_M_2111001.Mat00`, the diffuse texture is expected at `characters_m\head\textures\Avatar_P_M_2111001.dds` (not yet extracted — still in archive).

---

## Already Extracted (Ready to Mod)

```
Game/Interface/Flash/Menu_INVEN_CHAR_TEXTURE.dds   (262 KB — inventory panel texture atlas)
Game/Interface/Flash/Menu_REMODELING_TEXTURE.dds   (262 KB — remodeling panel atlas)
Game/Interface/Flash/Library/inven/Avatar/Police/Man/Icon_Avatar_P_M_*.dds
Game/Interface/Flash/Library/inven/Avatar/Gangster/Man/Icon_Avatar_G_M_*.dds
Game/Interface/Flash/Library/inven/Avatar/Gangster/Woman/Icon_Avatar_G_W_*.dds
```

Modding any of these DDS files immediately affects the inventory UI without needing a repack — they are loose files, not archived.

---

## 3D Skin Modding Pipeline

To replace a character's in-game 3D skin texture:

1. **Extract character assets from archive**
   ```
   python scripts/extract_resdt.py --filter characters_m/
   ```
   (outputs to `targets/district-187/extracted/`)

2. **Read the .Mat00 to find DDS path**
   ```python
   # Parse LTMI property blocks to locate tDiffuseMap value
   ```

3. **Create replacement DDS** (DXT5, power-of-two, e.g. 1024×1024)
   ```
   texconv -f DXT5 -m 0 my_skin.png
   ```

4. **Pack modified assets**
   ```
   python scripts/pack_lithtech_res.py \
     --source extracted/characters_m/ \
     --output CustomSkin_PTBR.Res00
   ```

5. **Mount with priority** in `Default.archcfg` (custom archive must come BEFORE `Game.Res00`)

---

## ChrDefaultSet.csv

Defines the default character assigned at account creation:

```
Index=1 → Char=2111099 (Police Male default), items: 1110099 1210099 1310099 1410099
Index=2 → Char=2113099 (Gangster Male default)
```

The game reads this to initialize new accounts with default avatars and equipment.

---

## Special Character Models

Animal head skins (holiday events) also map through the same pipeline:
```
characters_m\head\models\Avatar_Animal_Wolf_M.Model00p  (Wolf — 2111098)
characters_m\head\models\Avatar_Animal_Pig_M.Model00p   (Pig  — 2113098)
characters_m\head\models\Avatar_Animal_Duck_M.Model00p  (Duck — 2113097)
```
