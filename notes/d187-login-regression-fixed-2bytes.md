# D187 — RESOLVIDO: Regressão de Login era 2 Bytes de URL Corrompidos

**Data:** 2026-12-04 (noite, após o bisect)
**Alvo:** `targets/district-187/client-rebirth/Game/GameClient.dll`
**Ferramentas:** byte-diff Python, md5 verification, scan global de `.dll`/`.exe`
**Status:** ✅ **FIX APLICADO** via `scripts/d187_fix_gameclient_urls.py`
**Commit:** `a741d2d` (origin/main)

## TL;DR

A regressão documentada em [[d187-login-tamam-click-regression]] e investigada em [[d187-login-bisect-result]] tinha causa raiz **absurdamente simples**: **2 bytes zerados em `.rdata`** corromperam 2 strings `"https://s2rebirth.com/..."`.

- `file_off 0x4945f0` (rva `0x495ff0`): `0x68` ('h') → `0x00`  
  Virou: `"\0ttps://s2rebirth.com/#/beyan"`
- `file_off 0x4a88b0` (rva `0x4aa2b0`): `0x68` ('h') → `0x00`  
  Virou: `"\0ttps://s2rebirth.com/"`

Primeiro byte zerado = string vazia em C. Hipótese do mecanismo: após o clique TAMAM o cliente faz HTTP GET numa dessas URLs (notice board, TOS, auth landing), o parse de URL retorna erro ou ponteiro nulo, o fluxo de login entra em estado de erro silencioso → UI trava em "please wait" eterno.

## O que foi feito

### 1. Byte-diff identificou exatamente 2 bytes mudados

```
Sizes: cur=5566992  bak=5566992  diff=0
Total diff regions: 2

  file_off=0x4945f0  sec=.rdata  rva=0x495ff0  len=1
    was: 68
    now: 00

  file_off=0x4a88b0  sec=.rdata  rva=0x4aa2b0  len=1
    was: 68
    now: 00
```

Diff entre atual (`649a4e58`, 2026-11-30 20:16:43) e `.bak.createroom` (`b26dda8b`, 2026-11-28 21:37:04).

### 2. Confirmação do contexto das strings

```
BAK 0x4945e8:  00 00 00 00 00 00 00 00 68 74 74 70 73 3a 2f 2f  |........https://|
CUR 0x4945e8:  00 00 00 00 00 00 00 00 00 74 74 70 73 3a 2f 2f  |.........ttps://|
BAK 0x4945f8:  73 32 72 65 62 69 72 74 68 2e 63 6f 6d 2f 23 2f  |s2rebirth.com/#/|
BAK 0x494608:  62 65 79 61 6e 00 ...                            |beyan..|
```

### 3. Fix

Script [`scripts/d187_fix_gameclient_urls.py`](../scripts/d187_fix_gameclient_urls.py):

- Valida md5 atual é `649a4e58` (versão broken conhecida)
- Backup automático como `GameClient.dll.bak_broken_pre_url_fix`
- Reescreve os 2 bytes `0x00` → `0x68`
- Verifica md5 final é `b26dda8b` (== `.bak.createroom`)

Idempotente: se DLL já estiver no hash correto, apenas reporta e sai.

### 4. Varredura por regressões similares em outros binários

```
Scanned 27 DLL/EXE in client-rebirth
With truncated-URL pattern: 0
```

Nenhum outro binário tem o padrão `\0ttp`. Bug isolado em `GameClient.dll`.

## Como a investigação chegou aqui

1. **Fase 1** ([[d187-login-tamam-click-regression]]): 5 caminhos de automação de input (PostMessage, SendMessage, SendInput com foreground force in-process) todos falharam em disparar login. Hipótese incorreta foi que Scaleform bloqueava input.

2. **Fase 2** ([[d187-login-bisect-result]]): bisect manual revertendo `scripts/d187-mock-server.py`, `scripts/d187_autotest.py`, e `targets/district-187/data/s2rebirth.db` para `a2c4589` — screenshots **md5-idênticas** nos 3 runs. Conclusão parcial: regressão fora do git.

3. **Fase 3** (esta sessão): descobertos 11 backups do `GameClient.dll` + outros `.dll` no repo. Byte-diff contra `.bak.createroom` (data 2026-11-28, 1 dia antes da Matriz 6/6) revelou os 2 bytes.

## Origem provável do patch defeituoso

Timeline:
- 2026-11-28: `.bak.createroom` criado (estado pré-createroom-patch, URLs intactas)
- 2026-11-29: Fase 17 (Matriz 6/6 PASS)
- 2026-11-30 20:16:43: DLL atual modificado — patch dessa data zerou os 2 bytes

Candidatos de script responsável (todos escreveram no GameClient.dll depois de 11-28):
- Fase 18 (FMOD audio runtime extraction)
- Fase 19 (Scoreboard, SN_Info, Frida combat audio)
- Fase 20 (menus quick-wins)
- Fase 21 (bot PvE)

Padrão do bug sugere intenção de "neutralizar" URLs oficiais (talvez para forçar jogo offline-only) mas o patch foi mal-feito: zerar o primeiro byte não é equivalente a ter uma string nula — gera comportamento indefinido/crash dependendo de como a string é lida.

## Limitações do fix

- **Não testei E2E com janela em foreground real** — respeitei pedido do usuário de não puxar foreground durante sessão de jogo em outro título.
- Validação é via md5 match contra versão conhecida (`.bak.createroom`) — PROVA que os bytes voltaram ao estado correto, mas não prova que o login E2E vai passar agora. Testes futuros devem validar.
- Script é idempotente mas se outro patcher rodar e corromper de novo, re-aplicar fix é instantâneo.

## Próximos passos

1. **Usuário**: ao abrir o jogo normalmente, tentar login — deve passar.
2. Se login passar mas E2E ainda falhar em outros checks (`in_world=false`, etc), investigar separadamente — não é esta regressão.
3. Se login voltar a falhar após algum tempo, provável que o patcher malfeito rodou de novo. Procurar scripts em `scripts/` que escrevem no GameClient.dll e corrigir a lógica de patching deles.
4. **Tracking preventivo**: considerar adicionar check em `launch_game.bat` — rodar `d187_fix_gameclient_urls.py --check` antes de spawn, aborta se DLL está broken.
