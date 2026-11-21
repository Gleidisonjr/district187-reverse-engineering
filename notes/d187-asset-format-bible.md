# D187 Asset Format Bible
> **Alvo:** District 187: Sin Streets (S2 Online / S2 Rebirth) — Motor LithTech Jupiter EX  
> **Atualizado:** 2026-11-20 — Todos os formatos com `diff = 0` (reconstrução byte-exata validada)  
> **Fontes:** RE estático de `GameDatabase.dll`, `StringEditRuntime.dll`, extração de `Game.Res00/Game.ResDt`

---

## 1. HBEK Archive — `.Res00` (Índice) + `.ResDt` (Dados)

O sistema de empacotamento de assets do LithTech Jupiter EX usa dois arquivos complementares:
- **`.Res00`** — Índice binário (Table of Contents / TOC)
- **`.ResDt`** — Streams de dados comprimidos (zlib/Deflate)

### 1.1 Cabeçalho do `.Res00` — 32 Bytes (Little-Endian)

| Offset | Tipo | Campo | Valor em `Game.Res00` | Descrição |
|---|---|---|---|---|
| `0x00` | `char[4]` | `magic` | `"HBEK"` = `0x4B454248` | Identificador do formato LithTech HBEK |
| `0x04` | `uint32` | `version` | `2` | Versão do formato |
| `0x08` | `uint32` | `str_table_size` | `278.116` B | Tamanho da tabela de strings (nomes de arquivos/diretórios) |
| `0x0C` | `uint32` | `num_dirs` | `2.305` | Quantidade de diretórios na árvore |
| `0x10` | `uint32` | `num_files` | `13.824` | Quantidade de arquivos arquivados |
| `0x14` | `uint32` | `extra1` | `0` | Reservado / flags de compilação |
| `0x18` | `uint32` | `extra2` | `0` | Reservado |
| `0x1C` | `uint32` | `extra3` | `1` | Flag de montagem |

### 1.2 Tabela de Strings

- Inicia em offset `0x20` (após o cabeçalho).
- Sequências ASCII terminadas em nulo (`\x00`) com caminhos de diretórios e nomes de arquivos.
- Referenciada pelos campos `str_offset` das tabelas de Arquivos e Diretórios.

### 1.3 Tabela de Arquivos — 48 Bytes por Entrada (`num_files × 48B`)

| Offset | Tipo | Campo | Descrição |
|---|---|---|---|
| `+0x00` | `uint32` | `str_offset` | Ponteiro para o nome na tabela de strings |
| `+0x04` | `uint64` | `res_offset` | Offset absoluto dos dados comprimidos no `.ResDt` |
| `+0x0C` | `uint64` | `comp_size` | Tamanho comprimido no `.ResDt` |
| `+0x14` | `uint64` | `uncomp_size` | Tamanho após descompressão |
| `+0x1C` | `uint32` | `flags` | `0x09` = zlib Deflate |
| `+0x20` | `16B` | `reserved` | Padding / hash zerado |

### 1.4 Tabela de Diretórios — 16 Bytes por Entrada (`num_dirs × 16B`)

| Offset | Tipo | Campo | Descrição |
|---|---|---|---|
| `+0x00` | `uint32` | `str_offset` | Offset do nome do diretório na tabela de strings |
| `+0x04` | `int32` | `first_child` | Índice do primeiro subdiretório filho (`-1` se nenhum) |
| `+0x08` | `int32` | `next_sibling` | Índice do próximo diretório irmão (`-1` se nenhum) |
| `+0x0C` | `uint32` | `file_count` | Quantidade de arquivos nesta pasta |

**Layout total do `.Res00`:**
```
[header 32B][string_table str_table_size B][file_table num_files*48B][dir_table num_dirs*16B]
```

### 1.5 Formato dos Dados — `.ResDt`

- Dados de cada arquivo comprimidos individualmente com zlib Deflate.
- Magic bytes zlib no início do stream: `0x78 0xDA` (compressão máxima), `0x78 0x9C` (padrão) ou `0x78 0x01` (sem compressão).
- Para extrair: ler `comp_size` bytes em `res_offset` do `.ResDt` e chamar `zlib.decompress()`.

**Exemplo validado:**
- `twoway_night.World00p`: offset `.ResDt` = `0x00344564`, comp = 7.977B, uncomp = 72.128B
- Descomprimido começa com `b'[Automatic Assets]\r\n;Warning: All modifications...'`

### 1.6 Inventário de Assets em `Game.Res00`

| Tipo | Qtd | Descrição |
|---|---|---|
| `.mat00` | 5.577 | Definições de materiais e shaders LithTech |
| `.dds` | 4.552 | Texturas DirectDraw Surface |
| `.model00p` | 533 | Modelos 3D (armas, personagens, acessórios) |
| `.fxo` | 214 | Efeitos e shaders compilados DirectX 9 |
| `.csv` | 39 | Tabelas de balanceamento (armas, itens, cash) |
| `.world00p` | 27 | Mapas e geometria de fases |
| `.fsb` | 21 | FMOD SoundBanks (áudio) |
| `.strdb00e` | 12 | Bancos de strings e localização |
| `.anmtree00p` | 10 | Árvores de animação esquelética |

### 1.7 Pacotes `.Res00`/`.ResDt` Disponíveis

| Arquivo | Tamanho Approx | Conteúdo Principal |
|---|---|---|
| `Game.Res00` / `Game.ResDt` | 1,4 GB | 29 mapas, modelos, texturas base, áudio |
| `HD1.ResDt` a `HD6.ResDt` | 1,72 GB total | Texturas HD 2K/4K para qualidade gráfica ultra |
| `Update_1.Res00` / `Update_1.ResDt` | — | Mapas e assets adicionais do S2 Rebirth |
| `Update_2.Res00` / `Update_2.ResDt` | — | `DeadWood1.World00p` e outros |

**Ferramenta de extração:** `scripts/extract_resdt.py`  
**Repacker/compilador HBEK v2:** `scripts/pack_lithtech_res.py`

---

## 2. GADB v3 — GameDatabase (`.Gamdb00p`)

Formato proprietário do LithTech Jupiter EX para definições estruturadas de gameplay (arsenal, mapas, modos, HUD, animações, personagens). Gerenciado por `GameDatabase.dll`.

### 2.1 Cabeçalho — 28 Bytes (Little-Endian)

| Offset | Tipo | Campo | Descrição |
|---|---|---|---|
| `+0x00` | `char[4]` | `magic` | `"GADB"` = `0x42444147` |
| `+0x04` | `uint32` | `version` | `3` |
| `+0x08` | `uint32` | `string_pool_bytes` | Tamanho do String Pool após o header |
| `+0x0C` | `uint32` | `num_categories` | Total de categorias |
| `+0x10` | `uint32` | `num_records` | Soma de todos os registros |
| `+0x14` | `uint32` | `num_attributes` | Soma de todos os atributos |
| `+0x18` | `uint32` | `num_values` | Soma de todos os valores de 32 bits |

**Layout do arquivo:**
```
[header 28B][string_pool string_pool_bytes B][dados de categorias/records/atributos/valores]
```

### 2.2 Cadeia de Deserialização (`GameDatabase.dll`)

1. `CDatabaseLoader::OpenDatabase @ 0x1000B772` — valida magic+version, aloca buffer
2. `CDatabase::Unpack @ 0x1000B68D` — lê `uint32 cat_count`, itera categorias
3. `CCategory::Unpack @ 0x1000B55A` — 8B por categoria: `uint32 name_str_off` + `uint32 record_count`
4. Por registro: 8B: `uint32 rec_name_str_off` + `uint32 attrib_count`
5. `CAttribute::Unpack @ 0x100094A9` — 16B: `uint32 name_str_off` + `uint32 attr_type` + `uint32 attr_usage` + `uint32 value_count`; depois `value_count × 4B` de valores

### 2.3 Tipos de Atributos (`eAttributeType`)

| Código | Tipo | Formato dos Valores (4B × value_count) |
|---|---|---|
| `1` | `Float32` | IEEE 754 float32 |
| `2` | `Int32` / `Bool` | int32 (0=false, 1=true) |
| `3` | `RecordLink` | `(cat_idx << 16) \| rec_idx` ou `0xFFFFFFFF` para `<none>` |
| `4..8` | `String / WString / Res / Path` | uint32 offset dentro do String Pool para string null-terminated |
| `9` | `Vector2` | 2 × float32 |
| `10` | `Vector3` | 3 × float32 |

Verificação de tipo string: `0x1001013A(attr_type)` retorna `true` se `4 <= attr_type <= 8`.

### 2.4 Catálogo dos 5 Bancos `.Gamdb00p`

| Arquivo | Tamanho | String Pool | Categorias | Registros | Atributos |
|---|---|---|---|---|---|
| `Game/Database/TheRaw.Gamdb00p` | 2.258.252 B | 365.444 B | 179 | 2.886 | 91.436 |
| `Database/TheRaw.Gamdb00p` | 3.119.616 B | 363.620 B | 194 | 2.862 | 134.430 |
| `AnimationDatabase/S2_anim.Gamdb00p` | 136.456 B | 16.540 B | 194 | 357 | 5.537 |
| `Game/DatabaseLocalized/TheRawL.Gamdb00p` | 89.716 B | 23.796 B | 16 | 124 | 3.111 |
| `ProfileDatabase/Defaults.Gamdb00p` | 13.240 B | 2.048 B | 9 | 56 | 532 |

**Qual banco usar em runtime:** `Game/Database/TheRaw.Gamdb00p` é o carregado por `GameServer.dll` via `SetMasterDatabase` (export `12`). Contém `Arsenal/Weapons/MultiPlayer/00_Main` com 67 armas MP.

### 2.5 Categorias Principais de `Game/Database/TheRaw.Gamdb00p`

| Categoria | Descrição |
|---|---|
| `Arsenal/Ammo/MultiPlayer` | 180 definições de munição |
| `Arsenal/Weapons/MultiPlayer/00_Main` | 67 armas principais |
| `Arsenal/Weapons/MultiPlayer/01_Sub` | 11 armas secundárias |
| `Arsenal/Weapons/MultiPlayer/02_Melee` | 17 armas brancas |
| `Arsenal/Weapons/MultiPlayer/03_Item1` | 2 itens táticos |
| `Missions/Level` | 162 registros de mapas (156 com `DetailInfo >= 10000`) |
| `Missions/Mode` | 20 modos de jogo |
| `Characters/Player` | Personagens jogáveis com atributo `BaseModel` |

### 2.6 Causa Raiz do Patch `0x10408C7E` em `GameClient.dll`

6 registros em `Missions/Level` têm `DetailInfo == 0` (legados de teste): `01_DummyHouse2`, `03_OldWarLoad`, `04_UnderGround`, `05_Heaven`, `10009_DummyHouse`, `161_Tutorial`. O código em `0x10408B50` verificava `DetailInfo == 0` e abortava toda a listagem. Patch: `74 3f` → `74 27` em `0x10408C7E` pula apenas os 6 registros inválidos.

**Ferramenta de dissecação:** `scripts/inspect_gamdb00p.py`  
**Catálogo JSON:** `targets/district-187/data/gamdb00p_catalog.json`

---

## 3. SKDB v2 — StringDatabase Packed (`.Strdb00p`)

Formato de banco de strings de runtime compilado. Gerenciado por `StringEditRuntime.dll`.

### 3.1 Cabeçalho — 24 Bytes (Little-Endian)

| Offset | Tipo | Campo | Descrição |
|---|---|---|---|
| `+0x00` | `char[4]` | `magic` | `"SKDB"` = `0x42444B53` |
| `+0x04` | `uint32` | `version` | `2` |
| `+0x08` | `uint32` | `num_ids` | Quantidade de IDs ANSI |
| `+0x0C` | `uint32` | `num_ids_plus_values` | `num_ids + num_wvalues` |
| `+0x10` | `uint32` | `num_voices` | Quantidade de strings de áudio/voz |
| `+0x14` | `uint32` | `string_pool_bytes` | Tamanho do String Pool |

### 3.2 String Pool — Layout das 3 Regiões Contíguas

```
[Região 1: num_ids strings ANSI (IDs) — ordenadas por _stricmp]
  - Cada entrada: (strlen(id) + 4) & ~3 bytes (nul-terminado + alinhamento a 4B)
[Região 2: num_wvalues strings UTF-16LE (Valores localizados)]
  - Índice 0 sempre = string vazia L""
  - Cada entrada: (wcslen(val) * 2 + 5) & ~3 bytes
[Região 3: num_voices strings ANSI (caminhos/cues de voz FMOD)]
  - Índice 0 sempre = string vazia ""
  - Cada entrada: (strlen(voice) + 4) & ~3 bytes
```

### 3.3 Tabela de Registros — 8 Bytes por Entrada (após String Pool)

```
[int32 val_idx: índice na Região 2, -1 se inexistente]
[int32 voice_idx: índice na Região 3, -1 se inexistente]
```

**Fórmula de tamanho total:**
```
FileSize = 24 + string_pool_bytes + 8 × num_ids
```

### 3.4 Catálogo dos Bancos `.Strdb00p`

| Arquivo | Tamanho | Idioma | num_ids |
|---|---|---|---|
| `Game/StringDatabase/Turkey/TheRaw.Strdb00p` | 340.112 B | **Inglês S2 Rebirth** (customizado) | 3.525 |
| `StringDatabase/English/TheRaw.Strdb00p` | 314.092 B | Inglês original Netmarble | 3.492 |
| `StringDatabase/Turkey/TheRaw.Strdb00p` | 303.332 B | Turco original | 3.492 |
| `StringDatabase/Korea/TheRaw.Strdb00p` | 255.200 B | Coreano | 3.487 |
| `StringDatabase/Arabic/TheRaw.Strdb00p` | 245.324 B | Árabe (611 strings não traduzidas) | 3.487 |

**Banco ativo em runtime:** `Game/StringDatabase/Turkey/TheRaw.Strdb00p` é carregado por padrão pelo motor, mas contém o inglês expandido do S2 Rebirth (3.525 IDs, incluindo 7 armas customizadas `1337001..1337008` e 2 mapas novos).

---

## 4. `.Strdb00e` — StringDatabase Source (Tabelas-Fonte)

Arquivos UTF-16LE editáveis usados pelo editor `StringEdit` para compilar os `.Strdb00p`.

### 4.1 Formato Exato

```
[BOM: FF FE]
[Cabeçalho: "[Data]\r\n" em UTF-16LE (16 bytes)]
[Linhas: "StringID=Valor\r\n" em UTF-16LE]
  - Quebras de linha internas escapadas como literais "\n" (2 chars)
[Terminador: "\r\n" adicional (linha em branco final)]
```

### 4.2 Os 13 Arquivos-Fonte (`StringDatabase/source/`)

| Arquivo | Papel | Entradas |
|---|---|---|
| `english.Strdb00e` | Textos em Inglês (Netmarble Global) | 3.488 |
| `turkey.Strdb00e` | Textos em Turco (Joygame S2 Son Silah) | 3.488 |
| `kor.Strdb00e` | Textos em Coreano (CJ GameLab S2 Online) | 3.481 |
| `Arabic.strdb00e` | Textos em Árabe (611 não traduzidas) | 2.877 |
| `category.Strdb00e` | Mapeamento de ID → categoria (20 categorias) | 3.492 |
| `voice.Strdb00e` | Tags de rádio/voz FMOD | 55 |
| 7 outros | `comment`, `Character`, `Cinematic`, etc. | 0 (vazios) |

**Ferramenta de dissecação:** `scripts/inspect_strdb00e.py`  
**Catálogo JSON:** `targets/district-187/data/strdb00e_catalog.json`

---

## 5. `.World00p` — Mapa Compilado LithTech

### 5.1 Visão Geral

Formato proprietário do LithTech Jupiter EX para mapas compilados. Contém geometria BSP, spawns, triggers, objetivos e entidades de jogo.

### 5.2 Estrutura do Header

- Arquivos `.World00p` descomprimidos do `.ResDt` iniciam com:
  ```
  [Automatic Assets]
  ;Warning: All modifications should be done in the original .ltb / .world source files
  ```
- Dados binários seguem o header de texto.

### 5.3 Entidades Identificadas pelo Parser

O parser `scripts/inspect_world00p.py` detecta:

| Entidade | Descrição |
|---|---|
| `GameStartPoint` | Spawn points (coordenadas X/Y/Z por time) |
| `BombZoneTrigger` | Áreas de Bomb Site A/B (modo C4/Demolição) |
| `CarryObjectArea` | Áreas de objetivo (modo Gold Heist) |
| `ActiveWorldModel` | Objetos destrutíveis do cenário |

### 5.4 Mapas Disponíveis em Disco (28 correlacionados)

| DetailInfo ID | Registro Gamdb | Arquivo `.World00p` | Spawns | NavMesh A* |
|---|---|---|---|---|
| 10000 | `08_twoway` | `10044_TwoWay_Round.World00p` | 16 (8v8) | Sim |
| 10001 | `09_Kill_Port` | `Kill_Port.World00p` | 16 | Sim |
| 10002 | `10_lostland` | `lostland.World00p` | 16 | Sim |
| 10003 | `07_huntinghill` | `huntinghill.World00p` | 16 | Sim |
| 10007 | `10007_warload` | `10007_warload.World00p` | — | — |
| 10008 | `15_Ghost_Ship` | `Ghost_Ship.World00p` | 16 | Sim |
| 10013 | `19_twoway_night` | `twoway_night.World00p` | 16 | Sim |
| 10015 | `10015_Paradise` | `10015_Paradise.World00p` | — | — |
| 10016 | `10016_underworld` | `10016_underworld.World00p` | 16 | Sim |
| 10018 | `10018_moonnight` | `10018_moonnight.World00p` | 16 | Sim |
| 10022 | `10022_Heaven` | `10025_Heaven.World00p` | 16 | Sim |
| 10023 | `10023_GrandBazar` | `10023_GrandBazar.World00p` | 16 | Sim |
| 10024 | `10024_SandStorm` | `10024_SandStorm.World00p` | — | — |
| 10025 | `10025_Heaven` | `10025_Heaven.World00p` | 16 | Sim |
| 10026 | `10026_UnderGround` | `10026_UnderGround.World00p` | 16 | Sim |
| 10028 | `10028_DeadCenter` | `10028_DeadCenter.World00p` | — | — |
| 10029 | `10029_DummyHouse` | `10029_DummyHouse.World00p` | 16 | Sim |
| 10030 | `10030_wolfandduck` | `10030_wolfandduck.World00p` | 16 | Sim |
| 10031 | `10031_Hospital` | `10031_Hospital.World00p` | 16 | Sim |
| 10033 | `10033_BlackOut` | `10033_BlackOut.World00p` | 16 | Sim |
| 10034 | `10034_TheMetro` | `10034_TheMetro.World00p` | 15 | Sim |
| 10035 | `10035_HeadHunting` | `10035_HeadHunting.World00p` | 16 | Sim |
| 10036 | `10036_WhiteNight` | `10036_WhiteNight.World00p` | 16 | Sim |
| 10039 | `10039_UnderSiege` | `10039_UnderSiege.World00p` | 16 | Sim |
| 10044 | `10044_TwoWay_Round` | `10044_TwoWay_Round.World00p` | — | — |
| 10053 | `10053_Aim_Redline` | `aim_redline.World00p` | 16 | Sim |
| 10057 | `10057_Arrival` | `Arrival.World00p` | 32 (16v16) | Sim |
| 20032 | `10055_DeadWood` | `DeadWood1.World00p` | — | — |

### 5.5 Modos de Jogo (`Missions/Mode` — 20 Modos)

`000_TeamDeathMatch`, `001_C4`, `002_Assassin`, `003_Rescue`, `005_Conquest`, `006_SuddenDeath`, `007_FlexibleCapture`, `008_Rescue_2`, `009_Captin`, `010_DeathMatch`, `011_Extortion`, `012_Escape`, `013_Convoy`, `014_FFA`, `100_Clan_TeamDeathMatch`, `101_Clan_C4`, `102_Clan_SuddenDeath`, `103_Clan_FlexibleCapture`, `902_Rescue_Key`, `903_Single`

---

## 6. `.Gamdb00p` GADB — Dados de Balística de Armas

### 6.1 Cobertura Comparativa

| Fonte | Armas MP | Munições MP | Modos |
|---|---|---|---|
| `Game/Database/TheRaw.Gamdb00p` (GADB v3) | 97 | 180 | 20 |
| `s2rebirth.db` SQLite (`.weapons`) | 185 | — | — |

### 6.2 Top Snipers por Dano (`InstDamage`) no GADB

As snipers AWM 300, DSR-E1 e JNG-90 têm `InstDamage = 100` no banco SQLite do S2 Rebirth (que diverge do GADB nativo para expansão de conteúdo).

---

## 7. `.Model00p` — Modelo 3D LithTech

### 7.1 Visão Geral

Formato proprietário do LithTech Jupiter EX para modelos 3D (personagens, armas, acessórios).

| Campo | Notas |
|---|---|
| Vértices, normais, pesos de esqueleto | Struct proprietária LithTech (não documentada publicamente) |
| Submeshes / LODs | Múltiplos níveis de detalhe por modelo |
| Esqueleto | Hierarquia de ossos, joint constraints |
| Animações | Referência a `.anmtree00p` (árvores de animação) |

**Status:** Extração do arquivo `.model00p` do `.ResDt` está 100% resolvida. Conversão para `.obj`/`.gltf` requer mapeamento da struct de vértices (TODO).

**Fallback do motor:** Se `HRECORD = 0` em `NetClientData + 0x6C`, `GameServer.dll` usa `engine\default.Model00p` (caixa cinza).

---

## 8. `.Mat00p` — Material (Shader)

### 8.1 Visão Geral

Definições de materiais e shaders DirectX 9 utilizados pelo motor LithTech.

| Campo | Notas |
|---|---|
| Shader name | Nome do shader HLSL compilado |
| Texture slots | Mapas de difusa, normal, especular, emissiva |
| Parameters | Floats/vetores de parâmetros do shader |

**Contagem:** 5.577 arquivos `.mat00` em `Game.Res00`.

Exemplo de material customizado gerado:
- `Weapons\1_Main\Materials\Custom_Obsidian_Gold.Mat00` (incluído no `CustomMod_PTBR.Res00`)

---

## 9. `.Tex00p` — Textura

Texturas DirectX 9 (`.dds`) empacotadas dentro dos `.ResDt`. Os pacotes HD (`HD1.ResDt` a `HD6.ResDt`) contêm versões 2K/4K das mesmas texturas.

| Campo | Notas |
|---|---|
| Formato | DDS (DirectDraw Surface) padrão |
| Mip levels | Encadeados no arquivo `.dds` |
| Pixel data | RGBA ou DXT1/3/5 |

**Montagem automática de HD:** Configurada em `Default.archcfg` com prioridade sobre as texturas base.

---

## 10. FSB5 — FMOD SoundBank (`.fsb`)

Bancos de áudio FMOD FSB5 com codec CELT (ID 12).

### 10.1 Catálogo Completo (901 Amostras)

| SoundBank | Amostras | Codec | Conteúdo |
|---|---|---|---|
| `System.fsb` | 171 | CELT | Locutor (First Blood, Headshot, Multi-kills), sons de UI, rádio |
| `MainWeapon.fsb` | 361 | CELT | Disparos, rajadas, engatilhamentos de rifles/snipers/shotguns |
| `SubWeapon.fsb` | 78 | CELT | Pistolas e revólveres |
| `CloseWeapon.fsb` | 88 | CELT | Movimentação e golpes de facas/armas brancas |
| `CloseWeaponImpact.fsb` | 106 | CELT | Impactos cortantes e perfurantes |
| `TacticalWeapon.fsb` | 36 | CELT | Pinos de granada, C4, flashbangs, fumaça |
| `TacticalWeaponImpact.fsb` | 29 | CELT | Explosões e detonações táticas |
| `WeaponDrop.fsb` | 12 | CELT | Descarte e impacto no solo |
| `WeaponParts.fsb` | 20 | CELT | Recargas, ferrolhos, encaixe de pentes |
| **Total** | **901** | — | Extraídos em `targets/district-187/extracted/audio/` |

**Ferramenta de extração:** `scripts/extract_fmod_audio.py`  
**Manifesto:** `targets/district-187/data/audio_manifest.json`

---

## 11. Referências de Ferramentas e Artefatos

| Formato | Ferramenta / Script | Artefato Gerado |
|---|---|---|
| HBEK `.Res00`/`.ResDt` | `scripts/extract_resdt.py` | Assets extraídos em `client-rebirth/Game/` |
| HBEK Repacker | `scripts/pack_lithtech_res.py` | `CustomMod_PTBR.Res00` + `.ResDt` |
| GADB `.Gamdb00p` | `scripts/inspect_gamdb00p.py` | `targets/district-187/data/gamdb00p_catalog.json` |
| SKDB `.Strdb00p` | `scripts/inspect_strdb00e.py` | `targets/district-187/data/strdb00e_catalog.json` |
| `.World00p` | `scripts/inspect_world00p.py` | Spawns JSON + radar SVG/HTML |
| NavMesh A* | `scripts/d187_navmesh_generator.py` | `targets/district-187/navmeshes/*.json` + `.html` |
| FSB5 Audio | `scripts/extract_fmod_audio.py` | `targets/district-187/extracted/audio/` |
| Heatmaps | `scripts/generate_match_heatmap.py` | `targets/district-187/analytics/index.html` |
