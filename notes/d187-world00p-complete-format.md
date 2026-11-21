# District 187 — LithTech Jupiter EX `.World00p` Complete Binary Format

**Alvo:** `targets/district-187/client-rebirth/Game/Worlds/*.World00p`
**Data:** 2026-11-20
**Ferramentas:** Python `struct`, binary pattern scan, existing parser cross-reference
**Baseado em:** `scripts/parse_world00p_complete.py`, `scripts/inspect_world00p.py`, RE notes de `GameClient.dll` e `TheRaw.exe`

---

## O que foi descoberto

Especificação reversa completa do formato de arquivo `.World00p` da engine LithTech Jupiter EX (versão 113) utilizado nos 33 mapas do District 187. Inclui layout dos blocos principais, formato dos registros de objetos, propriedades binárias e catálogo completo das classes de entidades encontradas.

---

## 1. Visão Geral do Arquivo

### Magic / Versão

| Offset | Campo | Tipo | Valor | Descrição |
|---|---|---|---|---|
| `0x00` | `version` | `uint8` | `0x71` = 113 | Versão LithTech Jupiter EX v113 |
| `0x01..0x03` | `padding` | `3 bytes` | `0x20 0x20 0x20` | Alinhamento / padding |
| `0x04+` | `bsp_data` | variável | — | Geometria BSP compilada (opaca) |

O primeiro uint32 LE é `0x20202071` (538976369), mas o campo de versão real é o byte `0x00` = 113 (`0x71`), confirmado por `TheRaw.exe @ 0x10407650` que compara a versão ao abrir mundos.

### Estrutura Macro do Arquivo

```
[0x00..0x03]  File Header (version byte + padding)
[0x04..]      BSP / Geometry Block   — colisão compilada, PVS, Lightmaps (opaco)
              Object String Table    — nomes ASCII null-terminated de todos os objetos do mapa
              Object Property Data   — propriedades em pares (key\0, value_bytes)
              Lightmap Data          — dados de iluminação pré-computada (opaco)
              Portal / Vis Data      — PVS / clusters de visibilidade (opaco)
```

Não existe um Table of Contents explícito (como no HBEK `.Res00`). O formato LithTech Jupiter EX embute as strings de objetos e dados de propriedades diretamente no stream binário sem marcadores de seção explícitos — a localização é feita por scanning de padrões conhecidos.

---

## 2. Object Record Layout (Binário)

### 2.1 Nome da Entidade

Cada entidade começa com seu **nome como string ASCII terminada em nulo** (`\x00`), embutida no fluxo de dados. Exemplos:

```
GameStartPointTeam_0_00\x00
BombZoneTrigger00\x00
WorldModel01\x00
Ladder02\x00
DeadZone00\x00
PhysicsBSP\x00
Sky_Day00.Clouds\x00
```

Regras de nomenclatura observadas:
- Primeira letra maiúscula (CamelCase ou PascalCase)
- Seguido por sufixo numérico (dois dígitos) ou sufixo de equipe (`_0_00`, `_1_07`)
- Comprimento: 4 a ~40 caracteres
- Podem conter `.` (ex: `Sky_Day00.Clouds`)

### 2.2 Propriedades (key-value pairs)

Após o nome da entidade, as propriedades seguem como pares binários em um raio de até ~512 bytes. Cada propriedade é:

```
<prop_name_ascii>\x00  <value_bytes>
```

Propriedades identificadas:

| Chave | Tipo do Valor | Tamanho | Descrição |
|---|---|---|---|
| `Pos\x00` | `float32[3]` LE | 12 bytes | Posição (X, Y, Z) no espaço do mundo |
| `Rotation\x00` | `float32[3]` LE | 12 bytes | Ângulos de rotação (Euler, radianos) |
| `Dims\x00` | `float32[3]` LE | 12 bytes | Dimensões da caixa de colisão/gatilho |
| `Scale\x00` | `float32[3]` LE | 12 bytes | Escala XYZ (default: 1,1,1) |
| `Color\x00` | `float32[3]` LE | 12 bytes | Cor RGB normalizada (0.0–1.0) |
| `Radius\x00` | `float32` LE | 4 bytes | Raio de influência (luzes, sons) |
| `Intensity\x00` | `float32` LE | 4 bytes | Intensidade (luzes) |
| `Width\x00` | `float32` LE | 4 bytes | Largura (volumes) |
| `Height\x00` | `float32` LE | 4 bytes | Altura (volumes) |
| `Length\x00` | `float32` LE | 4 bytes | Comprimento (volumes) |
| `Team\x00` | `uint32` LE | 4 bytes | Equipe: 0=SWAT, 1=Gangsters |
| `Type\x00` | `uint32` LE | 4 bytes | Tipo de objeto (enum, contexto-específico) |

**Nota sobre offsets:** O valor não começa imediatamente após a chave + `\x00`. Há frequentemente 0–8 bytes de alinhamento ou metadado intermediário. O parser deve tentar até 8 offsets consecutivos buscando floats válidos (abs < 100000, não NaN/Inf).

### 2.3 Coordenadas Táticas

O sistema de coordenadas do LithTech Jupiter EX usa:
- **X**: Eixo Leste/Oeste (horizontal)  
- **Y**: Eixo de Elevação (vertical, positivo = acima do solo)  
- **Z**: Eixo Norte/Sul (profundidade)  
- 1 unidade LithTech ≈ 0.02 metros (escala observada nas distâncias Base-a-Base)

---

## 3. Catálogo de Classes de Objetos por Mapa

### 3.1 Tipos Encontrados em `twoway.World00p` (Mapa de Referência)

| String de Nome | Tipo | Função |
|---|---|---|
| `GameStartPointTeam_0_00` a `_0_07` | `SpawnPoint` | Spawn SWAT (8 slots) |
| `GameStartPointTeam_1_00` a `_1_07` | `SpawnPoint` | Spawn Gangsters (8 slots) |
| `BombZoneTrigger00` | `BombSite` | Site A — prop: `Dims`, posição |
| `BombZoneTrigger01` | `BombSite` | Site B — prop: `Dims`, posição |
| `Bomb_WorldModel` | `BombProp` | Prop visual da bomba C4 |
| `WorldModel` a `WorldModel11` | `WorldModel` | Geometria estática (caixas, paredes) |
| `Ladder02` a `Ladder06` | `Ladder` | Volumes de escalada |
| `DeadZone00` a `DeadZone03` | `DeadZone` | Zonas de morte instantânea |
| `PhysicsBSP` | `PhysicsBSP` | BSP com física habilitada |
| `Sky_Day00.Clouds` | `SkyRef` | Referência de céu diurno |
| `Sky_Night_sky00.sky00` | `SkyRef` | Referência de céu noturno |

### 3.2 Tipos Encontrados em `thebank.World00p`

| String de Nome | Tipo | Função |
|---|---|---|
| `CarryObjectArea00` a `CarryObjectArea02` | `CarryArea` | Cofres/zonas de loot — Heist |
| `GameStartPointTeam_0/1_*` | `SpawnPoint` | Spawns 8v8 |
| `WorldModel00` a `WorldModel15+` | `WorldModel` | Geometria de banco e ruas |
| `Ladder*` | `Ladder` | Escadas e tubulações |
| `DeadZone*` | `DeadZone` | Out-of-bounds |
| `PhysicsBSP` | `PhysicsBSP` | Física de caixas/objetos |

### 3.3 Tipos Encontrados em `Arrival.World00p` (mapa TDM 32v32)

| String de Nome | Tipo | Função |
|---|---|---|
| `GameStartPoint_0_00` a `_0_15` | `SpawnPoint` | 16 spawns SWAT |
| `GameStartPoint_1_00` a `_1_15` | `SpawnPoint` | 16 spawns Gangsters |
| `Ladder00` a `Ladder02` | `Ladder` | Pontos de acesso vertical |
| `PhysicsBSP` | `PhysicsBSP` | Cobertura física |

### 3.4 Classes Observadas Globalmente (todos os 33 mapas)

| Classe | Descrição | Maps com ocorrência |
|---|---|---|
| `SpawnPoint` | Pontos de spawn (GameStartPoint*) | 33/33 |
| `BombSite` | Zonas de plante C4 (BombZoneTrigger*) | ~18/33 |
| `CarryArea` | Zonas de loot/heist (CarryObjectArea*) | ~3/33 |
| `BombProp` | Prop visual da bomba (Bomb_WorldModel) | ~18/33 |
| `WorldModel` | Geometria estática (WorldModel*) | 33/33 |
| `Ladder` | Volumes de escalada (Ladder*) | ~25/33 |
| `DeadZone` | Zonas de morte (DeadZone*) | ~25/33 |
| `PhysicsBSP` | BSP físico (PhysicsBSP) | ~20/33 |
| `SkyRef` | Referência de ambiente (Sky_*) | ~28/33 |
| `AmbientLight` | Luz ambiente | ~5/33 |
| `DirectionalLight` | Sol/lua direcional | ~5/33 |
| `PointLight` | Luz pontual | ~8/33 |
| `Sound` / `SoundFX` | Emissor de áudio ambiental | ~15/33 |
| `ParticleSystem` | Efeitos visuais (chuva, fumaça) | ~10/33 |
| `Trigger` / `TriggerZone` | Gatilhos genéricos | ~12/33 |
| `AINode` / `AIVolume` | Nós de navegação de bots | ~5/33 |
| `PrefabRef` | Referência de prefab | ~8/33 |

---

## 4. Exemplo: Sites de Bomba em `twoway.World00p`

```
BombZoneTrigger00\x00
  Pos\x00     → (1965.0, 99.13, -2375.0)   ← float32[3] LE
  Dims\x00    → (205.0, 110.63, 195.0)      ← volume do site A
  [site label inferred: "Site A"]

BombZoneTrigger01\x00  
  Pos\x00     → (3825.0, 635.0, 765.0)     ← float32[3] LE
  Dims\x00    → (245.0, 245.0, 205.0)      ← volume do site B
  [site label inferred: "Site B"]
```

**Interpretação do volume:** `Dims` representa half-extents em X/Y/Z a partir do centro `Pos`. O volume real é uma AABB de `2*dx × 2*dy × 2*dz`.

---

## 5. Heurística de Parse do Fluxo Binário

Como não há marcadores de seção explícitos, a estratégia de parsing por scanning é:

1. **Regex de nomes:** `[A-Z][A-Za-z0-9_.]{3,62}\x00` — identifica strings com letra maiúscula inicial e terminador nulo.
2. **Filtros de qualidade:**
   - Descartar strings > 60 chars ou contendo `\`, `/`
   - Descartar todas-maiúsculas sem dígitos (constantes de enum, `SHADER_MAX`)
   - **Exigir** pelo menos uma das chaves `Pos\x00`, `Rotation\x00`, `Dims\x00`, `Team\x00`, `Color\x00` nos 400 bytes seguintes
3. **Extração de propriedades:** Para cada chave encontrada nos 512 bytes após o nome, tentar leitura de float triplet com 0–8 bytes de skip até obter valores válidos (abs < 100000, não-NaN).
4. **Deduplicação:** Manter apenas uma ocorrência por nome (última é mais completa).

---

## 6. Propriedades dos Spawn Points

### Padrão de Nome

```
GameStartPoint_<TeamID>_<Index>     (Arrival, format TDM 16v16)
GameStartPointTeam_<TeamID>_<Index> (twoway, format 8v8)
```

- `TeamID = 0`: SWAT / Law enforcement
- `TeamID = 1`: Gangsters / Crime
- `Index = 00..15`: Slot do jogador (máx. 16 por time)

### Propriedades Esperadas

```
Pos\x00     → (X, Y, Z)   posição de início
Rotation\x00 → (rX, rY, rZ) direção inicial de visão
Team\x00    → uint32: 0 ou 1
```

---

## 7. Seções Opacas (Ainda Não Mapeadas)

| Bloco | Descrição | Por que é difícil |
|---|---|---|
| **BSP Geometry** | Malha poligonal compilada, árvore BSP e PVS | Formato interno LithTech não documentado; nenhum open-source disponível |
| **Lightmap Atlas** | Texturas de iluminação pré-computadas | Formato DXT/raw embutido; não há chave de texto âncora |
| **Portal System** | Lista de portais de visibilidade (PVS clusters) | Dados puramente numéricos, sem strings de ancoragem |
| **Collision Mesh** | Malha BVH/AABB de colisão compilada | Interleaved com a geometria BSP |
| **Object IDs** | IDs numéricos internos das entidades | Presentes mas sem mapeamento confirmado para nomes |

A extração desses blocos exigiria:
1. Source code ou documentação do LithTech Jupiter EX (parcialmente disponível para versões antigas como NOLF2)
2. Instrumentação em runtime do `Engine_Client.dll` para interceptar leituras de arquivo
3. Comparação de múltiplos mapas para isolar estruturas comuns por diferença

---

## 8. Scripts de Parsing

| Script | Função |
|---|---|
| [`scripts/inspect_world00p.py`](../scripts/inspect_world00p.py) | Parser original (spawns + bomb sites + carry zones + minimapa HTML) |
| [`scripts/parse_world00p_complete.py`](../scripts/parse_world00p_complete.py) | Parser completo (todos os tipos de entidade, todas as propriedades) |
| [`scripts/export_world_to_json.py`](../scripts/export_world_to_json.py) | Exportador clean JSON para editores de mapa e bot AI |
| [`scripts/_probe_world_format.py`](../scripts/_probe_world_format.py) | Script de investigação binária (auxílio RE) |

Saídas dos scripts:
- `targets/district-187/data/maps/<mapname>_full.json` — parse completo com todos os tipos
- `targets/district-187/data/maps/<mapname>.json` — JSON limpo para mapa editor
- `targets/district-187/data/world_entity_catalog.json` — catálogo global de todos os mapas

---

## 9. Limitações

1. **A extração de propriedades é baseada em heurística de scanning**, não em um parser formal de TLV. O offset exato de cada propriedade dentro de um objeto pode variar em 0–8 bytes dependendo do alinhamento interno da engine.
2. **Tipos de dados além de float32 não estão mapeados.** Propriedades do tipo string (ex: `FileName` para `SoundFX`, `Model` para `PrefabRef`) existem mas o layout (comprimento prefixado vs. null-terminated) não foi confirmado.
3. **O sistema de BSP, iluminação e portais permanece opaco.** Para um editor de mapa completo seria necessário fazer dump da geometria poligonal compilada, o que requer RE mais profunda do `Engine_Client.dll` ou `Engine_Server.dll`.
4. **Deduplicação por nome pode perder objetos do mesmo tipo com nomes iguais.** No formato LithTech, múltiplos objetos `PhysicsBSP` com o mesmo nome podem existir em posições diferentes — atualmente apenas um é mantido.
5. **O campo `Type` é um enum não mapeado.** O significado exato dos valores (ex: `Type=1` em um `Trigger`) depende da lógica de `GameClient.dll`/`GameServer.dll` e não foi determinado por RE estática.

---

## Próximos Passos

1. **Deduplicação melhorada:** Usar offsets de arquivo para distinguir objetos com o mesmo nome (ex: múltiplos `PhysicsBSP`).
2. **Propriedades string:** Mapear `FileName\x00` e `Model\x00` para extrair caminhos de modelos e áudios referenciados.
3. **BSP geometry dump:** Instrumentar `Engine_Client.dll @ DoLoadWorld (0x0047D5FE → 0x00418BFB)` em runtime para capturar o estado do mundo 3D após `CreateVisContainerObjects`.
4. **Correlação com `TheRaw.Gamdb00p`:** Cruzar nomes de mapas com os registros `Missions/Level` do GADB para obter `DetailInfoID`, `MaxPlayers` e `SupportedModes`.
