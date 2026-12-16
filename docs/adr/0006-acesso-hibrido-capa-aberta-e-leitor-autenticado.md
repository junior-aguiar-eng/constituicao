# ADR-0006 — Acesso Híbrido (Capa Pública + Leitor Autenticado com Conta Gratuita)

**Data:** 16/12/2026
**Status:** Aprovado

## Contexto

Com a ativação do Firebase Auth em produção, o modelo anterior deixava todas as páginas do leitor da CF/88 (`/titulo/*`, `/cf/*`, índices e busca) abertas sem login e redirecionava o botão **Sair** para `/`, dando a impressão de que o usuário não era efetivamente desconectado do conteúdo do aplicativo.

## Decisão

Adotar o **modelo híbrido** quando a autenticação Firebase estiver habilitada (`auth_habilitado() == True`):

1. **Vitrine pública e cacheável no CDN (sem login):** `/`, `/planos`, `/sobre`, `/privacidade`, `/termos`, `/contato`, `/entrar`, `/criar-conta`, `/recuperar-senha`, `/saude`, `/robots.txt` e `/sitemap.xml`.
2. **Área do aplicativo protegida por conta gratuita (login obrigatório):** `/titulo/<slug>`, `/cf/<slug>`, `/sumulas-vinculantes`, `/repercussao-geral`, `/atualizacoes`, `/api/busca`, `/api/secoes` e `/api/dispositivos/<id>/timeline`.
   - Requisições HTML anônimas recebem `302` para `/entrar?proximo=<destino>` com `Cache-Control: private, no-store`.
   - Requisições de API anônimas recebem `401` JSON (`requer_login: true`).
3. **Logout com expulsão explícita:** `POST /api/auth/sair` encerra a sessão no servidor e o cliente redireciona com `window.location.replace('/entrar?saiu=1')`, exibindo confirmação na tela de acesso.
4. **Compatibilidade sem Firebase:** em ambientes locais/testes sem `FIREBASE_WEB_API_KEY`, o gate permanece inativo para preservar a retrocompatibilidade das suítes sem autenticação.

## Consequências

- **Positivas:** saída da conta inequívoca, captura de cadastro gratuito na entrada do leitor, preservação da capa e páginas institucionais/planos para SEO e zero cacheamento de páginas autenticadas no CDN.
- **Trade-off aceito:** páginas individuais de dispositivos (`/titulo/*`, `/cf/*`) e índices deixam de constar no `sitemap.xml` quando o Firebase Auth está ativo, evitando erros de redirecionamento `302` no Google Search Console.
