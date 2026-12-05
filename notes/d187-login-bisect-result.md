# D187 — Resultado do Bisect da Regressão de Login

**Data:** 2026-12-04 (sessão da noite, bisect)
**Alvo:** `targets/district-187/client-rebirth/TheRaw.exe` + handshake Hermit (TCP 12000)
**Ferramentas:** `git checkout <commit> -- <files>`, `d187_autotest.py e2e`, md5 compare de screenshots, análise do log do mock
**Ferramentas:** git bisect manual, autotest E2E repetido
**Status:** Causa raiz **FORA do controle do git** — arquivos binários do cliente modificados sem commit.

## O que foi descoberto

A regressão relatada em [[d187-login-tamam-click-regression]] (login não progride, autotest e cliques manuais ambos falham) **não está em arquivos tracked by git**. Revertendo os únicos candidatos tracked relevantes (`scripts/d187-mock-server.py`, `scripts/d187_autotest.py`, `targets/district-187/data/s2rebirth.db`) para a versão `a2c4589` (último commit conhecidamente passing, conforme `projects/now.md`), o autotest E2E continua falhando **exatamente no mesmo frame**.

### Evidência do bisect — screenshots determinísticas

Três runs do autotest E2E, com configurações progressivamente revertidas, produziram **MD5 hashes idênticos** em 100% das screenshots:

| Run | Config | 01_login | 02_notice + 03_server_list | 04..09 (demais frames) |
|-----|--------|----------|----------------------------|------------------------|
| HEAD (21:03) | Scripts HEAD + DB HEAD | `b3e54e0a25` | `89d810107b` | `ddd812eb83` |
| Bisect A (21:16) | Scripts a2c4589 + DB HEAD | `b3e54e0a25` | `89d810107b` | `ddd812eb83` |
| Bisect B (21:18) | Scripts a2c4589 + DB a2c4589 | `b3e54e0a25` | `89d810107b` | `ddd812eb83` |

Cada run tirou 16 screenshots. Em todos os 3 runs: 1 hash único (01_login), 1 hash para o par 02-03 (login após clique TAMAM), e 1 hash para todos os frames 04 em diante (travamento completo). **O travamento é 100% reproduzível e não depende dos scripts nem dos dados.**

### Evidência do mock: handshake abortado em milissegundos

```
[21:18:59] [+] Client connected from ('127.0.0.1', 39305)
[21:18:59] [-] Client ('127.0.0.1', 39305) closed connection.
```

Mock registra conexão e fechamento no **mesmo segundo**. Handler do mock é trivial — faz `recv(4096)` que retorna `b""` imediatamente. Portanto **o cliente conectou e fechou sem enviar um único byte**. Isso só acontece quando:

1. O cliente abre socket TCP para teste de conectividade e fecha ao receber ACK, OU
2. O setsockopt subsequente ao connect falhou, OU
3. O callback TCP do Scaleform tem erro e descarta o socket antes de enviar o handshake request (`CQ_HandshakeRequest 0x20080`).

Hipótese 3 é a mais provável: autotest conseguiu clicar TAMAM e disparou a conexão, mas o fluxo de login tem bug que mata o socket antes do primeiro send.

## Arquivos suspeitos (não tracked, mas modificados recentemente)

```
2026-11-30 20:16:43  5566992B  GameClient.dll        <- modificado APÓS Matriz 6/6 Fase 17
2026-12-04 21:19:xx    17704B  TheRaw_d3d9.log       <- log do DXVK (não é alvo)
2026-12-04 21:19:xx      562B  settings.cfg         <- ScreenWidth=1280 vs launcher pede 1920
2026-12-04 21:04:xx    11624B  Profile000.gdb       <- igual ao .safe de 12-03
```

**`GameClient.dll` mod date 2026-11-30 20:16:43** é relevante: as notas de Fase 17 (concluída 2026-11-29) reportam Matriz 6/6 PASS, e a DLL foi tocada **depois disso** — provavelmente patch binário aplicado por algum script da Fase 18 (FMOD/costume), Fase 19 (SN_Info/scoreboard), Fase 20 (menus quick-wins) ou Fase 21 (bot PvE). Não há arquivo `.bak` ou `.original` para compararmos.

**`settings.cfg` 1280×720 vs `+ScreenWidth 1920 +ScreenHeight 1080` nos args**: DXVK log confirma viewport interno 1280×720 (settings.cfg venceu os args). Explica diferença de coord mas não o handshake abort.

## Limitações da investigação

- **Sem baseline binário de GameClient.dll antes de 2026-11-30 20:16:43**: não existe commit do DLL, e nenhum script do repo tem referência a backup.
- **Sem captura wireshark/pktmon dos bytes**: não dá para ter certeza de qual lado abortou o socket (cliente ou mock). Log do mock sugere cliente, mas pode ser `RST` pra ambos.
- **Não analisei bytes dos patches no `.text`** do GameClient.dll para ver se algum endereço do handshake foi tocado. `scripts/map_district187_protocol.py` mapeou os 326 opcodes — comparar bytes atuais vs. layout canônico naquelas funções diria se o DLL foi corrompido.

## Próximos passos possíveis

1. **Capturar bytes do handshake via proxy TCP MITM**: `socat` ou script Python que aceita em 12001, loga tudo, forwarda para 12000. Redirect `settings.cfg` ou args do cliente para `+gs_port 12001`.
2. **Comparar GameClient.dll atual com cópia preservada**: buscar backup em `targets/district-187/backup/`, `targets/district-187/client-original/` ou similar. Se não houver, procurar no histórico git nos commits de Fase 18+ se alguém commitou o DLL.
3. **Rodar com `settings.cfg` reescrito para 1920×1080**: alinhar com args do launcher, remover o mismatch. Pode não ser a causa raiz mas é limpeza necessária.
4. **Hook `WSASend/connect` via Frida no TheRaw.exe** e logar: o que exatamente é enviado após o `connect(127.0.0.1, 12000)`. Se nada for enviado antes do close, cliente aborta sozinho — rastrear `shutdown()`/`closesocket()` callers.

## Nota meta (para futuras sessões)

O usuário está frustrado com perda de tempo em automação de click. O caminho produtivo não é mais input automation — já provamos (nesta sessão) que mesmo quando o click dispara a conexão TCP, o cliente aborta o handshake antes de enviar bytes. A questão é **por que o cliente aborta**, não **como clicar melhor**.
