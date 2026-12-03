# D187 — Profile000.gdb (LithTech GADB) Format

**Data:** 2026-12-03
**Alvo:** `targets/district-187/client-rebirth/Profiles/Profile000.gdb`
**Ferramenta:** `scripts/inspect_profile_gdb.py` (parser Python puro)

## O que foi descoberto

A profile do jogador é um **GADB (Game Database)** binário da LithTech Jupiter EX. Estrutura:

### Header (16 bytes)

| Offset | Tam | Campo       | Valor típico | Observação |
|-------:|----:|-------------|--------------|------------|
| +0x00  | 4   | magic       | `47 41 44 42` (`"GADB"`) | Big-endian na representação, LE no arquivo |
| +0x04  | 4   | version     | `03 00 00 00` (= 3)      | Versão do formato |
| +0x08  | 4   | ???         | `5c 07 00 00` (~1884)    | Provavelmente offset de tabela de registros |
| +0x0C  | 4   | ???         | `09 00 00 00` (= 9)      | Provavelmente contador (categorias?) |
| +0x10  | 4   | ???         | `38 00 00 00` (= 56)     | Offset ou contador |
| +0x14  | 4   | ???         | `d7 01 00 00` (= 471)    | ~número total de records |
| +0x18  | 4   | ???         | `d7 01 00 00` (= 471)    | Duplicado do +0x14 |

### Corpo (strings + records)

A partir de `+0x1C` começam os **nomes dos campos** em ASCII null-terminated, seguidos de valores ou referências:

```
@0x1c  "Bindings"
@0x28  "Activate"
@0x34  "Bindings.0.CommandMax"
@0x4c  "Bindings.0.CommandMin"
@0x64  "Bindings.0.DeadZoneMax"
...
@0x12c "BACKWARD"       <- keybind vk_name
@0x13c "ChatAll"
...
```

### Campos reconhecidos (keyword hits em runtime)

| Campo         | Offset típico | Tipo                           |
|---------------|--------------:|--------------------------------|
| `Login_ID`    | ~0x5A4 (1444) | string ASCII null-terminated   |
| `Player`      | ~0x6D8 (1752) | prefixo de record              |
| `Mouse`       | ~0x486 (1158) | prefixo de record (config)     |
| `Sound`       | ~0x740 (1856) | prefixo de record (volumes)    |
| `KeyBinding`  | múltiplos     | 150+ bindings de teclas        |

Também contém **strings UTF-16LE** (nicknames, clan names, GUIDs em formato texto).

## Tamanho típico

- **Profile saudável:** ~11644 bytes (cliente limpo) a ~11856 bytes (com nickname + binds customizados)
- **Suspeita de corrupção estrutural:** < 1024 bytes ou > 102400 bytes

## Validação

### Estrutural (barata, feita em `launch_game.bat`)

```batch
for %%I in ("%PROFILE_FILE%") do set "PROF_SIZE=%%~zI"
if !PROF_SIZE! LSS 1024 echo CORRUPT (too small)
if !PROF_SIZE! GTR 102400 echo CORRUPT (too large)
```

### Semântica (via `scripts/inspect_profile_gdb.py --validate`)

Checa:
1. Magic == `"GADB"`
2. Size dentro de [1024, 102400]
3. Presença de >= 5 strings válidas
4. Zero runs < 80% do arquivo (detectar truncation)

Exit code 1 se qualquer check falhar.

## Limitações conhecidas

- **Validação semântica NÃO detecta** corrupção byte-level em campos user-input (nicknames muito longos, GUIDs malformados, strings com encoding errado). Essa é a corrupção que causou o crash 0xC0000005 que motivou toda esta investigação — a profile mantinha tamanho válido mas tinha conteúdo que causava stack overflow no parser do cliente.
- **Mitigação real:** auto-backup `Profile000.gdb.safe` no `launch_game.bat`. Se a profile atual corromper, restaurar do .safe.
- Mapeamento preciso dos campos individuais exigiria desmontar `CPlayerProfile::Load` em `GameClient.dll` via Ghidra — fora de escopo aqui.

## Comandos de uso

```bash
# Inspecionar profile atual
python scripts/inspect_profile_gdb.py

# Inspecionar profile específica
python scripts/inspect_profile_gdb.py /path/to/Profile.gdb

# Validar e retornar exit code 1 se corrompida
python scripts/inspect_profile_gdb.py --validate && echo OK || echo CORRUPT
```

## Evidência

Comparação da profile pós-crash (11644B, "corrupt") vs profile recriada após reset (11856B):

- Ambos: `magic=GADB`, `version=3`, estrutura idêntica, 108 strings cada
- Diferem em: 4387 bytes de content (campos user-input diferentes)
- Conclusão: corrupção foi **semântica**, não estrutural — invisível para validação de header/size

## Referências

- `notes/d187-profile-corruption-crash.md` — Documentação do crash 0xC0000005 que motivou este mapeamento
- `scripts/inspect_profile_gdb.py` — Parser e validador
- `launch_game.bat` (seção 3.5) — Sanity check e auto-backup pré-launch
