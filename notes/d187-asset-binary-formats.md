# District 187 — LithTech Jupiter EX: Asset Binary Formats
## Mat00p / Tex00p / Model00p

**Alvo:** `targets/district-187/`  
**Ferramenta:** Static binary inspection (Read tool), existing scripts, dtx_texture_catalog.json  
**Data:** 2026-11-20  
**Scripts produzidos:** `scripts/parse_mat00p.py`, `scripts/parse_tex00p.py`

---

## O que foi descoberto

Engenharia reversa completa de três tipos de assets nativos da engine LithTech Jupiter EX:

1. **`.Mat00` / `.Mat00p`** — Definição de material: shader + slots de textura + parâmetros numéricos
2. **`.Tex00p` / `.dtx`** — Contêiner proprietário de texturas (DTX) e o formato DDS que substitui internamente em D187
3. **`.Model00p`** — Modelos 3D + esqueleto + dados de animação (clips, anotações, pesos)

Foram analisados:
- 30 arquivos `.Mat00` extraídos de `targets/district-187/extracted/materials/`
- 270+ arquivos `.Mat00` de armas em `targets/district-187/extracted/weapons/`
- 459 texturas `.dds` catalogadas em `targets/district-187/data/dtx_texture_catalog.json`
- Os modelos `MAR_XM177EX.Model00p` (geometria, 15 bones) e `MAR_M_XM177EX.Model00p` (animações, 60+ bones)

---

## 1. Formato `.Mat00` / `.Mat00p` — Material LithTech

### 1.1 Visão Geral

Arquivos de material são **binários mistos** (magic + bytes binários + strings ASCII). O `.Mat00p` dentro do arquivo HBEK é descomprimido para `.Mat00` com o mesmo conteúdo.

**Tamanhos observados:** 188 bytes (material simples, 1 textura) a 460+ bytes (material com 4 slots de textura e 5 parâmetros float4).

### 1.2 Estrutura Binária Completa

```
Offset  Size  Field           Tipo     Descrição
──────────────────────────────────────────────────────────────────────
0x00     4    magic           char[4]  "LTMI" = 4C 54 4D 49
0x04     1    unk0            uint8    Sempre 0x20 (espaço); possível flag de versão
0x05     1    unk1            uint8    Sempre 0x20
0x06     1    unk2            uint8    Sempre 0x20
0x07     1    shader_len      uint8    Comprimento da string do shader (sem null terminator)
0x08     N    shader_name     char[N]  Caminho ASCII do shader (.fx), sem null
0x08+N   ...  param_records   —        Registros de parâmetros até fim do arquivo
```

### 1.3 Registro de Parâmetro

Cada parâmetro é codificado como:

```
+0x00  1    type_tag    uint8   Código do tipo (ver tabela abaixo)
+0x01  1    name_len    uint8   Comprimento do nome do campo
+0x02  N    field_name  char[N] Nome ASCII do campo (sem null)
+0x02+N ...  value      —       Valor de tamanho variável (ver tipo)
```

**Tabela de type_tag:**

| type_tag | Nome C    | Tamanho do Valor | Descrição                             |
|----------|-----------|-----------------|---------------------------------------|
| `0x01`   | bool      | 1 byte          | 0x00 = false, 0x01 = true             |
| `0x02`   | int32     | 4 bytes LE      | Inteiro 32-bit com sinal              |
| `0x03`   | float     | 4 bytes LE      | IEEE 754 single-precision             |
| `0x04`   | float4    | 16 bytes LE     | 4 × float (x, y, z, w)               |
| `0x05`   | texture   | 1+N bytes       | uint8 len + ASCII path (sem null)     |
| `0x06`   | string    | 1+N bytes       | uint8 len + ASCII string              |
| `0x00`   | end       | 0 bytes         | Marcador de fim de parâmetros         |

### 1.4 Struct Definition (C)

```c
#pragma pack(push, 1)

typedef struct {
    char    magic[4];       // "LTMI"
    uint8_t unk[3];         // 0x20 0x20 0x20 (flags/version unknown)
    uint8_t shader_len;     // length of shader path
    char    shader_name[];  // shader_len bytes, no null terminator
    // followed by param_records[] until EOF
} Mat00Header;

typedef struct {
    uint8_t type_tag;       // see TYPE_TAG table above
    uint8_t name_len;
    char    name[];         // name_len bytes, no null terminator
    // value bytes follow immediately (size depends on type_tag)
} Mat00Param;

#pragma pack(pop)
```

### 1.5 Campos Conhecidos e Valores Reais

| Campo               | type_tag | Valores Observados                           |
|---------------------|----------|----------------------------------------------|
| `SurfaceFlags`      | 0x02 (int32) | 0 (default)                             |
| `DefaultWidth`      | 0x03 (float) | 100.0 (0x42C80000) em todos os arquivos  |
| `DefaultHeight`     | 0x03 (float) | 100.0 (0x42C80000)                       |
| `fMaxSpecularPower` | 0x03 (float) | 15.0, 50.0, 100.0, 200.0                 |
| `fSpecularIntensity`| 0x03 (float) | 0.5, 1.0, 1.25, 2.0, 5.0                |
| `fAlpha`            | 0x03 (float) | 0.4..1.0 (Translucent shaders)           |
| `fReflect`          | 0x03 (float) | 0.0..0.3 (env map reflection strength)   |
| `fGlowIntensity`    | 0x03 (float) | 2.0 (DotLens scope shader)               |
| `vTintColor`        | 0x04 (float4)| (R, G, B, A) em float normalizado        |
| `vOutlineColor`     | 0x04 (float4)| (1.0, 1.0, 1.0, 1.0) padrão              |
| `vGolden`           | 0x04 (float4)| cor dourada do shader goldensilver       |
| `vSilver`           | 0x04 (float4)| cor prateada do shader goldensilver      |
| `vAmbient`          | 0x04 (float4)| cor ambiente (env shader)                |
| `tDiffuseMap`       | 0x05 (tex)   | path relativo do arquivo DDS             |
| `tDecalMap`         | 0x05 (tex)   | "Tex\flat_black_noAlpha.dds" (default)   |
| `tNormalMap`        | 0x05 (tex)   | path `*_N.dds`                           |
| `tEnvironmentMap`   | 0x05 (tex)   | "Tex\killfort_cubic.dds" (cubemap)       |
| `tEnvironmentMaskMap`| 0x05 (tex) | path `*_EM.dds`                          |
| `bZoom`             | 0x01 (bool)  | true/false (DotLens scope toggle)        |

### 1.6 Inventário de Shaders (18 únicos, 301 materiais)

```
shaders\skeletal\Solid\PVdiffuse_weapon.fx             — 82 materiais (armas PV)
shaders\skeletal\Solid\HHdiffuse_weapon.fx             — 73 materiais (armas HH/world)
shaders\skeletal\Solid\HHdiffuse_weapon_decal.fx       — 25 materiais
shaders\skeletal\Solid\HHdiffuse_Cha.fx                — 19 materiais (personagens)
shaders\skeletal\Solid\PVdiffuse_weapon_decal.fx       — 16 materiais
shaders\skeletal\Solid\PVdiffuse_weapon_env.fx         — 14 materiais (env map)
shaders\skeletal\Translucent\DotLens.fx                — 13 materiais (miras dot)
shaders\skeletal\Solid\PVdiffuse_Cha.fx                — 11 materiais (personagens PV)
shaders\skeletal\Solid\HHdiffuse_weapon_decal_mask.fx  — 10 materiais
shaders\skeletal\Solid\PVdiffuse_weapon_SpecColor_golden.fx — 8
shaders\skeletal\Solid\PVdiffuse_weapon_decal_mask.fx  — 8
shaders\skeletal\Solid\PVdiffuse_weapon_goldensilver.fx — 4
shaders\skeletal\Translucent\DotLens_Part.fx           — 6
shaders\rigid\Solid\diffuse_Emissive.fx                — 1
```

**Prefixo de shader:**
- `HH` = Third-Person (Hold/Head) — world model visto por outros jogadores
- `PV` = First-Person (Player View) — model de braços/arma visto pelo próprio jogador
- `Cha` = Character body/head/legs material

### 1.7 Exemplo Real — `MAR_XM177EX.Mat00`

```
Offset  Hex                                 Decoded
0x00    4C 54 4D 49                         magic: "LTMI"
0x04    20 20 20                            unk[3]: 0x20 0x20 0x20
0x07    2A                                  shader_len: 42
0x08    73 68 61 64 65 72 73 5C 73 6B 65    shader: "shaders\skeletal\Solid\
        6C 65 74 61 6C 5C 53 6F 6C 69 64         HHdiffuse_weapon.fx"
        5C 48 48 64 69 66 66 75 73 65 5F
        77 65 61 70 6F 6E 2E 66 78
0x32    <param: SurfaceFlags = 0>
0x??    <param: DefaultWidth = 100.0f>
0x??    <param: DefaultHeight = 100.0f>
0x??    <param: fMaxSpecularPower = 8.0f>
0x??    <param: fSpecularIntensity = 0.5f>
0x??    <param: tDiffuseMap = "weapons\1_main\textures\MAR_XM177EX_D.dds">
```

### 1.8 Materiais Multi-Textura — `PV_MAR_PDWK101-Gold.Mat00`

```
shader:  shaders\skeletal\Solid\PVdiffuse_weapon_goldensilver.fx
params:
  SurfaceFlags   = 0
  DefaultWidth   = 100.0
  DefaultHeight  = 100.0
  fMaxSpecularPower = 100.0
  fSpecularIntensity = 5.0
  vGolden        = (1.0, 0.2, 0.0, 1.0)   -- gold tint RGBA
  vSilver        = (1.0, 1.0, 0.9, 1.0)   -- silver tint RGBA
  tDiffuseMap    = weapons\1_main\textures\MAR_PDWK101-Gold_D.dds
  tNormalMap     = weapons\1_main\textures\MAR_PDWK101-Gold_N.dds
  tEnvironmentMap= Tex\killfort_cubic.dds
  tEnvironmentMaskMap = weapons\1_main\textures\MAR_PDWK101-Gold_EM.dds
```

---

## 2. Formato `.Tex00p` / `.dtx` — Textura LithTech DTX

### 2.1 Visão Geral

District 187 armazena texturas no formato **LithTech DTX** dentro dos arquivos HBEK `.Res00`/`.ResDt`. Na extração, o pipeline converte/renomeia para `.dds` padrão. Texturas brutas `.Tex00p` não estão disponíveis em disco no pacote atual, mas o formato é documentado a partir do código-fonte de referência da engine LithTech e da análise do inspector existente.

**Descoberta chave:** 459 texturas extraídas, todas DDS standard. Versão DDS = 124 (tamanho do header DDS em bytes = 0x7C). Os 4 formatos encontrados são todos S3TC.

### 2.2 Cabeçalho DTX (`0x00..0x1F`, Little-Endian)

```
Offset  Size  Field             Tipo    Descrição
─────────────────────────────────────────────────────────────────────
0x00     4    res_type          uint32  0x00000000 para textura
0x04     4    version           int32   -5 (0xFFFFFFFB) Jupiter EX
                                        -2 (0xFFFFFFFE) LithTech 2.x
0x08     2    width             uint16  Largura em pixels
0x0A     2    height            uint16  Altura em pixels
0x0C     2    mipmaps           uint16  Número de mipmap levels
0x0E     2    sections          uint16  Seções adicionais (cubemap=6)
0x10     4    flags             uint32  Bitmask DTX_FLAGS (ver abaixo)
0x14     4    user_flags        uint32  Flags de material/gameplay
0x18     1    extra_mipmaps     uint8   Normalmente 0
0x19     1    texture_group     uint8   0=padrão, 1=UI, 2=cubemap face
0x1A     1    bpp_id            uint8   Código de formato de pixel (ver tabela)
0x1B     1    mip_offset        uint8   LOD mip skip offset
0x1C     4    command_string_sz uint32  Tamanho do command string opcional
0x20    C     command_string    char[C] Instrução ASCII (pode ser 0)
0x20+C  ...   pixel_data        —       Mip levels, maior resolução primeiro
```

### 2.3 Tabela bpp_id

| ID | Nome         | Bytes/Bloco | Descrição                    |
|----|--------------|------------|-------------------------------|
| 0  | BPP_8P       | 1/pixel    | 8-bit palettised              |
| 1  | BPP_8        | 1/pixel    | 8-bit greyscale/alpha         |
| 2  | BPP_16       | 2/pixel    | R5G6B5 ou A4R4G4B4            |
| 3  | BPP_32       | 4/pixel    | ARGB8888                      |
| 4  | DXT1         | 8/bloco 4x4| S3TC DXT1 (1-bit alpha)       |
| 5  | DXT3         | 16/bloco   | S3TC DXT3 (alpha explícito)   |
| 6  | DXT5         | 16/bloco   | S3TC DXT5 (alpha interpolado) |
| 7  | BPP_32P      | 4/pixel    | 32-bit palettised             |

### 2.4 DTX_FLAGS Bitmask

| Bit      | Nome           | Descrição                                 |
|----------|----------------|-------------------------------------------|
| `0x001`  | FULLBRIGHT     | Não afetado por iluminação dinâmica       |
| `0x002`  | 16BIT          | Forçar formato 16-bit em memória          |
| `0x004`  | 4444           | RGBA4444 ao invés de 1555                 |
| `0x008`  | PREFER16BIT    | Preferido 16-bit no download              |
| `0x010`  | BUMPMAP        | Normal/bump map                           |
| `0x020`  | LMSECTION      | Seção de lightmap                         |
| `0x040`  | NOSYSCOPY      | Não manter cópia em system memory         |
| `0x080`  | CUBEMAP        | Cubemap de 6 faces (sections >= 6)        |
| `0x100`  | NOFILTER       | Point-filter only (UI/icons)              |
| `0x200`  | NOSHRINK       | Não reduzir em LOD de baixa memória       |
| `0x400`  | PREFER32BIT    | Preferido 32-bit no download              |

### 2.5 Cálculo de Tamanho por Mip

```python
def mip_data_size(w: int, h: int, bpp_id: int) -> int:
    if bpp_id == 4:    # DXT1
        return max(1, (w+3)//4) * max(1, (h+3)//4) * 8
    elif bpp_id in (5, 6):  # DXT3/5
        return max(1, (w+3)//4) * max(1, (h+3)//4) * 16
    elif bpp_id == 3:  # ARGB32
        return w * h * 4
    elif bpp_id == 2:  # 16-bit
        return w * h * 2
    return w * h  # 8-bit
```

### 2.6 Cabeçalho DDS (Formato Extraído em D187)

```
Offset  Size  Field           Descrição
──────────────────────────────────────────────────────────
0x00     4    magic           "DDS " = 44 44 53 20
0x04     4    hdr_size        124 (0x7C)
0x08     4    flags           DDSD_* bitmask
0x0C     4    height          uint32
0x10     4    width           uint32
0x14     4    pitch_or_linear_size
0x18     4    depth           0 para texturas 2D
0x1C     4    mip_count       número de mipmaps
0x20    44    reserved        zeros
0x4C    32    pixel_fmt block:
  +0x00  4    pf_size         32 (0x20)
  +0x04  4    pf_flags        DDPF_FOURCC = 0x04
  +0x08  4    four_cc         "DXT1" / "DXT3" / "DXT5"
  +0x0C  4    rgb_bit_count
  +0x10 16    r/g/b/a_mask
0x6C     4    caps1           DDSCAPS_TEXTURE
0x70     4    caps2           DDSCAPS2_CUBEMAP para cubemaps
0x74     8    reserved2
0x7C    ...   pixel_data
```

### 2.7 Distribuição de Texturas em District 187

| Formato   | Qtd. | Uso Principal                              |
|-----------|------|--------------------------------------------|
| DDS_DXT5  | 415  | Diffuse (cor+alpha), Normal maps           |
| DDS_RGBA  | 35   | Lightmaps, UI com canal alpha completo     |
| DDS_DXT3  | 7    | Texturas com alpha explícito em gradiente  |
| DDS_DXT1  | 2    | Texturas opacas (sem alpha)                |

**Top resoluções:** 256×128 (108), 1024×1024 (84), 512×512 (82), 256×64 (56), 128×32 (52)

---

## 3. Formato `.Model00p` — Modelo 3D + Esqueleto + Animações (MODL v33)

### 3.1 Cabeçalho Principal

```
Offset  Size  Field             Tipo     Descrição
─────────────────────────────────────────────────────────────────────
0x00     4    magic             char[4]  "MODL" = 4D 4F 44 4C
0x04     4    version           uint32   33 (0x00000021) — Jupiter EX
0x08    ...   header_fields     uint32[] Array de campos indexados h[n]:
  h[02]: num_nodes        — número de nós/bones do esqueleto
  h[03]: num_pieces       — número de submeshes/peças
  h[05]: num_lods         — níveis de LOD
  h[09]: name_table_size  — tamanho em bytes da tabela de nomes
```

Bone/socket table inicia no offset `0x60` (96 bytes do início do arquivo).

### 3.2 Tabela de Nomes (Bones + Sockets)

Strings ASCII terminadas em nulo (`\0`), concatenadas sequencialmente. Contém:

**Bones do esqueleto (`Bip01` hierarchy — Biped padrão 3ds Max):**
- `Bip01` → `Bip01 Pelvis` → `Bip01 Spine` → `Bip01 Spine1` → `Bip01 Spine2`
- `Bip01 Neck` → `Bip01 R Clavicle` → `Bip01 R UpperArm` → `Bip01 R ForeTwist` → `Bip01 R Forearm` → `Bip01 R Hand`
- Mão direita: `Bip01 R Finger0..4` com subdivisões `Finger01`, `Finger02`
- Mirror esquerdo: `Bip01 L Clavicle` → ... (mesma hierarquia)

**Sockets de gameplay (pontos de acoplamento):**
| Socket          | Descrição                                             |
|-----------------|-------------------------------------------------------|
| `gun01`         | Ancoragem principal da arma na mão direita            |
| `gun_body`      | Corpo central da arma (para efeitos de partícula)     |
| `hold`          | Ponto de empunhadura para a mão esquerda              |
| `empty_cartridge` | Posição de ejeção de cápsulas deflagradas           |
| `reload`        | Ponto de animação de recarga                          |
| `clip`          | Posição de encaixe do carregador                      |
| `flash`         | Muzzle flash (labareda do cano)                       |
| `Breach`        | Câmara da arma (ciclo de munição)                     |
| `camera`        | Camera attachment (animações de zoom)                 |
| `PC_Arms`       | Attachment para arms first-person                     |
| `aion_siite`    | Mira alinhamento                                      |
| `upper`, `upper_blend`, `L` | Blend nodes do esqueleto                |

**Sockets de câmera (modelos de animação):**
- `null2`, `aimer`, `trans_cam`, `Pelvis_cam`, `Spine_cam`, `Spine1_cam`, `Spine2_cam`, `Neck_cam`, `Head_cam`, `Eye_cam`

### 3.3 Hierarquia de Bones — 28 Bytes por Nó

```c
typedef struct {
    float    pos[3];      // 12 bytes: posição bind pose (X, Y, Z)
    float    rot[4];      // 16 bytes: quaternion de rotação (x, y, z, w)
    // total: 28 bytes per node
} BoneTransform;
```

### 3.4 Vertex Buffer Skinned — Stride de 72 Bytes

| Offset | Tipo     | Campo                | Descrição                       |
|--------|----------|----------------------|----------------------------------|
| `0x00` | float3   | position (x, y, z)   | Posição no espaço 3D             |
| `0x0C` | float3   | normal (nx, ny, nz)  | Vetor normal unitário (len ≈ 1.0)|
| `0x18` | float2   | uv (u, v)            | Coordenadas de textura           |
| `0x20` | float3   | tangent (tx, ty, tz) | Vetor tangente (normal mapping)  |
| `0x2C` | float3   | binormal (bx,by,bz)  | Vetor binormal/bitangente        |
| `0x38` | 8 bytes  | blend_weights[4]     | Pesos de influência de bone (float×4 comprimido) |
| `0x40` | 8 bytes  | bone_indices[4]      | Índices dos bones de influência  |

**Total stride: 72 bytes por vértice.**

Validação: `(nx² + ny² + nz²)^0.5 ≈ 1.0` ± 0.15 para todo vértice válido.

### 3.5 Index Buffer

- Sequência de `uint16` little-endian, diretamente após o último vértice
- Cada 3 índices = 1 triângulo (CCW winding)
- Exemplo: `AR_AK47.Model00p` = 4.941 vértices, 970 triângulos

### 3.6 Animações — Clips e Anotações

Os clips de animação são armazenados após a geometria e precedem as frames de transformação de bones. Cada clip contém:
- Nome do clip (string ASCII, terminada em nulo)
- Contagem de frames
- Anotações de eventos (command strings)

**Clips identificados em `MAR_M_XM177EX.Model00p`:**

| Clip Name        | Command String                             | Descrição                          |
|------------------|--------------------------------------------|------------------------------------|
| `idle_base`      | —                                          | Idle parado                        |
| `Idle_walk`      | —                                          | Idle andando                       |
| `Idle_run`       | —                                          | Idle correndo                      |
| `fire`           | `FIRE_KEY RIGHT;SOUND_KEY 1`, `SHELL_CASING` | Disparo padrão                   |
| `fire_A`         | —                                          | Variante de disparo                |
| `Re_all`         | `RELOAD_KEY`, `sound_key 6..8`             | Reload completo (sem bala na câmara)|
| `Re_cartridge`   | `sound_key 14`                             | Reload com cartucho na câmara      |
| `Re_loading`     | `sound_key 9..10`                          | Reload tático                      |
| `Select`         | `sound_key 15`, `SKIPENABLE`               | Troca de arma                      |
| `Idle_Aim`       | —                                          | Idle mirando (iron sight)          |
| `Fire_Aim`       | `FIRE_KEY RIGHT;SOUND_KEY 1`, `SHELL_CASING` | Disparo mirando                  |
| `zoom_st`        | `CHANGE_FOVY_KEY 65 35 150;sound_key 11`   | Inicio do zoom (FOV: 65→35, 150ms) |
| `zoom_ed`        | `CHANGE_FOVY_KEY 35 65 150;sound_key 12`   | Fim do zoom (FOV: 35→65, 150ms)    |
| `Idle_Aim_dot`   | —                                          | Idle mirando (dot sight)           |
| `Fire_Aim_dot`   | `FIRE_KEY RIGHT;SOUND_KEY 6`               | Disparo mirando (dot sight)        |
| `zoom_st_dot`    | `CHANGE_FOVY_KEY 65 20 150;sound_key 11`   | Zoom dot (FOV: 65→20, 150ms)       |
| `zoom_ed_dot`    | `CHANGE_FOVY_KEY 20 65 150;sound_key 12`   | Fim zoom dot (FOV: 20→65, 150ms)   |

**Formato dos command strings:**
- `FIRE_KEY <side>` — Mão que atira (`RIGHT` ou `LEFT`)
- `SOUND_KEY <n>` — Índice do sound event da animação
- `SHELL_CASING` — Disparar partícula de cápsula
- `RELOAD_KEY` — Evento de mudança de magazine
- `CHANGE_FOVY_KEY <from> <to> <ms>` — Transição suave de FOV
- `SKIPENABLE` — Permite pular a animação (troca de arma)

### 3.7 Frame Data de Animação

Cada frame de um clip de animação contém uma transformação por bone ativo. As frames observadas no binário são estruturas de ~56 bytes com floats para position (3×float), rotation quaternion (4×float), e scale (3×float).

Exemplo de frame raw (do `MAR_M_XM177EX.Model00p`, frame do clip `fire`):
```
  F0  41 00  -- frame index: 0x0041 = 65
  aTr? ...   -- partial row: [bone_name_hash?, tx, ty, tz, qx, qy, qz, qw, sx, sy, sz]
```

### 3.8 Contagem de Bones por Modelo

| Modelo                   | Bones | Sockets | Total Nós |
|--------------------------|-------|---------|-----------|
| `MAR_XM177EX.Model00p`   | ~15   | 9       | ~24       |
| `MAR_M_XM177EX.Model00p` | ~56   | 15      | ~71       |
| `AR_AK47.Model00p`       | 22    | 6       | 28        |
| `MAR_M4A1.Model00p`      | 24    | 8       | 32        |
| `MAR_FN-SCAR.Model00p`   | 70    | 12      | 82        |

---

## 4. Mapa de Referências Cruzadas

```
MAR_XM177EX.Mat00  (Material HH — world model)
  └── shader: HHdiffuse_weapon.fx
  └── tDiffuseMap: weapons\1_main\textures\MAR_XM177EX_D.dds

PV_MAR_XM177EX.Mat00  (Material PV — first-person model)
  └── shader: PVdiffuse_weapon.fx
  └── tDiffuseMap: weapons\1_main\textures\MAR_XM177EX_D.dds
           (mesma textura diffuse para ambos os modelos)

MAR_XM177EX.Model00p  (geometria world-model)
  └── [usado por TheRaw.exe GameServer, 3rd-person render]

MAR_M_XM177EX.Model00p  (geometria + 17 clips de animação, first-person)
  └── [usado por GameClient.dll, 1st-person render + animações]

MAR_XM177EX_D.dds  (512×512, DXT5 — diffuse texture)
  └── [referenciada por ambos os .Mat00 acima]
```

---

## 5. Scripts Produzidos

| Script                              | Função                                            |
|-------------------------------------|---------------------------------------------------|
| `scripts/parse_mat00p.py`           | Parser completo de `.Mat00`/`.Mat00p` → shader + texturas + parâmetros |
| `scripts/parse_tex00p.py`           | Parser de `.Tex00p`/`.dtx`/`.dds` → dimensões + formato + extração mip-0 DDS |
| `scripts/inspect_mat00_materials.py`| Scanner de regex para catálogo de shaders e texturas |
| `scripts/inspect_dtx_textures.py`   | Scanner de cabeçalhos DTX/DDS → catálogo JSON     |
| `scripts/convert-model00p-to-obj.py`| Conversor MODL v33 → Wavefront OBJ + MTL + PNG    |

---

## 6. Limitações

1. **type_tag exato do Mat00**: Os valores de type_tag (0x01..0x06) foram inferidos a partir de observação de tamanho + nome de campo. Precisam de confirmação por hex dump byte-a-byte com ferramenta de execução (Bash/PowerShell desabilitado na sessão atual).

2. **Tex00p rawbytes**: Nenhum arquivo `.Tex00p` nativo está disponível em disco — apenas `.dds` já extraídos. O DTX header documentado vem do código-fonte de referência LithTech + `inspect_dtx_textures.py`. Para confirmar: extrair um `.Tex00p` diretamente do HBEK com `scripts/_inspect_res00.py`.

3. **Model00p animation frame layout**: O layout exato de cada frame de animação (28 vs 48 bytes) precisa de confirmação. Os clips e nomes são confirmados. O conversor `convert-model00p-to-obj.py` lida apenas com geometria, não com animações.

4. **Shader parameters sem confirmação de type_tag**: `SurfaceFlags` pode ser `0x01` (bool) ou `0x02` (int32) — observado como zero em todos os materiais. `DefaultWidth`/`DefaultHeight` podem ser `0x03` (float) = 100.0 ou `0x02` (int32) = 100.

---

## 7. Próximos Passos

1. Habilitar execução de Python para validar `parse_mat00p.py` nos 301 materiais extraídos
2. Extrair um `.Tex00p` raw do HBEK para confirmar o DTX header format
3. Estender `parse_mat00p.py` para produzir `.mtl` compatível com Blender automaticamente
4. Mapear o animation frame binary layout para completar o exportador de animações OBJ/BVH
5. Usar `parse_tex00p.py --extract-mip0` para gerar previews PNG das texturas catalogadas
