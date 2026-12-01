# D187 — English Localization + Startup Cleanup

**Data:** 2026-12-01  
**Status:** Applied (runtime, client-rebirth/ is gitignored)

---

## English Localization

### Como funciona

O jogo usa um banco de strings (`StringDatabase/TheRaw.Strdb00p`, formato SKDB binário) para toda a UI. As strings são referenciadas por chave no GFX ActionScript e substituídas em tempo de execução.

Chaves confirmadas no source (`source/english.Strdb00e`):
```
GlobalUI_strGameLobby   = Game Lobby    (← substitui "Oyun Lobisi")
GlobalUI_strWattingRoom = Waiting Room  (← substitui "Bekleme Odası")
GAME_WAITING            = Waiting for other players
GAME_BOMB_PLANT         = Arm
...e 3490 linhas adicionais
```

### Mudança Aplicada

```
StringDatabase/TheRaw.Strdb00p  ← substituído por English/TheRaw.Strdb00p
StringDatabase/TheRaw.Strdb00p.turkey-bak  ← backup da versão turca
```

Versões disponíveis:
- `English/TheRaw.Strdb00p` (314092 B) ← em uso
- `Turkey/TheRaw.Strdb00p` (303332 B) ← backup como `.turkey-bak`
- `Korea/TheRaw.Strdb00p` ← versão coreana (original)
- `Arabic/TheRaw.Strdb00p` ← versão árabe

### Como reverter para turco

```bash
cp StringDatabase/TheRaw.Strdb00p.turkey-bak StringDatabase/TheRaw.Strdb00p
```

---

## Startup Cleanup — Logos Transparentes

### Estrutura do Logo.gfx

`Interface/Flash/Logo.gfx` (CFX v9, 1401B → 3057B decomprimido) controla a animação de startup. Carrega 4 texturas DDS com fade in/out:

| Arquivo | Dimensão | Formato | Descrição |
|---------|----------|---------|-----------|
| Logo_I3.dds | 1024×256 | DXT5 | Banner/logo menor |
| Logo_I6.dds | 1024×1024 | DXT5 | Fundo principal do login |
| Logo_I9.dds | 256×256 | DXT5 | Logo pequeno |
| Logo_IC.dds | 512×256 | DXT5 | Banner médio |

### Mudança Aplicada

Todos os 4 DDS substituídos por versões DXT5 transparentes (mesmas dimensões). A animação roda mas exibe tela preta — startup aparece clean e rápido.

Backups salvos com extensão `.original-bak`.

### Arte Customizada (TODO)

Para adicionar arte personalizada à tela de login:
1. Criar imagem 1024×1024 pixels em formato DXT5 DDS
2. Substituir `Interface/Flash/Logo_I6.dds`
3. Para banner lateral: substituir `Logo_I3.dds` (1024×256)

Ferramentas para converter PNG → DDS DXT5:
- `texconv.exe` (DirectXTex): `texconv -f DXT5 imagem.png`
- GIMP + plugin DDS
- Python: biblioteca `imageio` + `dxt.py`

### Variável skipBool

O `Logo.gfx` tem uma variável `skipBool` e uma chamada `ExternalInterface.call("LogoSkip")`. Para skip instantâneo via código Python/Frida, injetar essa chamada logo após o processo iniciar.

---

## GFX UI — Strings Hardcoded (Pendente)

A maior parte das strings de UI vem do StrDB (troca acima resolve). Strings residuais hardcoded no `Menu.gfx` ActionScript (se houver) precisam de:
1. Decompressão do CFX (`zlib` a partir do offset 8)
2. Busca no bytecode AVM2/AS2
3. Patch binário ou decompilação via FFDec

FFDec não encontrado localmente — baixar de `https://github.com/jindrapetrik/jpexs-decompiler/releases` e executar com Java 21 disponível em `C:\Program Files\Eclipse Adoptium\jdk-21.0.13.9-hotspot`.
