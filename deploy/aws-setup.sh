#!/usr/bin/env bash
# One-time AWS setup for DocFlow on Lambda. Safe to re-run: existing resources are kept.
# Run it in AWS CloudShell (free, already signed in) or anywhere the AWS CLI is configured.
#
#   GITHUB_REPO=you/docflow ALERT_EMAIL=you@example.com bash deploy/aws-setup.sh
#
# Creates: a $5/month budget alert, an ECR repository that keeps only the last 3 images, a private encrypted
# S3 bucket, the Lambda execution role, a CloudWatch log group with 14-day retention, and a GitHub OIDC
# deploy role (no long-lived keys). The Lambda function itself is created by the first GitHub deploy.
set -euo pipefail

: "${GITHUB_REPO:?set GITHUB_REPO=owner/repo}"
: "${ALERT_EMAIL:?set ALERT_EMAIL=you@example.com}"
REGION="${AWS_REGION:-us-east-1}"
FUNCTION="${FUNCTION_NAME:-docflow-api}"
ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
BUCKET="${S3_BUCKET:-docflow-receipts-$ACCOUNT}"
echo "Account $ACCOUNT, region $REGION, function $FUNCTION, bucket $BUCKET"

exists() { "$@" >/dev/null 2>&1; }

# 1. Budget alert: email at 80% of $5 actual and 100% forecast.
if ! exists aws budgets describe-budget --account-id "$ACCOUNT" --budget-name docflow; then
  aws budgets create-budget --account-id "$ACCOUNT" \
    --budget '{"BudgetName":"docflow","BudgetLimit":{"Amount":"5","Unit":"USD"},"TimeUnit":"MONTHLY","BudgetType":"COST"}' \
    --notifications-with-subscribers "[
      {\"Notification\":{\"NotificationType\":\"ACTUAL\",\"ComparisonOperator\":\"GREATER_THAN\",\"Threshold\":80},
       \"Subscribers\":[{\"SubscriptionType\":\"EMAIL\",\"Address\":\"$ALERT_EMAIL\"}]},
      {\"Notification\":{\"NotificationType\":\"FORECASTED\",\"ComparisonOperator\":\"GREATER_THAN\",\"Threshold\":100},
       \"Subscribers\":[{\"SubscriptionType\":\"EMAIL\",\"Address\":\"$ALERT_EMAIL\"}]}]"
  echo "budget alert created"
fi

# 2. ECR repository, keeping the last 3 images so storage stays near zero.
if ! exists aws ecr describe-repositories --repository-names "$FUNCTION" --region "$REGION"; then
  aws ecr create-repository --repository-name "$FUNCTION" --region "$REGION" >/dev/null
fi
aws ecr put-lifecycle-policy --repository-name "$FUNCTION" --region "$REGION" --lifecycle-policy-text \
  '{"rules":[{"rulePriority":1,"description":"keep last 3","selection":{"tagStatus":"any","countType":"imageCountMoreThan","countNumber":3},"action":{"type":"expire"}}]}' >/dev/null

# Let the Lambda service (only for this account's function) pull the image.
aws ecr set-repository-policy --repository-name "$FUNCTION" --region "$REGION" --policy-text "{
  \"Version\":\"2012-10-17\",\"Statement\":[{\"Sid\":\"LambdaPull\",\"Effect\":\"Allow\",
  \"Principal\":{\"Service\":\"lambda.amazonaws.com\"},
  \"Action\":[\"ecr:BatchGetImage\",\"ecr:GetDownloadUrlForLayer\"],
  \"Condition\":{\"StringLike\":{\"aws:sourceArn\":\"arn:aws:lambda:$REGION:$ACCOUNT:function:*\"}}}]}" >/dev/null

# 3. Private S3 bucket for receipts (SSE-S3 encryption is the default for new buckets).
if ! exists aws s3api head-bucket --bucket "$BUCKET"; then
  if [ "$REGION" = "us-east-1" ]; then
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" >/dev/null
  else
    aws s3api create-bucket --bucket "$BUCKET" --region "$REGION" \
      --create-bucket-configuration LocationConstraint="$REGION" >/dev/null
  fi
fi
aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true

# 4. Lambda execution role: logs, the receipts bucket, and invoking itself for async processing.
EXEC_ROLE="$FUNCTION-exec"
if ! exists aws iam get-role --role-name "$EXEC_ROLE"; then
  aws iam create-role --role-name "$EXEC_ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$EXEC_ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
fi
aws iam put-role-policy --role-name "$EXEC_ROLE" --policy-name docflow-app --policy-document "{
  \"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":[\"s3:PutObject\",\"s3:GetObject\",\"s3:DeleteObject\"],\"Resource\":\"arn:aws:s3:::$BUCKET/*\"},
    {\"Effect\":\"Allow\",\"Action\":\"lambda:InvokeFunction\",\"Resource\":\"arn:aws:lambda:$REGION:$ACCOUNT:function:$FUNCTION\"}]}"

# 5. Logs kept for 14 days.
exists aws logs create-log-group --log-group-name "/aws/lambda/$FUNCTION" --region "$REGION" || true
aws logs put-retention-policy --log-group-name "/aws/lambda/$FUNCTION" --retention-in-days 14 --region "$REGION"

# 6. GitHub Actions deploy role via OIDC (pushes are allowed only from the main branch). New repos send an
#    immutable subject (repo:owner@ID/name@ID:...), older ones repo:owner/name:..., so both forms are trusted.
OIDC_ARN="arn:aws:iam::$ACCOUNT:oidc-provider/token.actions.githubusercontent.com"
if ! exists aws iam get-open-id-connect-provider --open-id-connect-provider-arn "$OIDC_ARN"; then
  aws iam create-open-id-connect-provider --url https://token.actions.githubusercontent.com \
    --client-id-list sts.amazonaws.com >/dev/null
fi
DEPLOY_ROLE="$FUNCTION-github-deploy"
TRUST="{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Principal\":{\"Federated\":\"$OIDC_ARN\"},
  \"Action\":\"sts:AssumeRoleWithWebIdentity\",\"Condition\":{
  \"StringEquals\":{\"token.actions.githubusercontent.com:aud\":\"sts.amazonaws.com\"},
  \"StringLike\":{\"token.actions.githubusercontent.com:sub\":[\"repo:$GITHUB_REPO:ref:refs/heads/main\",
                    \"repo:${GITHUB_REPO%%/*}@*/${GITHUB_REPO#*/}@*:ref:refs/heads/main\"]}}}]}"
if ! exists aws iam get-role --role-name "$DEPLOY_ROLE"; then
  aws iam create-role --role-name "$DEPLOY_ROLE" --assume-role-policy-document "$TRUST" >/dev/null
else
  aws iam update-assume-role-policy --role-name "$DEPLOY_ROLE" --policy-document "$TRUST"
fi
FN_ARN="arn:aws:lambda:$REGION:$ACCOUNT:function:$FUNCTION"
aws iam put-role-policy --role-name "$DEPLOY_ROLE" --policy-name docflow-deploy --policy-document "{
  \"Version\":\"2012-10-17\",\"Statement\":[
    {\"Effect\":\"Allow\",\"Action\":\"ecr:GetAuthorizationToken\",\"Resource\":\"*\"},
    {\"Effect\":\"Allow\",\"Action\":[\"ecr:BatchCheckLayerAvailability\",\"ecr:InitiateLayerUpload\",\"ecr:UploadLayerPart\",
      \"ecr:CompleteLayerUpload\",\"ecr:PutImage\",\"ecr:BatchGetImage\",\"ecr:GetDownloadUrlForLayer\"],
     \"Resource\":\"arn:aws:ecr:$REGION:$ACCOUNT:repository/$FUNCTION\"},
    {\"Effect\":\"Allow\",\"Action\":[\"lambda:GetFunction\",\"lambda:GetFunctionConfiguration\",\"lambda:CreateFunction\",
      \"lambda:UpdateFunctionCode\",\"lambda:UpdateFunctionConfiguration\",\"lambda:GetFunctionUrlConfig\",
      \"lambda:CreateFunctionUrlConfig\",\"lambda:AddPermission\",\"lambda:GetPolicy\",\"lambda:PutFunctionEventInvokeConfig\"],
     \"Resource\":\"$FN_ARN\"},
    {\"Effect\":\"Allow\",\"Action\":\"iam:PassRole\",\"Resource\":\"arn:aws:iam::$ACCOUNT:role/$EXEC_ROLE\"}]}"

cat <<DONE

Done. Add these to GitHub (Settings > Secrets and variables > Actions):
  Variables:  AWS_REGION=$REGION   S3_BUCKET=$BUCKET   LAMBDA_EXEC_ROLE_ARN=arn:aws:iam::$ACCOUNT:role/$EXEC_ROLE
              CORS_ORIGINS=https://<your-app>.vercel.app
  Secrets:    AWS_DEPLOY_ROLE_ARN=arn:aws:iam::$ACCOUNT:role/$DEPLOY_ROLE
              DATABASE_URL  API_JWT_SECRET  GEMINI_API_KEY  (optional: LANGFUSE_PUBLIC_KEY  LANGFUSE_SECRET_KEY)
Then push to main (or run the "Deploy API" workflow by hand). It prints the API URL.
DONE
