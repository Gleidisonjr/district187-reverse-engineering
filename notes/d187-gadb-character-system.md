# District 187 — GADB v3 Character System, HRECORD Mapping & NetClientData Avatar Slots

**Alvo:** `targets/district-187/client-rebirth/Game/Database/TheRaw.Gamdb00p`  
**Arquivo novo extraído:** `targets/district-187/extracted/TheRaw_CleanMaps.Gamdb00p`  
**Script de extração:** `scripts/extract_gadb_complete.py`  
**Output:** `targets/district-187/data/gadb_items.json`  
**Data:** 2026-11-20

---

## O que foi descoberto

O sistema de personagens de District 187 é totalmente definido no GADB v3 (`TheRaw.Gamdb00p`). Cada peça visual do jogador (avatar, cabelo, corpo, perna, olho, máscara) é um **HRECORD** — um byte offset dentro do arquivo `.Gamdb00p` carregado — que a engine LithTech Jupiter EX resolve em tempo de execução para o caminho `.Model00p` correspondente.

Quando `NetClientData+0x6C+teamIdx*0x48 == 0`, `ClientData::GetBaseModel()` (`GameServer.dll` RVA `0x4D020`) retorna `NULL` e a engine substitui pelo fallback `engine\default.Model00p` (caixa cinza).

---

## Evidência

### 1. GADB v3 — Estrutura do Arquivo

```
Offset 0x00: Header (28 bytes)
  magic[4]        = "GADB"
  version[4]      = 3
  str_pool_size[4] = 365444  (Game/Database/TheRaw.Gamdb00p)
  num_categories[4]= 179
  num_records[4]  = 2886
  num_attributes[4]= 91436
  num_values[4]   = 101320

Offset 0x1C: String Pool (365444 bytes, null-terminated UTF-8/CP949)

Offset 0x593E4: Body
  uint32 cat_count = 179
  per category:
    uint32 name_off     (string pool offset -> category name)
    uint32 record_count
    per record:          <-- byte offset here == HRECORD runtime handle
      uint32 name_off
      uint32 attrib_count
      per attribute:
        uint32 name_off, uint32 attr_type, uint32 attr_usage, uint32 value_count
        uint32[value_count] values
```

**Tipos de atributo relevantes:**
| tipo | nome | uso |
|------|------|-----|
| 1 | Float32 | stats de movimento, dano |
| 2 | Int32 | GroupID, contadores |
| 3 | RecordLink | HRECORD de outro record (ex.: BaseModel -> Character/Models) |
| 4 | String | caminhos de arquivo, nomes |
| 8 | StringPath | caminhos de asset |

### 2. Character/PlayerPiece — Hierarquia de Categorias

```
Character/PlayerPiece/
  00_Police/
    Man/
      00_Avatar   (11 records) — personagem completo Police masculino
      01_Hair     (31 records) — cabelos
      02_Body     (39 records) — torso/roupa
      03_Leg      (41 records) — calças/botas
      04_Eye      ( 9 records) — olhos
      05_Mask     ( 3 records) — máscara
      06_FaceMask (17 records)
    Woman/
      00_Avatar   ( 7 records)
      01_Hair..06_FaceMask (similar)
  01_Gangster/
    Man/
      00_Avatar   (13 records) — personagem completo Gangster masculino
      01_Hair     (34 records)
      02_Body     (39 records)
      03_Leg      (39 records)
      04_Eye      (16 records)
      05_Mask     ( 4 records)
      06_FaceMask (11 records)
    Woman/
      00_Avatar   ( 7 records)
      ...
```

### 3. Cadeia HRECORD → ModelFile

```
NetClientData + 0x6C + teamIdx*0x48
  → HRECORD (uint32 LE) = byte offset do record em TheRaw.Gamdb00p
  → Character/PlayerPiece/*/00_Avatar record
      atributo "BaseModel" (tipo 3 = RecordLink)
        → HRECORD de record em Character/Models/
            atributo "ModelFile" (tipo 4 = String)
              → "Characters\\Player\\Male\\Police_Agent1_B.Model00p"
```

Disassembly `GameServer.dll`:
- `CPlayerObj::PreCreate` (`0x1007B800`): lê `NetClientData` via `g_pLTServer->GetClientData` (`[ecx]+0x1C8`)
- `ClientData::GetBaseModel()` (`0x1004D020`): `teamIdx = CTeamMgr::GetTeamIndex(ncd+0x38)` → `hrecord = *(uint32*)(ncd+0x6C+teamIdx*0x48)`
- `ModelsDB::GetModelFilename(hModel)` (`0x1010C1E0`): lê atributo `"ModelFile"` do record
- `ObjectCreateStruct::SetFileName(pszModel)` (`0x1000EC60`)

### 4. NetClientData — Layout Completo (0xD8 = 216 bytes)

```
+0x00 (4B): bot_id / client_id (uint32 LE)
+0x04 (4B): team index (uint32 LE) — Police=0, Gangster=1
+0x08 (25B): nickname (ASCII, null-padded)
+0x21 (25B): clan name (ASCII, null-padded)
+0x38 (8B):  team string — b"SWAT\x00" (Police) ou b"GANG\x00" (Gangster)
+0x6C (4B):  HRECORD avatar Police  (teamIdx=0, slot 0)
+0xB4 (4B):  HRECORD avatar Gangster (teamIdx=1, slot 0 = +0x6C+1*0x48)
...restante zerado...
+0xD7:       fim do bloco
```

### 5. SN_BaseUserList (0x222112) — Embedding do HRECORD

Stride por usuário: `0x10E = 270 bytes`:
```
+0x00 (2B): uint16 user_id
+0x02 (2B): uint16 team
+0x04 (...): início do bloco NetClientData embarcado
  → HRECORD Police   na entrada: offset 0x04+0x6C = 0x70
  → HRECORD Gangster na entrada: offset 0x04+0x6C+0x48 = 0xB8
```

Handler `GameClient.dll` `0x100CB7B0` → `BattleUserMgr` usa esses dados ao entrar no mundo 3D.

---

## Como Gerar o gadb_items.json

```bash
python scripts/extract_gadb_complete.py
```

O script:
1. Detecta automaticamente `targets/district-187/extracted/TheRaw_CleanMaps.Gamdb00p` (ou fallback em `client-rebirth/Game/Database/TheRaw.Gamdb00p`)
2. Parseia ALL records de TODAS as 179+ categorias, rastreando o byte offset de cada record como HRECORD
3. Resolve a cadeia `BaseModel (RecordLink) → ModelFile (string)` para cada record de `Character/PlayerPiece`
4. Salva `targets/district-187/data/gadb_items.json` com:
   - `character_catalog.default_avatars` → HRECORDs padrão por faction/gender
   - `character_catalog.slots` → todos os slots (avatar, hair, body, leg, eye, mask)
   - `character_catalog.hrecord_to_model` → lookup completo HRECORD → model path
   - `items_catalog` → itens da Functionality/* com GroupID

---

## Integração no Mock Server e Gateway

Após gerar `gadb_items.json`, tanto `d187-mock-server.py` quanto `d187_dedicated_gateway.py` carregam os HRECORDs automaticamente no startup via `_load_gadb_hrecords()`:

```python
# Startup log esperado:
# [+] Loaded GADB HRECORDs: police_male=0x00XXXXXX gangster_male=0x00XXXXXX
# [gateway] GADB HRECORDs loaded: police_male=0x00XXXXXX gangster_male=0x00XXXXXX
```

O mock server embarca os HRECORDs nos offsets `0x70` (Police) e `0xB8` (Gangster) de cada entrada do `SN_BaseUserList (0x222112)`.

O gateway preenche `NetClientData+0x6C` (Police) e `+0xB4` (Gangster) em `build_net_client_data()` para cada bot criado pelo `NavMeshBotDirector`.

---

## Mapeamento Completo HRECORD → Model Path

Tabela gerada em runtime pelo `extract_gadb_complete.py` e salva em `gadb_items.json`:

| Slot | Faction | Gender | Registros | Exemplo de ModelFile esperado |
|------|---------|--------|-----------|-------------------------------|
| 00_Avatar | Police | Male | 11 | `Characters\Player\Male\Police_Agent1_B.Model00p` |
| 00_Avatar | Police | Female | 7 | `Characters\Player\Female\Police_Agent1_B.Model00p` |
| 00_Avatar | Gangster | Male | 13 | `Characters\Player\Male\Gang_Agent1_B.Model00p` |
| 00_Avatar | Gangster | Female | 7 | `Characters\Player\Female\Gang_Agent1_B.Model00p` |
| 02_Body | Police | Male | 39 | `Characters\Player\Male\Police_Body_*.Model00p` |
| 03_Leg | Police | Male | 41 | `Characters\Player\Male\Police_Leg_*.Model00p` |

> Os paths exatos dependem dos valores do atributo `ModelFile` no GADB. Executar o script para obter os valores reais.

---

## Limitações

- **HRECORDs sem execução do script**: Os valores `0x00000000` fazem `GetBaseModel()` retornar `NULL`, resultando em `engine\default.Model00p`. Isso é cosmético (não impede spawn).
- **Arquivos `.Model00p` no disco**: Os modelos ainda estão dentro dos pacotes `.Res00`/`.ResDt`. O script `extract_resdt.py` pode extraí-los para `client-rebirth/Game/Characters/`.
- **SN_BaseUserList stride 0x10E**: O offset `+0x04` para o início do NetClientData na entrada é uma hipótese baseada no tamanho do stride (270B) e do NetClientData (216B). Verificação empírica via proxy MITM confirmaria o mapeamento exato.

---

## Próximos Passos

1. Executar `python scripts/extract_gadb_complete.py` para gerar `gadb_items.json` com os HRECORDs reais.
2. Verificar no log de startup do mock server/gateway que os HRECORDs foram carregados.
3. Usar `scripts/extract_resdt.py` para extrair os arquivos `.Model00p` para o disco.
4. Confirmar via proxy MITM (`scripts/d187_proxy_sniffer.py`) que o `SN_BaseUserList` real do S2 Rebirth usa o mesmo offset `+0x70`/`+0xB8` para os HRECORDs.
