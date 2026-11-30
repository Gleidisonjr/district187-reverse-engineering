# District 187 — Frida Combat Audio Runtime Hook (`PlaySoundEvent` + `WeaponPV::ModelKey`)

- **Descoberto por:** `claude` (Agent B)
- **Data:** 2026-11-30
- **Alvo:** [`targets/district-187/`](../targets/district-187/README.md) (`TheRaw.exe` + `Game/GameClient.dll`, versão `client-rebirth`)
- **Script:** [`scripts/d187_frida_combat_audio.py`](../scripts/d187_frida_combat_audio.py)
- **Dependências:** `frida==17.27.4` (já presente), bancos FMOD extraídos via [`scripts/extract_fmod_runtime.py`](../scripts/extract_fmod_runtime.py)

---

## O que foi descoberto

A Fase 18 (ver [`notes/d187-fmod-weapon-audio-and-live-loadout-persistence.md`](d187-fmod-weapon-audio-and-live-loadout-persistence.md)) resolveu a extração dos 31 arquivos (`109.86 MB`) do runtime FMOD para `.\Game\fmod\data\` + `.\Game\fmod\table\`, e um disparo sintético via sonda no autotest provou que `FMOD_Event_start -> 0` (handles válidos). Porém **durante combate real** (gatilho pressionado) nem todo tiro gera som — o indicador é que a cadeia `CPlayerWeaponPV::ModelKey @ 0x10221D60` → `CClientSoundMgr::PlaySoundEvent @ 0x10019CB0` só dispara quando a animação em 1ª pessoa **passa pela keyframe** cujo atributo `FireSound` foi lido do `TheRaw.Gamdb00p`.

O script [`scripts/d187_frida_combat_audio.py`](../scripts/d187_frida_combat_audio.py) instala **três interceptores simultâneos** em `GameClient.dll` + um RPC de injeção direta:

| # | Endereço (RVA) | Função | O que o hook captura |
|---|---|---|---|
| 1 | `0x10019CB0` | `CClientSoundMgr::PlaySoundEvent` | Todo nome de evento FMOD que o cliente tenta tocar + handle retornado |
| 2 | `0x10019210` | Parser de tokens `[cat][weapon][key][mode]` | String bruta de `FireSound` lida do `.Gamdb00p` |
| 3 | `0x10221D60` | `CPlayerWeaponPV::ModelKey` callback | ModelKey name (`Fire`, `Reload`, `BoltPull`, `Select`...) emitido pela animação |
| 4 (RPC) | `rpc.exports.playEvent(name)` | `NativeFunction` thiscall | Permite forçar `PlaySoundEvent` da main thread com qualquer evento |

## Evidência

**Convenção de chamada** confirmada no run `20261130-091054-e2e` do autotest ([`scripts/d187_autotest.py`](../scripts/d187_autotest.py#L719)):

```js
const playEv = new NativeFunction(
    base.add(0x19CB0),
    'pointer', ['pointer','pointer','int','int'], 'thiscall'
);
const sndMgr = base.add(0x515A4C).readPointer();  // g_pClientSoundMgr
const s1 = Memory.allocUtf8String("[MainWeapon][AK47][6][-1]");
const h1 = playEv(sndMgr, s1, 0, -1);
// resultado real registrado: hAK=0x4220eec8, hM4=0x4220f030 (handles != 0)
```

**Chaves de evento** (`Game\FMOD\Table\MainWeapon.csv`):

```
Event,Index,key
Select,0,4
Fire,1,6
SilencedFire,2,8
ClipChange,3,1  (reload)
ClipFix,4,2
BoltPull,5,3
```

**Mapeamento weaponID → tag FMOD** (confirmado via cross-ref com `targets/district-187/data/gamdb_ballistics_and_modes.json` e `d187_server_host.cpp`):

| ItemGroup (DB) | Nome | Tag FMOD | Evento Fire canônico |
|---|---|---|---|
| `1120006` | AK47 (base, Gangster default) | `AK47` | `[MainWeapon][AK47][6][-1]` |
| `1120007` | AK47 Gold (Fase 18) | `AK47` | `[MainWeapon][AK47][6][-1]` |
| `1110099` | XM177-EX (Police default) | `XM177` | `[MainWeapon][XM177][6][-1]` |
| `1110035` | M4A1 | `M4A1` | `[MainWeapon][M4A1][6][-1]` |
| `1110036` | M4A1 Gold | `M4A1` | `[MainWeapon][M4A1][6][-1]` |
| `1150001` | AWM (Arctic Warfare Magnum) | `AWM` | `[MainWeapon][AWM][6][-1]` |
| `1160001` | Glock 18 | `Glock18` | `[SubWeapon][Glock18][6][-1]` |

> Skins premium (`Gold`, `Camo`) **herdam** o `FireSound` base pois compartilham o atributo `Weapon.Base.FireSound` no `TheRaw.Gamdb00p`. O sufixo `_Local` para áudio em 1ª pessoa é anexado **dentro** de `PlaySoundEvent` em `0x10019DDA` — o chamador não precisa fornecer.

## Como testar manualmente

Pré-requisito: `TheRaw.exe` rodando + runtime FMOD já extraído (`Game\FMOD\Data\TotalSound.fev` presente).

### 1. Modo passivo (logar o que o jogo realmente toca durante combate)
```powershell
# Terminal 1: subir o jogo via launcher (sobe Hermit + Server)
.\launch_game.bat

# Terminal 2: assim que entrar numa partida (map Arrival, F5 Basla)
python scripts\d187_frida_combat_audio.py attach
# agora segure gatilho / reload / arma toggle no jogo e observe o stream
```

Saída esperada (stream JSONL em stdout + `targets/district-187/traffic/combat_audio_<timestamp>.log`):
```
[12:34:56.789] {"evt":"hooks_installed", "playsound":"0x10019cb0", ...}
[12:34:58.120] {"evt":"WeaponPV_ModelKey", "key":"Fire"}
[12:34:58.121] {"evt":"SoundEventParser", "raw":"[MainWeapon][AK47][6][-1]"}
[12:34:58.122] {"evt":"PlaySoundEvent", "name":"[MainWeapon][AK47][6][-1]", "handle":"0x4220eec8", "ok":true}
```

Se durante o combate real aparecer `WeaponPV_ModelKey Fire` mas **nenhum** `PlaySoundEvent` correspondente, está confirmado: o callback da animação não está chamando o parser. Se aparecer `PlaySoundEvent` com `handle: 0x0`, o evento não existe no bank (problema de nome, não de hook).

### 2. Injeção sintética (confirmar que o pipeline FMOD está vivo)
```powershell
# Dentro do jogo, em partida, de outro terminal:
python scripts\d187_frida_combat_audio.py fire --weapon AK47 --delay 2
# ou: --weapon M4A1, --weapon XM177, --weapon AWM
```

### 3. Via Frida CLI direto (fluxo alternativo)
O script é feito para rodar como processo Python standalone (faz `frida.attach` internamente). Para usar `frida -l` puro, recrie o JS em `.js` separado — não recomendado aqui pois perde-se o RPC em Python.

## Limitações

1. **Precisa de offsets `client-rebirth`.** Se `GameClient.dll` for substituído por outra versão, os 4 offsets (`0x19CB0`, `0x19210`, `0x221D60`, `0x515A4C`) podem mudar. Validá-los contra `GameClient.dll.bak` antes de usar em outra build.
2. **`g_pClientSoundMgr` só é válido após o `CClientShell::OnEngineInitialized`.** Se o RPC `playEvent` for chamado antes de o jogador entrar em partida (ou pior, antes do mapa carregar), o ptr em `0x515A4C` é `NULL` e a chamada retorna `{ok: false, err: ...}` sem crash.
3. **O hook em `WeaponPV::ModelKey (0x10221D60)` lê `args[0]` como `const char*`.** A assinatura real é uma struct `LTModelKey` (string + hash + float params), mas o primeiro campo é o nome ASCII — leitura como `CString` é segura. Se o campo mudar de posição em outra build, trocar para leitura via offset.
4. **Não é possível testar em runtime nesta sessão** (o jogo precisa de janela ativa e usuário real apertando o gatilho). A validação estática confirmou: sintaxe Python OK, `frida.__version__ == 17.27.4` disponível, template JS renderiza corretamente com offsets decimais equivalentes aos hexadecimais documentados.
5. **Modo `--runtime=v8`** é o padrão aqui porque o Interceptor `onLeave` com `this.*` é mais estável que no QuickJS (comportamento observado no autotest).

## Próximos passos

1. Rodar o modo `attach` durante combate real e correlacionar `WeaponPV_ModelKey` vs `PlaySoundEvent` para identificar se o gap está:
   - **Animação:** `ModelKey Fire` ausente → o modelo `.Model00p` da arma equipada não tem keyframe `Fire` (bug de asset).
   - **Despacho:** `ModelKey Fire` presente mas sem `SoundEventParser` → o callback `0x10221D60` não está lendo o atributo `FireSound` corretamente.
   - **FMOD:** `PlaySoundEvent` chamado mas `handle=NULL` → nome de evento errado ou bank não carregado.
2. Se o problema for #1 ou #2, patch mais limpo é hook `onLeave` de `ModelKey` que **sempre** chama `playEvent(sndMgr, "[MainWeapon][<tag_da_arma_ativa>][6][-1]", 0, -1)` após detectar `key=="Fire"`. Para isso é preciso resolver `pLocalPlayer->activeWeaponID` — candidato provável: `GameClient.dll + 0x515AE0..0x515B20` (área próxima ao `g_pClientSoundMgr`). Requer análise estática adicional.
3. Automatizar a correlação como teste no `scripts/d187_autotest.py` subcomando `probe-audio`, gerando um relatório `audio_pipeline_coverage.json` com `fired_shots`, `playsound_calls`, `handles_null` e taxa de sucesso.
