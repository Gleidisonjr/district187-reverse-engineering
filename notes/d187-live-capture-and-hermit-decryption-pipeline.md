# Live Capture + Hermit Decryption Pipeline

**Descoberto por:** claude · 2026-11-30
**Status:** pronto para uso em sessões de jogo

## O que é

Pipeline passivo para capturar tráfego do cliente oficial S2 Rebirth (TCP para `179.61.147.154:13000`) em nível de kernel via `pktmon` do Windows 11 e decifrar o stream Hermit offline — sem tocar no processo do jogo e sem risco de detecção pelo anticheat.

## Por que é anticheat-safe

`pktmon` é um driver de kernel integrado ao Windows 11. Opera na mesma camada do TCP/IP stack, **abaixo** de qualquer processo usermode. Anticheats (como ApexGuard) rodam em usermode e detectam apenas DLL injection, hooks em processo, leitura cross-process de memória, drivers maliciosos assinados sob suspeita. Captura passiva em `pktmon` é indistinguível do uso normal do sistema.

## Arquivos

- `scripts/d187_live_capture.bat` — orquestrador admin: valida privilégio, inicia pktmon, aguarda jogador, para e converte
- `scripts/d187_decrypt_pcap.py` — lê PCAP puro Python, reassembly TCP, decrypt Hermit, emite JSONL
- `targets/district-187/live_capture/` — output dir (criado automaticamente)

## Como usar

1. Feche o jogo se estiver aberto (captura precisa pegar o handshake desde o início)
2. **Clique direito** em `scripts/d187_live_capture.bat` → **Executar como administrador**
3. O terminal vai mostrar: `Captura ATIVA. Jogue normalmente.`
4. Abra o S2 Rebirth e **passe por cada menu zero-handler**:
   - Friends list (abrir, adicionar amigo, whisper)
   - Mail/Inbox (abrir, ler, enviar)
   - Clan menu (ver clã, aplicar, ranking)
   - Tournament (brackets, inscrever)
   - Lucky Shop (M09 quebrado — 14 opcodes órfãos)
   - Shop completo (navegar categorias, preview, buy, gift)
   - Achievements (valida o nosso M16)
   - CharCreate (se acessível)
5. Quando terminar, volte ao terminal admin e aperte **Enter**
6. O script para pktmon, converte ETL→PCAP, chama o decoder Python e imprime o path final do `.jsonl`

## Formato do JSONL

Cada linha é um pacote Hermit decifrado:

```json
{
  "ts": "2026-11-30T19:45:12.345678",
  "direction": "S2C",
  "opcode_hex": "0x220203",
  "opcode_name": "SN_Info",
  "length": 192,
  "payload_hex": "01000000...",
  "payload_b64": "AQAAAA...",
  "payload_decoded": null
}
```

- `direction`: `C2S` (Client→Server) ou `S2C` (Server→Client)
- `opcode_hex`: opcode em hex
- `opcode_name`: resolvido via `targets/district-187/data/d187_protocol_schema.json` quando conhecido
- `payload_decoded`: estrutura pré-parseada quando o layout for conhecido no mock

## Análise pós-captura

Após gerar o JSONL, exemplos com `jq`:

```bash
# Contar opcodes únicos
jq -r '.opcode_hex' s2rebirth_*.jsonl | sort -u

# Opcodes nunca vistos no mock_server.py
# (o decoder já imprime essa lista no stdout final)

# Distribuição por família (NGuild, NMailBox, etc.)
jq -r '.opcode_name' s2rebirth_*.jsonl | grep -oP '^[A-Z]_[A-Za-z]+' | sort | uniq -c | sort -rn

# Primeiro pacote NGuild visto
jq 'select(.opcode_name | startswith("SN_Guild"))' s2rebirth_*.jsonl | head -20
```

## Limitações conhecidas

1. **Reassembly TCP simples** — ignora retransmissões e segmentos out-of-order severos. Para sessões curtas (< 30min) raramente afeta.
2. **Streams separados por direção** — a cifra Hermit tem estado por direção (C2S e S2C são streams independentes). O decoder mantém state separado.
3. **Handshake obrigatório** — se a captura começar DEPOIS do handshake, a chave inicial do stream já foi avançada e o decifrador vai produzir lixo. Sempre inicie a captura ANTES de abrir o jogo.
4. **PCAPNG** — pktmon exporta PCAP legacy; se gerar PCAPNG por alguma versão nova, o decoder já suporta ambos via magic number detection.
5. **Encoding de strings** — payloads com strings UTF-16LE (ex: nicknames) aparecem como hex no JSONL; decodificação de alto nível é tarefa de análise manual ou futura extensão do decoder.

## Dependências Python

**Pure stdlib** — não requer `scapy`, `dpkt` ou `pyshark`. Todo o parsing PCAP + TCP reassembly + Hermit decrypt está auto-contido no `d187_decrypt_pcap.py`.

A cifra Hermit reusa `HermitCipher` e `CRC32_TABLE` de `scripts/d187_protocol.py` (chave inicial `0x0F`, tabela IEEE 802.3 em VA `0x802a58` do `TheRaw.exe`).

## Próximos passos (após primeira captura)

1. Rodar o decoder sobre a captura e revisar o report final (opcodes únicos + zero-handler families).
2. Para cada família nova, portar o layout de payload observado para `scripts/d187-mock-server.py` como `build_*_hermit()`.
3. Atualizar `targets/district-187/data/d187_protocol_schema.json` com os opcodes recém-vistos.
4. Rodar smoke test estendido comparando mock output byte-a-byte vs real server output.
