# Como contribuir — Constituição e o Supremo

## Fluxo de trabalho

1. Confira a etapa aberta em [docs/PLANO.md](docs/PLANO.md) e o estado em [docs/PROGRESSO.md](docs/PROGRESSO.md).
2. Crie uma branch curta a partir de `main`:
   - `feat/<etapa-descricao>` (novas entregas)
   - `fix/<descricao>` (correções)
   - `docs/<descricao>` (documentação e ADRs)
   - `chore/<descricao>` (manutenção e governança)
3. Use commits claros no padrão convencional (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `chore:`).
4. Antes de abrir PR, execute localmente:
   ```powershell
   uv run --locked ruff check .
   uv run --locked ruff format --check .
   uv run --locked python -X utf8 -m unittest discover -s tests -v
   ```

## Regras de código e dados

- **Python 3.12+**, código limpo e tipado onde ajudar legibilidade, formatado e validado por `ruff`.
- **Mudança de arquitetura** exige ADR numerado em `docs/adr/` antes ou junto da implementação.
- **Mudança de schema SQLite** exige incremento de `PRAGMA user_version` e teste de compatibilidade/migração.
- **Dados jurídicos:** toda referência a julgado deve conservar identificador canônico, data de julgamento/publicação (ou marcação explícita `S/ data` quando ausente na fonte oficial) e link oficial verificável do STF.
- **Nunca versionar** `.env*`, bancos `.sqlite3`, capturas HTML/JSON brutas em `data/bruto/` ou obras protegidas por direitos autorais.
