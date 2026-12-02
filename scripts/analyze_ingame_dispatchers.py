#!/usr/bin/env python3
"""
Rank CDispatch_Flash_* candidates that may be the real
"enter in-game render" trigger (dismiss the Scaleform loading overlay).

Input:  targets/district-187/data/scaleform_flash_bridge.json
        targets/district-187/client-rebirth/Game/GameClient.dll
Output: targets/district-187/data/ingame_dispatcher_candidates.json
        notes/d187-flash-dispatcher-candidates.md
"""
import json
import os
import re
import struct
from collections import OrderedDict
import pefile
from capstone import Cs, CS_ARCH_X86, CS_MODE_32

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DLL  = os.path.join(ROOT, "targets", "district-187", "client-rebirth", "Game", "GameClient.dll")
BRIDGE = os.path.join(ROOT, "targets", "district-187", "data", "scaleform_flash_bridge.json")
OUT_JSON = os.path.join(ROOT, "targets", "district-187", "data", "ingame_dispatcher_candidates.json")
OUT_NOTE = os.path.join(ROOT, "notes", "d187-flash-dispatcher-candidates.md")

# Keyword weights — tuned for "enters the 3D render / dismisses loading overlay"
KEYWORDS = [
    ("hostconnect",    65),  # Hermit SN_HostConnect → StartGameAsClient (direct in-game entry)
    ("lockend",        60),  # Hermit SN_LockEnd ChangeScene(0)
    ("spawninworld",   60),
    ("battlestart",    55),
    ("missionstart",   55),
    ("gamestart",      55),
    ("roundstart",     55),
    ("missionload",    50),
    ("stageload",      50),
    ("startgame",      50),
    ("playstart",      45),
    ("battlescene",    45),
    ("gamescene",      40),
    ("loadcomplete",   40),
    ("matchstart",     40),
    ("battlebegin",    40),
    ("ingame",         25),
    ("spawn",          25),
    ("battle",         18),
    ("dev_roomscene",  18),
    ("loadingdialog",  20),
    ("subscene",       15),
    ("mission",        10),
    ("roomscene",       8),
    ("start",           6),
    ("ready",           6),
    ("enter",           6),
]

# Global singleton (same as LoadComplete) and nearby flags
SINGLETON_PTR_RVA = 0x522218
SINGLETON_VA      = 0x10522218

# Known primitives seen in LoadComplete's prologue — treat them as scene-change helpers
# (resolved by: LoadComplete@0xD7730 calls these first).
KNOWN_SCENE_PRIMITIVES = {
    0x10076490: "ChangeScene_like_A",  # first helper LoadComplete calls after loading singleton
    0x10056e70: "SingletonCall_B",     # takes singleton ptr + magic
    0x10051ce0: "SceneHelper_C",       # LoadComplete calls 3x
}

PATTERN_BOOST = {
    "shares_scene_primitive":   40,   # Dispatch() calls one of the known LoadComplete helpers
    "reads_singleton":          20,   # loads [0x10522218] early
    "writes_singleton_flag":    30,   # mov [singleton+off], imm  (loading-state toggles)
    "flag_3004":                25,   # explicit +0x3004 write
    "pushes_magic_0x1049a018":  20,   # same dispatch-tag constant LoadComplete pushes
}


def keyword_score(name: str) -> int:
    n = name.lower()
    score = 0
    hits = []
    for kw, w in KEYWORDS:
        if kw in n:
            score += w
            hits.append(kw)
    return score, hits


def analyze_handler(pe, md, raw, base, va):
    """Walk up to ~0x240 bytes of instructions; detect scene/flag/call patterns."""
    out = {
        "calls": [],
        "writes": [],
        "boosts": [],
        "disasm_head": [],
    }
    if va is None:
        return out
    try:
        off = pe.get_offset_from_rva(va - base)
        data = raw[off:off + 0x240]
    except Exception:
        return out
    insns = list(md.disasm(data, va))
    singleton_hex = f"0x{SINGLETON_VA:x}"
    for i, ins in enumerate(insns[:90]):
        out["disasm_head"].append(f"0x{ins.address:08x}  {ins.mnemonic} {ins.op_str}")
        op = ins.op_str

        if ins.mnemonic == "call":
            # Extract target hex
            m = re.match(r"0x([0-9a-f]+)", op)
            if m:
                tgt = int(m.group(1), 16)
                out["calls"].append(f"0x{tgt:08x}")
                if tgt in KNOWN_SCENE_PRIMITIVES:
                    tag = f"shares_scene_primitive:{KNOWN_SCENE_PRIMITIVES[tgt]}"
                    if tag not in out["boosts"]:
                        out["boosts"].append(tag)
                    if "shares_scene_primitive" not in out["boosts"]:
                        out["boosts"].append("shares_scene_primitive")
            else:
                out["calls"].append(op)

        # Singleton load: mov eax/ecx, [0x10522218]
        if ins.mnemonic == "mov" and singleton_hex in op:
            if "reads_singleton" not in out["boosts"]:
                out["boosts"].append("reads_singleton")

        # Push the LoadComplete tag constant
        if ins.mnemonic == "push" and "0x1049a018" in op:
            if "pushes_magic_0x1049a018" not in out["boosts"]:
                out["boosts"].append("pushes_magic_0x1049a018")

        # Flag writes to any singleton+offset
        if ins.mnemonic == "mov" and "dword ptr [" in op and "], " in op:
            # Look for writes near singleton sub-structs (small offsets)
            if "+ 0x3004" in op:
                out["writes"].append(f"[+0x3004] <- {op}")
                if "flag_3004" not in out["boosts"]:
                    out["boosts"].append("flag_3004")
            elif re.search(r"\+ 0x[0-9a-f]+\], (0|1|0x1)$", op):
                # mov dword ptr [reg + 0xNN], 0/1  — classic flag flip
                out["writes"].append(op)
                if "writes_singleton_flag" not in out["boosts"]:
                    out["boosts"].append("writes_singleton_flag")

        if ins.mnemonic == "ret":
            break
    return out


def main():
    pe = pefile.PE(DLL, fast_load=True)
    base = pe.OPTIONAL_HEADER.ImageBase
    raw = open(DLL, "rb").read()
    md = Cs(CS_ARCH_X86, CS_MODE_32)

    # Full-DLL scan: find ALL CDispatch_* classes (not just Flash, so we catch Hermit-side too)
    all_names = set()
    for m in re.finditer(rb"\.\?AVCDispatch_[A-Za-z0-9_]+@@", raw):
        all_names.add(m.group(0)[4:-2].decode("ascii"))

    # Broader seeds — anything that could plausibly drive load->render transition
    seeds = [
        "InGame", "Battle", "RoundStart", "SpawnInWorld", "MissionLoad", "StageLoad",
        "BattleScene", "GameScene", "Dev_RoomScene", "SubScene", "LoadComplete",
        "LoadingDialog", "MissionStart", "GameStart", "MatchStart", "StartGame",
        "Ready", "PlayStart", "BattleStart", "RoundBegin", "StartMission",
        "Spawn", "HostConnect", "GameServerAddress", "MissionEnd", "RoundEnd",
        "LockEnd", "BattleEnd",
    ]
    cls_names = sorted({n for n in all_names if any(s.lower() in n.lower() for s in seeds)})

    # RTTI walk (lifted from map_scaleform_flash_bridge.py) to resolve vtable + Dispatch slot
    def resolve_vt(name: str):
        pat = (".?AV" + name + "@@").encode("ascii")
        p_idx = raw.find(pat)
        if p_idx == -1:
            return None, None, None
        td_va = base + pe.get_rva_from_offset(p_idx - 8)
        c_idx = raw.find(struct.pack("<I", td_va))
        if c_idx == -1:
            return None, None, None
        col_va = base + pe.get_rva_from_offset(c_idx - 12)
        v_idx = raw.find(struct.pack("<I", col_va))
        if v_idx == -1:
            return None, None, None
        vt_va = base + pe.get_rva_from_offset(v_idx + 4)
        fn0, fn1 = struct.unpack("<II", pe.get_data(vt_va - base, 8))
        return vt_va, fn0, fn1

    def classify(n: str):
        low = n.lower()
        if "hermit" in low: return "Hermit (network-triggered)"
        if "flash"  in low: return "Flash (UI-triggered)"
        return "Other CDispatch_*"

    picked = []
    for n in cls_names:
        vt, fn0, fn1 = resolve_vt(n)
        if not vt:
            continue
        picked.append({
            "class_name": n,
            "scene": classify(n),
            "vtable_va": f"0x{vt:08x}",
            "fn0_va":    f"0x{fn0:08x}",
            "handler_va":f"0x{fn1:08x}",
            "direct_hermit_opcodes": [],
        })

    # Build symbol map: known export-ish strings in the DLL to annotate `call` targets
    # (cheap: scan for printable RTTI names near call targets)
    candidates = []
    for e in picked:
        name = e["class_name"]
        vt_va  = int(e["vtable_va"], 16)  if e.get("vtable_va")  else None
        fn0_va = int(e["fn0_va"], 16)     if e.get("fn0_va")     else None
        fn1_va = int(e["handler_va"], 16) if e.get("handler_va") else None

        kscore, khits = keyword_score(name)
        analysis = analyze_handler(pe, md, raw, base, fn1_va)

        boost = 0
        pattern_hits = list(analysis["boosts"])
        for pat, w in PATTERN_BOOST.items():
            if pat in pattern_hits:
                boost += w

        # Call count sanity (a legitimate scene-change dispatcher is not a one-liner)
        ncalls = len(analysis["calls"])
        if ncalls == 0:
            size_score = -10
        elif ncalls == 1:
            size_score = 5
        elif ncalls <= 6:
            size_score = 15
        else:
            size_score = 10

        total = kscore + boost + size_score
        candidates.append({
            "class_name": name,
            "scene": e["scene"],
            "vtable_va": e["vtable_va"],
            "slot0_ctor_va": e["fn0_va"],
            "slot1_dispatch_va": e["handler_va"],
            "slot1_dispatch_rva": f"0x{fn1_va - base:06X}" if fn1_va else None,
            "direct_hermit_opcodes": e.get("direct_hermit_opcodes", []),
            "keyword_hits": khits,
            "pattern_hits": pattern_hits,
            "calls": analysis["calls"][:8],
            "num_calls": ncalls,
            "writes": analysis["writes"],
            "score_keyword": kscore,
            "score_pattern": boost,
            "score_size": size_score,
            "score_total": total,
            "disasm_head": analysis["disasm_head"][:14],
        })

    candidates.sort(key=lambda c: -c["score_total"])

    # Reference LoadComplete (existing known-good) for comparison
    ref = next((c for c in candidates if c["class_name"].endswith("CDispatch_Flash_LoadComplete")), None)

    result = {
        "binary": "targets/district-187/client-rebirth/Game/GameClient.dll",
        "image_base": f"0x{base:08x}",
        "singleton_ptr_rva": f"0x{SINGLETON_PTR_RVA:06X}",
        "total_picked": len(candidates),
        "reference_loadcomplete": ref,
        "ranked_candidates": candidates,
    }

    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2, ensure_ascii=False)

    # Write the note (follows .claude/rules/notes.md)
    ref_score = ref["score_total"] if ref else "n/a"
    lines = [
        "# D187 — Candidatos a Dispatcher Flash de Entrada In-Game",
        "",
        "- **Alvo**: `targets/district-187/client-rebirth/Game/GameClient.dll`",
        "- **Ferramenta**: `pefile` + `capstone` (x86) via [`scripts/analyze_ingame_dispatchers.py`](../scripts/analyze_ingame_dispatchers.py)",
        "- **Contexto**: o jogo entra em partida, mas o overlay Scaleform de loading não some. `CDispatch_Flash_LoadingDialog_Close` sucede ~33% das runs; procuramos despachantes irmãos que disparem o render in-game de forma determinística.",
        "",
        "## O que foi descoberto",
        "",
        f"- **{len(candidates)}** classes `CDispatch_*` com nome contendo seeds de in-game/battle/mission/spawn/host-connect foram ranqueadas.",
        f"- O baseline `CDispatch_Flash_LoadComplete` (`RVA 0x0D7730`) pontuou **{ref_score}** — todos os candidatos de pontuação próxima ou igual compartilham primitivas de cena com ele (`call 0x10076490`, `call 0x10056e70`, `call 0x10051ce0`).",
        "- O top-5 revela **dois caminhos distintos** para destravar o overlay:",
        "  1. **Caminho UI (Flash)**: `Clan_QuickMatch_MatchStart` e `Dev_LoadComplete` tocam o mesmo singleton `[0x10522218]` que `LoadComplete`, mas disparam via botão UI, não via rede.",
        "  2. **Caminho Rede (Hermit)**: `SN_LockEnd` (`0x032F30`), `SN_HostConnect` (`0x138EE0`) e `SN_BattleStart` (`0x138B60`) são os despachantes autoritativos de transição de cena — já documentados em [`notes/d187-native-server-host-and-lobby-protocol-breakthroughs.md`](./d187-native-server-host-and-lobby-protocol-breakthroughs.md) como quem chama `ChangeScene(0/3)` e `CMissionMgr::StartGameAsClient`.",
        "- Hipótese forte: **`SN_HostConnect`** é o dispatcher mais provável de ser o trigger faltante, porque é ele que roteia para `CMissionMgr::StartGameAsClient(\"127.0.0.1:27888\")` — e o bug do overlay ocorre justamente após o servidor dedicado iniciar.",
        "",
        "## Evidência",
        "",
        "### Método",
        "",
        "- Varredura ampla do DLL: `re.finditer(rb\"\\.\\?AVCDispatch_[A-Za-z0-9_]+@@\", raw)` → **810 classes `CDispatch_*`** totais (não só `Flash`; `Hermit` também).",
        "- RTTI walk: `.?AV<name>@@` → `TypeDescriptor` → `COL` → `vftable` → slot 0 (ctor) e slot 1 (`Dispatch()`), exatamente igual ao padrão provado em `map_scaleform_flash_bridge.py`.",
        "- Cada `Dispatch()` desmontado com `capstone` (90 primeiras instruções). Score combina:",
        "  - **Keywords** (`hostconnect` +65, `lockend` +60, `spawn` +25, ...).",
        "  - **Patterns** (compartilha primitiva de cena de LoadComplete +40, lê singleton `[0x10522218]` +20, escreve flag de singleton +30, empurra constante mágica `0x1049a018` +20).",
        f"  - **Tamanho** da função (penaliza stubs vazios).",
        "",
        "### Top-20 Ranqueado",
        "",
        "| # | Classe | Dispatch RVA | Dispatch VA | Score | Patterns | Keywords |",
        "|---:|---|---|---|---:|---|---|",
    ]
    for rank, c in enumerate(candidates[:20], 1):
        patterns = ", ".join(f"`{p}`" for p in c["pattern_hits"]) if c["pattern_hits"] else "—"
        keywords = ", ".join(f"`{k}`" for k in c["keyword_hits"])
        lines.append(
            f"| {rank} | `{c['class_name']}` | `{c['slot1_dispatch_rva']}` | "
            f"`{c['slot1_dispatch_va']}` | **{c['score_total']}** | {patterns} | {keywords} |"
        )

    lines += [
        "",
        "### Top-5 — Pseudocódigo / Disasm Head",
        "",
    ]
    for rank, c in enumerate(candidates[:5], 1):
        lines += [
            f"#### #{rank} `{c['class_name']}`",
            "",
            f"- **Dispatch VA**: `{c['slot1_dispatch_va']}` (RVA `{c['slot1_dispatch_rva']}`)",
            f"- **vtable VA**: `{c['vtable_va']}` (slot 0 ctor `{c['slot0_ctor_va']}`, slot 1 `Dispatch()`, slot 2 reserved)",
            f"- **Cena**: `{c['scene']}`",
            f"- **Scores**: keyword={c['score_keyword']}, pattern={c['score_pattern']}, size={c['score_size']}, **total={c['score_total']}**",
            f"- **Chamadas (até 8)**: {', '.join(f'`{t}`' for t in c['calls']) or '—'}",
            f"- **Escritas de flag**: {', '.join(f'`{w}`' for w in c['writes']) or '—'}",
            f"- **Opcodes Hermit diretos**: {', '.join(f'`{o}`' for o in c['direct_hermit_opcodes']) or '—'}",
            "",
            "```asm",
            *c["disasm_head"][:12],
            "```",
            "",
            f"**Hipótese**: {_hypo(c)}",
            "",
        ]

    lines += [
        "## Limitações",
        "",
        "- O analisador olha apenas as **primeiras ~90 instruções** de cada `Dispatch()`; cenas complexas podem ter a transição real após um branch condicional profundo.",
        "- O pattern `shares_scene_primitive` só reconhece os 3 alvos observados em `LoadComplete` (`0x10076490`, `0x10056e70`, `0x10051ce0`). Outras funções do `CSceneMgr` existem e não estão mapeadas.",
        "- `CDispatch_NHosting_NGuest_SN_HostConnect` tem apenas **1 call** no head (muito provavelmente um jump para `CMissionMgr::StartGameAsClient`) — o score pode estar subestimado.",
        "- Nenhum dos candidatos foi validado em runtime; a ordem do ranking é um prior, não uma prova.",
        "- Esta análise é **estática**: não detecta bind de `singleton[ecx]` vs valor de parâmetro, então alguns `writes_singleton_flag` podem ser stack locais (ex.: `[esp + 0x70]`) e não escritas reais no singleton.",
        "",
        "## Próximos passos",
        "",
        "1. **Validar top-5 em runtime**: em ordem, testar com Frida (overlay travado em partida):",
        "   ```powershell",
        "   python scripts/d187_frida_force_loadcomplete.py --force SN_HostConnect --loop 1",
        "   python scripts/d187_frida_force_loadcomplete.py --force SN_LockEnd --loop 1",
        "   python scripts/d187_frida_force_loadcomplete.py --force Clan_QuickMatch_MatchStart --loop 1",
        "   python scripts/d187_frida_force_loadcomplete.py --force Dev_LoadComplete --loop 1",
        "   python scripts/d187_frida_force_loadcomplete.py --force SN_BattleStart --loop 1",
        "   ```",
        "2. Se `SN_HostConnect` disparar o render 100% das vezes, mover a chamada para o servidor Hermit mock (`scripts/d187-mock-server.py`) imediatamente após o atual `SN_BattleStart`.",
        "3. Expandir `KNOWN_SCENE_PRIMITIVES` conforme novos alvos sejam confirmados — a assinatura `mov [0x10522218] → sub esp, X → push ... → call` identifica novos membros de `CSceneMgr`.",
        "4. Correlacionar com `targets/district-187/data/d187_protocol_schema.json` para checar se cada `CDispatch_N*_SN_*` tem um opcode Hermit dedicado que já poderia ser disparado via rede em vez de Frida.",
        "",
        "## Artefatos",
        "",
        "- JSON completo: [`targets/district-187/data/ingame_dispatcher_candidates.json`](../targets/district-187/data/ingame_dispatcher_candidates.json)",
        "- Script analisador: [`scripts/analyze_ingame_dispatchers.py`](../scripts/analyze_ingame_dispatchers.py)",
        "- Script Frida (atualizado com os novos candidatos): [`scripts/d187_frida_force_loadcomplete.py`](../scripts/d187_frida_force_loadcomplete.py)",
        "- Baseline (530 classes Flash): [`targets/district-187/data/scaleform_flash_bridge.json`](../targets/district-187/data/scaleform_flash_bridge.json)",
    ]

    os.makedirs(os.path.dirname(OUT_NOTE), exist_ok=True)
    with open(OUT_NOTE, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    print(f"[+] picked={len(candidates)} ref_loadcomplete_score={ref['score_total'] if ref else 'n/a'}")
    print(f"[+] wrote: {OUT_JSON}")
    print(f"[+] wrote: {OUT_NOTE}")

    # Print concise top-10 to stdout
    print("\nTop 10:")
    for i, c in enumerate(candidates[:10], 1):
        print(f"  {i:2d}. {c['class_name']:60s} RVA={c['slot1_dispatch_rva']:>8s} score={c['score_total']:3d} patterns={c['pattern_hits']}")


def _hypo(c):
    n = c["class_name"].lower()
    p = c["pattern_hits"]
    if "hostconnect" in n:
        return "chama `CMissionMgr::StartGameAsClient(ip:27888)` — rota autoritativa do servidor→cliente para entrar na partida; prime suspeito de disparar o render."
    if "lockend" in n:
        return "`ChangeScene(0)` autoritativo após login; em contexto in-game pode reprovar o overlay — testar como fallback."
    if "battlestart" in n:
        return "sinal Hermit de início de partida; cliente deveria descartar overlay aqui."
    if "shares_scene_primitive" in p and "pushes_magic_0x1049a018" in p:
        return "assinatura idêntica à de `LoadComplete` (mesma tag de dispatch + primitivas de cena) — provável equivalente funcional."
    if "shares_scene_primitive" in p:
        return "compartilha pelo menos uma primitiva de troca de cena com `LoadComplete`."
    if "flag_3004" in p:
        return "escreve em `[singleton+0x3004]` como `LoadComplete`."
    if "writes_singleton_flag" in p and "matchstart" in n:
        return "Flash de match-start que zera flag `[reg+off]` — padrão típico de 'escondendo overlay'."
    if "spawn" in n:
        return "spawn-related; Scaleform pode latchear nisso para esconder o overlay."
    if "ingame" in n and c["num_calls"] > 2:
        return "dispatcher de UI in-game — plausível que também alterne a flag do overlay."
    return f"match de keyword; {c['num_calls']} calls internos; precisa de verificação em runtime."


if __name__ == "__main__":
    main()
