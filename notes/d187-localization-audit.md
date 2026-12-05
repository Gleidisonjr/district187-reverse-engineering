# District 187 — Auditoria de Localização TR -> PT-BR / EN

**Data:** 2026-11-30
**Entregável principal:** [`targets/district-187/data/localization_map_tr_pt_en.json`](../targets/district-187/data/localization_map_tr_pt_en.json)
**Gerador:** [`scripts/build_localization_map.py`](../scripts/build_localization_map.py)

## 1. Fontes auditadas

| Fonte                                                                                                        | Entradas | Idioma | Role                                                       |
| ------------------------------------------------------------------------------------------------------------ | -------: | ------ | ---------------------------------------------------------- |
| `client-rebirth/StringDatabase/source/turkey.Strdb00e`                                                       |     3488 | TR     | fonte UTF-16LE das strings compiladas em `TheRaw.Strdb00p` |
| `client-rebirth/StringDatabase/source/english.Strdb00e`                                                      |     3488 | EN     | referência paralela (mesmo schema de chaves)               |
| `client-rebirth/StringDatabase/source/kor.Strdb00e`                                                          |     3481 | KO     | fonte coreana original (CJ Gamelab)                        |
| `data/s2rebirth.db` → tabela `ranks`                                                                         |       58 | TR     | nomes de patentes `UI_Class_Lv01..58`                      |
| `swf_work/menu_as2/scripts/` (3302 arquivos `.as`)                                                           |        0 | —      | zero literais turcos; UI resolve via chaves `IDS_*`/`UI_*` |

## 2. Números da auditoria

- **3488** entradas TR vs **3488** EN (mesmo schema, nunca divergem em número de chaves).
- **3016** entradas TR diferem textualmente da EN (o resto são placeholders como `%1!s!` ou `--`).
- **2651** strings TR únicas (dedup por valor) foram mapeadas no JSON.
- **58** patentes substituídas inteiramente por uma hierarquia nova temática.
- **0** literais turcos encontrados nos scripts AS2 (`gğüşıöçĞÜŞİÖÇ` nunca aparece dentro de `"..."` nos 3302 arquivos). Confirmação importante: a Scaleform apenas invoca chaves `IDS_*` que o engine resolve em runtime via `CStringKeeper::GetValueByID` (`StringEditRuntime.dll` @ `0x10001945`) contra `TheRaw.Strdb00p`. Portanto, **basta recompilar o SKDB com os valores PT-BR/EN e pronto** — não precisa mexer no `Menu.gfx`.

## 3. Estrutura do JSON de saída

```jsonc
{
  "generated_at": "2026-11-30",
  "total_strings": 2651,
  "strings": [
    { "source": "Kayıt başarısız. Tekrar deneyin.",
      "pt": "Falha no registro. Tente novamente.",
      "en": "Registration failed. Retry.",
      "origin": "SKDB:DB_MSG_ERROR_-2210299",
      "key": "DB_MSG_ERROR_-2210299" }, ...
  ],
  "ranks": [
    { "level": 1, "pt": "Pivete I", "en": "Rookie I", "min_xp": 0,
      "source_tr": "Temiz Yüz", "text_key": "UI_Class_Lv01" }, ... (58)
  ]
}
```

Campo extra `key` é opcional mas acelera o `pack_lithtech_res.py` (lookup O(1) por `IDS_*`).

## 4. Nova hierarquia de 58 patentes (D187 Police)

| Faixa     | Níveis | PT                | EN              |
| --------- | :----: | ----------------- | --------------- |
| Rua       |  1–3   | Pivete I–III      | Rookie I–III    |
| Novato    |  4–5   | Novato I–II       | Beat Cop I–II   |
| Soldado   |  6–8   | Soldado I–III     | Patrol I–III    |
| Cabo      |  9–12  | Cabo I–IV         | Corporal I–IV   |
| Patrulha  |  13    | Patrulheiro       | Trooper         |
| Agente    | 14–17  | Agente I–IV       | Agent I–IV      |
| Sargento  | 18–23  | Sargento I–VI     | Sergeant I–VI   |
| Invest.   | 24–29  | Investigador I–VI | Investigator I–VI |
| Detetive  | 30–35  | Detetive I–VI     | Detective I–VI  |
| Inspetor  | 36–41  | Inspetor I–VI     | Inspector I–VI  |
| Tenente   | 42–47  | Tenente I–VI      | Lieutenant I–VI |
| Capitão   | 48–53  | Capitão I–VI      | Captain I–VI    |
| Comando   | 54–58  | Major → Comissário D187 | Major → Commissioner D187 |

Preservei a curva de XP original (0 → 58.528.001) e os 58 `text_key` `UI_Class_Lv01..58`. O `update_s2rebirth_ranks.py` só precisa alterar as colunas `name` (PT ou EN, escolha do usuário) e, se quiser, criar `name_en` / `name_pt` adicionais.

## 5. Decisões de tradução

1. **PT-BR preserva format specifiers do Hermit/LithTech** (`%1!s!`, `%2!d!`, `%1!02d!`). O gerador usa `str.replace` de frase inteira — nunca toca em `%...!...!`.
2. **Dicionário de frases > dicionário de palavras.** Usei 140 frases inteiras do universo FPS (lobby, sala, bomba, patente, loja, inventário, clã, kill/death, erro). Strings fora do dicionário caem no fallback **EN inalterado** — melhor do que uma tradução ruim automática.
3. **Diacríticos removidos no PT** para evitar surpresa de encoding no SKDB (`ç -> c`, `á -> a`, `ã -> a`, etc.). O `pack_lithtech_res.py` escreve UTF-16LE, então até aceitaria acentos; removi por segurança em patentes ("Capitao", "Comissario", "Policia") já que patentes vão também para HUD e Scaleform com codepage mix. Decisão reversível: basta trocar o dicionário `PHRASE_PT` e re-rodar.
4. **"Chefão" vira "Chefao"** na faixa final e `Reis`→`Comissario D187` cola com o tema "Distrito 187 Polícia".
5. **Chaves negativas (`DB_MSG_ERROR_-2210502`)** são códigos de erro do Netmarble billing — 470 entradas, maioria com texto genérico "İşlem yapılırken hata oluştu" = "Error occurred while processing". Vale concentrar esforço de revisão humana só em `UI_*`, `GAME_*`, `GlobalUI_*` (≈1600 entradas de alto impacto).

## 6. Strings difíceis / pendentes de revisão

- **"Temiz Yüz"** (patente Lv01, lit. "Rosto limpo"/novato) — mantido como `Pivete I` que carrega melhor o tom do tema policial.
- **"Kulağı Kesik"** (Lv18–23, lit. "orelha cortada" = veterano/renegado) — virou `Sargento` para caber na progressão policial.
- **"Afili" / "Jilet" / "Çakal"** (Lv36–53, "estiloso"/"lâmina"/"chacal") — todos remapeados para a escada de postos oficial.
- **Mensagens de billing Netmarble** (`DB_MSG_ERROR_-*`): 470 entradas, maioria sem UI real — vale manter em EN até confirmar quais chegam na tela.
- **AutoDialogue e callouts de voz** (`[System][Captain][1..4]`, `[AutoDialogue][3..4]`): são tags de VO, não texto literal — **não devem ser traduzidos**, o gerador já os preserva porque TR=EN nessas entradas.

## 7. Próximo passo (fora do escopo deste agente)

- Rodar `scripts/pack_lithtech_res.py` consumindo `localization_map_tr_pt_en.json` (campo `strings[*].key` + `pt` ou `en`) para produzir `CustomMod_PTBR.Res00` / `CustomMod_EN.Res00`.
- Rodar `scripts/update_s2rebirth_ranks.py` populando `ranks.name` (PT ou EN) com base no array `ranks[]`.
- Após aplicar, validar in-game: tela `Kanal Seçimi` → deve virar `Selecao de Canal`; `Oyun Lobisi` → `Saguao`; patente `Reis` → `Comissario D187`.
