# District 187 - QA Guide

Guia operacional do sistema de testes e observabilidade da suite de
engenharia reversa de District 187.

> **Owner:** Agent E (Dashboard + Reports).
> **Alvo:** `targets/district-187/` + servidor Hermit `scripts/d187-mock-server.py`.

---

## 1. Arquitetura dos testes

A suite e estruturada em 5 camadas concentricas, do mais rapido/puro ao mais
pesado/integrado:

| Camada | Diretorio | O que testa | Dependencias |
|---|---|---|---|
| **Unit** | `tests/unit/` | funcoes puras (parsing binario, checksums, serializers) | nenhuma |
| **Integration** | `tests/integration/` | multiplos modulos do mock server interagindo | sqlite, stdlib |
| **Protocol** | `tests/protocol/` | validacao bit-exact dos opcodes do Hermit contra o schema | `targets/district-187/data/d187_protocol_schema.json` |
| **Capture** | `tests/capture/` | replay de capturas JSONL reais contra o mock | JSONL de `d187_decrypt_pcap.py` |
| **E2E** | `tests/e2e/` | smoke test completo: client <-> mock <-> dedicated server | subprocess + portas 12000/27888 |

### Observabilidade complementar

- `scripts/d187_protocol_coverage.py` - compara schema (326 opcodes) com
  handlers do mock. Gera JSON + HTML.
- `scripts/d187_opcode_diff.py` - diff entre capturas reais e mock, com
  priorizacao dos opcodes a implementar.
- `scripts/d187_test_dashboard.py` - consolida JUnit, `coverage.xml`,
  protocolo e menu audit em um unico HTML.
- `scripts/d187_qa_report.sh` / `scripts/d187_qa_report.ps1` - orquestrador
  end-to-end.

---

## 2. Como rodar localmente

### 2.1 Pipeline completa

```bash
# Linux / macOS / Git Bash
bash scripts/d187_qa_report.sh

# Windows PowerShell
powershell -ExecutionPolicy Bypass -File scripts\d187_qa_report.ps1
```

Saidas:

- `test_results.xml` (JUnit)
- `coverage.xml` (Cobertura)
- `targets/district-187/data/protocol_coverage.json`
- `targets/district-187/analytics/protocol_coverage.html`
- `targets/district-187/analytics/qa_dashboard.html`

### 2.2 So cobertura de protocolo (rapido)

```bash
python scripts/d187_protocol_coverage.py
```

### 2.3 Diff com captura real

```bash
# 1. Gere JSONL a partir de um pcapng (ferramenta existente)
python scripts/d187_decrypt_pcap.py capture.pcapng --output capture.jsonl

# 2. Compare com o mock atual
python scripts/d187_opcode_diff.py capture.jsonl --output notes/opcode_diff.md
```

### 2.4 So dashboard (sem rodar pytest)

```bash
python scripts/d187_test_dashboard.py
# abre: targets/district-187/analytics/qa_dashboard.html
```

---

## 3. Como adicionar um novo teste

### 3.1 Teste de unidade

1. Crie `tests/unit/test_<thing>.py`.
2. Importe do script analisado:
   ```python
   from scripts.d187_protocol_coverage import compute_coverage
   ```
3. Siga o padrao AAA (Arrange / Act / Assert).
4. Rode `pytest tests/unit/test_<thing>.py -v`.

### 3.2 Teste de protocolo (bit-exact)

1. Carregue o schema: `targets/district-187/data/d187_protocol_schema.json`.
2. Instancie o serializer do opcode em `scripts/d187_protocol.py`.
3. Assert do `bytes` resultante contra um fixture hex em
   `tests/protocol/fixtures/`.

### 3.3 Teste de captura (replay)

1. Coloque um JSONL pequeno em `tests/capture/fixtures/`.
2. Use um helper que leia o JSONL e dispare cada pacote `C2S` contra o
   mock rodando em `127.0.0.1:12000` (background).
3. Compare as respostas `S2C` com as esperadas (`direction=="S2C"`).

---

## 4. Como ler os reports

### 4.1 Protocol coverage

- **Totals:** opcodes totais vs. handled (RX) vs. emitted (TX) vs. touched.
- **Per family:** ordena pelo tamanho do gap. `NMatchup`, `NGuild` e
  `NHangar` concentram a maior parte dos opcodes.
- **Top gap families:** lista P0 - o que implementar em seguida.

### 4.2 Opcode diff

- **P0-CRITICAL:** familia core (`NAccount`, `NLaunch`) + CQ (cliente
  espera resposta) + alta frequencia -> implementar imediatamente.
- **P1-HIGH:** `NMatchup`, `NHangar`, `NBattle`, `NHosting` com CQ.
- **P2-MEDIUM:** SN/SA com baixa frequencia.
- **P3-LOW:** notificacoes, resultados batch, familias secundarias.
- **Possibly obsolete:** opcodes handled no mock mas nunca observados em
  capturas - candidatos a review/remocao.

### 4.3 QA dashboard

Cards no topo (verde / laranja / vermelho):

- **Protocol coverage %:** quanto do schema esta implementado.
- **Tests passing:** `N / M` do JUnit XML.
- **Code coverage:** `line-rate` do `coverage.xml`.
- **Menu audit done %:** proporcao de celulas `✅` no blueprint.

Tabelas sortaveis (DataTables): clique nos cabecalhos para ordenar.

---

## 5. Debugando falhas no CI

### 5.1 `test_results.xml` esta vazio ou faltando

- Verifique se `pytest` esta instalado no venv do CI.
- Verifique se `--junitxml` esta sendo passado.
- Em CI containerizado, confirme que o path do XML e artifact.

### 5.2 `protocol coverage` reportou queda inesperada

- Alguem renomeou `PACKET_*` -> o regex nao resolve mais.
- Verifique se a constante foi movida para outro modulo.
- Rode `python scripts/d187_protocol_coverage.py --quiet --output /tmp/x.json`
  e inspecione `handled_opcodes`.

### 5.3 `d187_opcode_diff.py` reporta falso P0

- Pode ser pacote de protocolo auxiliar (`0x20080..0x20090` Hermit
  framing) nao mapeado no schema - esses nao sao "faltas", sao
  framing nativo. Confirme o `family` no schema.

### 5.4 Dashboard renderiza "n/a"

- Caminhos padrao esperam `test_results.xml` e `coverage.xml` na raiz.
- Se pytest foi rodado em subdir, passe `--junit` e `--coverage` explicitos
  para `d187_test_dashboard.py`.

---

## 6. Como rodar E2E localmente

> Pre-requisito: cliente `TheRaw.exe` disponivel ou matriz
> `scripts/d187_autotest.py` instalada.

```bash
# 1. Subir o mock server
python scripts/d187-mock-server.py &

# 2. Subir o dedicated server nativo
# (compilado em targets/district-187/server_host/)

# 3. Rodar a matriz
python scripts/d187_autotest.py --matrix

# 4. Gerar relatorio consolidado
bash scripts/d187_qa_report.sh
```

Smoke test minimo (sem cliente real):

```bash
python scripts/test_client_handshake_smoke.py
```

---

## 7. Prioridade de expansao

Com base no ultimo run (coverage ~8.59%, veja `qa_dashboard.html`):

1. **`NGuild` (66 opcodes, 0% coverage)** - adicionar handlers Factory +
   Clanner + Update. Sub-familia `NFactory` desbloqueia a scene CClanScene.
2. **`NMessanger` (23 opcodes, 0%)** - NFriend desbloqueia CFriendListScene.
3. **`NMailBox` (17 opcodes, 0%)** - desbloqueia CMailBoxScene.
4. **`NMatchup` gaps (102 de 118)** - sub-familias NQuickMatch, NInvite,
   NTournament, NResult.
5. **`NHangar` gaps (37 de 43)** - NPurchase + NMarble (LuckyShop).

Cada implementacao deve:

- Ser acompanhada de teste em `tests/protocol/`.
- Atualizar `notes/d187-menu-audit-master-blueprint.md` (celulas `❌` -> `✅`).
- Ser medida no proximo `d187_qa_report.sh` para confirmar o aumento do %.
