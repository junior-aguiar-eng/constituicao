#!/usr/bin/env bash
# Autoriza o GitHub Actions a publicar no Cloud Run sem chave salva. Executar uma vez no
# Cloud Shell, com a conta dona do projeto. Pode ser repetido sem duplicar recursos.
set -euo pipefail

PROJETO='constituicao-e-o-supremo'
NUMERO_PROJETO='128559612245'
REGIAO='southamerica-east1'
SERVICO='constituicao-e-o-supremo'
REPOSITORIO_IMAGENS='constituicao'
ID_REPOSITORIO_GITHUB='1495758858' # junior-aguiar-eng/constituicao
POOL='github'
PROVEDOR='constituicao'
CONTA_DEPLOY="constituicao-deploy@${PROJETO}.iam.gserviceaccount.com"

if [ "$(gcloud projects describe "$PROJETO" --format='value(projectNumber)')" != "$NUMERO_PROJETO" ]; then
  echo "ERRO: o número do projeto $PROJETO não é $NUMERO_PROJETO. Nada foi alterado." >&2
  exit 1
fi

# A conta que o site já usa é lida do serviço, para não depender do nome padrão.
CONTA_SITE="$(gcloud run services describe "$SERVICO" --project "$PROJETO" --region "$REGIAO" \
  --format='value(spec.template.spec.serviceAccountName)')"
if [ -z "$CONTA_SITE" ]; then
  echo "ERRO: não foi possível identificar a conta de serviço do site." >&2
  exit 1
fi

echo '1/4 Habilitando as APIs de identidade...'
gcloud services enable iam.googleapis.com iamcredentials.googleapis.com sts.googleapis.com \
  --project "$PROJETO" --quiet

echo '2/4 Criando a conta de deploy...'
if ! gcloud iam service-accounts describe "$CONTA_DEPLOY" --project "$PROJETO" >/dev/null 2>&1; then
  gcloud iam service-accounts create "${CONTA_DEPLOY%%@*}" --project "$PROJETO" \
    --display-name 'Deploy pelo GitHub Actions'
  sleep 15 # A conta nova demora a aparecer para as permissões.
fi

echo '3/4 Aceitando só o ambiente producao, na main deste repositório...'
if ! gcloud iam workload-identity-pools describe "$POOL" --project "$PROJETO" --location global \
  >/dev/null 2>&1; then
  gcloud iam workload-identity-pools create "$POOL" --project "$PROJETO" --location global \
    --display-name 'GitHub Actions'
fi
acao='create-oidc'
if gcloud iam workload-identity-pools providers describe "$PROVEDOR" --project "$PROJETO" \
  --location global --workload-identity-pool "$POOL" >/dev/null 2>&1; then
  acao='update-oidc'
fi
gcloud iam workload-identity-pools providers "$acao" "$PROVEDOR" --project "$PROJETO" \
  --location global --workload-identity-pool "$POOL" \
  --issuer-uri 'https://token.actions.githubusercontent.com' \
  --attribute-mapping 'google.subject=assertion.sub,attribute.repository_id=assertion.repository_id' \
  --attribute-condition "assertion.repository_id == '${ID_REPOSITORIO_GITHUB}' && assertion.environment == 'producao' && assertion.ref == 'refs/heads/main'"

echo '4/4 Concedendo as permissões mínimas...'
gcloud iam service-accounts add-iam-policy-binding "$CONTA_DEPLOY" --project "$PROJETO" \
  --role roles/iam.workloadIdentityUser --quiet >/dev/null \
  --member "principalSet://iam.googleapis.com/projects/${NUMERO_PROJETO}/locations/global/workloadIdentityPools/${POOL}/attribute.repository_id/${ID_REPOSITORIO_GITHUB}"
gcloud run services add-iam-policy-binding "$SERVICO" --project "$PROJETO" --region "$REGIAO" \
  --member "serviceAccount:$CONTA_DEPLOY" --role roles/run.developer --quiet >/dev/null
gcloud artifacts repositories add-iam-policy-binding "$REPOSITORIO_IMAGENS" --project "$PROJETO" \
  --location "$REGIAO" --member "serviceAccount:$CONTA_DEPLOY" \
  --role roles/artifactregistry.writer --quiet >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$CONTA_SITE" --project "$PROJETO" \
  --member "serviceAccount:$CONTA_DEPLOY" --role roles/iam.serviceAccountUser --quiet >/dev/null

echo
echo 'Pronto. O GitHub já pode publicar o site depois da sua aprovação.'
