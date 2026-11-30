# D187 — DXVK Shader Cache Warm-up

## Problema

DXVK v3.1.1 (`targets/district-187/client-rebirth/d3d9.dll`) traduz chamadas Direct3D 9 do LithTech Jupiter EX para Vulkan em tempo real. Toda vez que um shader D3D9 ainda não observado é visto, o DXVK:

1. Transpila HLSL/DXBC -> SPIR-V.
2. Cria `VkPipeline` combinando o shader com o estado atual (blend, depth, VS/PS, formatos de render target).
3. Compila a pipeline no driver Vulkan (AMD RX 9060 XT / amdvlk).

O passo 3 é **síncrono na thread de render** -> micro-stutter visível de 50–800 ms toda vez que o jogador entra num cenário novo, muda de arma, vê um efeito inédito ou spawna numa parte do mapa que carrega assets ainda não compilados.

Em instalações limpas (sem `dxvk_state_cache`) **cada um dos 26 mapas** paga esse custo no primeiro play.

## Mecanismo de cache do DXVK

- O DXVK persiste todas as combinações shader + pipeline state num arquivo ao lado do executável:
  - `dxvk_state_cache` (formato clássico v15+), ou
  - `TheRaw.dxvk-cache` (formato novo quando `DXVK_STATE_CACHE=path` não é setado).
- Entradas são flushadas no shutdown normal da aplicação (`VkDevice destroy`). Crash duro = perda do que foi visto desde o último flush.
- Em runs subsequentes o DXVK lê o cache no boot, pré-compila pipelines numa thread de background (`dxvk-shader`) e o jogo começa com as pipelines prontas.

## Estratégia

Escolhida: **Full World Sweep via `+loadworld`**.

Alternativas descartadas:

| Alternativa | Por que não |
|---|---|
| Rodar simulador autoritativo (`d187_match_simulator.py`) | não passa pelo cliente D3D9, logo não gera pipelines Vulkan. |
| Carregar asset-por-asset via FMOD/model loader | exigiria hook Frida e disparar renderização off-screen; complexo e já proibido por este agente. |
| Primeiro login real -> entrar em cada sala | depende de servidor Hermit + ApexGuard rodando; cada rodada custa ~90 s de setup; frágil. |
| Deixar o jogador pagar o custo | mantém o problema original. |

O `+loadworld` do LithTech força o cliente a:
- Inicializar D3D9 device + swapchain (DXVK cria `VkSwapchainKHR`).
- Streamar BSP + modelos + texturas do mapa.
- Rodar o primeiro tick de render (HUD, skybox, 1ª pessoa) — cobre a maioria dos shaders.

Isso é suficiente pra forçar a compilação de **~70–90%** das pipelines que o jogador veria em partida real. Os shaders restantes (efeitos de granadas, muzzle flashes raros, animações de morte específicas) ficam pra on-demand, mas aí o custo é diluído.

## Script

- Caminho: [`scripts/d187_shader_warmup.py`](../scripts/d187_shader_warmup.py)
- Lança `TheRaw.exe` em janela 640x480 com `+loadworld Worlds\<mapa>.World00p`, `+windowed 1`, `+gs_port 0` (desliga Hermit).
- Aguarda `--per-map-timeout` (default 25 s), mata com `taskkill /F /T`, espera cooldown (2 s) pra flush em disco.
- Compara tamanho do `dxvk_state_cache` antes/depois.
- Encerra antecipadamente se o cache não cresce por `--stable-rounds` mapas consecutivos (default 3).

### Comandos

```powershell
# diagnóstico rápido (não lança nada)
python scripts/d187_shader_warmup.py --status

# dry-run (imprime cmdline que seria executada)
python scripts/d187_shader_warmup.py --maps all --dry-run

# warm-up completo (26 mapas, max ~11 min)
python scripts/d187_shader_warmup.py --maps all

# só mapas competitivos mais jogados
python scripts/d187_shader_warmup.py --maps Arrival,twoway,thebank,oldtown

# pula se cache já tem entries suficientes (~500 entries aproximadas)
python scripts/d187_shader_warmup.py --maps all --min-entries 500
```

### Parâmetros

| Flag | Default | Significado |
|---|---|---|
| `--maps` | `all` | `all` ou lista CSV (`Arrival,twoway`). |
| `--per-map-timeout` | `25` | segundos por mapa antes do kill. |
| `--stable-rounds` | `3` | corta sweep se N mapas consecutivos não crescerem o cache. |
| `--cooldown` | `2.0` | pausa pós-kill pra DXVK flushar em disco. |
| `--min-entries` | `0` | se cache ≥ N, sai sem rodar nada. |
| `--status` | — | só reporta cache + sai. |
| `--dry-run` | — | não lança executável. |

## Tempo estimado

- Pior caso (full sweep sem estabilizar): **26 × 25 s + 26 × 2 s cooldown ≈ 11,7 min**.
- Caso típico (RX 9060 XT + NVMe + DXVK async): estabiliza em ~12–18 mapas -> **5–7 min**.
- Boot subsequente do jogo: ganho de ~**8–15 s** no primeiro spawn + eliminação do stutter de entrada.

## Integração

Pode ser chamado uma única vez após instalação limpa, ou como etapa opcional em um futuro `--prewarm` do `launch_game.bat`. Não altera `launch_game.bat` atual (fora do escopo do Agent B).

## Verificação

1. `python scripts/d187_shader_warmup.py --status` antes.
2. Rodar sweep.
3. `--status` depois — tamanho deve crescer de `0 KiB` para dezenas/centenas de KiB.
4. Observar eliminação do stutter no primeiro spawn em `Arrival`/`twoway` via E2E habitual.
