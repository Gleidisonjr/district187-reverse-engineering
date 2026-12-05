# D187 — DXVK 3.2 Upgrade: Não Resolveu

**Data:** 2026-12-05 01:40
**Objetivo:** testar se atualizar DXVK 3.1.1 → 3.2 resolveria a regressão de login
**Status:** ❌ NÃO RESOLVEU

## Mudança

- `targets/district-187/client-rebirth/d3d9.dll` atualizado de DXVK 3.1.1 (2026-11-03) para DXVK 3.2 (2026-11-26)
- Backup preservado: `d3d9.dll.dxvk311.bak`
- Confirmado via `TheRaw_d3d9.log`: `info: DXVK: v3.2`

## Resultado

Mesmo sintoma: 15/15 screenshots md5-idênticas, zero conexões TCP ao Hermit, in_world=false.

## Conclusão

O driver gráfico **não é** a causa da regressão. Permanece desconhecido o que mudou no ambiente Windows entre 2026-12-02 (jogo funcionava) e agora.
