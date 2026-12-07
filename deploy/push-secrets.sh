#!/usr/bin/env bash
# Copies deploy/.secrets.env into the GitHub repo's Actions secrets and variables with the gh CLI.
# Values go straight from the file to GitHub; nothing is printed.
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=deploy/.secrets.env
[ -f "$FILE" ] || { echo "Create $FILE from deploy/.secrets.env.example first"; exit 1; }
VARS="AWS_REGION S3_BUCKET LAMBDA_EXEC_ROLE_ARN CORS_ORIGINS"
SECRETS="AWS_DEPLOY_ROLE_ARN DATABASE_URL API_JWT_SECRET GEMINI_API_KEY LANGFUSE_PUBLIC_KEY LANGFUSE_SECRET_KEY OPENAI_API_KEY"
get() { grep -E "^$1=" "$FILE" | head -1 | cut -d= -f2- | tr -d '\r'; }
for k in $VARS; do v=$(get "$k"); [ -n "$v" ] && gh variable set "$k" --body "$v" >/dev/null && echo "variable $k set" || echo "variable $k skipped (empty)"; done
for k in $SECRETS; do v=$(get "$k"); [ -n "$v" ] && printf '%s' "$v" | gh secret set "$k" >/dev/null && echo "secret   $k set" || echo "secret   $k skipped (empty)"; done
