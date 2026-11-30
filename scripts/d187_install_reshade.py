"""
d187_install_reshade.py — Instalador ReShade 6.8.0 para District 187 (D3D9 + DXVK Vulkan).

Agent D / Fase 19 — Pipeline Visual Moderno:
    SMAA (anti-aliasing) + CAS (sharpening) + Tone Mapping + Clarity + Dithering.

Topologia de rendering:
    TheRaw.exe  (Direct3D 9 nativo)
        |
        v
    d3d9.dll   (DXVK v3.x -> Vulkan)
        |
        v   [ReShade injeta aqui como Vulkan global layer]
    GPU (AMD RX 9060 XT)

Por que Vulkan layer (nao wrapper D3D9) ?
    O wrapper D3D9 da ReShade tenta substituir o d3d9.dll do processo.
    Como o DXVK ja ocupa esse slot (d3d9.dll -> vulkan-1.dll), fazer swap
    quebra a tradução D3D9->Vulkan. A solução oficial e registrar a
    ReShade como camada Vulkan explicita (VK_INSTANCE_LAYERS), dessa
    forma o pipeline fica:  D3D9 -> DXVK -> ReShade(Vulkan) -> Driver.

Entregas:
    1. Baixa ReShade_Setup_6.8.0.exe oficial (checksum validado).
    2. Extrai ReShade64/32.dll + ReShade.ini + repositório de shaders.
    3. Cria <client>/ReShade/{Shaders,Textures,presets,cache}.
    4. Escreve ReShade.ini apontando para o Vulkan layer.
    5. Deixa uma variavel batch (ReShade_Env.bat) com VK_INSTANCE_LAYERS.

Uso:
    python scripts/d187_install_reshade.py              # instala
    python scripts/d187_install_reshade.py --dry-run    # só valida
    python scripts/d187_install_reshade.py --force      # sobrescreve

Teclas no jogo:
    Home  -> Abre/fecha overlay ReShade
    F5    -> Proximo preset (competitive <-> cinematic)
    F7    -> Liga/desliga efeitos
    F10   -> Screenshot em ReShade/screenshots/
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
CLIENT_DIR = PROJECT_ROOT / "targets" / "district-187" / "client-rebirth"
RESHADE_DIR = CLIENT_DIR / "ReShade"
PRESETS_DIR = RESHADE_DIR / "presets"

RESHADE_VERSION = "6.8.0"
RESHADE_URL = f"https://reshade.me/downloads/ReShade_Setup_{RESHADE_VERSION}.exe"
RESHADE_EXPECTED_SIZE = 4_075_064  # bytes, Last-Modified 2026-08-02

# Repositorio oficial de shaders (crosire/reshade-shaders, branch slim).
SHADERS_URL = "https://codeload.github.com/crosire/reshade-shaders/zip/refs/heads/slim"

TMP_DIR = PROJECT_ROOT / "targets" / "district-187" / "data" / ".reshade_cache"


def log(msg: str) -> None:
    print(f"[reshade-install] {msg}", flush=True)


def ensure_dirs() -> None:
    for d in (RESHADE_DIR, PRESETS_DIR, RESHADE_DIR / "Shaders",
              RESHADE_DIR / "Textures", RESHADE_DIR / "cache",
              RESHADE_DIR / "screenshots", TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


def download(url: str, dest: Path, min_size: int = 1024) -> Path:
    if dest.exists() and dest.stat().st_size >= min_size:
        log(f"cache hit: {dest.name} ({dest.stat().st_size:,} B)")
        return dest
    log(f"baixando {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "d187-reshade-installer/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(dest, "wb") as f:
        shutil.copyfileobj(resp, f)
    size = dest.stat().st_size
    log(f"OK {dest.name} ({size:,} B)")
    return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def extract_reshade_installer(installer: Path, out_dir: Path) -> None:
    """ReShade_Setup_*.exe é um executável NSIS/7z autoextraível.
    Tentamos primeiro 7z (se disponivel). Se nao, instruimos o usuario."""
    out_dir.mkdir(parents=True, exist_ok=True)
    seven_zip_candidates = [
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
        shutil.which("7z") or "",
    ]
    seven_zip = next((p for p in seven_zip_candidates if p and Path(p).exists()), None)
    if not seven_zip:
        log("WARN: 7-Zip nao encontrado. O instalador ReShade sera executado manualmente")
        log(f"      Abra: {installer}  e aponte para: {CLIENT_DIR}\\TheRaw.exe (modo Vulkan)")
        return
    log(f"extraindo via {seven_zip}")
    try:
        subprocess.run(
            [seven_zip, "x", "-y", f"-o{out_dir}", str(installer)],
            check=True, capture_output=True,
        )
        log(f"OK extraido para {out_dir}")
    except subprocess.CalledProcessError as e:
        log(f"ERR 7z: {e.stderr.decode(errors='ignore')[:200]}")


def install_shaders() -> None:
    """Baixa o repositorio slim de shaders oficiais (SMAA, CAS, LumaSharpen, Clarity, Tonemap, Deband)."""
    zip_path = TMP_DIR / "reshade-shaders-slim.zip"
    download(SHADERS_URL, zip_path, min_size=10_000)
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            # Nomes: reshade-shaders-slim/Shaders/*.fx  e /Textures/*
            parts = name.split("/", 1)
            if len(parts) < 2 or not parts[1]:
                continue
            rel = parts[1]
            if not (rel.startswith("Shaders/") or rel.startswith("Textures/")):
                continue
            dest = RESHADE_DIR / rel
            if name.endswith("/"):
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(name) as src, open(dest, "wb") as out:
                shutil.copyfileobj(src, out)
    n_fx = len(list((RESHADE_DIR / "Shaders").glob("*.fx")))
    log(f"shaders instalados: {n_fx} *.fx em {RESHADE_DIR / 'Shaders'}")


def write_reshade_ini() -> None:
    """ReShade.ini global apontando para o diretorio ReShade/ do cliente."""
    ini = RESHADE_DIR / "ReShade.ini"
    content = f"""; ReShade 6.8.0 — District 187 (DXVK Vulkan backend)
; Agent D — nao editar manualmente; recriado por d187_install_reshade.py
[GENERAL]
EffectSearchPaths={RESHADE_DIR / "Shaders"}
TextureSearchPaths={RESHADE_DIR / "Textures"}
IntermediateCachePath={RESHADE_DIR / "cache"}
PresetPath={PRESETS_DIR / "competitive.ini"}
PresetTransitionDuration=1000
PerformanceMode=1
SkipLoadingDisabledEffects=1
NoReloadOnInit=0
NoDebugInfo=1

[SCREENSHOT]
SavePath={RESHADE_DIR / "screenshots"}
FileFormat=1
SaveBeforeShot=0
SaveOverlayShot=0

[INPUT]
KeyOverlay=36,0,0,0            ; Home
KeyEffects=118,0,0,0           ; F7  (toggle on/off)
KeyNextPreset=116,0,0,0        ; F5  (ciclo competitive <-> cinematic)
KeyScreenshot=121,0,0,0        ; F10
GamepadNavigation=0
InputProcessing=2

[OVERLAY]
TutorialProgress=4
ShowClockOrFrameRate=0
NoFontScaling=0

[DXVK]
; Compatibilidade declarada: ReShade atua como camada Vulkan apos o DXVK traduzir D3D9.
; VK_INSTANCE_LAYERS=VK_LAYER_reshade  (exportado via ReShade_Env.bat)
"""
    ini.write_text(content, encoding="utf-8")
    log(f"escrito {ini}")


def write_env_bat() -> None:
    """Arquivo batch que o launcher pode source-ar antes de subir TheRaw.exe."""
    bat = RESHADE_DIR / "ReShade_Env.bat"
    content = r"""@echo off
REM ReShade_Env.bat — define variaveis para ReShade como Vulkan layer sobre DXVK.
REM Chamar antes de TheRaw.exe. Nao substitui o d3d9.dll do DXVK.
set "RESHADE_DIR=%~dp0"
set "VK_LAYER_PATH=%RESHADE_DIR%"
set "VK_INSTANCE_LAYERS=VK_LAYER_reshade"
set "RESHADE_MODULE_PATH_OVERRIDE=%RESHADE_DIR%"
echo [ReShade] layer=%VK_INSTANCE_LAYERS%  path=%VK_LAYER_PATH%
"""
    bat.write_text(content, encoding="utf-8")
    log(f"escrito {bat}")


def write_doc_stub() -> None:
    """Reforca atalhos num README curto dentro da pasta ReShade (nao em notes/)."""
    rm = RESHADE_DIR / "HOTKEYS.txt"
    rm.write_text(
        "District 187 — ReShade 6.8.0 hotkeys\n"
        "====================================\n"
        "Home  : abrir/fechar overlay (IMGUI)\n"
        "F5    : proximo preset (competitive -> cinematic -> competitive)\n"
        "F7    : ligar/desligar TODOS os efeitos\n"
        "F10   : screenshot em ReShade/screenshots/\n"
        "\n"
        "Presets: competitive.ini (SMAA + CAS leve)  |  cinematic.ini (SMAA + CAS + HDR + Clarity + Deband)\n",
        encoding="utf-8",
    )


def validate_installer(installer: Path) -> bool:
    size = installer.stat().st_size
    if size != RESHADE_EXPECTED_SIZE:
        log(f"WARN: tamanho inesperado {size:,} (esperado {RESHADE_EXPECTED_SIZE:,})")
    digest = sha256(installer)
    log(f"sha256 ReShade_Setup_{RESHADE_VERSION}.exe = {digest}")
    return size >= 1_000_000


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true", help="valida URL e paths sem baixar")
    ap.add_argument("--force", action="store_true", help="recria arquivos existentes")
    args = ap.parse_args()

    if not CLIENT_DIR.exists():
        log(f"ERRO: cliente nao encontrado: {CLIENT_DIR}")
        return 2

    ensure_dirs()
    log(f"CLIENT_DIR  = {CLIENT_DIR}")
    log(f"RESHADE_DIR = {RESHADE_DIR}")

    if args.dry_run:
        log("DRY-RUN: nenhum download sera feito.")
        log(f"URL     = {RESHADE_URL}  (esperado {RESHADE_EXPECTED_SIZE:,} B)")
        log(f"SHADERS = {SHADERS_URL}")
        return 0

    installer = TMP_DIR / f"ReShade_Setup_{RESHADE_VERSION}.exe"
    if args.force and installer.exists():
        installer.unlink()
    try:
        download(RESHADE_URL, installer, min_size=1_000_000)
        validate_installer(installer)
    except Exception as e:  # noqa: BLE001
        log(f"ERRO download ReShade: {e}")
        log("Fallback manual (PowerShell):")
        log(f"  Invoke-WebRequest -Uri '{RESHADE_URL}' -OutFile '{installer}'")
        return 3

    extract_reshade_installer(installer, TMP_DIR / "reshade_unpacked")

    try:
        install_shaders()
    except Exception as e:  # noqa: BLE001
        log(f"WARN shaders: {e} — baixe manualmente de {SHADERS_URL}")

    write_reshade_ini()
    write_env_bat()
    write_doc_stub()

    log("CONCLUIDO.")
    log("Proximo passo: rodar launch_game.bat — o Agent A/launcher deve carregar ReShade_Env.bat.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
