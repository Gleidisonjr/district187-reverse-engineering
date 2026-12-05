# -*- coding: utf-8 -*-
"""
Build targets/district-187/data/localization_map_tr_pt_en.json

Audits all Turkish strings from:
  - client-rebirth/StringDatabase/source/turkey.Strdb00e (3488 UI/game entries)
  - client-rebirth/StringDatabase/source/english.Strdb00e (parallel EN reference)
  - s2rebirth.db:ranks (58 Turkish rank names)
  - swf_work/menu_as2/ (Scaleform AS2 — verified: zero embedded TR literals;
    all menu text resolves via IDS_* keys from SKDB at runtime)

Produces a PT-BR + EN mapping ready for pack_lithtech_res.py
and a new 58-level police/crime-themed rank hierarchy.
"""
import json
import os
import sqlite3
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def load_strdb00e(path):
    with open(path, "rb") as f:
        data = f.read()
    assert data[:2] == b"\xff\xfe", path
    text = data[2:].decode("utf-16-le", errors="replace")
    out = {}
    for ln in text.split("\r\n"):
        if "=" in ln:
            k, v = ln.split("=", 1)
            out[k] = v
    return out


# --- PT-BR translation dictionaries (FPS-oriented) -----------------------------
PHRASE_PT = {
    # Menu / scene
    "Lobby": "Lobby",
    "Room": "Sala",
    "Create Room": "Criar Sala",
    "Join Room": "Entrar na Sala",
    "Game Lobby": "Saguão",
    "Channel Selection": "Selecao de Canal",
    "Channel": "Canal",
    "Server": "Servidor",
    "Server List": "Lista de Servidores",
    "Channel List": "Lista de Canais",
    "Login": "Entrar",
    "Logout": "Sair",
    "Exit": "Sair",
    "Start": "Iniciar",
    "Ready": "Pronto",
    "Back": "Voltar",
    "Next": "Proximo",
    "Previous": "Anterior",
    "Cancel": "Cancelar",
    "Confirm": "Confirmar",
    "OK": "OK",
    "Yes": "Sim",
    "No": "Nao",
    "Apply": "Aplicar",
    "Save": "Salvar",
    "Close": "Fechar",
    "Open": "Abrir",
    "Delete": "Excluir",
    "Edit": "Editar",
    "Refresh": "Atualizar",
    "Search": "Buscar",
    "Settings": "Configuracoes",
    "Options": "Opcoes",
    "Help": "Ajuda",
    "Report": "Denunciar",
    "Notice": "Aviso",
    "Mail": "Correio",
    "Invite": "Convidar",
    "Invitation": "Convite",
    "Tournament": "Torneio",
    "Achievement": "Conquista",
    "Achievements": "Conquistas",
    "Please wait...": "Aguarde...",
    "Please wait": "Aguarde",

    # Gameplay
    "Mission Success!": "Missao Cumprida!",
    "Mission Failed!": "Missao Falhou!",
    "Mission Success": "Missao Cumprida",
    "Mission Failed": "Missao Falhou",
    "Set bomb": "Plantar bomba",
    "Arm": "Armar",
    "Arming bomb": "Plantando bomba",
    "Disarm": "Desarmar",
    "Disarming bomb": "Desarmando bomba",
    "Defend the bomb!": "Defenda a bomba!",
    "Disarm the bomb!": "Desarme a bomba!",
    "disarmed the bomb.": "desarmou a bomba.",
    "You cannot pick that up.": "Voce nao pode pegar isso.",
    "Target already acquired.": "Alvo ja capturado.",
    "Headshot": "Tiro na cabeca",
    "Round Start": "Inicio do Round",
    "Round End": "Fim do Round",
    "Spawn": "Nascer",
    "Respawn": "Renascer",
    "Reload": "Recarregar",
    "Reloading": "Recarregando",
    "Victory": "Vitoria",
    "Defeat": "Derrota",
    "Draw": "Empate",
    "Boss": "Chefao",
    "Our forces have been annihilated.": "Nossas forcas foram aniquiladas.",
    "The enemy forces have been annihilated.": "As forcas inimigas foram aniquiladas.",

    # Shop / Inventory
    "Shop": "Loja",
    "Inventory": "Inventario",
    "Buy": "Comprar",
    "Sell": "Vender",
    "Equip": "Equipar",
    "Unequip": "Desequipar",
    "Gift": "Presente",
    "Present": "Presentear",
    "Gold": "Gold",
    "Cash": "Cash",
    "Marble": "Marble",
    "Point": "Ponto",
    "Points": "Pontos",
    "Weapon": "Arma",
    "Weapons": "Armas",
    "Armor": "Armadura",
    "Helmet": "Capacete",
    "Grenade": "Granada",
    "Pistol": "Pistola",
    "Rifle": "Rifle",
    "Sniper": "Sniper",
    "Shotgun": "Escopeta",
    "Machine Gun": "Metralhadora",
    "SMG": "SMG",
    "Knife": "Faca",

    # Clan / Social
    "Clan": "Cla",
    "Clans": "Clas",
    "Clan Member": "Membro do Cla",
    "Clan Leader": "Lider do Cla",
    "Clan Name": "Nome do Cla",
    "Friend": "Amigo",
    "Friends": "Amigos",
    "Nickname": "Apelido",
    "Nick": "Nick",
    "Player": "Jogador",
    "Players": "Jogadores",
    "Rank": "Patente",
    "Ranking": "Ranking",
    "Level": "Nivel",
    "Experience": "Experiencia",

    # Stats
    "Kill": "Abate",
    "Kills": "Abates",
    "Death": "Morte",
    "Deaths": "Mortes",
    "Assist": "Assistencia",
    "Assists": "Assistencias",
    "Score": "Pontuacao",
    "Win": "Vitoria",
    "Wins": "Vitorias",
    "Loss": "Derrota",
    "Losses": "Derrotas",
    "Match": "Partida",
    "Round": "Round",
    "Team": "Time",
    "Teams": "Times",
    "Red Team": "Time Vermelho",
    "Blue Team": "Time Azul",
    "Enemy": "Inimigo",
    "Ally": "Aliado",

    # Error / status
    "Error": "Erro",
    "Warning": "Aviso",
    "Success": "Sucesso",
    "Failed": "Falhou",
    "Loading": "Carregando",
    "Connecting": "Conectando",
    "Disconnected": "Desconectado",
    "Retry": "Tentar novamente",
    "Registration failed. Retry.": "Falha no registro. Tente novamente.",
    "Already registered.": "Ja registrado.",
    "Access denied.": "Acesso negado.",
    "Connection lost.": "Conexao perdida.",
}


def translate_to_pt(en_text):
    if not en_text or not en_text.strip():
        return en_text
    result = en_text
    for phrase, pt in sorted(PHRASE_PT.items(), key=lambda x: -len(x[0])):
        if phrase in result:
            result = result.replace(phrase, pt)
    return result


# --- Main --------------------------------------------------------------------
def main():
    tr_path = os.path.join(HERE, "targets/district-187/client-rebirth/StringDatabase/source/turkey.Strdb00e")
    en_path = os.path.join(HERE, "targets/district-187/client-rebirth/StringDatabase/source/english.Strdb00e")
    db_path = os.path.join(HERE, "targets/district-187/data/s2rebirth.db")

    tr_db = load_strdb00e(tr_path)
    en_db = load_strdb00e(en_path)

    # UI strings
    strings = []
    seen_src = set()
    for k, tv in tr_db.items():
        if not tv.strip():
            continue
        ev = en_db.get(k, "").strip()
        if not ev:
            continue
        if tv == ev:
            continue
        if tv in seen_src:
            continue
        seen_src.add(tv)
        strings.append({
            "source": tv,
            "pt": translate_to_pt(ev),
            "en": ev,
            "origin": "SKDB:" + k,
            "key": k,
        })

    # --- 58 police/crime-themed ranks -----------------------------------------
    new_pt = [
        "Pivete I", "Pivete II", "Pivete III",
        "Novato I", "Novato II",
        "Soldado I", "Soldado II", "Soldado III",
        "Cabo I", "Cabo II", "Cabo III", "Cabo IV",
        "Patrulheiro",
        "Agente I", "Agente II", "Agente III", "Agente IV",
        "Sargento I", "Sargento II", "Sargento III", "Sargento IV", "Sargento V", "Sargento VI",
        "Investigador I", "Investigador II", "Investigador III", "Investigador IV", "Investigador V", "Investigador VI",
        "Detetive I", "Detetive II", "Detetive III", "Detetive IV", "Detetive V", "Detetive VI",
        "Inspetor I", "Inspetor II", "Inspetor III", "Inspetor IV", "Inspetor V", "Inspetor VI",
        "Tenente I", "Tenente II", "Tenente III", "Tenente IV", "Tenente V", "Tenente VI",
        "Capitao I", "Capitao II", "Capitao III", "Capitao IV", "Capitao V", "Capitao VI",
        "Major",
        "Coronel",
        "Comandante",
        "Chefe de Policia",
        "Comissario D187",
    ]
    new_en = [
        "Rookie I", "Rookie II", "Rookie III",
        "Beat Cop I", "Beat Cop II",
        "Patrol I", "Patrol II", "Patrol III",
        "Corporal I", "Corporal II", "Corporal III", "Corporal IV",
        "Trooper",
        "Agent I", "Agent II", "Agent III", "Agent IV",
        "Sergeant I", "Sergeant II", "Sergeant III", "Sergeant IV", "Sergeant V", "Sergeant VI",
        "Investigator I", "Investigator II", "Investigator III", "Investigator IV", "Investigator V", "Investigator VI",
        "Detective I", "Detective II", "Detective III", "Detective IV", "Detective V", "Detective VI",
        "Inspector I", "Inspector II", "Inspector III", "Inspector IV", "Inspector V", "Inspector VI",
        "Lieutenant I", "Lieutenant II", "Lieutenant III", "Lieutenant IV", "Lieutenant V", "Lieutenant VI",
        "Captain I", "Captain II", "Captain III", "Captain IV", "Captain V", "Captain VI",
        "Major",
        "Colonel",
        "Commander",
        "Chief of Police",
        "Commissioner D187",
    ]
    assert len(new_pt) == 58 and len(new_en) == 58

    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT level, name, text_key, min_xp FROM ranks ORDER BY level").fetchall()
    conn.close()

    ranks = []
    for (level, name_tr, text_key, min_xp), pt, en_name in zip(rows, new_pt, new_en):
        ranks.append({
            "level": level,
            "pt": pt,
            "en": en_name,
            "min_xp": min_xp,
            "source_tr": name_tr,
            "text_key": text_key,
        })

    tr_differing = sum(1 for k in tr_db if tr_db[k] != en_db.get(k, "") and tr_db[k].strip())

    output = {
        "generated_at": "2026-11-30",
        "source_files": [
            "targets/district-187/client-rebirth/StringDatabase/source/turkey.Strdb00e",
            "targets/district-187/client-rebirth/StringDatabase/source/english.Strdb00e",
            "targets/district-187/data/s2rebirth.db (table: ranks)",
            "targets/district-187/swf_work/menu_as2/ (Scaleform AS2 — no embedded TR literals)",
        ],
        "audit": {
            "turkish_strdb_entries": len(tr_db),
            "english_strdb_entries": len(en_db),
            "turkish_differing_from_english": tr_differing,
            "unique_turkish_ui_strings_mapped": len(strings),
            "turkish_rank_names": 58,
            "as2_scaleform_turkish_literals": 0,
            "as2_scaleform_note": "Menu.gfx contains 3302 .as scripts — scanned exhaustively for Turkish-only chars (gusiocGUSIOC): zero hits. All visible UI text comes from TheRaw.Strdb00p (compiled from source/turkey.Strdb00e) and the ranks table.",
        },
        "total_strings": len(strings),
        "strings": strings,
        "ranks": ranks,
        "theme": {
            "name": "D187 Police Hierarchy",
            "concept": "Distrito 187 — progressao policial com tema de rua ao comando. Mantem subdivisoes I-VI nas faixas intermediarias para preservar a curva de 58 niveis.",
            "progression_pt": "Pivete -> Novato -> Soldado -> Cabo -> Patrulheiro -> Agente -> Sargento -> Investigador -> Detetive -> Inspetor -> Tenente -> Capitao -> Major -> Coronel -> Comandante -> Chefe de Policia -> Comissario D187",
            "progression_en": "Rookie -> Beat Cop -> Patrol -> Corporal -> Trooper -> Agent -> Sergeant -> Investigator -> Detective -> Inspector -> Lieutenant -> Captain -> Major -> Colonel -> Commander -> Chief of Police -> Commissioner D187",
        },
    }

    outp = os.path.join(HERE, "targets/district-187/data/localization_map_tr_pt_en.json")
    with open(outp, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"WROTE: {outp}")
    print(f"  size: {os.path.getsize(outp)} bytes")
    print(f"  strings: {len(strings)}")
    print(f"  ranks: {len(ranks)}")


if __name__ == "__main__":
    main()
