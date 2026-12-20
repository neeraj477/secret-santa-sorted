#!/usr/bin/env bash
# Deploys Secret Santa, Sorted to your AWS account. Run it in AWS CloudShell:
#   git clone <this repo> && cd secret-santa-sorted && bash deploy.sh
# Creates: a DynamoDB table, an IAM role, a Lambda function with a Function URL,
# and an AWS Amplify Hosting app for the frontend. Safe to re-run.
set -euo pipefail
REGION=${AWS_REGION:-ap-south-1}
APP=secret-santa-sorted
TABLE=$APP-groups
ROLE=$APP-lambda-role
FN=$APP-api
cd "$(dirname "$0")"

ACCOUNT=$(aws sts get-caller-identity --query Account --output text)
echo "==> Deploying to account $ACCOUNT in $REGION"

echo "==> DynamoDB table $TABLE"
aws dynamodb describe-table --table-name "$TABLE" --region "$REGION" >/dev/null 2>&1 ||
  aws dynamodb create-table --table-name "$TABLE" \
    --attribute-definitions AttributeName=pk,AttributeType=S \
    --key-schema AttributeName=pk,KeyType=HASH \
    --billing-mode PAY_PER_REQUEST --region "$REGION" >/dev/null
aws dynamodb wait table-exists --table-name "$TABLE" --region "$REGION"

echo "==> IAM role $ROLE"
if ! aws iam get-role --role-name "$ROLE" >/dev/null 2>&1; then
  aws iam create-role --role-name "$ROLE" --assume-role-policy-document \
    '{"Version":"2012-10-17","Statement":[{"Effect":"Allow","Principal":{"Service":"lambda.amazonaws.com"},"Action":"sts:AssumeRole"}]}' >/dev/null
  aws iam attach-role-policy --role-name "$ROLE" \
    --policy-arn arn:aws:iam::aws:policy/service-role/AWSLambdaBasicExecutionRole
fi
# Least privilege: the function can only read and write items in its own table.
aws iam put-role-policy --role-name "$ROLE" --policy-name table-access --policy-document \
  "{\"Version\":\"2012-10-17\",\"Statement\":[{\"Effect\":\"Allow\",\"Action\":[\"dynamodb:GetItem\",\"dynamodb:PutItem\"],\"Resource\":\"arn:aws:dynamodb:$REGION:$ACCOUNT:table/$TABLE\"}]}"
ROLE_ARN=arn:aws:iam::$ACCOUNT:role/$ROLE

echo "==> Lambda function $FN"
rm -f /tmp/fn.zip
(cd backend && zip -q /tmp/fn.zip app.py draw.py)
# Token-derivation secret: generated once, then kept, so links keep working across redeploys.
SS_SECRET=$(aws lambda get-function-configuration --function-name "$FN" --region "$REGION" \
  --query 'Environment.Variables.SS_SECRET' --output text 2>/dev/null || true)
if [ -z "$SS_SECRET" ] || [ "$SS_SECRET" = "None" ]; then SS_SECRET=$(openssl rand -hex 32); fi
ENV_VARS="Variables={TABLE_NAME=$TABLE,SS_SECRET=$SS_SECRET}"
if aws lambda get-function --function-name "$FN" --region "$REGION" >/dev/null 2>&1; then
  aws lambda update-function-code --function-name "$FN" --zip-file fileb:///tmp/fn.zip --region "$REGION" >/dev/null
  aws lambda wait function-updated-v2 --function-name "$FN" --region "$REGION"
  aws lambda update-function-configuration --function-name "$FN" --environment "$ENV_VARS" \
    --timeout 10 --memory-size 256 --region "$REGION" >/dev/null
else
  for i in 1 2 3 4 5 6 7 8; do
    if aws lambda create-function --function-name "$FN" --runtime python3.12 --handler app.handler \
      --role "$ROLE_ARN" --zip-file fileb:///tmp/fn.zip --timeout 10 --memory-size 256 \
      --environment "$ENV_VARS" --region "$REGION" >/dev/null 2>/tmp/lambda.err; then
      break
    fi
    echo "    waiting for the new IAM role to become usable..."; sleep 8
  done
fi
aws lambda wait function-active-v2 --function-name "$FN" --region "$REGION"
aws lambda wait function-updated-v2 --function-name "$FN" --region "$REGION"

echo "==> Function URL"
API=$(aws lambda get-function-url-config --function-name "$FN" --region "$REGION" --query FunctionUrl --output text 2>/dev/null || true)
if [ -z "$API" ] || [ "$API" = "None" ]; then
  API=$(aws lambda create-function-url-config --function-name "$FN" --auth-type NONE --region "$REGION" \
    --cors '{"AllowOrigins":["*"],"AllowMethods":["GET","POST"],"AllowHeaders":["content-type","x-ss-token","idempotency-key"]}' \
    --query FunctionUrl --output text)
fi
# Idempotent: re-running after a half-finished deploy must not fail on "statement already exists".
aws lambda add-permission --function-name "$FN" --statement-id public-url --action lambda:InvokeFunctionUrl \
  --principal '*' --function-url-auth-type NONE --region "$REGION" >/dev/null 2>&1 || true
aws lambda add-permission --function-name "$FN" --statement-id public-url-invoke --action lambda:InvokeFunction \
  --principal '*' --invoked-via-function-url --region "$REGION" >/dev/null 2>&1 || true
API=${API%/}
echo "    API: $API"

echo "==> Amplify Hosting"
echo "window.API_BASE = \"$API\";" > frontend/config.js
rm -f /tmp/site.zip
# Ship only what index.html references, not stale bundles from older builds.
(cd frontend && zip -q /tmp/site.zip index.html config.js logo.svg $(grep -o 'assets/[^"]*' index.html | sort -u))
APP_ID=$(aws amplify list-apps --region "$REGION" --query "apps[?name=='$APP'].appId | [0]" --output text)
if [ -z "$APP_ID" ] || [ "$APP_ID" = "None" ]; then
  APP_ID=$(aws amplify create-app --name "$APP" --region "$REGION" --query app.appId --output text)
fi
aws amplify get-branch --app-id "$APP_ID" --branch-name main --region "$REGION" >/dev/null 2>&1 ||
  aws amplify create-branch --app-id "$APP_ID" --branch-name main --region "$REGION" >/dev/null
read -r JOB UPLOAD < <(aws amplify create-deployment --app-id "$APP_ID" --branch-name main --region "$REGION" \
  --query '[jobId,zipUploadUrl]' --output text)
curl -sS -f -T /tmp/site.zip "$UPLOAD"
aws amplify start-deployment --app-id "$APP_ID" --branch-name main --job-id "$JOB" --region "$REGION" >/dev/null
for i in $(seq 1 30); do
  STATUS=$(aws amplify get-job --app-id "$APP_ID" --branch-name main --job-id "$JOB" --region "$REGION" --query job.summary.status --output text)
  [ "$STATUS" = "SUCCEED" ] && break
  [ "$STATUS" = "FAILED" ] && { echo "Amplify deployment failed"; exit 1; }
  sleep 4
done
[ "$STATUS" = "SUCCEED" ] || echo "    warning: Amplify deployment still $STATUS after 2 minutes; check the Amplify console"

echo "==> Restrict API CORS to the site's own origin"
SITE="https://main.$APP_ID.amplifyapp.com"
aws lambda update-function-url-config --function-name "$FN" --region "$REGION" \
  --cors "{\"AllowOrigins\":[\"$SITE\",\"http://localhost:8000\",\"http://localhost:5173\"],\"AllowMethods\":[\"GET\",\"POST\"],\"AllowHeaders\":[\"content-type\",\"x-ss-token\",\"idempotency-key\"],\"MaxAge\":600}" >/dev/null

echo "==> Smoke test"
curl -sS -o /dev/null -w "    API /groups/x/public -> HTTP %{http_code} (404 expected)\n" "$API/groups/x/public"
echo
echo "LIVE: https://main.$APP_ID.amplifyapp.com"
