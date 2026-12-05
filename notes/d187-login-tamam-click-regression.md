# D187 — Login TAMAM Click: Regressão de Input no Scaleform

**Data:** 2026-12-04 (sessão da noite)
**Alvo:** `targets/district-187/client-rebirth/TheRaw.exe` + `Game/GameClient.dll`
**Ferramentas:** Frida (exception shield, PostMessage/SendInput injectors, thread snapshot, health probe), Python + ctypes (SendInput), autotest E2E
**Status:** Problema aberto — login não progride após TAMAM.

## O que foi descoberto

A stack atual (commits `6b32b60 → 022cf96`: Frida exception shield + ApexGuard stub + Hermit mock + TheRawServer) permite TheRaw.exe iniciar e renderizar a tela de login (GİRİŞ / Kullanıcı Adı / Şifre / TAMAM). Mas **nenhum caminho de input conseguiu fazer o botão TAMAM disparar o fluxo de login**.

Caminhos tentados nesta sessão, todos falharam:

| Caminho | Como | Resultado |
|---|---|---|
| SendInput + SetForegroundWindow externo | `scripts/d187_native_click.py` via ctypes | Foreground bloqueado (S1879) — click caiu no Chrome |
| Frida PostMessage WM_LBUTTONDOWN | `scripts/d187_frida_click.py` | Click chega ao HWND, Scaleform ignora |
| Frida PostMessage + full flow (field + type + TAMAM + Enter) | `scripts/d187_frida_login.py` | Zero resposta |
| Frida AttachThreadInput + SetForegroundWindow in-process + SendMessage | `scripts/d187_frida_autoplay.py` | Confirma `is_fg=True` mas Scaleform ignora |
| Frida force-foreground + Python nativo SendInput (hardware) | `scripts/d187_frida_sendinput.py` | Scaleform ignora mesmo com DirectInput |
| Autotest E2E completo (sequência validada em runs antigos) | `python scripts/d187_autotest.py e2e --no-restart-servers` | **FALHA no primeiro click TAMAM** |

Evidência decisiva do autotest run `targets/district-187/autotest-runs/20261204-210321-e2e/`:

- 16 screenshots capturadas (01_login → 09_final_020s)
- MD5 agrupamento:
  - `b3e54e0a2550`: só `01_login.png` (único)
  - `89d810107bac`: `02_notice.png` + `03_server_list.png` (idênticas)
  - `ddd812eb8330`: TODAS de `04_channel_list.png` até `09_final_020s.png` (12 arquivos idênticos)
- `02_notice.png` visualmente: ainda a tela de login (nickname "CHRIS" visível, password field vazio) — a transição server_list → channel_list → lobby → wait_room → in-game **não ocorreu**.
- Report final: `passed=false`, `in_world=false`, `client_udp_updates_streaming=false`, `inven_count=0`, `cam_pos=(0,0,0)`.

## Evidência

### Confirmação de foreground via Frida in-process (funciona)

```
[*] attempt scaled_1920x1080: field=(970,889) tamam=(921,947)
    foreground: hwnd=0x3a0a02 fg_after=0x3a0a02 is_fg=True
    screen coords: field={'x': 973, 'y': 915, ...} tamam={'x': 924, 'y': 973, ...}
    [-] no TCP after scaled_1920x1080
```

Após `AttachThreadInput + SetForegroundWindow + SwitchToThisWindow + SetFocus` executados de dentro do próprio processo do jogo, `GetForegroundWindow()` retorna o HWND do CPM Strike. `SendInput` com coords absolutas corretas (verificadas via scan do pixel amarelo do botão TAMAM em `919,943` ≈ `921,947`) **não dispara nenhum callback**. Hermit (TCP 12000, PID 7872) continua sem conexão ESTABLISHED. Verificado via `netstat -ano -p TCP`.

### Hermit saudável, cliente que não tenta conectar

```
> python -c "import socket; s=socket.socket(); s.connect(('127.0.0.1',12000)); print('OK')"
OK
```

Hermit aceita e processa conexões TCP de clientes de teste. O problema é **100% no cliente que nunca inicia o `connect()`** — o click TAMAM nunca chega ao callback que abre o socket.

### Shield silencioso durante a tentativa

`sessions/exception_shield.log` após todos os attempts contém apenas as 10 ocorrências normais de `KERNELBASE.dll!0x164644` (debug prints em `RaiseException`) durante o startup. **Zero access-violations ou exceções novas durante os clicks**. O shield novo (com dedupe + context + pc_advance threshold=16) está instalado e funcional, mas nada pra reportar — o Scaleform sequer processa o click, muito menos entra em caminho que cause exceção.

### Thread snapshot do TheRaw.exe (sessão viva)

`scripts/d187_thread_snapshot.py <pid>` com `Backtracer.ACCURATE`:

```
Total threads: 36
Top PC locations:
   18  ntdll.dll!0x7b00c       <- NtWaitForMultipleObjects
    8  ntdll.dll!0x7978c       <- NtDelayExecution/NtWaitForSingleObject
    4  ntdll.dll!0x7b03c
    3  ntdll.dll!0x791fc
    1  win32u.dll!0x11bc       <- GetMessageW (message pump)
    1  amdvlk32.dll!0x109052   <- Vulkan driver worker
Threads w/ game code frames: (none captured by ACCURATE backtracer)
```

Com `Backtracer.FUZZY` o main thread (tid=1724) aparece em:
```
pc: 0x66f3207e  (d3d9.dll + 0x45207e)
bt: d3d9.dll+0x4501ad, d3d9.dll+0x23e3a, d3d9.dll+0x39e8a (loop),
    TheRaw.exe+0xbf95f, TheRaw.exe+0xb76cf, TheRaw.exe+0x16c76,
    TheRaw.exe+0x90f18, TheRaw.exe+0x9119d, TheRaw.exe+0x1c813c
```

Main thread está no render loop do DXVK (d3d9.dll via Vulkan em amdvlk32). CPU constante ~1.3 cores = renderização a 144+ FPS, não busy-wait patológico.

### Shield loop quente de sessões anteriores (contexto histórico)

No run de 20:06 (anterior ao `pc_advance`) o shield suprimiu 10.6M AVs em **`GameClient.dll!0xd796e`** em ~7k/s. Esse endereço está no `.text` normal mas cai **no meio de uma instrução** `mov dword ptr [esp+0x6c], 0x463b8000` (bytes `c7 44 24 6c 00 80 3b 46` em RVA 0xd7967..0xd796f). Isso é execução desalinhada via callback indireto — alguém pula para 0xd796e, executa `80 3b 46` (`cmp byte ptr [ebx], 0x46`) com `ebx` inválido, OS re-executa a mesma instrução (shield retornando true naive), loop. Nenhuma referência estática a 0x100d796e no binário (procurei LE `6e 79 0d 10` e também `6e 79 0d 00`): é callback indireto (vtable? jump computado?).

No run atual (`pc_advance` threshold=16) esse loop **não se manifestou** — mas o login também não funcionou. São problemas aparentemente independentes.

### Dados da run do autotest (`20261204-210321-e2e/harness.log`)

```
[Mem] PlayerMgr +0x20..0x48: +20=0x073EBFE8 ... +3C=0 +40=0 +44=0
[Mem] cand +34=0x07206688: pos=(0.0,0.0,82.9) useSock=40 tgt=0x4243CB2A mode=2348891648 (0x8BFF0000)
[Mem] BodyMgr=0x073E97B8: m_hObj=0x00000000 m_hModel=0x00000000 flags=0x0
[Mem] Inven=0 items | Police(char=0,wpn0=0) | Gangster(char=0,wpn0=0)
```

Todas as estruturas de estado in-game vazias — consistente com não ter chegado em-mundo. O autotest clicou F5 Basla às 21:04:02 e monitorou até 21:04:24, mas o estado interno nunca mudou.

## Hipóteses para a regressão

Em ordem decreasing de confiança:

1. **(Alta) O Scaleform login screen tem um "wait for something" bloqueado**: possivelmente aguarda uma resposta do ApexGuard stub que mudou de formato, ou um registro em `Interface/Flash/*.swf` esperado por `S2Launcher` ou pela SWF root. Durante a sessão atual, o stub (PID 23732) está vivo há 2h+ e seus 3 shared memory segments (`Local\ApexRing_`, `Local\ApexRing_D187`, `Local\ApexGuard_Ring0`) estão criados, mas talvez o layout bytes mudou sem perceber.

2. **(Alta) Alguma mudança nos commits recentes (profile backup 8860b08, ApexGuard stub 9115496, Frida shield 6b32b60 → 022cf96) alterou um side-effect do fluxo**: ex. `apexguard_stub.py` ou a ordem de startup em `launch_game.bat`. O autotest ignora esse launcher e spawna TheRaw direto — então bugs no `launch_game.bat` não explicam, mas bugs no `apexguard_stub.py` sim.

3. **(Media) As coords do botão TAMAM mudaram entre revisões do SWF**: a pasta `Interface/Flash/` foi atualizada; o botão TAMAM no SWF novo pode estar em `(757, 32)` (que o autotest usa depois para F5) em vez de `(614, 626)`. Mas isso só explica se AMBAS as runs do autotest antes do breakage usavam SWF antigo.

4. **(Baixa) Regressão de compatibilidade com DXVK/Scaleform**: DXVK 3.1.1 + Scaleform 4.x podem ter alguma incompatibilidade de input redirecting que não existia antes.

## Limitações da investigação

- **Desktop isolation (nota S1879)**: `SetForegroundWindow` da sessão Claude falha, impedindo validar manualmente qual coord acerta o botão. O truque Frida in-process confirma que a janela VAI pra foreground, mas cliques subsequentes (SendInput) ainda são descartados pelo Scaleform.
- **Sem autotest antigo para comparação direta**: as "Matriz 6/6 PASS" das notas anteriores foram em stacks diferentes; não existe baseline recente numerificável.
- **Não desmontei o callback do TAMAM no Scaleform**: o próximo passo seria encontrar o FSCommand ou Flash→C++ dispatch que o TAMAM dispara no SWF do login, achar a função C++ em GameClient.dll, e chamá-la diretamente via Frida — bypass completo da UI.

## Próximos passos possíveis

1. **Chamar o callback C++ do TAMAM via Frida**: encontrar na memória o handler de `LoginClick` ou `OnTamamPressed` (procurar strings turcas `GIRIS`, `TAMAM` nos XRefs, decompilar vizinhança). Uma vez achado, `new NativeFunction(addr, 'void', [...])` + invocar com `this` certo bypassa 100% a UI.
2. **Bisect dos commits recentes para achar a regressão exata**: `git bisect` entre o último commit que passou autotest 6/6 e `022cf96`. Rodar `d187_autotest.py e2e --no-restart-servers` em cada ponto.
3. **Comparar `apexguard_stub.py` atual vs. o que estava ativo na última run 6/6**: `git log scripts/apexguard_stub.py` + diff.
4. **Verificar Interface/Flash SWF changes**: `git log -- "targets/district-187/client-rebirth/Interface/Flash/"` para ver se algum SWF do login foi atualizado após a última 6/6.

## Ferramentas criadas (deixadas no repo)

- `scripts/d187_frida_click.py` — PostMessage WM_LBUTTONDOWN in-process
- `scripts/d187_frida_login.py` — Fluxo login completo (click + type + enter) via WM_
- `scripts/d187_frida_autoplay.py` — Força foreground in-process + SendMessage sincrono, varre 4 pares de coords
- `scripts/d187_frida_sendinput.py` — Mistura Frida foreground + Python SendInput (hardware)
- `scripts/d187_frida_health.py` — Enumera módulos carregados, backtrace FUZZY do main thread
- `scripts/d187_thread_snapshot.py` — Snapshot de todos os threads com PC + backtrace

Shield novo (`commit 022cf96`):
- `scripts/d187_launch_with_exception_shield.py` com dedupe exponencial por `(type, module!rva)` + context ao vivo (registradores + mem_addr + bytes da instrução) + pc_advance apenas após 16 repetições do mesmo signature (evita quebrar first-chance AVs legítimas).
