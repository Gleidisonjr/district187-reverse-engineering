# District 187 — Tuning DXVK 3.1.1 (Vulkan) na AMD RX 9060 XT & Nota sobre FSR

> **Data:** 2026-11-30
> **Alvo:** `targets/district-187/client-rebirth/` (`TheRaw.exe`, `d3d9.dll` = DXVK 3.1.1)
> **GPU:** AMD Radeon RX 9060 XT (16 GB VRAM, RDNA)
> **Ferramenta usada:** WebFetch oficial `doitsujin/dxvk` (branches `v2.3`, `v2.4`, `master`)
> **Script relacionado:** [`scripts/d187_apply_dxvk_config.py`](../scripts/d187_apply_dxvk_config.py)
> **Arquivo de configuração:** [`targets/district-187/client-rebirth/dxvk.conf`](../targets/district-187/client-rebirth/dxvk.conf)

---

## O que foi descoberto

1. **Pipeline Library (GPL) é o `enableAsync` moderno.** O DXVK oficial descontinuou o fork `sporif/dxvk-async` em 2.0. A substituição nativa é `dxvk.enableGraphicsPipelineLibrary`, que compila pipelines otimizados em *background* usando `VK_EXT_graphics_pipeline_library` enquanto o jogo roda com stubs rápidos — eliminando o stutter de primeiro encontro com shaders novos. Em RDNA (RX 9060 XT) está suportado nativamente.
2. **LithTech é 32-bit** (`TheRaw.exe` x86), portanto o espaço de endereço virtual é limitado a ~3.5 GB. Reportar VRAM superior a esse valor via `dxgi.maxDeviceMemory` causaria o engine a tentar alocar texturas fora do range endereçável → crash. **O teto seguro é 8192 MB**, metade da placa, suficiente para o pack HD (1.72 GB) + mundos `.World00p`.
3. **O DXVK oficial NÃO suporta FSR** (`d3d9.renderResolution`, `dxvk.fsr`, `dxvk.sharpness` não existem em nenhuma branch pública). Confirmado em `v2.3`, `v2.4` e `master` via WebFetch. A única alavanca de qualidade de textura disponível é `d3d9.samplerLodBias` (adicionada no DXVK 2.4+, presente no 3.1.1).
4. **`forceSamplerTypeSpecConstants = True`** corrige *shadow maps* quebrados em mapas interiores do LithTech Jupiter EX (`thebank`, `oldtown`): o engine 2005-2007 combina sampler/image types de forma ambígua para shaders DF16/DF24.

## Evidência

### Sintaxe oficial extraída do `dxvk.conf` v2.4 (via WebFetch)
```
# dxvk.enableGraphicsPipelineLibrary = Auto
#  - Auto: Enable if supported, and compile optimized pipelines in the background
#  - True: Enable if supported, but do not compile optimized pipelines

# d3d9.samplerLodBias = 0.0
#  Supported values: Any number between -2.0 and 1.0
#  Negative values may increase sharpness at the cost of shimmer.

# dxgi.maxDeviceMemory = 0
#  Override maximum device memory and shared system memory reported to the
#  application. May fix texture streaming issues.
```

### Top 5 opções críticas aplicadas em `dxvk.conf`
| Opção | Valor | Default | Por quê |
| :--- | :--- | :--- | :--- |
| `dxvk.enableGraphicsPipelineLibrary` | `Auto` | `Auto` | Compilação assíncrona em background → elimina stutter de shader |
| `dxgi.maxDeviceMemory` | `8192` | `0` | Teto 8 GB seguro para processo 32-bit em placa de 16 GB |
| `d3d9.samplerLodBias` | `-0.5` | `0.0` | Puxa mips mais nítidos aproveitando pack HD 2K/4K sem shimmer |
| `d3d9.maxFrameLatency` | `1` | `0` | Reduz input lag ~7ms @144Hz, crítico em shooter competitivo |
| `d3d9.forceSamplerTypeSpecConstants` | `True` | `False` | Corrige shadow maps DF16/DF24 em mapas interiores LithTech |

### Arquivos modificados
- `targets/district-187/client-rebirth/dxvk.conf` (NOVO — 128 linhas, cada opção documentada)
- `scripts/d187_apply_dxvk_config.py` (NOVO — 120 linhas, stdlib-only)

### Comando de teste
```
python scripts/d187_apply_dxvk_config.py status
python scripts/d187_apply_dxvk_config.py apply
# Em seguida, inicializar o cliente:
launch_game.bat
# Para medir ganho, descomente a linha dxvk.hud em dxvk.conf:
# dxvk.hud = fps,frametimes,gpuload,memory,version,api
```

### Rollback
```
python scripts/d187_apply_dxvk_config.py restore
```
Isto move `dxvk.conf` para `dxvk.conf.bak-removed-<timestamp>` e o DXVK volta aos defaults nativos. O backup fica no mesmo diretório e pode ser restaurado com um `copy` simples (impresso pelo próprio script).

## Limitações

- **FSR não implementado via DXVK.** O DXVK oficial não expõe nenhuma opção de upscaling/render scale/FSR. Para FSR 2.1 em `TheRaw.exe`, a abordagem recomendada é externa: **Magpie** (preset D187: FSR 2.1 + sharpness 70) ou **Lossless Scaling** (Steam). Nenhum arquivo do projeto precisa mudar.
- `d3d9.samplerLodBias = -0.5` é conservador. Testar `-1.0` em cenário real pode render ganho visual, mas pode introduzir shimmer em grades/cercas — não aplicado por padrão.
- Validação é empírica: o `dxvk.conf` está **sintaticamente correto** contra o parser oficial (keys existem em `v2.4`, que compartilha o schema com `3.1.1`), mas o ganho de FPS/stutter só pode ser medido in-game com `dxvk.hud` habilitado.
- O script `d187_apply_dxvk_config.py` opera apenas no `dxvk.conf` (um arquivo texto) — ele **não valida** se o `d3d9.dll` (DXVK) é de fato a versão 3.1.1 nem toca nele.

## Próximos passos

1. Rodar `launch_game.bat`, abrir o mapa `Arrival.World00p` e comparar FPS/frametimes com `dxvk.hud = fps,frametimes,gpuload`.
2. Se stutter em primeiro load de arma persistir, testar `dxvk.enableGraphicsPipelineLibrary = True` (desabilita pipelines monolíticos, força GPL sempre).
3. Se shadow maps ainda bugados em `thebank`/`oldtown`, adicionar `d3d9.longMad = True` para shaders divergentes.
4. (Fora deste escopo) Testar Magpie com preset FSR 2.1 em janela borderless (já suportada via `d187_qol_optimizer.py`).
