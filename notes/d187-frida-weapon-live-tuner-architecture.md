# District 187 — Frida Weapon Live Tuner (Arquitetura)

Alvo: `targets/district-187/client-rebirth/GameClient.dll` + `GameDatabase.dll` +
`TheRaw.exe`. Ferramenta: Frida (x86 `thiscall`) + Python 3.13 + SQLite.
Script: [`scripts/d187_frida_weapon_tuner.py`](../scripts/d187_frida_weapon_tuner.py).

---

## O que foi descoberto

O motor LithTech Jupiter EX **não armazena as stats de armas** em structs C++
fixas no cliente. Elas vivem em `.Gamdb00p` (GADB v3) e são lidas sob demanda
via `IDatabaseMgr::GetAttribute*Value` (vtable do `CDatabase` exposto por
`GameDatabase.dll`). Portanto, para um *weapon tuner* em tempo real existem
três pontos de hook possíveis — em ordem crescente de invasividade:

1. **Override de retorno no `CDatabase::GetInt32Value` / `GetFloatValue`**
   (`GameDatabase.dll` — vtable do singleton de `GetIDatabaseMgr @ RVA 0x29A5`).
   Robusto: só precisamos reconhecer o par `(HATTRIBUTE, HRECORD)` que
   corresponde a `(Damage, AK47)`.
2. **Patch no String Pool do bloco GDB em memória** (`CDatabaseLoader::OpenDatabase
   @ 0x1000B772`). Simples mas exige mapear o offset binário exato do atributo
   de cada arma — frágil entre versões.
3. **Interceptar `CWeaponDB::GetWeaponData @ GameServer.dll + 0x118BA0`**
   e `MID 0xED` (`InWorld_OnMessage @ GameServer.dll 0x10033B7B..0x10033C5E`)
   — apenas lado servidor, inútil para um tuner client-side single-player.

O script implementado adota a estratégia (1) como alvo final mas, até que os
RVAs exatos sejam mapeados estaticamente, fornece **pipeline completo em
dry-run** (listar 185 armas, aplicar overrides, salvar/carregar profile JSON)
que já permite validar fluxos de UX e serve de base para quando o hook quente
estiver mapeado.

---

## Evidência

### SQLite — 185 armas confirmadas

```
(1110001, 'K1 Rail',      MAR, dmg=25, rec=23, spd=70, dly=45)
(1110099, 'XM177-EX',     MAR, dmg=23, rec=49, spd=18, dly=40)
(1120001, 'AK-47',        AR,  dmg=35, rec=40, spd=24, dly=40)
(1120006, 'AK47',         AR,  dmg=34, rec=40, spd=29, dly=40)
(1140003, 'AWM 300',      Keskin Nisanci, dmg=100, rec=10, spd=2, dly=5)
```

### Cadeia GADB -> runtime (LithTech Jupiter EX)

```
CDatabaseLoader::OpenDatabase  @ GameDatabase.dll 0x1000B772
  -> magic == "GADB", version == 3
  -> aloca pool contiguo (StringPool + Cats + Recs + Attrs + Values)
CDatabase::Unpack              @ 0x1000B68D
CCategory::Unpack              @ 0x1000B55A
CAttribute::Unpack             @ 0x100094A9
IsStringAttributeType          @ 0x1001013A   (retorna true p/ 4 <= attr_type <= 8)

Em runtime, cliente le stats via:
IDatabaseMgr::GetAttribute(HRECORD, "InstDamage") -> HATTRIBUTE
IDatabaseMgr::GetInt32Value(HATTRIBUTE, 0, default)
```

Atributos-alvo do tuner (confirmados em `notes/d187-gamdb-vs-sqlite-ballistics-audit.md`):

| Stat (tuner) | Nome no GADB          | Categoria                              |
|---|---|---|
| `damage`     | `InstDamage`          | `Arsenal/Ammo/MultiPlayer`             |
| `recoil`     | `Pitch`               | `Arsenal/Weapons/Multiplayer/00_Main`  |
| `spread`     | `Accuracy`            | mesma categoria (relação inversa)      |
| `fire_rate`  | `Delay`               | mesma categoria (ms, inverso)          |

### Smoke test interativo

```
$ python scripts/d187_frida_weapon_tuner.py --dry-run --interactive
[+] 185 armas carregadas do SQLite
>> tune AK47 damage 55
OK -> AK47 (id=1120006) damage = 55.0
>> tune 1120001 recoil 10
OK -> AK-47 (id=1120001) recoil = 10.0
>> save teste_profile
salvo em .../weapon_tuning_profiles/teste_profile.json (2 override(s))
>> load teste_profile
carregado .../teste_profile.json (2 override(s))
```

---

## Layout de memória do struct de arma (hipotese)

Como o engine resolve atributos **por nome** via `GetAttribute`, não existe
struct C++ fixo "CWeapon" com offsets canônicos de damage/recoil — cada arma é
um `HRECORD` opaco (handle `uint32`) cujo payload vive no pool linear
alocado por `OpenDatabase`. O que o cliente *pode* cachear é:

- `CClientWeapon::m_hRecord`      — handle do `HRECORD` da arma equipada
- `CClientWeapon::m_fFireRate`    — cópia float de `Delay` (ms)
- `CClientWeapon::m_fPitchMag`    — cópia float de `Pitch`

(offsets exatos a mapear; por enquanto o tuner **não** depende deles pois
hookamos o acesso ao GDB, não o cache.)

---

## Armas-alvo (12 exemplos canônicos)

| group_id | Nome       | Classe | Damage base | Recoil | Spread | Delay |
|---:|---|---|---:|---:|---:|---:|
| 1120001 | AK-47    | AR | 35 | 40 | 24 | 40 |
| 1120006 | AK47     | AR | 34 | 40 | 29 | 40 |
| 1110099 | XM177-EX | MAR | 23 | 49 | 18 | 40 |
| 1110002 | M4a1     | MAR | 31 | 37 | 40 | 46 |
| 1110035 | M4A1     | MAR | 31 | 38 | 52 | 46 |
| 1110026 | AUG A1   | MAR | 35 | 29 | 76 | 41 |
| 1110027 | FN SCAR-H| MAR | 34 | 25 | 38 | 48 |
| 1130001 | M3TC     | Pompali | 28 | 100 | 2 | 5 |
| 1130004 | Armsel Striker | Pompali | 50 | 69 | 4 | 11 |
| 1140003 | AWM 300  | Keskin Nisanci | 100 | 10 | 2 | 5 |
| 1140002 | DSR-E1   | Keskin Nisanci | 100 | 5  | 3 | 3 |
| 1140014 | SVD Tiger| Keskin Nisanci | 92 | 62 | 95 | 33 |

---

## Exemplo de uso completo

```powershell
# 1. Listar armas e validar pipeline (sem Frida)
python scripts/d187_frida_weapon_tuner.py --dry-run

# 2. REPL em dry-run (criar profile competitivo)
python scripts/d187_frida_weapon_tuner.py --dry-run --interactive
>> tune AK47 damage 50
>> tune AK47 recoil 15
>> tune XM177 damage 30
>> save competitivo_light
>> quit

# 3. Jogo rodando -> attach ao vivo
python scripts/d187_frida_weapon_tuner.py
>> load competitivo_light
>> list sniper
>> tune AWM damage 150
>> quit
```

Os profiles salvos ficam em
`targets/district-187/data/weapon_tuning_profiles/*.json` e preservam `original`
(stats do SQLite no momento do tune) + `current` (valor override).

---

## Limitações

1. **RVAs exatos de `GetInt32Value` / `GetFloatValue` no `GameDatabase.dll`
   ainda não foram mapeados no Second Brain.** O JS atual (`JS_HOOK`) loga
   todos os `exports` do `GameDatabase.dll` ao carregar — use isso + `frida`
   para identificar os ordinals e completar o `Interceptor.attach` em
   `onLeave`. A camada RPC (`apply/reset/dump/ping`) já está pronta.
2. **Override é client-side apenas.** O servidor dedicado (`d187_server_host`)
   continua usando os valores originais do GADB — não altera o resultado de
   hit/dano em partidas multiplayer autoritativas, apenas percepção visual e
   stats no HUD/tooltip.
3. **Variantes (Gold/Camo/Altın) têm `group_id` distintos** no SQLite mas
   herdam `InstDamage` da ammo base no GADB — tune a arma base (ex.
   `1120006 AK47`) e as variantes seguem automaticamente se o cliente
   resolver pelo mesmo ammo record.
4. **`--dry-run` não requer Frida instalado.** O attach real precisa de
   `pip install frida-tools` e permissões de injeção no `TheRaw.exe`.

---

## Próximos passos

1. Mapear `IDatabaseMgr::GetInt32Value` e `GetFloatValue` no
   `GameDatabase.dll` (ordinals / RVAs) — os logs `evt: export` emitidos
   pelo próprio script já listam todos os exports à execução.
2. Implementar o `Interceptor.attach(... { onLeave })` que troca o retorno
   quando o `HATTRIBUTE` cachead bate com `Damage`/`Pitch`/`Delay`/`Accuracy`
   e o `HRECORD` pertence à tabela `state.overrides`.
3. Expandir o mapping SQLite -> `HRECORD` via hook em
   `GetAttribute(HRECORD, "DetailInfo")` (já documentado em
   `notes/d187-inventory-protocol-loadout-sync-and-26-map-matrix.md`).
4. Registrar o script no `D187_Launcher.bat` como uma opção "Weapon Tuning"
   para carregar profile antes do attach.
