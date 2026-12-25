# ADR-0010 — Deploy pelo GitHub Actions com aprovação

**Data:** 25/12/2026
**Status:** Proposto

## Contexto

A publicação dependia de rodar `publicar_gcp.ps1` em um computador com ferramentas e login do Google Cloud
configurados. O repositório é público, então nenhuma credencial pode ficar exposta nele.

## Decisão

1. O merge na `main` com CI verde inicia o deploy, que só prossegue com aprovação no ambiente `producao`. Se o
   ambiente não existir ou não exigir aprovação, o fluxo falha.
2. O acesso usa Workload Identity Federation, sem chave salva. O Google Cloud só aceita este repositório, pelo ID,
   no ambiente `producao` e na `main`.
3. A conta de deploy publica apenas neste serviço, envia imagens e usa a conta do site. Ela não lê o banco nem os
   segredos diretamente. Como o código publicado roda com a conta do site, a aprovação é a barreira principal.
4. O deploy troca só a imagem. A revisão nova recebe tráfego depois de passar em `verificar_publicacao.sh`.
5. As actions são fixadas por commit.

## Alternativas descartadas

- **Chave JSON da conta de serviço em segredo do GitHub:** não expira e exige rotação.
- **Deploy sem aprovação:** o merge publicaria imediatamente, sem uma última conferência.

## Consequências

`publicar_gcp.ps1` continua como alternativa e para mudanças de configuração, Firebase e job de vigilância.
