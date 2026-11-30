# District 187 — Tierlist de Nomes de Bots PvE (160 nicks)

**Arquivo de dados:** [`targets/district-187/data/bot_names_tierlist.json`](../targets/district-187/data/bot_names_tierlist.json)
**Gerado em:** 2026-11-30
**Total:** 160 nicks únicos distribuídos em 8 tiers (20 por tier).
**Validação:** `UNIQUE: 160 / DUPES: set()` — nenhum nome colide entre tiers.

---

## Resumo da pesquisa

### Fontes consultadas via WebSearch

1. **HLTV Top 20 Players of 2025** (dotesports, hltv.org, liquipedia) — base canônica para Radiante/Mestre em CS2.
2. **VCT Champions 2026** (thespike.gg, rib.gg, Liquipedia VCT 2026) — LOUD campeão em Shanghai; estatísticas de `erde`, `tkzin`, `kamo`, `lukxo`, `Timotino`, `trexx`, `Dambi`.
3. **Cenário brasileiro CS2 2026** (maisesports, pichauarena, dust2) — `KSCERATO` #9 HLTV 2025, `insani` MVP CS Asia, `latto`, `dumau`, `vsm`.
4. **CS 1.6 legends** (hotspawn, draft5, csdownload.net, Wikipedia GeT_RiGhT/Neo) — Golden Five polonês, era NiP sueca, `cogu` BR com maior rating 1.6 histórico (1.26).
5. **Streamers FPS BR 2026** (olhardigital, creators-brazil, negociosegames) — Gaules dominando CS BR com 95M hours watched, Nobru/Fluxo no Free Fire, ecossistema LOUD.
6. **Políticos BR 2026** (metropoles, ABC News, Diário do Centro do Mundo) — Lula reeleito, memes pós-primeiro turno sobre Flávio Bolsonaro, Tarcísio/Republicanos.
7. **Copa 2026 Seleção Brasileira** (Olympics.com, band.com.br, Goal) — convocação Ancelotti: Neymar, Vinicius Jr, Casemiro, Raphinha, Marquinhos, Militão, Alisson, Endrick.
8. **Pop culture BR** (yahoo, know-your-meme, tvglobo-fandom) — Faustão "tá pegando fogo bicho", Silvio Santos "Raça Negra", Chacrinha, Trapalhões, Chaves.

---

## Preview (3 nomes por tier)

| Tier | MMR | Nicks (amostra) |
|------|-----|-----------------|
| **Radiante** | 2400–3000 | `ZyW0o_TM`, `d0nk17`, `T3nZ` |
| **Mestre** | 2100–2400 | `dev1ce__`, `XANTARES_T`, `m0NESY_` → *(nota: m0NESY está em Radiante; aqui: `nAtS_quiet`)* |
| **Diamante** | 1800–2100 | `KSCERATO_BR`, `FalleN_igl`, `insani_14R` |
| **Platina** | 1500–1800 | `NEO_GOAT`, `f0rest_sw`, `cogu_br16` |
| **Ouro** | 1200–1500 | `Gaules_TM`, `nobru_fluxo`, `alanzoka_lag` |
| **Prata** | 900–1200 | `Dr_Lula_Silva`, `Bolsonerd_22`, `Ciro_1x1` |
| **Bronze** | 600–900 | `Hulk_do_AWP`, `Neymar_Lag`, `Vini_Jr_0ping` |
| **Ferro** | 100–600 | `Faustao_1x1`, `Silvio_HS`, `Ze_Carioca_rush` |

Cada tier traz `reaction_time_ms` e `accuracy_pct` já parametrizados para alimentar o `NavMeshBotDirector` (`d187_dedicated_gateway.py`) e a curva Elo/DDA (`d187_mmr_engine.py`).

---

## Notas sobre tiers difíceis

### Radiante vs Mestre — decisão de corte
A HLTV Top 20 2025 serve como linha de água: **#1–#8 (ZywOo, donk, ropz, m0NESY, sh1ro, molodoy, flameZ, frozen) + MVPs do VCT Champions 2026 (LOUD)** ficaram em Radiante. Os demais Top 20 CS2 (`XANTARES`, `Twistzz`, `mezii`, `Senzu`, `torzsi`, `iM`, `b1t`) mais lendas Valorant (`ScreaM`, `cNed`, `nAts`) formaram o Mestre. Critério: Radiante = múltiplos MVPs ou rating ≥ 1.25 em majors 2025–26.

### Diamante (BRs) — escassez de top-tier atual
A cena BR em 2026 tem **apenas KSCERATO no Top 20 HLTV**. Para completar 20 nomes recorri a: (a) staff atual da FURIA (`yuurih`, `FalleN`, `YEKINDAR`, `molodoy`); (b) destaque CS Asia 2026 (`latto`, `insani`, `dumau`); (c) roster paiN (`vsm`, `biguzera`, `snow`, `exit`); (d) Legacy (`nqz`, `dgt`); (e) lendas recentes (`fer`, `HEN1`, `LUCAS1`, `kNgV`, `chelo`, `arT`, `saffee`). Mistura respeita o escopo "ativos em 2026" com fallback para a diáspora recente.

### Ouro (streamers FPS) — foi complicado
Muitos top streamers BR migraram para variety/RPG (`cellbit`, `alanzoka`) ou Free Fire mobile (`nobru`). O único streamer FPS puro com audiência massiva em 2026 é **Gaules**. Preenchi com: (a) ecossistema LOUD/Fluxo (que produz o conteúdo Valorant/CS do país); (b) ex-pros que viraram streamer (`YoDa`, `Pac`); (c) nicks genéricos de criadores FPS Twitch BR (`fallenKid__`, `MeuRushB`, `Rakin__`). Honesto: 5 dos 20 do Ouro são "arquétipos" de streamer, não pessoas específicas — isso é intencional para não inflar com nomes irrelevantes.

### Platina (CS 1.6) — rico, sobrou material
Golden Five polonês (`NEO`, `TaZ`, `LoorD`, `kuben`, `pashaBiceps`) + era NiP sueca (`HeatoN`, `SpawN`, `f0rest`, `GeT_RiGhT`, `Delpan`, `RobbaN`) + americanos (`fRoD`, `n0thing`, `SlevenC`) + BR 1.6 (`cogu`, `KHRN`, `bit`) + dinamarqueses (`fisker`, `walle`, `Johnny_R`). Tier com a geografia mais rica.

### Prata/Bronze/Ferro — satírico mas contido
Prata usa políticos **atuais e históricos** (Lula, Bolsonaro, Ciro, Tarcísio, Marina, Haddad, Dilma, Temer, FHC, Collor, Alckmin, Zema, Freixo, Boulos, Datena, Russomanno, Doria, Lira, Pacheco, Janones). Bronze pega a convocação Copa 2026 de Ancelotti + lendas eternas (Ronaldinho, R9, Rivaldo, Romário, Kaká, Zico, Pelé). Ferro foca em ícones televisivos (Faustão, Silvio, Hebe, Chacrinha, Dercy, Xuxa, Angélica), memes clássicos (`errou`, `ta pegando fogo bicho`, `Raça Negra`), Trapalhões (Mussum, Didi, Dedé) e Chaves (Seu Barriga, Kiko).

---

## Avisos éticos — o que evitei e por quê

1. **Sem racismo / misoginia / ataque pessoal real.** Todas as sátiras políticas usam jogos de palavras com o cargo, símbolo da campanha (ex: `Bolsonerd_22` = número do partido), ou meme público já consagrado (ex: `Dilma_nuvem` = estocar vento). Nenhum nick ataca etnia, orientação, família ou aspecto físico.
2. **Sem apologia a crime ou extremismo.** Evitei nicks que remetessem a episódios judiciais, violência política, 8 de janeiro, PCC, milícias.
3. **Sem nomes de celebridades falecidas em contextos sensíveis.** Pelé, Silvio Santos, Chacrinha, Hebe, Dercy, Mussum aparecem em contexto 100% afetivo/humorístico, nunca ligado à morte ou causa dela.
4. **Sem menores de idade identificáveis.** O único "jovem" na lista é `tkzin_18` (Enzo Zimiani, 18 anos, pro player profissional LOUD — persona pública com idade legal).
5. **Sem conteúdo sexual, nudez ou piada de gênero.** Nicks tipo `Xuxa_baixinh0s` referem-se ao programa infantil dos anos 90 ("Baixinhos da Xuxa"), não à pessoa.
6. **Sem uso de nomes reais de jogadores não-profissionais.** Qualquer civil mencionado tem exposição pública voluntária (streamer, político eleito, atleta profissional).
7. **Nomes de futebolistas vivos recebem sufixo técnico de FPS** (`Hulk_do_AWP`, `Casemiro_1v5`) — é claro que é mock/sátira, não imitação de identidade.

---

## Integração sugerida com o sistema existente

```python
# scripts/d187_mmr_engine.py — carregar os tiers como presets de bot

import json
with open('targets/district-187/data/bot_names_tierlist.json') as f:
    tierlist = json.load(f)

def spawn_bots_by_tier(tier: str, count: int):
    tier_data = tierlist['tiers'][tier]
    mmr_min, mmr_max = tier_data['mmr_range']
    reaction = tier_data['reaction_time_ms']
    accuracy = tier_data['accuracy_pct']
    pool = tier_data['names']
    # Aplicar em NavMeshBotDirector (d187_dedicated_gateway.py)
    ...
```

Os campos `mmr_range`, `reaction_time_ms`, `accuracy_pct` e `difficulty` foram projetados para plugar direto no `NavMeshBotDirector` do gateway UDP autoritativo e no comando in-game `/bots <N> <tier>` já implementado em `d187_lobby_extensions.py`.
