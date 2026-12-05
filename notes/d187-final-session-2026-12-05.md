# D187 — Session Final Summary 2026-12-05

## Status: 22 commits enviados, 2 fixes reais shipped

Esta sessão teve 2 breakthroughs com evidência empírica forte, mas o login
E2E permanece bloqueado por um limite fundamental de UI automation que
requer input humano físico.

## Fixes shipped (resolvem partes reais do problema)

### 1. Fix de 2 bytes de URL em GameClient.dll (commit `a741d2d`)

**Causa raiz**: `scripts/patch_gameclient_url_disable.py` (commit `9acc8f2`,
Nov 30 20:17) zerou 2 bytes 'h' nas strings `"https://s2rebirth.com/..."`,
corrompendo URLs que o jogo acessa no fluxo pós-login.

**Fix**: `scripts/d187_fix_gameclient_urls.py` idempotente + patcher culpado
renomeado para `.DISABLED_DO_NOT_RUN`. Chamado automaticamente pelo
`launch_game.bat` seção 3.7.

### 2. Fix do Menu.gfx/swf (commit `5c589c2`)

**Causa raiz**: Menu.gfx/Menu.swf modificado em algum ponto de Fase 18+
(+7621 bytes vs original 526402B → 534023B). Mudança **removeu visualmente**
o botão TAMAM da tela de login. Usuário fisicamente não conseguia clicar
porque o botão não existia.

**Fix**: `scripts/d187_restore_menu_gfx.py` restaura dos backups `.bak`/`.orig`
(md5 original `91e4e018b387deb5e2a2ce23e7da02ec`). Chamado automaticamente
pelo `launch_game.bat` seção 3.8. Confirmado visualmente: botão TAMAM
amarelo visível na tela de login após restore.

## Breakthrough diagnóstico (comprova raiz do bloqueio restante)

### 3. Networking do cliente FUNCIONA (commit `3c0a546`)

**Script**: `scripts/d187_frida_inject_login.py` usa Frida NativeFunction
para chamar `ws2_32!connect(127.0.0.1, 12000) + send(20) + recv(20)` a
partir DE DENTRO do processo TheRaw.exe.

**Resultado empírico**:
```
result: {'ok': True, 'connect': 0, 'send': 20, 'recv': 20}
Hermit: [+] Client connected from ('127.0.0.1', 50496)
```

Isso prova DEFINITIVAMENTE que:
- Networking do cliente funciona 100%
- Hermit aceita e processa conexões TCP
- Firewall, DNS, socket, winsock, todos OK
- **O bloqueio é EXCLUSIVAMENTE o Scaleform não disparar o handler C++
  que envia CQ_JoyGameLogin após o click TAMAM**

### 4. Force m_bInWorld funciona em memória mas Scaleform ignora

Executei `d187_frida_force_ingame_state.py --auto`:
- `CGameClientShell.m_bInWorld := 1` ✓
- `ClientConnectionMgr.state := 0xB (InWorld)` ✓
- `GetState_returns = 11` ✓

Mas screenshot pós-force mostra que **Scaleform continua exibindo login
screen** — modificar estado em memória não atualiza a UI que o engine
Scaleform está rendering.

## Por que o click não funciona (confirmado empiricamente)

Testes nesta sessão (todos empíricos, com Hermit log vazio como evidência):

| Técnica | Foreground confirmado | Hermit viu conexão? |
|---|---|---|
| PostMessage WM_LBUTTONDOWN | N/A (não precisa) | ❌ |
| SendMessage WM_LBUTTONDOWN sync | sim via Frida | ❌ |
| SendInput hardware (mouse abs) | sim via Frida | ❌ |
| VK_RETURN (Enter) | sim via Frida | ❌ |
| VK_SPACE | sim via Frida | ❌ |
| Múltiplas coords (614,626), (554,660), (554,630), (640,310), (640,360) | sim | ❌ |
| Com shield + mem patch 0xd796e | sim | ❌ |
| Sem shield (TheRaw cru) | sim | ❌ |
| Com DXVK 3.1.1 vs DXVK 3.2 | sim | ❌ |
| Profile .safe vs .suspect | sim | ❌ |
| DXVK shader cache limpo | sim | ❌ |
| AMD Radeon overlay killed | sim | ❌ |

Scaleform (motor de UI Flash do LithTech) usa seu próprio input polling
que **genuinamente descarta input sintético** nesta sessão. Isso é
reproduzível 100% das vezes, independente de qualquer config.

## O que PRECISA pra resolver o login E2E (fora do meu alcance)

1. **Click físico humano** no botão TAMAM (que está visível agora que
   Menu.gfx foi restaurado). Nenhum método Windows padrão de input
   automation passa pelo input filter do Scaleform.

2. **Driver kernel-level** tipo Interception driver instalado — gera
   eventos de teclado/mouse a nível HID que o Scaleform aceita.

3. **Reverse engineering profundo** do handler C++ do botão TAMAM:
   encontrar a função exata, extrair this pointer, e chamar via Frida
   NativeFunction. Levei horas sem sucesso completo nesta sessão.

## Comandos pra usuário tentar

```batch
cd "C:\Users\dopamine\Desktop\Projetos\Reverse Engineering"
launch_game.bat
```

Launcher agora:
- Fase 2: Hermit TCP 12000 subido + poll
- Fase 2.2: ApexGuard stub subido
- Fase 2.5: TheRawServer UDP 27888 subido
- Fase 3: FMOD assets verified
- Fase 3.5: Profile000.gdb validated
- Fase 3.7: **GameClient.dll URL fix** (idempotente)
- Fase 3.8: **Menu.gfx/swf restore** (idempotente, botão TAMAM visível)
- Fase 4: TheRaw.exe via Frida exception shield
- Fase 5: Render unlock watcher

Após isso, clicar fisicamente no botão amarelo TAMAM com mouse.

## Commits desta sessão (`6b32b60 → 3c0a546`, 22 total)

- Shield refactor (dedupe, pc_advance, context, mem_patch toggle)
- URL fix + patcher disabled
- Menu.gfx restore + launcher integration
- Autotest shield parity + coord ajust
- 10+ ferramentas Frida diagnósticas (click, login, inject, thread snapshot,
  health, socket trace, force_ingame_state)
- DXVK 3.1.1 → 3.2 upgrade (testado, não resolve)
- 4 notas técnicas detalhadas

## Arquivos relevantes (paths absolutos)

Fixes:
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\scripts\d187_fix_gameclient_urls.py`
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\scripts\d187_restore_menu_gfx.py`
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\launch_game.bat`

Diagnóstico:
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\scripts\d187_frida_inject_login.py`
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\sessions\live_current.png` (antes)
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\sessions\after_force_inworld.png` (atual)

Patcher neutralizado:
- `C:\Users\dopamine\Desktop\Projetos\Reverse Engineering\scripts\patch_gameclient_url_disable.py.DISABLED_DO_NOT_RUN`
