"""D187 Win11 Modern Gaming Stack Optimizer.

Detecta, aplica e reverte o preset "D187 Optimal" para o executavel do
District 187 (`TheRaw.exe`) em Windows 11. Opera apenas no hive do usuario
(HKCU) por padrao; o toggle de HAGS (HKLM) e marcado como opcional e
requer elevacao administrativa.

Uso:
    python scripts/d187_win11_optimizer.py --detect
    python scripts/d187_win11_optimizer.py --apply
    python scripts/d187_win11_optimizer.py --revert
    python scripts/d187_win11_optimizer.py --apply --include-admin   # inclui HAGS/HDR

Backup: gravado em
    targets/district-187/data/win11_optimizer_backup.json
"""

from __future__ import annotations

import argparse
import ctypes
import datetime as _dt
import json
import os
import subprocess
import sys
import winreg
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
THERAW_EXE = PROJECT_ROOT / "targets" / "district-187" / "client-rebirth" / "TheRaw.exe"
BACKUP_PATH = PROJECT_ROOT / "targets" / "district-187" / "data" / "win11_optimizer_backup.json"

# Registry anchors
HKCU = winreg.HKEY_CURRENT_USER
HKLM = winreg.HKEY_LOCAL_MACHINE

PATH_DIRECTX_PREFS = r"Software\Microsoft\DirectX\UserGpuPreferences"
PATH_GAMEBAR = r"Software\Microsoft\GameBar"
PATH_GAMECONFIG = r"System\GameConfigStore"
PATH_HAGS = r"SYSTEM\CurrentControlSet\Control\GraphicsDrivers"  # HKLM

# ---------- helpers ----------


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _read_value(hive: int, path: str, name: str) -> Any:
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as k:
            v, _ = winreg.QueryValueEx(k, name)
            return v
    except FileNotFoundError:
        return None
    except OSError:
        return None


def _read_value_wow(hive: int, path: str, name: str) -> Any:
    # HAGS vive em 64-bit; from py 32-bit poderiamos cair em Wow64.
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            v, _ = winreg.QueryValueEx(k, name)
            return v
    except FileNotFoundError:
        return None
    except OSError:
        return None


def _write_value(hive: int, path: str, name: str, kind: int, value: Any) -> None:
    with winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def _write_value_wow(hive: int, path: str, name: str, kind: int, value: Any) -> None:
    with winreg.CreateKeyEx(hive, path, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY) as k:
        winreg.SetValueEx(k, name, 0, kind, value)


def _delete_value(hive: int, path: str, name: str) -> None:
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass
    except OSError:
        pass


# ---------- detect ----------


def _parse_directx_prefs(raw: str | None) -> dict[str, str]:
    """Parse 'VRROptimizeEnable=1;SwapEffectUpgradeEnable=1;' format."""
    out: dict[str, str] = {}
    if not raw:
        return out
    for kv in raw.split(";"):
        if "=" in kv:
            k, v = kv.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _format_directx_prefs(items: dict[str, str]) -> str:
    return ";".join(f"{k}={v}" for k, v in items.items() if v is not None) + (";" if items else "")


def detect() -> dict[str, Any]:
    exe_key = str(THERAW_EXE)
    directx_global_raw = _read_value(HKCU, PATH_DIRECTX_PREFS, "DirectXUserGlobalSettings")
    directx_global = _parse_directx_prefs(directx_global_raw if isinstance(directx_global_raw, str) else None)
    exe_prefs_raw = _read_value(HKCU, PATH_DIRECTX_PREFS, exe_key)
    exe_prefs = _parse_directx_prefs(exe_prefs_raw if isinstance(exe_prefs_raw, str) else None)

    gameconfig_exe = f"{PATH_GAMECONFIG}\\Children"
    # Per-exe GameConfigStore e identificado por GUID filho + MatchedExeFullPath.
    per_exe_fso = _find_gameconfig_child(exe_key)

    return {
        "theraw_exe": exe_key,
        "theraw_exe_exists": THERAW_EXE.exists(),
        "hags": {
            "value": _read_value_wow(HKLM, PATH_HAGS, "HwSchMode"),
            "meaning": {0: "OFF (legacy)", 1: "OFF", 2: "ON"},
        },
        "vrr_global": {
            "raw": directx_global_raw,
            "VRROptimizeEnable": directx_global.get("VRROptimizeEnable"),
            "SwapEffectUpgradeEnable": directx_global.get("SwapEffectUpgradeEnable"),
        },
        "game_mode": {
            "AutoGameModeEnabled": _read_value(HKCU, PATH_GAMEBAR, "AutoGameModeEnabled"),
            "AllowAutoGameMode": _read_value(HKCU, PATH_GAMEBAR, "AllowAutoGameMode"),
        },
        "dwm_fso_global": {
            # GameDVR_FSEBehavior: 0=enabled FSO, 2=disabled FSO globally
            "GameDVR_FSEBehavior": _read_value(HKCU, PATH_GAMECONFIG, "GameDVR_FSEBehavior"),
            "GameDVR_FSEBehaviorMode": _read_value(HKCU, PATH_GAMECONFIG, "GameDVR_FSEBehaviorMode"),
            "GameDVR_HonorUserFSEBehaviorMode": _read_value(HKCU, PATH_GAMECONFIG, "GameDVR_HonorUserFSEBehaviorMode"),
        },
        "theraw_per_exe_gpu_pref": {
            "raw": exe_prefs_raw,
            "GpuPreference": exe_prefs.get("GpuPreference"),
            "AutoHDREnable": exe_prefs.get("AutoHDREnable"),
        },
        "theraw_per_exe_fso": per_exe_fso,
        "hdr_notes": "HDR por monitor nao e controlado via reg simples; usar ms-settings:display ou DISPLAYCONFIG_SET_TARGET_HDR.",
        "is_admin": is_admin(),
    }


def _find_gameconfig_child(exe_full_path: str) -> dict[str, Any] | None:
    """Varre HKCU\\System\\GameConfigStore\\Children\\<GUID> procurando por MatchedExeFullPath == exe."""
    base = PATH_GAMECONFIG + "\\Children"
    try:
        with winreg.OpenKey(HKCU, base, 0, winreg.KEY_READ) as root:
            i = 0
            while True:
                try:
                    guid = winreg.EnumKey(root, i)
                    i += 1
                except OSError:
                    break
                try:
                    with winreg.OpenKey(HKCU, f"{base}\\{guid}", 0, winreg.KEY_READ) as sub:
                        matched = _read_value(HKCU, f"{base}\\{guid}", "MatchedExeFullPath")
                        if isinstance(matched, str) and matched.lower() == exe_full_path.lower():
                            return {
                                "guid": guid,
                                "MatchedExeFullPath": matched,
                                "GameDVR_FSEBehaviorMode": _read_value(HKCU, f"{base}\\{guid}", "GameDVR_FSEBehaviorMode"),
                                "GameDVR_DXGIHonorFSEWindowsCompatible": _read_value(HKCU, f"{base}\\{guid}", "GameDVR_DXGIHonorFSEWindowsCompatible"),
                            }
                except OSError:
                    continue
    except FileNotFoundError:
        return None
    return None


# ---------- backup ----------


def save_backup(state: dict[str, Any]) -> Path:
    BACKUP_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "timestamp": _dt.datetime.now().isoformat(),
        "state": state,
    }
    BACKUP_PATH.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return BACKUP_PATH


def load_backup() -> dict[str, Any]:
    if not BACKUP_PATH.exists():
        raise FileNotFoundError(f"Backup nao encontrado em {BACKUP_PATH}")
    return json.loads(BACKUP_PATH.read_text(encoding="utf-8"))


# ---------- apply ----------


def apply_preset(include_admin: bool = False) -> dict[str, Any]:
    """Aplica preset D187 Optimal. Faz backup antes."""
    before = detect()
    save_backup(before)

    results: dict[str, Any] = {"backup": str(BACKUP_PATH), "actions": []}
    exe_key = str(THERAW_EXE)

    # 1) Game Mode ON (HKCU)
    _write_value(HKCU, PATH_GAMEBAR, "AutoGameModeEnabled", winreg.REG_DWORD, 1)
    _write_value(HKCU, PATH_GAMEBAR, "AllowAutoGameMode", winreg.REG_DWORD, 1)
    results["actions"].append("GameMode: AutoGameModeEnabled=1, AllowAutoGameMode=1 (HKCU)")

    # 2) VRR global ON + SwapEffectUpgrade (HKCU) — mantem outros flags
    directx_global_raw = before["vrr_global"]["raw"] if isinstance(before["vrr_global"]["raw"], str) else ""
    current = _parse_directx_prefs(directx_global_raw)
    current["VRROptimizeEnable"] = "1"
    current["SwapEffectUpgradeEnable"] = "1"
    _write_value(HKCU, PATH_DIRECTX_PREFS, "DirectXUserGlobalSettings", winreg.REG_SZ, _format_directx_prefs(current))
    results["actions"].append(f"VRR global: {_format_directx_prefs(current)} (HKCU)")

    # 3) GPU preference HIGH PERF (2) + AutoHDR OFF per-exe (HKCU)
    #    Formato canonico: "GpuPreference=2;AutoHDREnable=0;"
    exe_prefs = {"GpuPreference": "2", "AutoHDREnable": "0"}
    _write_value(HKCU, PATH_DIRECTX_PREFS, exe_key, winreg.REG_SZ, _format_directx_prefs(exe_prefs))
    results["actions"].append(f"TheRaw.exe GPU: GpuPreference=2 (High Perf), AutoHDREnable=0 (HKCU)")

    # 4) DWM FSO: desabilitar globalmente via GameDVR_FSEBehavior=2 e per-exe via Children\<GUID>
    _write_value(HKCU, PATH_GAMECONFIG, "GameDVR_FSEBehavior", winreg.REG_DWORD, 2)
    _write_value(HKCU, PATH_GAMECONFIG, "GameDVR_FSEBehaviorMode", winreg.REG_DWORD, 2)
    _write_value(HKCU, PATH_GAMECONFIG, "GameDVR_HonorUserFSEBehaviorMode", winreg.REG_DWORD, 1)
    results["actions"].append("DWM FSO global: GameDVR_FSEBehavior=2, FSEBehaviorMode=2, HonorUserFSEBehaviorMode=1 (HKCU)")

    # Per-exe FSO desabilitado: cria/reusa GUID em Children\
    guid = _ensure_gameconfig_child(exe_key)
    child_path = f"{PATH_GAMECONFIG}\\Children\\{guid}"
    _write_value(HKCU, child_path, "GameDVR_FSEBehaviorMode", winreg.REG_DWORD, 2)
    _write_value(HKCU, child_path, "GameDVR_DXGIHonorFSEWindowsCompatible", winreg.REG_DWORD, 1)
    results["actions"].append(f"DWM FSO per-exe: Children\\{guid}\\GameDVR_FSEBehaviorMode=2 (HKCU)")

    # 5) HAGS ON (HKLM) — requer admin
    if include_admin:
        if not is_admin():
            results["actions"].append("HAGS: SKIPPED (precisa de --include-admin em um shell admin)")
        else:
            _write_value_wow(HKLM, PATH_HAGS, "HwSchMode", winreg.REG_DWORD, 2)
            results["actions"].append("HAGS: HwSchMode=2 (ON) (HKLM, requer reboot)")
    else:
        results["actions"].append("HAGS: nao alterado (use --include-admin em shell admin para habilitar)")
        results["actions"].append("HDR desktop: nao alterado via registry (use Win+Alt+B ou ms-settings:display)")

    results["after"] = detect()
    return results


def _ensure_gameconfig_child(exe_full_path: str) -> str:
    """Retorna GUID do child entry existente ou cria um novo."""
    existing = _find_gameconfig_child(exe_full_path)
    if existing and isinstance(existing.get("guid"), str):
        return existing["guid"]
    import uuid
    guid = "{" + str(uuid.uuid4()).upper() + "}"
    base = f"{PATH_GAMECONFIG}\\Children\\{guid}"
    _write_value(HKCU, base, "MatchedExeFullPath", winreg.REG_SZ, exe_full_path)
    return guid


# ---------- revert ----------


def revert() -> dict[str, Any]:
    data = load_backup()
    state = data["state"]
    exe_key = state["theraw_exe"]
    actions: list[str] = []

    # Game Mode
    gm = state["game_mode"]
    for name in ("AutoGameModeEnabled", "AllowAutoGameMode"):
        v = gm.get(name)
        if v is None:
            _delete_value(HKCU, PATH_GAMEBAR, name)
            actions.append(f"GameMode: {name} deletado (era ausente)")
        else:
            _write_value(HKCU, PATH_GAMEBAR, name, winreg.REG_DWORD, int(v))
            actions.append(f"GameMode: {name}={v} restaurado")

    # VRR global
    raw = state["vrr_global"].get("raw")
    if raw is None:
        _delete_value(HKCU, PATH_DIRECTX_PREFS, "DirectXUserGlobalSettings")
        actions.append("VRR global: deletado (era ausente)")
    else:
        _write_value(HKCU, PATH_DIRECTX_PREFS, "DirectXUserGlobalSettings", winreg.REG_SZ, str(raw))
        actions.append(f"VRR global: {raw} restaurado")

    # Per-exe GPU pref
    exe_raw = state["theraw_per_exe_gpu_pref"].get("raw")
    if exe_raw is None:
        _delete_value(HKCU, PATH_DIRECTX_PREFS, exe_key)
        actions.append(f"TheRaw.exe GPU pref: deletado (era ausente)")
    else:
        _write_value(HKCU, PATH_DIRECTX_PREFS, exe_key, winreg.REG_SZ, str(exe_raw))
        actions.append(f"TheRaw.exe GPU pref: {exe_raw} restaurado")

    # DWM FSO global
    dwm = state["dwm_fso_global"]
    for name in ("GameDVR_FSEBehavior", "GameDVR_FSEBehaviorMode", "GameDVR_HonorUserFSEBehaviorMode"):
        v = dwm.get(name)
        if v is None:
            _delete_value(HKCU, PATH_GAMECONFIG, name)
            actions.append(f"GameConfigStore: {name} deletado")
        else:
            _write_value(HKCU, PATH_GAMECONFIG, name, winreg.REG_DWORD, int(v))
            actions.append(f"GameConfigStore: {name}={v} restaurado")

    # Per-exe FSO entry
    per_exe = state.get("theraw_per_exe_fso")
    if per_exe is None:
        # Remove child que criamos (se existe)
        existing = _find_gameconfig_child(exe_key)
        if existing:
            _delete_tree(HKCU, f"{PATH_GAMECONFIG}\\Children\\{existing['guid']}")
            actions.append(f"GameConfigStore per-exe child {existing['guid']} removido")
    else:
        guid = per_exe.get("guid")
        if guid:
            base = f"{PATH_GAMECONFIG}\\Children\\{guid}"
            for name, val in (
                ("GameDVR_FSEBehaviorMode", per_exe.get("GameDVR_FSEBehaviorMode")),
                ("GameDVR_DXGIHonorFSEWindowsCompatible", per_exe.get("GameDVR_DXGIHonorFSEWindowsCompatible")),
            ):
                if val is None:
                    _delete_value(HKCU, base, name)
                else:
                    _write_value(HKCU, base, name, winreg.REG_DWORD, int(val))
            actions.append(f"GameConfigStore per-exe child {guid} restaurado")

    # HAGS
    hags_v = state["hags"].get("value")
    if hags_v is not None and is_admin():
        try:
            _write_value_wow(HKLM, PATH_HAGS, "HwSchMode", winreg.REG_DWORD, int(hags_v))
            actions.append(f"HAGS: HwSchMode={hags_v} restaurado (HKLM)")
        except OSError as e:
            actions.append(f"HAGS: falha ao restaurar ({e})")
    else:
        actions.append("HAGS: nao tocado (fora do escopo user ou nao estava setado)")

    return {"actions": actions, "backup_used": str(BACKUP_PATH)}


def _delete_tree(hive: int, path: str) -> None:
    try:
        with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as k:
            while True:
                try:
                    sub = winreg.EnumKey(k, 0)
                    _delete_tree(hive, f"{path}\\{sub}")
                except OSError:
                    break
        winreg.DeleteKey(hive, path)
    except FileNotFoundError:
        pass
    except OSError:
        pass


# ---------- CLI ----------


def main() -> int:
    ap = argparse.ArgumentParser(description="D187 Win11 Gaming Stack Optimizer")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--detect", action="store_true", help="Reporta o estado atual")
    g.add_argument("--apply", action="store_true", help="Aplica preset D187 Optimal (backup automatico)")
    g.add_argument("--revert", action="store_true", help="Restaura do backup")
    ap.add_argument("--include-admin", action="store_true", help="Inclui mudancas em HKLM (HAGS). Requer shell admin.")
    ap.add_argument("--json", action="store_true", help="Saida JSON crua")
    args = ap.parse_args()

    if args.detect:
        state = detect()
        if args.json:
            print(json.dumps(state, indent=2, default=str))
        else:
            _print_detect(state)
        return 0

    if args.apply:
        res = apply_preset(include_admin=args.include_admin)
        print(json.dumps(res, indent=2, default=str) if args.json else _format_actions(res))
        return 0

    if args.revert:
        res = revert()
        print(json.dumps(res, indent=2, default=str) if args.json else _format_actions(res))
        return 0

    return 1


def _print_detect(s: dict[str, Any]) -> None:
    print("=" * 72)
    print("D187 Win11 Gaming Stack - Estado Atual")
    print("=" * 72)
    print(f"TheRaw.exe           : {s['theraw_exe']}  (existe: {s['theraw_exe_exists']})")
    print(f"Admin                : {s['is_admin']}")
    print("-" * 72)
    hv = s["hags"]["value"]
    print(f"HAGS (HKLM)          : HwSchMode={hv}  [{s['hags']['meaning'].get(hv, 'desconhecido')}]  (requer admin para alterar)")
    vrr = s["vrr_global"]
    print(f"VRR global (HKCU)    : VRROptimize={vrr['VRROptimizeEnable']}  SwapEffectUpgrade={vrr['SwapEffectUpgradeEnable']}")
    gm = s["game_mode"]
    print(f"Game Mode (HKCU)     : AutoGameMode={gm['AutoGameModeEnabled']}  Allow={gm['AllowAutoGameMode']}")
    dwm = s["dwm_fso_global"]
    print(f"DWM FSO global       : FSEBehavior={dwm['GameDVR_FSEBehavior']}  FSEBehaviorMode={dwm['GameDVR_FSEBehaviorMode']}  Honor={dwm['GameDVR_HonorUserFSEBehaviorMode']}")
    exe = s["theraw_per_exe_gpu_pref"]
    print(f"TheRaw GPU pref      : {exe['raw'] or 'AUSENTE'}  (GpuPreference={exe['GpuPreference']}, AutoHDR={exe['AutoHDREnable']})")
    per = s["theraw_per_exe_fso"]
    print(f"TheRaw FSO per-exe   : {per if per else 'AUSENTE'}")
    print(f"HDR desktop          : {s['hdr_notes']}")
    print("=" * 72)
    print("Legenda HAGS HwSchMode: 1=OFF, 2=ON")
    print("Legenda FSEBehavior  : 0=FSO habilitado, 2=FSO desabilitado")
    print("Legenda GpuPreference: 0=sistema, 1=power save, 2=high performance")


def _format_actions(res: dict[str, Any]) -> str:
    out = ["=" * 72]
    for a in res.get("actions", []):
        out.append(f"  - {a}")
    if "backup" in res:
        out.append(f"\nBackup salvo em: {res['backup']}")
    if "backup_used" in res:
        out.append(f"\nBackup lido de: {res['backup_used']}")
    out.append("=" * 72)
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())
