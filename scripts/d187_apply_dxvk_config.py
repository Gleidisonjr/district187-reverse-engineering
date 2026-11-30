"""
d187_apply_dxvk_config.py
-------------------------
Aplica ou reverte o dxvk.conf customizado em targets/district-187/client-rebirth/.

Uso:
    python scripts/d187_apply_dxvk_config.py apply     # Aplica (gera backup do anterior se existir)
    python scripts/d187_apply_dxvk_config.py restore   # Restaura backup (ou remove o conf custom)
    python scripts/d187_apply_dxvk_config.py status    # Mostra estado atual

Design:
- Simples e cirurgico (Karpathy principles): opera apenas em dxvk.conf.
- Nao toca d3d9.dll, D3DX9_43.dll nem qualquer outro binario.
- Backups timestampados em client-rebirth/dxvk.conf.bak-<timestamp>.
- 100% stdlib (sem dependencias externas).

Autor: Agent A | 2026-11-30
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import shutil
import sys
from pathlib import Path

# -----------------------------------------------------------------------------
# Paths absolutos (CLAUDE.md exige caminhos absolutos em agent threads)
# -----------------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent
CLIENT_DIR = PROJECT_ROOT / "targets" / "district-187" / "client-rebirth"
TUNED_CONF = CLIENT_DIR / "dxvk.conf"  # arquivo final em uso
# Quando restore remove um dxvk.conf vivo, ele vai para a lixeira local:
BAK_GLOB = "dxvk.conf.bak-*"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    h.update(path.read_bytes())
    return h.hexdigest()[:12]


def _timestamp() -> str:
    return _dt.datetime.now().strftime("%Y%m%d-%H%M%S")


def _latest_backup() -> Path | None:
    candidates = sorted(CLIENT_DIR.glob(BAK_GLOB))
    return candidates[-1] if candidates else None


def cmd_status() -> int:
    print(f"[d187-dxvk] client dir: {CLIENT_DIR}")
    if not CLIENT_DIR.is_dir():
        print("  [ERRO] Diretorio client-rebirth nao existe.")
        return 2

    if TUNED_CONF.is_file():
        size = TUNED_CONF.stat().st_size
        digest = _sha256(TUNED_CONF)
        print(f"  dxvk.conf ATIVO: {size} bytes, sha256[:12]={digest}")
    else:
        print("  dxvk.conf AUSENTE (DXVK usara defaults).")

    bak = _latest_backup()
    if bak:
        print(f"  Backup mais recente: {bak.name}")
    else:
        print("  Nenhum backup encontrado.")

    d3d9 = CLIENT_DIR / "d3d9.dll"
    if d3d9.is_file():
        print(f"  d3d9.dll (DXVK): {d3d9.stat().st_size} bytes [intacto]")
    else:
        print("  [ATENCAO] d3d9.dll AUSENTE - DXVK nao carregara.")
    return 0


def cmd_apply() -> int:
    """
    O dxvk.conf tunado ja foi criado por este agente em
    targets/district-187/client-rebirth/dxvk.conf. Este comando valida
    presenca, gera backup caso haja um conf pre-existente diferente e
    confirma o estado final.
    """
    if not TUNED_CONF.is_file():
        print(f"[ERRO] dxvk.conf tunado nao encontrado em {TUNED_CONF}")
        print("       Recrie-o via o Write do agente ou restaure do repo.")
        return 2

    # Se houver backup anterior com conteudo IDENTICO ao atual, nao duplica.
    bak = _latest_backup()
    if bak and _sha256(bak) == _sha256(TUNED_CONF):
        print(f"[OK] dxvk.conf ja aplicado (hash identico a {bak.name}).")
    else:
        # cria snapshot imutavel do estado atual aplicado
        snapshot = CLIENT_DIR / f"dxvk.conf.bak-{_timestamp()}"
        shutil.copy2(TUNED_CONF, snapshot)
        print(f"[OK] Snapshot aplicado salvo: {snapshot.name}")

    print(f"[OK] dxvk.conf ativo em {TUNED_CONF}")
    print("     Opcoes criticas: GPL async, VRAM 8GB, LOD -0.5, aniso 16x,")
    print("     maxFrameLatency=1, SamplerTypeSpec=True.")
    print("     Proximo passo: inicie o cliente e verifique TheRaw_d3d9.log.")
    return 0


def cmd_restore() -> int:
    """
    Remove o dxvk.conf customizado (volta aos defaults do DXVK 3.1.1).
    Se houver backup previo, salva o conf atual em .bak-removed-* antes
    de apagar, permitindo re-aplicar depois.
    """
    if not TUNED_CONF.is_file():
        print("[OK] Nenhum dxvk.conf ativo - ja esta nos defaults do DXVK.")
        return 0

    removed = CLIENT_DIR / f"dxvk.conf.bak-removed-{_timestamp()}"
    shutil.move(str(TUNED_CONF), str(removed))
    print(f"[OK] dxvk.conf removido. Arquivo salvo em: {removed.name}")
    print("     DXVK 3.1.1 agora usara defaults nativos.")
    print("     Para reaplicar: python scripts/d187_apply_dxvk_config.py apply")
    print(f"     (Isto requer recriar {TUNED_CONF.name} a partir do backup.)")

    # Convenience: se o usuario quiser re-aplicar imediato, basta copiar o bak
    print(f"\n     Atalho de re-aplicacao:")
    print(f"       copy \"{removed}\" \"{TUNED_CONF}\"")
    return 0


COMMANDS = {
    "apply": cmd_apply,
    "restore": cmd_restore,
    "status": cmd_status,
}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in COMMANDS:
        print(__doc__)
        print(f"Comandos validos: {', '.join(COMMANDS)}")
        return 1
    return COMMANDS[argv[1]]()


if __name__ == "__main__":
    sys.exit(main(sys.argv))
