# CPM Strike

Um FPS tático preservado e revivido a partir do motor nativo *LithTech Jupiter EX*, com servidor próprio, 26 mapas jogáveis, 185 armas balanceadas e suporte a bots com IA por tier.

> Projeto pessoal de engenharia reversa e preservação de jogo clássico. Fruto de uma longa investigação em cima do executável original, hoje roda do boot até a partida 3D sem dependências externas de servidores de terceiros.

---

## 🎮 O que é

**CPM Strike** é a nossa versão do clássico FPS tático *District 187: Sin Streets* (também conhecido como *S2 Online*). O projeto dá uma segunda vida ao jogo:

- 🟢 Boot em **GPUs modernas** (AMD RX 9000, Windows 11) via tradução Vulkan
- 🟢 **Servidor próprio local** (sem dependência de servidor oficial fora do ar)
- 🟢 **26 mapas** jogáveis + **185 armas** com stats reais de balística
- 🟢 **Bots com IA** em 9 tiers (Ferro → Fênix) e 45 clãs famosos (FURIA, LOUD, STF…)
- 🟢 **Áudio original** de armas, recargas, passos e impactos
- 🟢 **Interface em inglês** (tradução PT-BR disponível em bundle opcional)
- 🟢 Sistema de **Loadout persistente** (até 3 slots)

---

## 🚀 Como jogar

### Opção 1 — Launcher gráfico (recomendado)

Execute na raiz do projeto:

```
D187_Launcher.bat
```

Tela de configuração abre; escolha mapa, quantidade de bots e tier → clique em **Jogar**.
O launcher sobe o servidor local e abre o jogo automaticamente.

### Opção 2 — 1 clique

```
launch_game.bat
```

Sobe tudo (servidor + jogo) sem menu. Na tela de login, use qualquer usuário/senha.

### Jogar com amigos

Em desenvolvimento: integração **ZeroTier** (VPN virtual) para que amigos se conectem ao seu servidor sem configuração de roteador. Instruções entrarão em `docs/ONLINE_WITH_FRIENDS.md` assim que fechado.

---

## 📥 Primeira instalação

1. Baixe o cliente base em **[Releases → v1.0.0-s2rebirth-base](https://github.com/Gleidisonjr/district187-reverse-engineering/releases/tag/v1.0.0-s2rebirth-base)**
2. Extraia o conteúdo em `targets/district-187/client-rebirth/`
3. Rode `D187_Launcher.bat`

Pronto — primeira execução extrai o áudio automaticamente (~110 MB).

---

## 🧑‍💻 Para quem curte o lado técnico

Toda a engenharia reversa (protocolo de rede, formatos binários, servidor dedicado nativo em C++, patches de assembly, decompilação de 326 opcodes, etc.) está documentada:

- **Visão geral da arquitetura** → [`docs/MODDING_AND_ARCHITECTURE.md`](docs/MODDING_AND_ARCHITECTURE.md)
- **Notas técnicas detalhadas** (50+ arquivos, um tópico por arquivo) → [`notes/`](notes/)
- **QA / Testes** → [`docs/testing/qa_guide.md`](docs/testing/qa_guide.md) · dashboard em [`targets/district-187/analytics/qa_dashboard.html`](targets/district-187/analytics/qa_dashboard.html)
- **Histórico completo das fases** → mensagens de commit no `git log`

Suíte de testes automatizados cobre protocolo, servidor nativo, UI 3D e round-trip de formatos binários — **149 testes, 100% verdes**.

---

## 📂 Estrutura do repositório

```
├── scripts/              # Servidor, launcher, ferramentas, testes
├── targets/district-187/ # Alvo principal da RE: cliente, mapas, dados, SQLite
├── notes/                # Descobertas técnicas (uma por arquivo)
├── docs/                 # Manuais e guias
├── sessions/             # Estado de handoff entre sessões de dev
└── tests/                # Suíte pytest
```

---

## 👤 Autor

**Gleidison Carvalho** — Senior Data Analyst @ Meta
GitHub: [@Gleidisonjr](https://github.com/Gleidisonjr)

Projeto de preservação, estudo e paixão pelo FPS tático clássico. Contribuições, issues e forks são bem-vindos.

---

## ⚖️ Nota legal

Este repositório **não contém binários proprietários do jogo original**. O cliente base deve ser obtido pelo usuário final via Releases (versão arquivística pública). Todo o código de engenharia reversa aqui é para fins de **preservação, estudo e interoperabilidade** — direitos do jogo original pertencem a CJ GameLab / Netmarble.
