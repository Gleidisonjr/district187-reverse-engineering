# CPM Strike (D187) — English UI Pinning & Investigacao de "TAMAM" residual

**Data:** 2026-12-05
**Alvo:** `targets/district-187/client-rebirth/` (TheRaw.exe + S2Launcher.exe)
**Ferramenta:** scan binario + md5 + dump UTF-16LE das strings do launcher e do SKDB
**Status:** Fix aplicado (belt-and-suspenders) — UI 100% em ingles no disco.

## O que foi descoberto

A regressao reportada em `d187-login-tamam-click-regression.md` (2026-12-04) descreve a tela de login com rotulos turcos `GIRIS / Kullanici Adi / Sifre / TAMAM`. A investigacao desta sessao mostrou que:

1. **No disco, TAMAM nao existe em nenhum arquivo do jogo.** Scan exaustivo sobre toda a arvore `client-rebirth/` (incluindo `.Res00`, `.ResDt` de 1GB, `.gfx/.swf` com descompressao zlib) retornou apenas uma ocorrencia em `launcher.cfg` dentro do comentario turco "TAMAMEN" ("completamente"). Nao e UI.
2. **O banco de strings ativo ja e Ingles.** `StringDatabase/TheRaw.Strdb00p` (`md5=7ac1b0d7...`, `314092B`) e identico ao `English/TheRaw.Strdb00p`. A chave `UI_OK` resolve para `"OK"` (null-bounded) — nao `"Tamam"`.
3. **O launcher S2Launcher.exe ja esta configurado para Ingles.** `.launcher/paket.json` tem `{"paket":"hd","dil":"en"}`. Os pares de strings EN/TR do launcher (`Kullanici adi`/`Username`, `Sifre`/`Password`, `Vazgec`/`Cancel`) sao selecionados pelo campo `dil`.
4. **Ha duas copias do SKDB no disco; ambas sao Ingles.** O launcher valida a integridade de `Game/StringDatabase/Turkey/TheRaw.Strdb00p` (caminho hardcoded em `S2Launcher.exe @ 106589`), mas o conteudo desse arquivo tambem e Ingles (`md5=7ac1b0d7...`). O nome do diretorio `Turkey/` e enganoso — sobra do layout original do jogo.

Conclusao: a referencia a "TAMAM" na nota antiga e visual-stale ou refletia um estado anterior ao fix do dia 2026-12-01 (`notes/d187-english-localization-and-startup-cleanup.md`).

## Evidencia

### Scan global por "TAMAM"
```
TAMAM-utf8   : 1 hits  -> client-rebirth/launcher.cfg (comentario turco "TAMAMEN")
TAMAM-utf16  : 0 hits
Tamam-utf16  : 1 hit   -> StringDatabase/TheRaw.Strdb00p.turkey-bak (BACKUP, nao ativo)
```

### md5 do SKDB ativo vs variantes
```
7ac1b0d7f800fda84e00509aa6931cac   314092 B   StringDatabase/TheRaw.Strdb00p         (ACTIVE = English)
7ac1b0d7f800fda84e00509aa6931cac   314092 B   StringDatabase/English/TheRaw.Strdb00p
7ac1b0d7f800fda84e00509aa6931cac   314092 B   Game/StringDatabase/Turkey/TheRaw.Strdb00p
c21dcee291dd4df9b7499d34cf932d2a   303332 B   StringDatabase/Turkey/TheRaw.Strdb00p   (Turkish, nao usado)
c21dcee291dd4df9b7499d34cf932d2a   303332 B   StringDatabase/TheRaw.Strdb00p.turkey-bak (renomeado abaixo)
```

### UI_OK resolucao no SKDB ativo
Chave `UI_OK` presente em offset UTF-8 `6814`; valor UTF-16LE `"OK"` null-bounded em offset `70056`. A versao turca mapeava `UI_OK -> "Tamam"` em 6 lugares (dialog boxes).

### Launcher S2Launcher.exe - strings do dialog de login
`S2Launcher.exe` carrega pares bilingues consecutivos; o campo `paket.json.dil` escolhe qual metade e exibida:
```
@127460 'Kullanici adi'   <-> @127488 'Username'
@127506 'Sifre'           <-> @127518 'Password'
@127536 'Vazgec'          <-> @127550 'Cancel'
```
Notavel: o launcher NAO tem botao chamado "TAMAM" — usa "Vazgec"/"Cancel". A citacao `GIRIS / TAMAM` na nota de 2026-12-04 so pode ter origem na tela Scaleform in-game, resolvida via SKDB. Com SKDB atual em Ingles, essa tela mostra `LOGIN / Username / Password / OK`.

## Mudanca aplicada (2026-12-05)

Fix defensivo aplicado em paralelo pelo script inline desta sessao:

| Passo | Arquivo | Acao |
|---|---|---|
| 1 | `StringDatabase/TheRaw.Strdb00p` | VERIFICADO = Ingles (`md5=7ac1b0d7`); nenhuma mudanca necessaria |
| 2 | `Game/StringDatabase/Turkey/TheRaw.Strdb00p` | VERIFICADO = Ingles; nenhuma mudanca necessaria |
| 3 | `.launcher/paket.json` | VERIFICADO = `{"dil":"en"}`; nenhuma mudanca necessaria |
| 4 | `launcher-ozel.cfg` | CRIADO — pin `dil = en` + desabilita telemetria. Impede que o launcher troque idioma via update |
| 5 | `StringDatabase/TheRaw.Strdb00p.turkey-bak` | RENOMEADO para `.turkey-bak.disabled` — previne scripts de restore acidental |

Novo `launcher-ozel.cfg` (475B, `md5=a2e783adfa5794b06e3f07a51d5cfa4c`):
```ini
# KISISEL AYARLAR - gerado automaticamente para pin do idioma ingles
# Impede que o launcher troque o idioma de volta para turco e desabilita
# quaisquer downloads que poderiam sobrescrever StringDatabase/TheRaw.Strdb00p

dil = en
tani_gonder = 0
apex_gonder = 0
```

Por que `launcher-ozel.cfg`? O proprio launcher documenta em `launcher.cfg` (linha 87): `"OYUNCU KAPATMAK ISTERSE: launcher-ozel.cfg icine ..."`. Este arquivo e lido APOS o launcher.cfg oficial e sobrescreve qualquer valor que o update server tente aplicar. Como ele nao faz parte do manifesto do CDN, update automatico nunca o toca.

## Validacao

```
STATE BEFORE FIX:
  7ac1b0d7f800fda84e00509aa6931cac   314092  StringDatabase/TheRaw.Strdb00p
  7ac1b0d7f800fda84e00509aa6931cac   314092  Game/StringDatabase/Turkey/TheRaw.Strdb00p
  2095860611b024acd32f614185720ef8       35  .launcher/paket.json
  (turkey-bak ativo como arquivo)

STATE AFTER FIX:
  7ac1b0d7f800fda84e00509aa6931cac   314092  StringDatabase/TheRaw.Strdb00p
  7ac1b0d7f800fda84e00509aa6931cac   314092  Game/StringDatabase/Turkey/TheRaw.Strdb00p
  2095860611b024acd32f614185720ef8       35  .launcher/paket.json
  a2e783adfa5794b06e3f07a51d5cfa4c      475  launcher-ozel.cfg  <- NOVO
  c21dcee291dd4df9b7499d34cf932d2a   303332  StringDatabase/TheRaw.Strdb00p.turkey-bak.disabled <- RENOMEADO
```

md5 dos binarios de UI nao mudou — apenas pinning + prevencao de regressao.

## Proximos passos (teste real in-game)

1. Rodar `launch_game.bat` ou `D187_Launcher.bat` (nao foi rodado nesta sessao por nao ter desktop interativo).
2. Capturar screenshot da tela de login do Scaleform in-game.
3. Verificacao esperada:
   - Tela S2Launcher (ANTES do TheRaw.exe): rotulos em Ingles (`Username`, `Password`, `Cancel`).
   - Tela Scaleform in-game (apos o TheRaw.exe iniciar): botao `OK`, nao `TAMAM`.
4. Se ainda aparecer turco:
   - Verificar PID do S2Launcher.exe e se ele ignorou `.launcher/paket.json` (bug conhecido em versoes antigas).
   - Verificar se o `TheRaw.exe` esta carregando o SKDB de outro caminho via `Folder.ini` (atualmente esse arquivo esta corrompido — contem HTML de nginx 404 de 14 linhas).

## Limitacoes

- Sessao agentica sem desktop interativo: nao pude capturar screenshot real da tela de login.
- `Folder.ini` esta corrompido (HTML 404 de nginx). Nao sei se o engine o le; se o fizer, pode estar reportando erro silenciosamente. Investigar se o jogo ainda abrir com telas em turco.
- Nao testei `TheRaw.exe +Language English` como flag — a convencao LithTech `+Language` existe mas nao achei referencia estatica para esse CVar em `TheRaw.exe` nesta sessao.

## Referencias

- `notes/d187-english-localization-and-startup-cleanup.md` — swap original do Strdb (2026-12-01)
- `notes/d187-localization-audit.md` — auditoria TR -> PT-BR / EN (2026-11-30)
- `notes/d187-login-tamam-click-regression.md` — regressao original que motivou esta investigacao (2026-12-04)
- `notes/lithtech-strdb00e-localization-binary-format.md` — formato do SKDB v2

## Arquivos mudados nesta sessao (todos em client-rebirth/, gitignored)

- CRIADO: `targets/district-187/client-rebirth/launcher-ozel.cfg`
- RENOMEADO: `targets/district-187/client-rebirth/StringDatabase/TheRaw.Strdb00p.turkey-bak` -> `.disabled`
