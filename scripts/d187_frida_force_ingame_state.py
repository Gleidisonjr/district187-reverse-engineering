"""
d187_frida_force_ingame_state.py
================================
Força o cliente LithTech Jupiter EX (TheRaw.exe + GameClient.dll) a sair da
tela de loading Scaleform (Scene 8 / "Please wait...") e entrar no estado
de gameplay 3D (Scene 12 / eClientConnectionState_InWorld), contornando
completamente o dispatcher Flash.

Estratégia: ataca a máquina de estados NATIVA da engine, não a UI Flash.

Os 6 gates verificados em `CInGameLoadingHandler::Update` (0x1016D520) são:
  1. CGameClientShell::m_bInWorld             @ [0x10548860] + 0x798 == 1
  2. ClientConnectionMgr async-queue          vazia (não hookamos)
  3. ClientConnectionMgr::GetState()          == 0xB (eClientConnectionState_InWorld)
  4. HUD::CUserInfo::GetMyInfo()              != NULL
  5. g_pPlayerMgr->m_ePlayerState             != 0 em [0x10533B94] + 0x3C
  6. g_pPlayerMgr->m_pMoveMgr->m_pCharFX      != NULL em [[0x10533B94]+0x24]+0x20

Este script expõe via RPC:
  - force_inworld(): escreve state=0xB em [ClientConnectionMgr+0x50], m_bInWorld=1,
    e opcionalmente chama ChangeScene(12) diretamente.
  - call_onenterworld(): chama CGameClientShell::OnEnterWorld @ 0x10236B18 (seta
    m_bInWorld=1, inicializa mgrs, dispara callbacks do mundo).
  - change_scene(n): chama CSceneMgr::ChangeScene(n) diretamente
    (10=Login, 2=Lobby, 3=WaitRoom, 8=Loading, 12=InGame).
  - set_player_state(v): força g_pPlayerMgr->m_ePlayerState (1=Alive, 4=Dead, 5=Spectator).
  - probe(): lê todos os 6 gates e retorna estado atual.

Uso:
    pip install frida frida-tools
    python scripts/d187_frida_force_ingame_state.py            # modo interativo
    python scripts/d187_frida_force_ingame_state.py --auto     # força InWorld ao attach
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

try:
    import frida
except ImportError:
    print("[!] frida nao instalado. Rode: pip install frida frida-tools", file=sys.stderr)
    sys.exit(1)

PROCESS_NAME = "TheRaw.exe"

# RVAs em GameClient.dll (ImageBase = 0x10000000)
# Validados via pefile+capstone 2026-12-02.
RVA = {
    # Singletons (ptrs globais em .data)
    "CGameClientShell_singleton":       0x00548860,  # byte ptr [X+0x798] = m_bInWorld
    "ClientConnectionMgr_singleton":    0x00516990,  # dword ptr [X+0x4C] = state, [X+0x50] = pending state
    "PlayerMgr_singleton":              0x00533B94,  # dword ptr [X+0x3C] = m_ePlayerState
    "SceneMgr_singleton":               0x00527960,  # CSceneMgr*
    # Funções chave
    "ChangeScene":                      0x0004B8A0,  # void CSceneMgr::ChangeScene(this, int sceneIdx) (thiscall)
    "OnEnterWorld":                     0x00236B18,  # void CGameClientShell::OnEnterWorld(this) (thiscall)
    "GetState":                         0x00023AC0,  # int ClientConnectionMgr::GetState(this) (thiscall)
    "LoadingHandler_Update":            0x0016D520,  # bool CInGameLoadingHandler::Update(this) (thiscall)
    "GetMyInfo":                        0x0018E180,  # HUD::ST_InGameUserInfo* CUserInfo::GetMyInfo()
    "HandleClientConnect":              0x00023390,  # CDispatch que escreve state=0xB em offset 0x50
    "SMSG_LOADWORLD_handler":           0x001000883B0 & 0xFFFFFF,  # abre Scene 8 via ChangeScene(8)
}

JS_PAYLOAD = r"""
'use strict';

var RVA = __RVA__;
var mod = Process.getModuleByName('GameClient.dll');
var base = mod.base;

function addr(name) { return base.add(RVA[name]); }
function singletonPtr(name) { return addr(name).readPointer(); } // [RVA]

/**
 * Lê o estado atual dos 6 gates de transição Scene 8 → Scene 12.
 * Retorna dicionário com bool/int para cada gate.
 */
function probeGates() {
    var out = {};
    try {
        var shell = singletonPtr('CGameClientShell_singleton');
        out.CGameClientShell_ptr = shell.toString();
        out.m_bInWorld = shell.add(0x798).readU8();
    } catch (e) { out.err_shell = e.message; }

    try {
        var ccm = singletonPtr('ClientConnectionMgr_singleton');
        out.ClientConnectionMgr_ptr = ccm.toString();
        out.state_0x4c = ccm.add(0x4C).readU32();
        out.pending_state_0x50 = ccm.add(0x50).readU32();
    } catch (e) { out.err_ccm = e.message; }

    try {
        var pm = singletonPtr('PlayerMgr_singleton');
        out.PlayerMgr_ptr = pm.toString();
        out.m_ePlayerState_0x3c = pm.add(0x3C).readU32();
        var moveMgr = pm.add(0x24).readPointer();
        out.MoveMgr_ptr = moveMgr.toString();
        if (!moveMgr.isNull()) {
            var charFX = moveMgr.add(0x20).readPointer();
            out.m_pCharFX_0x20 = charFX.toString();
        }
    } catch (e) { out.err_pm = e.message; }

    try {
        var GetMyInfo = new NativeFunction(addr('GetMyInfo'), 'pointer', []);
        var myInfo = GetMyInfo();
        out.GetMyInfo = myInfo.toString();
    } catch (e) { out.err_getmyinfo = e.message; }

    try {
        var GetState = new NativeFunction(addr('GetState'), 'int', ['pointer'], 'thiscall');
        var ccm = singletonPtr('ClientConnectionMgr_singleton');
        out.GetState_returns = GetState(ccm);
    } catch (e) { out.err_getstate = e.message; }

    return out;
}

/**
 * Escreve state=0xB (eClientConnectionState_InWorld) em ClientConnectionMgr.
 * Escreve m_bInWorld=1 em CGameClientShell.
 * NÃO inicializa CharFX nem UserInfo: use com cuidado se já houver spawn válido.
 */
function forceInWorld(opts) {
    opts = opts || {};
    var changeScene = opts.change_scene !== false; // default true
    var sceneIdx = opts.scene_idx !== undefined ? opts.scene_idx : 12;
    var r = { steps: [] };

    try {
        var shell = singletonPtr('CGameClientShell_singleton');
        shell.add(0x798).writeU8(1);
        r.steps.push('m_bInWorld := 1');
    } catch (e) { r.err_shell = e.message; }

    try {
        var ccm = singletonPtr('ClientConnectionMgr_singleton');
        ccm.add(0x4C).writeU32(0xB); // state
        ccm.add(0x50).writeU32(0xB); // pending state
        r.steps.push('ClientConnectionMgr.state := 0xB (InWorld)');
    } catch (e) { r.err_ccm = e.message; }

    if (changeScene) {
        try {
            var sceneMgr = singletonPtr('SceneMgr_singleton');
            var ChangeScene = new NativeFunction(addr('ChangeScene'), 'void', ['pointer', 'int'], 'thiscall');
            ChangeScene(sceneMgr, sceneIdx);
            r.steps.push('ChangeScene(' + sceneIdx + ') chamado');
        } catch (e) { r.err_cs = e.message; }
    }
    return r;
}

/**
 * Chama CGameClientShell::OnEnterWorld — caminho "legítimo":
 * seta m_bInWorld=1, inicializa post-load, dispara callbacks de entrada no mundo.
 * É a transição canônica que o motor usa em resposta ao servidor.
 */
function callOnEnterWorld() {
    var r = {};
    try {
        var shell = singletonPtr('CGameClientShell_singleton');
        var OnEnterWorld = new NativeFunction(addr('OnEnterWorld'), 'void', ['pointer'], 'thiscall');
        OnEnterWorld(shell);
        r.ok = true;
        r.shell = shell.toString();
    } catch (e) { r.err = e.message; }
    return r;
}

/**
 * Chama CSceneMgr::ChangeScene(n) cru.
 *   0=ServerList 1=ChannelList 2=Lobby 3=WaitRoom 4/5=Shop/Inven
 *   8=InGameLoading 10=Login 11=CharCreate 12=InGame 13=LuckyShop
 */
function changeScene(n) {
    var r = {};
    try {
        var sceneMgr = singletonPtr('SceneMgr_singleton');
        var ChangeScene = new NativeFunction(addr('ChangeScene'), 'void', ['pointer', 'int'], 'thiscall');
        ChangeScene(sceneMgr, n);
        r.ok = true;
        r.target = n;
    } catch (e) { r.err = e.message; }
    return r;
}

function setPlayerState(v) {
    var r = {};
    try {
        var pm = singletonPtr('PlayerMgr_singleton');
        var prev = pm.add(0x3C).readU32();
        pm.add(0x3C).writeU32(v);
        r.prev = prev; r.now = v;
    } catch (e) { r.err = e.message; }
    return r;
}

/**
 * Hook passivo em CInGameLoadingHandler::Update — loga quando entra, retorna, qual gate falhou.
 */
function installLoadingHandlerTracer() {
    try {
        var upd = addr('LoadingHandler_Update');
        Interceptor.attach(upd, {
            onEnter: function(args) { this.ts = Date.now(); },
            onLeave: function(ret) {
                var dt = Date.now() - this.ts;
                send({ type: 'loading_update', retval: ret.toInt32(), dt_ms: dt, gates: probeGates() });
            }
        });
        return { ok: true };
    } catch (e) { return { err: e.message }; }
}

/**
 * Hook passivo no handler que escreve state=0xB.
 */
function installStateTransitionTracer() {
    try {
        Interceptor.attach(addr('HandleClientConnect'), {
            onEnter: function(args) {
                send({ type: 'handle_connect_enter', this: this.context.ecx ? this.context.ecx.toString() : '?' });
            },
            onLeave: function(ret) {
                send({ type: 'handle_connect_leave', gates: probeGates() });
            }
        });
        return { ok: true };
    } catch (e) { return { err: e.message }; }
}

rpc.exports = {
    probe: probeGates,
    forceInworld: forceInWorld,
    callOnenterworld: callOnEnterWorld,
    changeScene: changeScene,
    setPlayerState: setPlayerState,
    traceLoading: installLoadingHandlerTracer,
    traceState: installStateTransitionTracer,
};

send({ type: 'ready', module_base: base.toString(), rvas: RVA });
"""

def on_message(message, data):
    print(f"[frida] {message}")


def build_payload() -> str:
    import json as _json
    return JS_PAYLOAD.replace("__RVA__", _json.dumps(RVA))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--process", default=PROCESS_NAME)
    p.add_argument("--auto", action="store_true", help="Força InWorld logo apos attach")
    p.add_argument("--scene", type=int, default=None, help="Chama ChangeScene(N) e sai")
    p.add_argument("--probe-only", action="store_true", help="So le os gates e sai")
    p.add_argument("--trace", action="store_true", help="Instala tracers passivos")
    args = p.parse_args()

    print(f"[+] Anexando em {args.process}...")
    session = frida.attach(args.process)
    script = session.create_script(build_payload())
    script.on("message", on_message)
    script.load()
    api = script.exports_sync

    print("[+] Script carregado.")
    print("[+] Probe inicial:")
    import json
    print(json.dumps(api.probe(), indent=2, default=str))

    if args.trace:
        print("[+] Instalando tracers...")
        print(api.trace_loading())
        print(api.trace_state())

    if args.scene is not None:
        print(f"[+] ChangeScene({args.scene})...")
        print(api.change_scene(args.scene))

    if args.auto:
        print("[+] Forcando InWorld...")
        print(api.force_inworld({"change_scene": True, "scene_idx": 12}))
        print("[+] Probe apos forca:")
        print(json.dumps(api.probe(), indent=2, default=str))

    if args.probe_only:
        return

    print()
    print("Comandos interativos (ENTER para probe):")
    print("  f           = force_inworld (state=0xB + ChangeScene(12))")
    print("  o           = call OnEnterWorld")
    print("  s N         = ChangeScene(N)")
    print("  ps N        = set_player_state(N)  (1=Alive 4=Dead 5=Spectator)")
    print("  t           = instalar tracers")
    print("  q           = sair")
    try:
        while True:
            try:
                cmd = input("> ").strip()
            except EOFError:
                break
            if not cmd:
                print(json.dumps(api.probe(), indent=2, default=str))
                continue
            if cmd == "q":
                break
            if cmd == "f":
                print(api.force_inworld({"change_scene": True, "scene_idx": 12}))
            elif cmd == "o":
                print(api.call_onenterworld())
            elif cmd.startswith("s "):
                print(api.change_scene(int(cmd.split()[1], 0)))
            elif cmd.startswith("ps "):
                print(api.set_player_state(int(cmd.split()[1], 0)))
            elif cmd == "t":
                print(api.trace_loading()); print(api.trace_state())
            else:
                print("Comando desconhecido.")
    finally:
        session.detach()


if __name__ == "__main__":
    main()
