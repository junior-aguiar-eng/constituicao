# ADR-0006 — Acesso Aberto para Leitura e SEO + Autenticação em Estudo Ativo, Conta e IA

**Data:** 16/12/2026 (revisada em 17/12/2026)
**Status:** Revisada e aprovada

## Contexto

Na versão original desta ADR (16/12/2026), ativar o Firebase Auth em produção passou a exigir login gratuito (`302 /entrar`) em `/titulo/*`, `/cf/*`, índices orgânicos e busca, retirando essas URLs do `sitemap.xml`. Na prática, esse *login wall* bloqueava o principal canal de aquisição orgânica (buscas de cauda longa por artigos da CF/88, Súmulas Vinculantes e Temas de Repercussão Geral) e impedia o visitante de experimentar a leitura antes de criar conta.

## Decisão (Revisão 17/12/2026)

Adotar o modelo **freemium aberto para leitura e SEO**, preservando o logout inequívoco e o isolamento total das áreas autenticadas:

1. **Leitura constitucional, timelines básicas, índices e vitrine 100% públicos e cacheáveis (sem login):** `/`, `/titulo/<slug>`, `/cf/<slug>`, `/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`, `/planos`, `/sobre`, `/privacidade`, `/termos`, `/contato`, `/api/busca`, `/api/secoes`, `/api/dispositivos/<id>/timeline` (sem filtros Pro), `/api/dispositivos/<slug>/remissoes`, `/api/dispositivos/<slug>/previa`, `/saude`, `/robots.txt` e `/sitemap.xml` completo.
2. **Estudo ativo, conta, IA, cobrança e painéis internos protegidos por autenticação:** `/conta`, `/conta/*`, `/api/conta/*` (exceto `/api/conta/me`, que responde `autenticado: false` sem `Set-Cookie`), `/api/ia/*`, filtros avançados Pro na timeline, `/api/billing/*`, `/revisao*` e `/admin*`.
   - Rotas HTML privadas redirecionam anônimos com `302` para `/entrar?proximo=<destino>` e `Cache-Control: private, no-store`.
   - APIs privadas respondem `401` JSON com `Cache-Control: private, no-store`.
3. **Logout com expulsão explícita:** `POST /api/auth/sair` encerra a sessão no servidor e o cliente redireciona com `window.location.replace('/entrar?saiu=1')`, exibindo confirmação na tela de acesso.

## Consequências

- **Positivas:** recuperação integral do SEO de cauda longa (`/titulo/*`, `/cf/*`, Súmulas Vinculantes e Repercussão Geral de volta ao `sitemap.xml`), zero atrito na primeira experiência de leitura e conversão orientada a valor real (estudo ativo, sincronização na nuvem e IA).
- **Segurança e cache preservados:** rotas públicas nunca emitem `Set-Cookie` nem expõem dados pessoais; todas as rotas autenticadas mantêm `Cache-Control: private, no-store` e CSRF obrigatório em mutações.
