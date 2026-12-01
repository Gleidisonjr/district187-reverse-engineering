"""Testes para o pipeline PT-BR string database (d187_deploy_ptbr.py).

Comportamento testado:
- O script de deploy existe e é importável
- O localization_map existe e carrega com >=2600 entradas PT-BR
- O SKDB v2 da Turkey strDB parseia corretamente (magic, contagens)
- O arquivo PT-BR construído pelo deploy tem magic SKDB correto
- Strings conhecidas no PT-BR map têm valores Portuguese corretos
- Round-trip SKDB: parse → build → parse produz contagens idênticas

Instrução original: "faça todas as tarefas necessárias automaticamente,
teste o jogo, valide, corrija, crie a estrutura e processo para termos
isso feito de maneira mais automática."
"""
from __future__ import annotations

import importlib.util
import json
import os
import struct
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
DEPLOY_SCRIPT = ROOT / "scripts" / "d187_deploy_ptbr.py"
LOC_MAP = ROOT / "targets" / "district-187" / "data" / "localization_map_tr_pt_en.json"
TURKEY_STRDB = (
    ROOT / "targets" / "district-187" / "client-rebirth"
    / "Game" / "StringDatabase" / "Turkey" / "TheRaw.Strdb00p"
)
PTBR_BUILT = ROOT / "targets" / "district-187" / "extracted" / "TheRaw_PTBR_full.Strdb00p"

pytestmark = pytest.mark.unit


# ---------------------------------------------------------------------------
# Helpers — carrega o módulo deploy sem executar main()
# ---------------------------------------------------------------------------

def _load_deploy_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("d187_deploy_ptbr", str(DEPLOY_SCRIPT))
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["d187_deploy_ptbr"] = mod
    old = Path.cwd()
    try:
        os.chdir(ROOT)
        spec.loader.exec_module(mod)  # type: ignore[union-attr]
    finally:
        os.chdir(old)
    return mod


# ---------------------------------------------------------------------------
# Testes de existência de artefatos
# ---------------------------------------------------------------------------

def test_deploy_script_exists():
    assert DEPLOY_SCRIPT.exists(), f"deploy script não encontrado: {DEPLOY_SCRIPT}"


def test_localization_map_exists():
    assert LOC_MAP.exists(), f"localization_map não encontrado: {LOC_MAP}"


def test_ptbr_built_file_exists():
    assert PTBR_BUILT.exists(), (
        f"arquivo PT-BR construído não encontrado: {PTBR_BUILT}. "
        "Execute: python scripts/d187_deploy_ptbr.py --dry-run"
    )


# ---------------------------------------------------------------------------
# Testes do localization_map
# ---------------------------------------------------------------------------

def test_localization_map_has_enough_pt_entries():
    with open(LOC_MAP, encoding="utf-8") as f:
        data = json.load(f)
    pt_entries = [e for e in data.get("strings", []) if e.get("pt", "").strip()]
    assert len(pt_entries) >= 2600, (
        f"esperado >=2600 entradas PT-BR no map, encontrado {len(pt_entries)}"
    )


def test_localization_map_function_name_key():
    """FunctionName_1024 deve ter tradução PT-BR (Indicador de Granada)."""
    with open(LOC_MAP, encoding="utf-8") as f:
        data = json.load(f)
    by_key = {e["key"]: e for e in data.get("strings", []) if "key" in e}
    assert "FunctionName_1024" in by_key, "FunctionName_1024 não encontrado no map"
    pt_val = by_key["FunctionName_1024"].get("pt", "")
    assert pt_val.strip(), "FunctionName_1024 não tem tradução PT-BR"


# ---------------------------------------------------------------------------
# Testes do SKDB v2 — Turkey source
# ---------------------------------------------------------------------------

def test_turkey_strdb_has_skdb_magic():
    if not TURKEY_STRDB.exists():
        pytest.skip("Turkey strDB não disponível (client-rebirth gitignored)")
    raw = TURKEY_STRDB.read_bytes()
    assert raw[:4] == b"SKDB", f"magic inválido: {raw[:4]!r}"


def test_turkey_strdb_version_2():
    if not TURKEY_STRDB.exists():
        pytest.skip("Turkey strDB não disponível")
    raw = TURKEY_STRDB.read_bytes()
    ver = struct.unpack_from("<I", raw, 4)[0]
    assert ver == 2, f"versão esperada 2, veio {ver}"


def test_turkey_strdb_id_count():
    if not TURKEY_STRDB.exists():
        pytest.skip("Turkey strDB não disponível")
    raw = TURKEY_STRDB.read_bytes()
    num_ids = struct.unpack_from("<I", raw, 8)[0]
    assert num_ids >= 3000, f"esperado >=3000 IDs, veio {num_ids}"


# ---------------------------------------------------------------------------
# Testes do arquivo PT-BR construído
# ---------------------------------------------------------------------------

def test_ptbr_built_has_skdb_magic():
    raw = PTBR_BUILT.read_bytes()
    assert raw[:4] == b"SKDB", f"magic inválido no arquivo PT-BR: {raw[:4]!r}"


def test_ptbr_built_version_2():
    raw = PTBR_BUILT.read_bytes()
    ver = struct.unpack_from("<I", raw, 4)[0]
    assert ver == 2, f"versão PT-BR esperada 2, veio {ver}"


def test_ptbr_built_id_count_matches_source():
    """O arquivo PT-BR deve ter o mesmo número de IDs que o source Turkey."""
    if not TURKEY_STRDB.exists():
        pytest.skip("Turkey strDB não disponível para comparação")
    src_raw = TURKEY_STRDB.read_bytes()
    ptbr_raw = PTBR_BUILT.read_bytes()
    src_ids = struct.unpack_from("<I", src_raw, 8)[0]
    ptbr_ids = struct.unpack_from("<I", ptbr_raw, 8)[0]
    assert src_ids == ptbr_ids, (
        f"num_ids diferente: source={src_ids}, PT-BR={ptbr_ids}"
    )


# ---------------------------------------------------------------------------
# Testes de round-trip via módulo de deploy
# ---------------------------------------------------------------------------

def test_deploy_module_parse_skdb_roundtrip():
    """parse_skdb → build_skdb deve produzir mesmo número de IDs/wvals."""
    mod = _load_deploy_module()
    raw = PTBR_BUILT.read_bytes()
    ids, wvals, voices, table = mod.parse_skdb(raw)
    rebuilt = mod.build_skdb(ids, wvals, voices, table)
    ids2, wvals2, voices2, table2 = mod.parse_skdb(rebuilt)
    assert len(ids2) == len(ids)
    assert len(wvals2) == len(wvals)
    assert len(voices2) == len(voices)


def test_deploy_module_ptbr_map_loads():
    """load_ptbr_map deve retornar dict com >=2600 entradas."""
    mod = _load_deploy_module()
    result = mod.load_ptbr_map(str(LOC_MAP))
    assert len(result) >= 2600, f"esperado >=2600 no map, veio {len(result)}"


def test_ptbr_built_has_portuguese_content():
    """Verifica que a string FunctionName_1024 no arquivo PT-BR veio do localization_map."""
    mod = _load_deploy_module()
    # Carrega o map PT-BR para saber o valor esperado
    ptbr_map = mod.load_ptbr_map(str(LOC_MAP))
    expected = ptbr_map.get("FunctionName_1024", "")
    if not expected:
        pytest.skip("FunctionName_1024 não presente no localization_map")

    raw = PTBR_BUILT.read_bytes()
    ids, wvals, _voices, table = mod.parse_skdb(raw)
    id_to_idx = {iid: i for i, iid in enumerate(ids)}
    idx = id_to_idx.get("FunctionName_1024")
    assert idx is not None, "FunctionName_1024 não encontrado nos IDs do SKDB"
    vi, _ = table[idx]
    assert vi >= 0, "FunctionName_1024 não tem valor (vi < 0)"
    actual = wvals[vi]
    assert actual == expected, (
        f"FunctionName_1024: esperado '{expected}', veio '{actual}'"
    )
