#!/usr/bin/env python3
"""District 187 — FMOD Audio Expansion Runtime Hook (Frida).

Fase 19 (expansao do `scripts/d187_frida_combat_audio.py`):
    - O script de combate ja hookeia `CClientSoundMgr::PlaySoundEvent`
      @ `GameClient.dll + 0x19CB0` e dispara sons de tiro.
    - Este script ESTENDE o escopo para **reload, bolt pull, passos,
      cliques de UI, musica de lobby e callouts de voz** reutilizando
      o MESMO `PlaySoundEvent` (unico ponto de saida para o FMOD
      EventSystem) e enriquecendo o log + expondo um RPC de injecao
      categorizado.

Descobertas estaticas (REA + xref scan em `GameClient.dll`):
    * `CClientSoundMgr::PlaySoundEvent`       -> `0x10019CB0`  (thiscall, `__thiscall(this, const char*, int, int)` -> `FMOD::Event*`).
    * `CClientSoundMgr::GetEvent` (parser)    -> `0x10019210`  (tokenizer `[Cat][Sub][Key][Mode]`).
    * `CPlayerWeaponPV::ModelKey` (anim cb)   -> `0x10221D60`  (atributo `FireSound`/`ReloadSound` lido do `Gamdb00p`).
    * `CCharacterFX` FX attribute reader      -> `0x10005630`  (xref a `FootStepSound` em `0x10005B7D` e a `Reload` em `0x10005BDD`).
    * `CGfxUIClick` dispatcher (Scaleform)    -> `0x100B4850` / `0x100D9BA0` (xref a `ButtonClick` em `0x100B4906` / `0x100D9CF0`).
    * `CGfxUIButton` FPU handler (slide/vol)  -> `0x101747E0` (xref a `ButtonClick` em `0x10174807`).
    * Callout constructor (`/Localizing/<L>/Character_PM{id}/AutoDialogue[_Local]/<Action>`)
                                              -> `0x100FC760` (xref a `Character_PM` em `0x100FC84C`).
    * `CCaptainFX::Dispatch`                  -> `0x10218EF0` (xref a `Captain` em `0x1021935A`).
    * `g_pClientSoundMgr` (ptr global)        -> `0x10515A4C`.

Taxonomia FMOD coberta (extraida de `Game\\fmod\\data\\TotalSound.txt`):
    1. **Reload / Bolt pull / Slide**
       Via `MainWeapon.csv` key 1 (ClipChange), 2 (ClipFix), 3 (BoltPull);
       `SubWeapon.csv` key 1 (ClipChange), 2 (SlideOut), 3 (SlideIn).
       Eventos FMOD gerados pelo `CClientSoundMgr::GetEvent`:
         [MainWeapon][<Weapon>][1][-1]   -> /Global/Default/MainWeapon/<W>/ClipChange
         [MainWeapon][<Weapon>][2][-1]   -> /Global/Default/MainWeapon/<W>/ClipFix
         [MainWeapon][<Weapon>][3][-1]   -> /Global/Default/MainWeapon/<W>/BoltPull
         [SubWeapon][<Pistol>][2][-1]    -> /Global/Default/SubWeapon/<P>/SlideOut
         [SubWeapon][<Pistol>][3][-1]    -> /Global/Default/SubWeapon/<P>/SlideIn
    2. **Footsteps (par L/R, com sufixo _Local para o jogador local)**
         [Collision][FootStep][FootStep_L_Local][-1]
         [Collision][FootStep][FootStep_R_Local][-1]
         [Collision][FootStep][FootStep_L][-1]  (remote)
         [Collision][Land][Land_Local][-1]
         [Collision][Land][HeavyLand_Local][-1]
    3. **UI**
         [UI][ButtonClick][DefaultClick][-1]  /  [MainClick] / [ListClick] / [ExitCancel]
         [UI][ButtonOver][DefaultOver][-1]    /  [MainOver]  / [ListOver]
         [UI][PopupOpen][PopUpOpen][-1]       /  [PopUpClose]
         [UI][BGM][MainBGM][-1]               /  [RoomBGM] / [ScoreBGM] / [ServerSenceBGM] / [LuckyShopBGM]
    4. **HUD / Music (ambiente de partida)**
         [HUD][RoundStart][BGM][-1]  /  [In] / [Out] / [Impact]
         [HUD][RoundWin][BGM][-1]    /  [Impact]
         [HUD][RoundLose][BGM][-1]
         [HUD][TimeLimited][TimeLimited][-1]
         [HUD][KillImpact][01_HeadShot][-1]  /  [00_FirstKill] / [02_DubleKill] / [10_GodOfWar]
    5. **Voice callouts (idioma selecionado dinamicamente pelo game, Eng aqui)**
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Damaged][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Dying][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][LowHealth][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][GrenadeThrow][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Reloading][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][AmmoEmpty][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Killed][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][TakingWeapon][-1]
         [Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Respawn][-1]
    6. **System / Danger alarms**
         [System][DangerAlarm][BulletFlyBy][-1]
         [System][DangerAlarm][HeartBeat][-1]
         [System][DangerAlarm][ExplodeNear][-1]
         [System][Demolition][Planted][-1]      /  [Defused] / [Defusing] / [SetUnable]
         [System][Notice][LevelUp][-1]          /  [MissionStart] / [Purchased] / [Equiped]
         [System][Captain][EnemyLederKill][-1]  /  [AllyLederSelected] / [intro]
         [System][AttackAction][HeadHit][-1]    /  [DropWeapon] / [ZoomIn] / [ZoomOut]

Uso:
    # modo attach + hooks passivos — observa TUDO que o cliente toca
    python scripts/d187_frida_audio_expansion.py attach

    # categoria -> injetar preset
    python scripts/d187_frida_audio_expansion.py play --category reload --weapon AK47 --key 1
    python scripts/d187_frida_audio_expansion.py play --category ui     --sub ButtonClick --name MainClick
    python scripts/d187_frida_audio_expansion.py play --category hud    --sub RoundStart --name BGM
    python scripts/d187_frida_audio_expansion.py play --category voice  --name Damaged --char 2111099 --lang Eng
    python scripts/d187_frida_audio_expansion.py play --category footstep --surface FootStep_L_Local
    python scripts/d187_frida_audio_expansion.py play --category music  --name MainBGM
    python scripts/d187_frida_audio_expansion.py play --category raw    --event "[System][DangerAlarm][HeartBeat][-1]"

    # bateria completa — dispara 1 evento por categoria
    python scripts/d187_frida_audio_expansion.py sweep

Entrada esperada:
    - `TheRaw.exe` em execucao, idealmente dentro do lobby/partida
    - `Game\\FMOD\\Data\\TotalSound.fev` + CSVs extraidos (ver
      `scripts/extract_fmod_runtime.py`).

Saida:
    - JSONL em stdout + `targets/district-187/traffic/audio_exp_<timestamp>.log`.

Limitacoes:
    - O construtor de callouts de voz (`0x100FC760`) monta `Character_PM`
      token por token, o que o hook em `PlaySoundEvent` ainda captura
      intacto (o nome final chega pronto). Nao hookamos a construcao
      pois duplicaria eventos.
    - `g_pClientSoundMgr` em `0x10515A4C` so esta populado APOS a
      inicializacao do cliente (login completo + entrada em lobby).
      Em cena de login puro o RPC retorna `g_pClientSoundMgr == NULL`.
    - Alguns eventos requerem parametros FMOD runtime (ex.: `(distance)`
      em `Fire00`): o engine usa valor default do grupo — para probe
      estatico isso e suficiente.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime

try:
    import frida  # type: ignore
except ImportError:
    print("[ERR] Frida nao instalado. pip install frida-tools", file=sys.stderr)
    raise

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOG_DIR = os.path.join(ROOT, "targets", "district-187", "traffic")
os.makedirs(LOG_DIR, exist_ok=True)

# RVAs validados em `GameClient.dll` (client-rebirth, SHA256
# 803351b52cb11bc6ffeb1de4d32b56aa8ed4fc5ac7c277a4910bd5db4ce608fd).
OFFSET_PLAY_SOUND_EVENT   = 0x19CB0   # CClientSoundMgr::PlaySoundEvent
OFFSET_SOUND_EVENT_PARSER = 0x19210   # CClientSoundMgr::GetEvent (tokenizer)
OFFSET_WEAPONPV_MODELKEY  = 0x221D60  # CPlayerWeaponPV::ModelKey (fire/reload)
OFFSET_CHARFX_ATTR_READER = 0x05630   # xref: FootStepSound + Reload literals
OFFSET_UICLICK_A          = 0xB4850   # Scaleform UI click dispatcher #1
OFFSET_UICLICK_B          = 0xD9BA0   # Scaleform UI click dispatcher #2
OFFSET_UIBUTTON_FPU       = 0x1747E0  # UI button w/ FPU (slide/volume)
OFFSET_CALLOUT_BUILDER    = 0xFC760   # /Localizing/.../Character_PM.../AutoDialogue builder
OFFSET_CAPTAINFX_DISPATCH = 0x218EF0  # CCaptainFX::Dispatch
OFFSET_G_SOUNDMGR_PTR     = 0x515A4C  # g_pClientSoundMgr (ptr global)

# Chaves (3a coluna do CSV MainWeapon/SubWeapon/CloseWeapon/TacticalWeapon) ---
KEY_SELECT        = 4
KEY_CLIP_CHANGE   = 1   # Reload magazine
KEY_CLIP_FIX      = 2   # Mag out
KEY_BOLT_PULL     = 3   # Bolt pull / Slide In
KEY_SLIDE_OUT     = 2   # SubWeapon only
KEY_SLIDE_IN      = 3   # SubWeapon only
KEY_FIRE          = 6
KEY_SILENCED_FIRE = 8
KEY_ALT_FIRE      = 7
KEY_SETUP         = 3
KEY_ACTIVATE      = 1

# Presets prontos para cada categoria (eventos FMOD reais, validados contra
# `Game\\fmod\\data\\TotalSound.txt`).
PRESET_RELOAD = {
    "AK47":    f"[MainWeapon][AK47][{KEY_CLIP_CHANGE}][-1]",
    "M4A1":    f"[MainWeapon][M4A1][{KEY_CLIP_CHANGE}][-1]",
    "XM177":   f"[MainWeapon][XM177-EX][{KEY_CLIP_CHANGE}][-1]",
    "MP5":     f"[MainWeapon][MP5][{KEY_CLIP_CHANGE}][-1]",
    "AWM":     f"[MainWeapon][AWM][{KEY_BOLT_PULL}][-1]",      # sniper -> bolt
    "Glock18": f"[SubWeapon][Glock18][{KEY_SLIDE_OUT}][-1]",
    "Desert":  f"[SubWeapon][Desert][{KEY_SLIDE_OUT}][-1]",
}
PRESET_UI_CLICK = {
    "DefaultClick":        "[UI][ButtonClick][DefaultClick][-1]",
    "MainClick":           "[UI][ButtonClick][MainClick][-1]",
    "ListClick":           "[UI][ButtonClick][ListClick][-1]",
    "ExitCancel":          "[UI][ButtonClick][ExitCancel][-1]",
    "SpecialClick":        "[UI][ButtonClick][SpecialClick][-1]",
    "SubClick":            "[UI][ButtonClick][SubClick][-1]",
    "MachineBottonClick":  "[UI][ButtonClick][MachineBottonClick][-1]",
    "MachineListClick":    "[UI][ButtonClick][MachineListClick][-1]",
    "TitleUseClick":       "[UI][ButtonClick][TitleUseClick][-1]",
    "PopUpOpen":           "[UI][PopupOpen][PopUpOpen][-1]",
    "PopUpClose":          "[UI][PopupOpen][PopUpClose][-1]",
}
PRESET_UI_BGM = {
    "MainBGM":        "[UI][BGM][MainBGM][-1]",
    "RoomBGM":        "[UI][BGM][RoomBGM][-1]",
    "ScoreBGM":       "[UI][BGM][ScoreBGM][-1]",
    "ServerSenceBGM": "[UI][BGM][ServerSenceBGM][-1]",
    "LuckyShopBGM":   "[UI][BGM][LuckyShopBGM][-1]",
}
PRESET_HUD = {
    "RoundStart":  "[HUD][RoundStart][BGM][-1]",
    "RoundStart_In":  "[HUD][RoundStart][In][-1]",
    "RoundStart_Impact":  "[HUD][RoundStart][Impact][-1]",
    "RoundWin":    "[HUD][RoundWin][BGM][-1]",
    "RoundLose":   "[HUD][RoundLose][BGM][-1]",
    "RoundDraw":   "[HUD][RoundDraw][BGM][-1]",
    "TeamWin":     "[HUD][TeamWin][BGM][-1]",
    "TeamLose":    "[HUD][TeamLose][BGM][-1]",
    "TeamDraw":    "[HUD][TeamDraw][BGM][-1]",
    "Situation":   "[HUD][Situation][BGM][-1]",
    "RoleChange":  "[HUD][RoleChange][BGM][-1]",
    "TimeLimited": "[HUD][TimeLimited][TimeLimited][-1]",
    "FirstKill":   "[HUD][KillImpact][00_FirstKill][-1]",
    "HeadShot":    "[HUD][KillImpact][01_HeadShot][-1]",
    "DoubleKill":  "[HUD][KillImpact][02_DubleKill][-1]",
    "TripleKill":  "[HUD][KillImpact][03_TripleKill][-1]",
    "GodOfWar":    "[HUD][KillImpact][10_GodOfWar][-1]",
}
PRESET_FOOTSTEP = {
    "FootStep_L":        "[Collision][FootStep][FootStep_L][-1]",
    "FootStep_R":        "[Collision][FootStep][FootStep_R][-1]",
    "FootStep_L_Local":  "[Collision][FootStep][FootStep_L_Local][-1]",
    "FootStep_R_Local":  "[Collision][FootStep][FootStep_R_Local][-1]",
    "Land":              "[Collision][Land][Land][-1]",
    "Land_Local":        "[Collision][Land][Land_Local][-1]",
    "HeavyLand_Local":   "[Collision][Land][HeavyLand_Local][-1]",
    "ShellBounce":       "[Collision][ShellBounce][ShellBounce][-1]",
    "WeaponDrop":        "[Collision][WeaponDrop][WeaponDrop][-1]",
    "BulletImpact":      "[Collision][BulletImpact][BulletImpact][-1]",
}
PRESET_SYSTEM = {
    "BulletFlyBy":   "[System][DangerAlarm][BulletFlyBy][-1]",
    "HeartBeat":     "[System][DangerAlarm][HeartBeat][-1]",
    "ExplodeNear":   "[System][DangerAlarm][ExplodeNear][-1]",
    "BombPlanted":   "[System][Demolition][Planted][-1]",
    "BombDefusing":  "[System][Demolition][Defusing][-1]",
    "BombDefused":   "[System][Demolition][Defused][-1]",
    "BombUnable":    "[System][Demolition][SetUnable][-1]",
    "LevelUp":       "[System][Notice][LevelUp][-1]",
    "MissionStart": "[System][Notice][MissionStart][-1]",
    "Purchased":    "[System][Notice][Purchased][-1]",
    "Equiped":      "[System][Notice][Equiped][-1]",
    "LeaderKill":   "[System][Captain][EnemyLederKill][-1]",
    "LeaderSelect": "[System][Captain][EnemyLederSelected][-1]",
    "LeaderIntro":  "[System][Captain][intro][-1]",
    "HeadHit":      "[System][AttackAction][HeadHit][-1]",
    "DropWeapon":   "[System][AttackAction][DropWeapon][-1]",
    "ZoomIn":       "[System][AttackAction][ZoomIn][-1]",
    "ZoomOut":      "[System][AttackAction][ZoomOut][-1]",
    "Jump":         "[System][MovingAction][Jump][-1]",
    "LandMovement": "[System][MovingAction][Land][-1]",
    "Move":         "[System][MovingAction][Move][-1]",
    "WindowBreak":  "[System][ObjectAction][WindowBreak][-1]",
    "DoorOpen":     "[System][ObjectAction][Door_Open][-1]",
    "DoorClose":    "[System][ObjectAction][Door_Close][-1]",
}
# Callouts de voz. Char_PM2111098 (SWAT) e Char_PM2111099 (Gangster) estao em
# /Localizing/Eng/ (idioma Eng — ver nota `d187-fmod-audio-expansion-reload-ui-music.md`
# para a lista completa de idiomas).
VOICE_ACTIONS = [
    "Damaged", "Dying", "LowHealth", "Respawn", "Killed", "AmmoEmpty",
    "TakingWeapon", "Reloading", "GrenadeThrow", "Jump", "FromWater",
    "FromWaterDeep",
]

JS_HOOK = r"""
'use strict';

const OFFSET_PLAY_SOUND_EVENT   = %(playsound)d;
const OFFSET_SOUND_EVENT_PARSER = %(parser)d;
const OFFSET_WEAPONPV_MODELKEY  = %(modelkey)d;
const OFFSET_CHARFX_ATTR_READER = %(charfx)d;
const OFFSET_UICLICK_A          = %(ui_a)d;
const OFFSET_UICLICK_B          = %(ui_b)d;
const OFFSET_UIBUTTON_FPU       = %(ui_fpu)d;
const OFFSET_CALLOUT_BUILDER    = %(callout)d;
const OFFSET_CAPTAINFX_DISPATCH = %(captain)d;
const OFFSET_G_SOUNDMGR_PTR     = %(sndmgr)d;

function classify(name) {
    if (!name) return 'unknown';
    // Nome tipico: "[MainWeapon][AK47][6][-1]" ou
    //              "[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Damaged][-1]"
    if (name.indexOf('[Localizing]') === 0) return 'voice';
    if (name.indexOf('[UI][BGM]') === 0) return 'ui_bgm';
    if (name.indexOf('[UI]') === 0) return 'ui';
    if (name.indexOf('[HUD]') === 0) return 'hud';
    if (name.indexOf('[Collision][FootStep]') === 0) return 'footstep';
    if (name.indexOf('[Collision][Land]') === 0) return 'land';
    if (name.indexOf('[Collision]') === 0) return 'collision';
    if (name.indexOf('[System][DangerAlarm]') === 0) return 'danger';
    if (name.indexOf('[System][Demolition]') === 0) return 'demolition';
    if (name.indexOf('[System][Captain]') === 0) return 'captain';
    if (name.indexOf('[System][Notice]') === 0) return 'notice';
    if (name.indexOf('[System]') === 0) return 'system';
    if (name.indexOf('[MainWeapon]') === 0 || name.indexOf('[SubWeapon]') === 0
     || name.indexOf('[CloseWeapon]') === 0 || name.indexOf('[TacticalWeapon]') === 0) {
        // extrai a chave (3o token) para classificar fire vs reload
        const parts = name.replace(/^\[/, '').replace(/\]$/, '').split('][');
        if (parts.length >= 3) {
            const k = parseInt(parts[2], 10);
            if (k === 1 || k === 2 || k === 3) return 'weapon_reload';
            if (k === 6 || k === 8 || k === 7) return 'weapon_fire';
            if (k === 4) return 'weapon_select';
        }
        return 'weapon';
    }
    return 'other';
}

const mod = Process.findModuleByName('GameClient.dll');
if (!mod) {
    send({evt: 'error', msg: 'GameClient.dll nao esta carregado no processo alvo'});
} else {
    const base = mod.base;
    send({evt: 'init', base: base.toString(), module: 'GameClient.dll', size: mod.size});

    const playEv = new NativeFunction(
        base.add(OFFSET_PLAY_SOUND_EVENT),
        'pointer', ['pointer', 'pointer', 'int', 'int'], 'thiscall'
    );

    // 1) Hook universal em PlaySoundEvent — captura e CATEGORIZA tudo.
    //    Reaproveita o unico ponto de saida para o FMOD EventSystem.
    const counters = {total: 0};
    Interceptor.attach(base.add(OFFSET_PLAY_SOUND_EVENT), {
        onEnter(args) {
            try { this.ev = args[0].readCString(); } catch (_) { this.ev = '<unreadable>'; }
            this.cat = classify(this.ev);
            this.ts = Date.now();
        },
        onLeave(retval) {
            const handle = retval;
            const ok = handle && !handle.isNull();
            counters.total++;
            counters[this.cat] = (counters[this.cat] || 0) + 1;
            send({
                evt: 'PlaySoundEvent',
                ts: this.ts,
                cat: this.cat,
                name: this.ev,
                handle: handle.toString(),
                ok: ok,
                n: counters.total
            });
        }
    });

    // 2) Hook no tokenizer — captura o nome bruto ANTES do dispatch
    //    (útil se o `PlaySoundEvent` sofrer rewrite em alguma branch).
    Interceptor.attach(base.add(OFFSET_SOUND_EVENT_PARSER), {
        onEnter(args) {
            try { this.raw = args[0].readCString(); } catch (_) { this.raw = null; }
            if (this.raw) {
                send({evt: 'GetEvent', raw: this.raw, cat: classify(this.raw)});
            }
        }
    });

    // 3) Hooks de ORIGEM — mostram QUEM pediu o som, antes de PlaySoundEvent.
    //    CPlayerWeaponPV::ModelKey — animacao 1a pessoa (Fire/Reload/Bolt).
    Interceptor.attach(base.add(OFFSET_WEAPONPV_MODELKEY), {
        onEnter(args) {
            try {
                const k = args[0].readCString();
                if (k && k.length < 48) send({evt: 'src_WeaponPV_ModelKey', key: k});
            } catch (_) {}
        }
    });

    //    CCharacterFX::ReadAttr (parser Gamdb00p p/ FootStepSound/Reload).
    Interceptor.attach(base.add(OFFSET_CHARFX_ATTR_READER), {
        onEnter(args) {
            // args[0] = attribute name (ex.: "FootStepSound", "ReloadSound")
            try {
                const n = args[0].readCString();
                if (n && n.length < 32) send({evt: 'src_CharFX_Attr', attr: n});
            } catch (_) {}
        }
    });

    //    UI dispatchers (Scaleform GFx -> C++ ButtonClick).
    Interceptor.attach(base.add(OFFSET_UICLICK_A), {
        onEnter(args) { send({evt: 'src_UIClick_A', this_: this.context.ecx.toString()}); }
    });
    Interceptor.attach(base.add(OFFSET_UICLICK_B), {
        onEnter(args) { send({evt: 'src_UIClick_B', this_: this.context.ecx.toString()}); }
    });
    Interceptor.attach(base.add(OFFSET_UIBUTTON_FPU), {
        onEnter(args) { send({evt: 'src_UIButton_FPU', this_: this.context.ecx.toString()}); }
    });

    //    CCaptainFX::Dispatch — leaderkill/intro/select triggers.
    Interceptor.attach(base.add(OFFSET_CAPTAINFX_DISPATCH), {
        onEnter(args) { send({evt: 'src_CaptainFX', this_: this.context.ecx.toString()}); }
    });

    //    Callout builder (Localizing/Character_PM/AutoDialogue).
    Interceptor.attach(base.add(OFFSET_CALLOUT_BUILDER), {
        onEnter(args) { send({evt: 'src_CalloutBuilder'}); }
    });

    // RPC — injecao sintetica categorizada. ----------------------------
    rpc.exports.playEvent = function(eventName) {
        const sndMgr = base.add(OFFSET_G_SOUNDMGR_PTR).readPointer();
        if (sndMgr.isNull()) {
            return {ok: false, err: 'g_pClientSoundMgr e NULL (entre em uma partida/lobby)'};
        }
        const evPtr = Memory.allocUtf8String(eventName);
        const handle = playEv(sndMgr, evPtr, 0, -1);
        return {ok: !handle.isNull(), event: eventName, handle: handle.toString(),
                cat: classify(eventName)};
    };

    rpc.exports.counters = function() { return counters; };

    send({evt: 'hooks_installed',
          playsound: base.add(OFFSET_PLAY_SOUND_EVENT).toString(),
          parser: base.add(OFFSET_SOUND_EVENT_PARSER).toString(),
          modelkey: base.add(OFFSET_WEAPONPV_MODELKEY).toString(),
          charfx: base.add(OFFSET_CHARFX_ATTR_READER).toString(),
          ui_a: base.add(OFFSET_UICLICK_A).toString(),
          ui_b: base.add(OFFSET_UICLICK_B).toString(),
          ui_fpu: base.add(OFFSET_UIBUTTON_FPU).toString(),
          callout: base.add(OFFSET_CALLOUT_BUILDER).toString(),
          captain: base.add(OFFSET_CAPTAINFX_DISPATCH).toString()
    });
}
""" % {
    "playsound": OFFSET_PLAY_SOUND_EVENT,
    "parser":    OFFSET_SOUND_EVENT_PARSER,
    "modelkey":  OFFSET_WEAPONPV_MODELKEY,
    "charfx":    OFFSET_CHARFX_ATTR_READER,
    "ui_a":      OFFSET_UICLICK_A,
    "ui_b":      OFFSET_UICLICK_B,
    "ui_fpu":    OFFSET_UIBUTTON_FPU,
    "callout":   OFFSET_CALLOUT_BUILDER,
    "captain":   OFFSET_CAPTAINFX_DISPATCH,
    "sndmgr":    OFFSET_G_SOUNDMGR_PTR,
}


# -------------------- Helpers: construcao de eventos -----------------------

def build_event(args) -> str:
    cat = args.category
    if cat == "raw":
        if not args.event:
            raise SystemExit("--event obrigatorio para --category raw")
        return args.event
    if cat == "reload":
        w = args.weapon or "AK47"
        preset = PRESET_RELOAD.get(w)
        if preset and args.key is None:
            return preset
        key = args.key if args.key is not None else KEY_CLIP_CHANGE
        table = "SubWeapon" if w in ("Glock18", "Desert") else "MainWeapon"
        return f"[{table}][{w}][{key}][-1]"
    if cat == "ui":
        sub = args.sub or "ButtonClick"
        name = args.name or "DefaultClick"
        key = PRESET_UI_CLICK.get(name)
        if key and sub == "ButtonClick":
            return key
        return f"[UI][{sub}][{name}][-1]"
    if cat == "music":
        name = args.name or "MainBGM"
        return PRESET_UI_BGM.get(name, f"[UI][BGM][{name}][-1]")
    if cat == "hud":
        sub = args.sub or "RoundStart"
        name = args.name or "BGM"
        preset_key = f"{sub}_{name}" if name != "BGM" else sub
        return PRESET_HUD.get(preset_key, f"[HUD][{sub}][{name}][-1]")
    if cat == "footstep":
        surface = args.surface or "FootStep_L_Local"
        return PRESET_FOOTSTEP.get(surface, f"[Collision][FootStep][{surface}][-1]")
    if cat == "voice":
        name = args.name or "Damaged"
        char = args.char or "2111099"
        lang = args.lang or "Eng"
        local = "_Local" if args.local_voice else ""
        return f"[Localizing][{lang}][Character_PM{char}][AutoDialogue{local}][{name}][-1]"
    if cat == "system":
        name = args.name or "HeartBeat"
        return PRESET_SYSTEM.get(name, f"[System][DangerAlarm][{name}][-1]")
    raise SystemExit(f"categoria desconhecida: {cat}")


# -------------------- CLI helpers ------------------------------------------

def _find_pid(process_name: str = "TheRaw.exe"):
    for p in frida.enumerate_processes():
        if p.name.lower() == process_name.lower():
            return p.pid
    return None


def _open_log():
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path = os.path.join(LOG_DIR, f"audio_exp_{stamp}.log")
    return open(path, "a", encoding="utf-8"), path


def _attach_and_run(args, inject_queue=None):
    pid = args.pid or _find_pid(args.process)
    if not pid:
        print(f"[ERR] Processo {args.process} nao encontrado.")
        return 2

    log_f, log_path = _open_log()
    print(f"[+] Attached pid={pid} process={args.process} log={log_path}")

    session = frida.attach(pid)
    script = session.create_script(JS_HOOK, runtime="v8")

    def on_message(message, _data):
        payload = message.get("payload", message)
        line = f"[{datetime.now():%H:%M:%S.%f}] {json.dumps(payload, default=str)}\n"
        sys.stdout.write(line)
        sys.stdout.flush()
        log_f.write(line)
        log_f.flush()

    script.on("message", on_message)
    script.load()

    if inject_queue:
        print(f"[~] Aguardando {args.delay}s antes de injetar presets...")
        time.sleep(args.delay)
        for ev in inject_queue:
            print(f"[>] playEvent('{ev}')")
            r = script.exports_sync.play_event(ev)
            log_f.write(json.dumps({"rpc_play": ev, "result": r}, default=str) + "\n")
            print(f"    -> {json.dumps(r, default=str)}")
            time.sleep(args.gap)

    try:
        print("[*] Observando. Ctrl+C para sair.")
        while True:
            time.sleep(1.0)
    except KeyboardInterrupt:
        try:
            counts = script.exports_sync.counters()
            print("\n[+] Counters:", json.dumps(counts, default=str))
            log_f.write(json.dumps({"counters": counts}, default=str) + "\n")
        except Exception:
            pass
        print("[+] Encerrando.")
    finally:
        try:
            script.unload()
        except Exception:
            pass
        session.detach()
        log_f.close()
    return 0


# -------------------- Subcomandos ------------------------------------------

def cmd_attach(args):
    return _attach_and_run(args)


def cmd_play(args):
    ev = build_event(args)
    print(f"[+] Evento montado: {ev}")
    return _attach_and_run(args, inject_queue=[ev])


def cmd_sweep(args):
    queue = [
        PRESET_RELOAD["AK47"],
        PRESET_RELOAD["M4A1"],
        PRESET_RELOAD["AWM"],
        PRESET_RELOAD["Glock18"],
        PRESET_UI_CLICK["MainClick"],
        PRESET_UI_CLICK["ListClick"],
        PRESET_UI_CLICK["PopUpOpen"],
        PRESET_UI_BGM["MainBGM"],
        PRESET_UI_BGM["RoomBGM"],
        PRESET_HUD["RoundStart"],
        PRESET_HUD["HeadShot"],
        PRESET_HUD["TimeLimited"],
        PRESET_FOOTSTEP["FootStep_L_Local"],
        PRESET_FOOTSTEP["Land_Local"],
        PRESET_SYSTEM["HeartBeat"],
        PRESET_SYSTEM["BulletFlyBy"],
        PRESET_SYSTEM["BombPlanted"],
        PRESET_SYSTEM["LeaderKill"],
        PRESET_SYSTEM["HeadHit"],
        PRESET_SYSTEM["ZoomIn"],
        # Voice (Gangster EN)
        "[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Damaged][-1]",
        "[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][AmmoEmpty][-1]",
        "[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][GrenadeThrow][-1]",
        "[Localizing][Eng][Character_PM2111099][AutoDialogue_Local][Killed][-1]",
        # Voice (SWAT EN)
        "[Localizing][Eng][Character_PM2111098][AutoDialogue_Local][Reloading][-1]",
    ]
    return _attach_and_run(args, inject_queue=queue)


# -------------------- Argparse ---------------------------------------------

def _add_common(sp):
    sp.add_argument("--pid", type=int, default=None)
    sp.add_argument("--process", default="TheRaw.exe")
    sp.add_argument("--delay", type=float, default=10.0,
                    help="Segundos antes do 1o RPC (tempo p/ entrar em cena).")
    sp.add_argument("--gap", type=float, default=0.8,
                    help="Intervalo entre injecoes consecutivas.")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="District 187 — FMOD Audio Expansion Hook")
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("attach", help="Attach + hooks passivos (so observa).")
    _add_common(a)

    pl = sub.add_parser("play", help="Attach + injetar 1 preset.")
    _add_common(pl)
    pl.add_argument("--category", required=True,
                    choices=["reload", "ui", "music", "hud", "footstep",
                             "voice", "system", "raw"])
    pl.add_argument("--weapon", default=None, help="AK47 | M4A1 | XM177 | MP5 | AWM | Glock18 | Desert ...")
    pl.add_argument("--sub", default=None, help="Subgrupo FMOD (ButtonClick, ButtonOver, PopupOpen, RoundStart, ...)")
    pl.add_argument("--name", default=None, help="Nome final do evento (MainClick, HeadShot, MainBGM, Damaged, HeartBeat, ...)")
    pl.add_argument("--key", type=int, default=None, help="Chave FMOD (override).")
    pl.add_argument("--surface", default=None, help="FootStep_L_Local, FootStep_R, Land_Local, HeavyLand_Local, ...")
    pl.add_argument("--char", default=None, help="ID do personagem (2111098 SWAT, 2111099 Gangster).")
    pl.add_argument("--lang", default="Eng", help="Idioma do callout (Eng, Kor, Tur, Arab, Global).")
    pl.add_argument("--local-voice", action="store_true", help="Usa AutoDialogue_Local (jogador local).")
    pl.add_argument("--event", default=None, help="Raw event (categoria=raw).")
    pl.set_defaults(func=cmd_play)

    sw = sub.add_parser("sweep", help="Attach + bateria de 1 evento por categoria.")
    _add_common(sw)
    sw.set_defaults(func=cmd_sweep)

    a.set_defaults(func=cmd_attach)
    return p


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
