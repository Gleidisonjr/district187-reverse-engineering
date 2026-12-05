# District 187 — Aba nativa "vs Bots" no diálogo Create Room (Caminho A2)

**Alvo:** `targets/district-187/client-rebirth/Interface/Flash/Menu.gfx` + patch cirúrgico em `GameClient.dll!0x10131F70`.
**Ferramenta de RE:** JPEXS FFDec (Java 21).
**Ferramenta de repack:** `scripts/pack_lithtech_res.py` (Fase 12).
**Status:** planejamento — nenhum byte alterado ainda.

---

## 1. Plano de ataque

### 1.1 Descoberta no SWF (FFDec)

1. `java -jar tools/ffdec/ffdec.jar -export script menu_as2/ Menu.gfx`
   → decompila todo o ActionScript 2 para `menu_as2/`
2. `java -jar tools/ffdec/ffdec.jar -export shape menu_shapes/ Menu.gfx`
   → exporta shapes (pra referência visual)
3. Localizar o MovieClip do Create Room (grep por `CreateRoom`, `RoomCreate`, `mapCombo`, `modeCombo` em AS2)
4. Mapear:
   - Qual MovieClip contém os controles existentes (nome, map, mode, max_players, time_limit)
   - Quais variáveis AS2 guardam os valores
   - Qual função dispara o `fscommand`/`ExternalInterface` que chama `CDispatch_Flash_LobbyScene_RoomCreate` (vtable `0x1049d9fc` → handler `GameClient.dll!0x100d3ea0`)

### 1.2 Edição do SWF

Adicionar dentro do mesmo MovieClip (ou um sub-MovieClip novo) uma seção "vs Bots" com:

- **Checkbox** `cb_vsBots` → variável `_root.vsBots : Boolean`
- **RadioButton group** `rg_mode` → variável `_root.botSelectionMode : Number` (0=Tier, 1=Clã)
- **ComboBox** `cmb_tier` → variável `_root.botTier : Number` (0..8, nomes do catálogo)
- **ComboBox** `cmb_clan` → variável `_root.botClanId : Number` (populado a partir de constante AS2 embarcada)

**Posicionamento visual:** aba lateral ou seção embaixo dos campos existentes, dentro do mesmo painel do dialog.

**Fonte das listas:** hardcoded em AS2 (array de string constants com 9 tiers + 45 clãs, copiado de `bot_names_tierlist_v2.json` via gerador Python).

**Sem conexão de rede direta** — valores viajam via o serializer existente (patch no binário abaixo os captura).

### 1.3 Patch cirúrgico em `GameClient.dll!0x10131F70`

O serializer atual monta `CQ_CreateRoom (0x220201)` lendo variáveis Scaleform. Vamos:

1. Desmontar a função inteira (`java -jar ffdec`, Ghidra, ou REA MCP `re_decompile_function`)
2. Identificar onde ela escreve `max_players` em `payload[+17]`
3. **Inserir ~30 bytes** de código depois disso que:
   - Lê `_root.vsBots` (via `GFxValue::GetMember`)
   - Escreve `payload[+24] = vsBots ? 1 : 0`
   - Lê `_root.botSelectionMode` → `payload[+25]`
   - Lê `_root.botTier` ou `_root.botClanId` → `payload[+26..+27]` (u16 LE)
   - Escreve `payload[+28] = 0xD1` (sentinel)

Técnica: se função for curta, achar padding/`nop`s no fim; se não, pular ("code cave") para um trampolim num pedaço livre de `.text`.

### 1.4 Repack

```
python scripts/pack_lithtech_res.py --swf Menu.gfx \
  --input client-rebirth/Interface/Flash/Menu.gfx \
  --output client-rebirth/CustomMod_D187.Res00
```

### 1.5 Mock server

`scripts/d187-mock-server.py` já recebe o `CQ_CreateRoom` — adicionar parse dos bytes `+24..+28` quando `payload[+28] == 0xD1`, chamar `restart_raw_server(stem, bot_count=..., tier=..., clan_id=...)` + preencher `SN_UserList` com os bots selecionados do `bot_names_tierlist_v2.json`.

---

## 2. Riscos e mitigações

| Risco | Mitigação |
|-------|-----------|
| FFDec não decompila bem AS2 nativo da Scaleform GFx (tags extras) | Fork `ffdec-nightly` tem suporte GFx melhor; fallback é decompilar manualmente via JPEXS RAW view + tabela de tags Scaleform |
| MovieClip do Create Room usa coordenadas hardcoded — adicionar widgets sem quebrar layout | Testar em janela 1920x1080 primeiro; usar `_root._xscale`/`_yscale` se precisar escalar |
| Patch cirúrgico em `0x10131F70` pode conflitar com integridade (CRC check de GameClient.dll feito pelo servidor) | CRC check atual é do CLIENT verificando CLIENT — se mock server não verifica, não há problema; se futuro servidor oficial for ligado, GameClient.dll precisa ter CRC32 recalculado e o cliente autenticar com o novo hash (já fizemos isso na Fase 11 de reversão). Documentar no README. |
| Repack `.gfx` pode mudar Scaleform tag parsing e crashar o jogo | Validar com `ScaleformPlayer` (viewer standalone) antes de deployar |
| Scaleform versão do jogo pode não suportar ComboBox nativo | Usar sprite custom como dropdown se o componente padrão não estiver disponível |

---

## 3. Próximos passos

1. [ ] Instalar JPEXS FFDec em `tools/ffdec/` (usuário baixa — git clone bloqueado)
2. [ ] `ffdec -export script ... Menu.gfx` → ler AS2 do Create Room
3. [ ] Mapear variáveis + MovieClip do dialog
4. [ ] Prototipar edição AS2 em branch (comentar changes com `// D187-OVERLAY`)
5. [ ] Gerar `bot_names_tierlist_v2.as` a partir do JSON (gerador Python)
6. [ ] Preview visual com FFDec Preview antes de repack
7. [ ] Desmontar `0x10131F70`, planejar patch
8. [ ] Bytes patch + repack `.gfx`
9. [ ] Extender mock server pra parsear bytes +24..+28
10. [ ] E2E: abrir jogo → Create Room → marcar vs Bots → tier Ouro → OK → verificar `SN_UserList` com bots da tier Ouro
