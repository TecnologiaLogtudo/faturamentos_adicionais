# Changelog

## [2.0.0] - 2026-12-14

### Adicionado
- Novo frontend SPA em React 18 + Vite + Tailwind CSS v4 (`web/`) alinhado ao padrão visual da Logtudo (`Contratos_auto` / `web-automation-interface`), com temas escuro e claro (`ThemeContext`).
- `Sidebar` com mini-card fixo de **Lote Ativo**, status de conexão, link para Manual do Usuário e alternância de tema.
- Fluxo guiado e seguro para operadores na aba **Faturamento**:
  - Card de **Credenciais do ERP & UF** (`Bahia`, `Ceará`, `Pernambuco`).
  - Upload com pré-validação automática das 6 colunas (`6 de 6 colunas identificadas automaticamente`), painel de revisão recolhível e abertura automática se faltar alguma coluna.
  - Escolha explícita entre **Modo Teste (Seguro)** e **Modo Produção (Executar Envios)** com modal de confirmação (`ConfirmEnvioModal`).
  - Card `LOTE ATIVO` com `StepperFases` (`F1`–`F5`), progresso em tempo real, botão principal **"Baixar Planilha Atualizada (.xlsx)"** e filtro rápido de erros.
  - Grid com `Console de Execução` (`TerminalLogs`) e `ITENS DO LOTE` com drawer `DET.` traduzindo erros via `formatError.js` + `config/known-errors.json` ("O que aconteceu" + "Como resolver").
- Aba **Histórico** com busca, filtro por status e filtro por operador (`Todos` / `Apenas Meus Lotes`).
- Aba **Admin** com `Visão Geral`, `Trace & Audit`, `Sessões & Reset` e `Configurações & Delays` (proteção por senha admin para gravação e reset).
- Persistência de itens por nota fiscal (`JobItem` / `job_items`), migração idempotente (`ensure_schema_updates`), WebSocket `/ws/jobs/{id}`, endpoints `/api/jobs/upload-and-validate`, `/api/jobs/{id}/start`, `/api/jobs/{id}/cancel`, `/api/config`, `/api/known-errors`, `/health/ready`, e controle multi-operador (`X-Session-Token` + `MAX_CONCURRENT_JOBS=4`).
- `Dockerfile` multi-stage (`node:20-alpine` + `python:3.11-slim`) e `tests/test_webapp_v2_api.py`.
