# D187 — Pipeline Visual Moderno com ReShade 6.8.0 sobre DXVK Vulkan

**Autor:** Agent D · **Data:** 2026-11-30 · **Fase:** 19

## 1. Contexto

District 187 (`TheRaw.exe`) renderiza em **Direct3D 9** nativo, mas o
cliente usa um `d3d9.dll` do **DXVK v3.1.1** que traduz D3D9 → Vulkan
para a AMD RX 9060 XT. O pipeline atual sofre de:

| Problema                | Causa                                     |
|-------------------------|-------------------------------------------|
| Serrilhado agressivo    | MSAA 2x é o único AA exposto pelo D3D9    |
| Imagem "mole"           | Upscale do DXVK sem sharpening pós-filtro |
| Banding em céus/fumaça  | Back-buffer A8R8G8B8 sem dithering        |
| Highlights estourados   | Sem tone mapping — brilho queima no HDR do monitor |

## 2. Arquitetura escolhida

ReShade 6.8.0 injetada **como Vulkan layer**, não como wrapper D3D9:

```
TheRaw.exe (D3D9)
   -> client-rebirth/d3d9.dll    (DXVK 3.1.1)
   -> Vulkan 1.3                 (driver AMD)
   -> [VK_LAYER_reshade]         (ReShade 6.8.0)
   -> swapchain → monitor
```

**Por que não wrapper D3D9?** Porque o slot `d3d9.dll` já está ocupado
pelo DXVK; trocar por `ReShade64.dll` quebraria a tradução para Vulkan.
A camada Vulkan é oficialmente suportada desde a ReShade 4.5 e é o
caminho recomendado pela comunidade DXVK.

Ativação via `ReShade_Env.bat`:

```bat
set VK_LAYER_PATH=%RESHADE_DIR%
set VK_INSTANCE_LAYERS=VK_LAYER_reshade
```

## 3. Entregáveis

| Caminho | Função |
|---|---|
| `scripts/d187_install_reshade.py` | Baixa ReShade 6.8.0 (3.88 MB oficial) + repo de shaders; monta `ReShade/` no cliente; valida SHA-256 |
| `client-rebirth/ReShade/presets/competitive.ini` | SMAA High + CAS leve (0.35) — alvo < 0.7 ms |
| `client-rebirth/ReShade/presets/cinematic.ini` | SMAA + Tonemap ACES + Clarity + CAS + Deband — alvo < 2 ms |
| `client-rebirth/ReShade/ReShade.ini` | Config global gerada pelo script (paths + hotkeys) |
| `client-rebirth/ReShade/ReShade_Env.bat` | Exporta `VK_INSTANCE_LAYERS=VK_LAYER_reshade` antes do launcher |

## 4. Presets

### competitive.ini (padrão ao instalar)
- **SMAA** (`EdgeDetectionType=0 Luma`, threshold 0.10, 32 steps)
- **CAS** (`Contrast=0.35 Sharpening=0.40`)
- **Proibido ligar:** tonemap/clarity/deband (mudam contraste/cor,
  dão vantagem contra adversário visível em sombra).

### cinematic.ini (streaming / replay HLTV)
- **SMAA** mais agressiva (threshold 0.08, 48 steps)
- **Tonemap** Reinhard modificado + exposure +0.05 + saturation +0.08
- **Clarity** radius 3, strength 0.40 (micro-contraste localizado)
- **CAS** stronger (`0.55`)
- **Deband** 2 iterações + grain 0.006 (banda em fumaça/céu some)

## 5. Teclas no jogo

| Tecla | Ação |
|-------|------|
| `Home` | Abre/fecha overlay ImGui do ReShade |
| `F5`   | Próximo preset (competitive ↔ cinematic) |
| `F7`   | Liga/desliga TODOS os efeitos |
| `F10`  | Screenshot → `ReShade/screenshots/` |

`InputProcessing=2` passa cliques do ReShade para o jogo apenas quando
o overlay está fechado — não quebra mira nem inventário.

## 6. Compatibilidade ReShade + DXVK em 2026

Confirmado via `reshade.me` e guia `martysmods.com`:

- ReShade **suporta Vulkan** como backend de primeira classe (6.8.0).
- O DXVK expõe uma instância Vulkan padrão onde layers externas podem
  rodar sem patch. Nenhuma alteração em `dxvk.conf` é necessária do
  nosso lado (responsabilidade do Agent A).
- **Não substituir o `d3d9.dll`** do cliente — ele é DXVK.
- **Não** instalar o ReShade pelo setup gráfico apontando para
  `TheRaw.exe` no modo D3D9: isso sobrescreve o DXVK. Usar sempre o
  modo Vulkan, que só coloca arquivos auxiliares + layer.

## 7. Download oficial

```
URL     : https://reshade.me/downloads/ReShade_Setup_6.8.0.exe
Tamanho : 4.075.064 bytes  (3.88 MB)
Modified: 2026-08-02
HTTP    : 200 OK (Cloudflare, cf-cache HIT)
```

Validação no script via `HEAD` request antes do download e checagem
de tamanho + SHA-256 impresso no log.

Fallback manual (se o script falhar por firewall):

```powershell
Invoke-WebRequest `
  -Uri 'https://reshade.me/downloads/ReShade_Setup_6.8.0.exe' `
  -OutFile 'targets\district-187\data\.reshade_cache\ReShade_Setup_6.8.0.exe'
```

Shaders oficiais (`crosire/reshade-shaders`, branch `slim`):

```
https://codeload.github.com/crosire/reshade-shaders/zip/refs/heads/slim
```

Inclui SMAA.fx, CAS.fx, Tonemap.fx, Clarity.fx, Deband.fx, LumaSharpen,
FXAA, ReShade.fxh — tudo o que os dois presets consomem.

## 8. Próximas fases sugeridas

1. Benchmark no `thebank.World00p` comparando MSAA 2x nativo vs
   SMAA ReShade em 1080p/1440p.
2. Adicionar preset `streamer.ini` (SMAA + CAS + leve vignette).
3. Integrar o toggle de preset ao painel web (`d187_web_panel.py`),
   escrevendo em `ReShade.ini` → `PresetPath`.
