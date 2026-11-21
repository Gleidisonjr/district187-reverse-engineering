# District 187 — Dedicated Server (`D187_ServerHost.exe`) — Complete Reference Guide

> **Data:** 2026-11-20
> **Alvo:** `targets/district-187/` (Motor LithTech Jupiter EX, `Engine_Server.dll` + `Game/GameServer.dll`)
> **Script principal:** `targets/district-187/server_host/d187_server_host.cpp`
> **Build:** `targets/district-187/server_host/build_server_host.bat`
> **Dependência de contexto:** `notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md`

---

## 1. Visão Geral

`D187_ServerHost.exe` (compilado como `TheRawServer.exe` por exigência de `GameServer.dll` em `0x10034B92`) é um servidor dedicado nativo do motor **LithTech Jupiter EX** para District 187: Sin Streets. Ele carrega diretamente `Engine_Server.dll` e `Game/GameServer.dll` sem passar pelo cliente `TheRaw.exe`, abre um socket UDP na porta 27888, hospeda um mapa `.World00p` e corre o loop autoritativo a 60 Hz.

O nome do executável **deve ser `TheRawServer.exe`** — `GameServer.dll` faz `strstr(GetModuleFileName(), "TheRawServer.exe")` em `0x10034B92` e rejeita conexões caso o nome seja diferente.

---

## 2. CLI — Flags Completas

```
TheRawServer.exe [--map <mapname>] [--port <port>] [--maxplayers <N>] [--mode <mode>] [--timeout <s>] [--world <full_path>]
```

| Flag | Padrão | Efeito |
|------|--------|--------|
| `--map <mapname>` | `Arrival` | Nome do mapa **sem caminho e sem extensão** (ex: `twoway`, `thebank`, `10025_Heaven`). O servidor constrói `Worlds\<mapname>.World00p` automaticamente. |
| `--port <port>` | `27888` | Porta UDP em que `Engine_Server.dll` escuta via `CUDPDriver::HostSession`. |
| `--maxplayers <N>` | `16` | Número máximo de conexões UDP simultâneas (válido: 2–32). Passado para `NetHost.m_dwMaxConnections`. |
| `--mode <mode>` | `tdm` | Modo de jogo: `tdm` (2), `bomb` / `demolition` (3), `elimination` / `practice` (6). Valores verificados no jump table `0x101394D8` de `GameClient.dll` (`SN_Info` payload[6]). |
| `--timeout <s>` | `0` | Encerra o servidor após `<s>` segundos (0 = roda até `Ctrl+C`). |
| `--world <path>` | — | Compatibilidade retroativa: especifica caminho completo do `.World00p` (ex: `Worlds\Arrival.World00p`). Supera `--map` quando presente. |

### Exemplos

```bat
rem Mapa padrão (Arrival), TDM, porta 27888
TheRawServer.exe

rem twoway, Bomb/Demolition, 8 jogadores
TheRawServer.exe --map twoway --mode bomb --maxplayers 8

rem 10025_Heaven, Elimination, porta alternativa
TheRawServer.exe --map 10025_Heaven --mode elimination --port 27900

rem oldtown, TDM, 2 minutos de timeout (para testes automatizados)
TheRawServer.exe --map oldtown --timeout 120
```

---

## 3. Mapas Disponíveis

Todos os 33 mapas na pasta `Game/Worlds/` do cliente. Use o nome exato (case-sensitive no Windows) como argumento `--map`.

| Stem (`--map`) | Arquivo |
|----------------|---------|
| `Arrival` | `Arrival.World00p` (padrão) |
| `aim_redline` | `aim_redline.World00p` |
| `awm_lego_2` | `awm_lego_2.World00p` |
| `DeadWood1` | `DeadWood1.World00p` |
| `Sky_Night_Stars` | `Sky_Night_Stars.World00p` |
| `10007_warload` | `10007_warload.World00p` |
| `10015_Paradise` | `10015_Paradise.World00p` |
| `10016_underworld` | `10016_underworld.World00p` |
| `10018_moonnight` | `10018_moonnight.World00p` |
| `10023_GrandBazar` | `10023_GrandBazar.World00p` |
| `10024_SandStorm` | `10024_SandStorm.World00p` |
| `10025_Heaven` | `10025_Heaven.World00p` |
| `10026_UnderGround` | `10026_UnderGround.World00p` |
| `10028_DeadCenter` | `10028_DeadCenter.World00p` |
| `10029_DummyHouse` | `10029_DummyHouse.World00p` |
| `10030_wolfandduck` | `10030_wolfandduck.World00p` |
| `10031_Hospital` | `10031_Hospital.World00p` |
| `10033_BlackOut` | `10033_BlackOut.World00p` |
| `10034_TheMetro` | `10034_TheMetro.World00p` |
| `10035_HeadHunting` | `10035_HeadHunting.World00p` |
| `10036_WhiteNight` | `10036_WhiteNight.World00p` |
| `10039_UnderSiege` | `10039_UnderSiege.World00p` |
| `10044_TwoWay_Round` | `10044_TwoWay_Round.World00p` |
| `Ghost_Ship` | `Ghost_Ship.World00p` |
| `ghostcity` | `ghostcity.World00p` |
| `huntinghill` | `huntinghill.World00p` |
| `Kill_Port` | `Kill_Port.World00p` |
| `lostland` | `lostland.World00p` |
| `oldtown` | `oldtown.World00p` |
| `oldtown_night` | `oldtown_night.World00p` |
| `thebank` | `thebank.World00p` |
| `twoway` | `twoway.World00p` |
| `twoway_night` | `twoway_night.World00p` |

Se `--map` receber um nome que não existe em disco, o servidor imprime o erro e sai com código 10 **antes** de carregar qualquer DLL.

---

## 4. Como Compilar

### Pré-requisitos
- **MSVC 2019 Build Tools (x86)** — instalado em `C:\Program Files (x86)\Microsoft Visual Studio\2019\BuildTools\`
- Nenhuma dependência externa além das DLLs do próprio jogo.

### Comando
```bat
cd targets\district-187\server_host
build_server_host.bat
```

O script chama `vcvars32.bat`, compila `d187_server_host.cpp` como `TheRawServer.exe` com `/O2 /EHsc` e copia o binário para `targets/district-187/client-rebirth/TheRawServer.exe`.

Saída esperada:
```
[*] Compilando TheRawServer.exe (x86 — nome exigido por GameServer.dll @ 0x10034B92)...
[+] TheRawServer.exe compilado e copiado para client-rebirth\TheRawServer.exe!
```

---

## 5. Sequência Completa de Inicialização

A ordem abaixo é **obrigatória** — `OnServerInitialized` consulta o socket UDP aberto por `HostGame` antes de `LoadBinaries`.

```
                 ┌─────────────────────────────────────┐
                 │         Engine_Server.dll            │
CreateServer ──> │  SetAppHandler → ParseCommandLine   │
                 │  AddResources (11 archives)          │
                 │  InitNetworking → GetServiceList     │
                 │  SelectService → HostGame (UDP 27888)│  <── DEVE vir antes de LoadBinaries!
                 │  SetGameInfo(&ServerGameOptions)     │
                 │  LoadBinaries (GameServer.dll)       │
                 │  StartWorld(Worlds\<map>.World00p)   │
                 │  Update(0) @ 60 Hz                  │
                 └─────────────────────────────────────┘
```

### Como hospedar uma partida com amigos (LAN / Internet)

**Passo 1 — Servidor Hermit (TCP 12000)**
```bat
python scripts/d187-mock-server.py
```
Mantém a sessão TCP do lobby. Deve estar rodando antes do cliente conectar.

**Passo 2 — Servidor Dedicado (UDP 27888)**
```bat
cd targets\district-187\client-rebirth
TheRawServer.exe --map twoway --mode tdm --maxplayers 8
```
Aguardar as linhas:
```
[+] HostGame(port=27888) -> OK
[+] LoadBinaries (GameServer.dll) -> OK
[+] StartWorld('Worlds\twoway.World00p') -> OK
[*] Entering server tick loop...
```

**Passo 3 — Cliente**
Iniciar `TheRaw.exe` (ou via `D187_Launcher.bat`), fazer login no Hermit, criar sala e clicar `F5 Başla`. O mock server envia `SN_HostConnect (0x420303)` com `ip:27888`, e `CMissionMgr::StartGameAsClient` conecta ao servidor dedicado.

---

## 6. Requisitos de Rede

| Protocolo | Porta | Direção | Uso |
|-----------|-------|---------|-----|
| **TCP** | **12000** | entrada | Servidor Hermit (login, lobby, sala) — `scripts/d187-mock-server.py` |
| **UDP** | **27888** | entrada | Servidor Dedicado LithTech (`TheRawServer.exe`) — combate 3D |
| UDP | 27888 | saída | O cliente envia pacotes LithTech ao servidor |

**Para LAN**: não requer configuração adicional; use o IP local do host (ex: `192.168.1.x`).

**Para Internet (port forwarding no roteador)**:
1. Abrir **UDP 27888** e **TCP 12000** no roteador para o IP local do servidor.
2. No `d187-mock-server.py`, trocar `SN_HostConnect` para enviar o IP público em vez de `127.0.0.1`.
3. Em `SN_ServerInfo (0x220101)`, atualizar o campo `ip[16]` (+0x0A) para o IP público.

---

## 7. Localização dos Arquivos

```
targets/district-187/
├── client-rebirth/
│   ├── TheRawServer.exe         ← binário compilado (cópia automática do build)
│   ├── Engine_Server.dll        ← motor LithTech EX (carregado pelo host)
│   ├── Game/
│   │   ├── GameServer.dll       ← lógica de jogo server-side
│   │   └── Worlds/              ← 33 mapas .World00p
│   └── Default.archcfg          ← monta archives Res00/ResDt na engine
└── server_host/
    ├── d187_server_host.cpp     ← código-fonte do servidor host
    └── build_server_host.bat    ← script de compilação MSVC x86
```

Log de execução: `targets/district-187/client-rebirth/../traffic/server_host.log`
(o servidor tenta abrir `..\\traffic\\server_host.log` relativo ao cwd; falha silenciosamente se a pasta não existir, mas continua a logar em stdout.)

---

## 8. Troubleshooting

### `[-] Map file not found: ...\Worlds\<name>.World00p` (exit code 10)
- O stem passado em `--map` não corresponde exatamente a nenhum arquivo em `Game/Worlds/`.
- Nomes são case-sensitive: `Arrival` funciona, `arrival` não.
- Use a tabela da seção 3 para o nome correto.

### `[-] Failed to load Engine_Server.dll`
- Certifique-se de que `TheRawServer.exe` está em `targets/district-187/client-rebirth/`.
- `Engine_Server.dll` deve estar no mesmo diretório do executável.

### `[-] LoadBinaries (GameServer.dll) -> FAIL`
- `Game/GameServer.dll` não encontrado ou falha de CRC.
- `GameServer.dll` em `0x10034B85` chama `GetModuleFileNameA` e verifica se `strstr` encontra `"TheRawServer.exe"` no caminho.
- Se o executável tiver outro nome, renomeie para `TheRawServer.exe`.

### `The file is corrupted. ErrorCode : 02`
- `GameServer.dll` comparou o CRC32 de `Game/GameClient.dll` enviado pelo cliente com o CRC local.
- Garantir que o `Game/GameClient.dll` no servidor é a mesma versão que o cliente usa.

### `HostGame(port=27888) -> FAIL`
- Porta já ocupada por outro processo (ex: `d187_dedicated_gateway.py` rodando na 27888).
- Use `--port 27900` ou encerre o processo concorrente.
- `WSAGetLastError` é impresso na mesma linha para diagnóstico.

### Servidor sobe mas cliente fica em tela de loading
- Validar que `SN_HostConnect (0x420303)` no mock server envia o IP e porta corretos.
- Verificar se `LTGUID` `{DF560590-D918-4A51-9CB1-38EBBE3879AD}` está idêntico entre cliente e servidor.
- Checar log `server_host.log` pela linha `[*] Active UDP Clients: 1` indicando que o cliente conectou.

### `S2-320` ou `R6025 — pure virtual function call`
- Ver `notes/d187-apexguard-s2-320-dx-proxy.md`: `D3DX9_43.dll` proxy é exigida por `ApexGuard.dll`.
- Garantir que `targets/district-187/client-rebirth/D3DX9_43.dll` (119.864 bytes) está presente.

---

## 9. Implementação Técnica das Mudanças (2026-11-20)

### Mudanças em `d187_server_host.cpp`

1. **`GameMode` enum** (linha ~19): valores `2/3/6` verificados contra o jump table `0x101394D8` em `GameClient.dll` para `SN_Info` payload[6].

2. **Parsing de CLI em `main()`**: adicionados `--map`, `--maxplayers`, `--mode`. O argumento `--world` mantido para compatibilidade retroativa. Lógica de construção do caminho: `snprintf(worldBuf, ..., "Worlds\\%s.World00p", mapName)`.

3. **Validação do mapa antes de qualquer DLL**: `GetFileAttributesA()` com caminho resolvido via `GetModuleFileNameA()`. Sai com código 10 e mensagem diagnóstica clara se o arquivo não existe.

4. **`NetHost.m_dwMaxConnections`**: substituído literal `16` pela variável `maxPlayers`.

5. **`ServerGameOptions.fieldA8`**: recebe o valor do enum `gameMode` (`2/3/6`), passado ao motor via `SetGameInfo`.

Nenhuma estrutura ou sequência de inicialização foi alterada.
