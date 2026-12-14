## Resumo da mudança

- Etapa relacionada em `docs/PLANO.md`: (ex.: `E1.2`)
- O que mudou e por quê:

## Evidências de verificação

- [ ] `uv run --locked ruff check .`
- [ ] `uv run --locked ruff format --check .`
- [ ] `uv run --locked python -X utf8 -m unittest discover -s tests -v`
- [ ] Validação de navegador (Playwright em 1440, 768 e 360 px) — quando houver mudança visual/UI

## Governança e integridade jurídica

- [ ] Sem credenciais, `.env*`, bancos `.sqlite3` ou dados brutos comerciais versionados
- [ ] Sem publicação automática de candidatos da vigilância sem aprovação humana
- [ ] Preservação de identidade, datas, divergências e links oficiais do STF
- [ ] Mudança de schema acompanhada de atualização de `PRAGMA user_version` e teste de migração (quando aplicável)
- [ ] `docs/PLANO.md` / `docs/PROGRESSO.md` ou ADR atualizados (quando aplicável)
