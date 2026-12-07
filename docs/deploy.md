# Deploying DocFlow (free or nearly free)

| Part | Where | Cost at student-org scale |
|---|---|---|
| Web app | Vercel Hobby | $0 |
| API | AWS Lambda (container image) + Function URL | $0: always-free tier is 1M requests and 400k GB-seconds a month |
| Async receipt processing | Lambda invoking itself | $0, same free tier |
| Database | Neon free tier (Postgres) | $0 |
| Receipt files | S3 (private, encrypted) | ~$0.01/month |
| Docker images | ECR, last 3 images kept | a few cents a month (ECR has no always-free storage after the first year) |
| Logs | CloudWatch, 14-day retention | $0 within the 5 GB free tier |
| Secrets | Lambda environment variables set from GitHub secrets | $0 (Secrets Manager would be $0.40/month) |
| Tracing | Langfuse Hobby | $0 |
| Sign-in | Google OAuth | $0 |
| AI | Gemini Flash-Lite | about $0.005–0.01 per request: ~$3–5 for 500 requests |

Expected total: **under $1/month for AWS**, plus a few dollars of Gemini usage. A $5 budget alert is part of
the setup.

How it fits together: the browser talks only to Vercel. Vercel's server-side proxy signs a short-lived JWT and
calls the Lambda Function URL. On upload, the API saves the receipt to S3 and **invokes itself asynchronously**
to process it, so the upload returns immediately and Lambda doesn't freeze the work when the response is sent.
Photos are shrunk in the browser first, because Vercel and Lambda cap request bodies at about 4.5 MB and 6 MB.

> Gemini's free tier is fine for development and evals on public datasets, but Google may use free-tier data to
> improve its products. Turn on billing before real students upload receipts (it costs a few dollars a
> semester).

## 1. Accounts you need

AWS, GitHub, Vercel, Neon, Google Cloud (for OAuth), Google AI Studio (Gemini key), and optionally Langfuse.

## 2. Database (Neon)

Create a project, copy the connection string, and change the scheme to SQLAlchemy's psycopg driver:
`postgresql+psycopg://USER:PASS@HOST/DB?sslmode=require`. Neon's compute sleeps when idle and wakes in about a
second on the next query.

## 3. One-time AWS setup

Open **AWS CloudShell** (the `>_` icon in the console: free and already signed in), upload
`deploy/aws-setup.sh` (or clone the repo), and run:

```bash
GITHUB_REPO=<your-github-user>/<repo> ALERT_EMAIL=<you@example.com> AWS_REGION=us-east-1 bash deploy/aws-setup.sh
```

It creates the budget alert, the ECR repository (keeps 3 images), the private S3 bucket, the Lambda execution
role (logs, the bucket, and self-invoke), a 14-day log group, and a GitHub OIDC deploy role that only `main`
can assume, so no AWS keys are stored in GitHub. It prints the values for step 4. Re-running it is safe.

## 4. GitHub settings

In the repo: **Settings → Secrets and variables → Actions**.

| Kind | Name | Value |
|---|---|---|
| Variable | `AWS_REGION` | e.g. `us-east-1` |
| Variable | `S3_BUCKET` | printed by the setup script |
| Variable | `LAMBDA_EXEC_ROLE_ARN` | printed by the setup script |
| Variable | `CORS_ORIGINS` | `https://<your-app>.vercel.app` |
| Secret | `AWS_DEPLOY_ROLE_ARN` | printed by the setup script |
| Secret | `DATABASE_URL` | the Neon URL from step 2 |
| Secret | `API_JWT_SECRET` | `openssl rand -base64 48` (Vercel needs the same value) |
| Secret | `GEMINI_API_KEY` | from aistudio.google.com (it also turns on the LLM eval gate in CI) |
| Secret | `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | optional |
| Secret | `OPENAI_API_KEY` | optional, only for the model comparison |

Optional variables: `EXTRACTION_MODEL` and `AGENT_MODEL` (default `gemini:gemini-3.5-flash-lite`).

## 5. Deploy the API

Push to `main`, or run **Actions → Deploy API → Run workflow**. The workflow
([.github/workflows/deploy.yml](../.github/workflows/deploy.yml)):

1. builds `backend/Dockerfile.lambda` (single-platform, `--provenance=false`, as Lambda requires) and pushes it
   to ECR with a commit-SHA tag
2. runs `alembic upgrade head` against Neon
3. creates the function the first time (1 GB memory, 300 s timeout, no automatic async retries) or updates its
   code and environment
4. creates the public Function URL the first time. Since October 2025 that needs both the
   `lambda:InvokeFunctionUrl` and `lambda:InvokeFunction` permissions. Every API route except `/health`
   still requires the signed JWT.
5. curls `/health` and prints the **API URL** in the run summary

## 6. Web app on Vercel

1. Import the repo in Vercel and set **Root Directory** to `frontend`.
2. Environment variables:
   - `NEXTAUTH_URL=https://<app>.vercel.app`
   - `NEXTAUTH_SECRET` (random)
   - `API_JWT_SECRET` (**same** as the GitHub secret)
   - `API_URL=<API URL from step 5>`
   - `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`
   - optionally `ALLOWED_EMAIL_DOMAINS=umd.edu,terpmail.umd.edu`
   - never set `DEV_LOGIN`
3. Google Cloud Console → APIs & Services → Credentials → **OAuth client ID** (Web application). Authorized
   redirect URI: `https://<app>.vercel.app/api/auth/callback/google`. While the consent screen is in "Testing",
   add your treasurers as test users, or publish it (email and profile scopes need no review).
4. Put the Vercel URL in the `CORS_ORIGINS` GitHub variable and re-run the deploy.

## 7. Langfuse (optional)

Create a project at cloud.langfuse.com and add its keys as GitHub secrets. Each receipt produces a
`process_request` trace with the extraction generation, one generation per agent step and one span per tool
call, with model, prompt version, tokens, cost and latency. Build the cost, latency and error dashboard from
those fields.

## Checklist

- [ ] Budget alert email confirmed (AWS sends a confirmation)
- [ ] `<API URL>/health` returns `{"status":"ok","db":true,...}`
- [ ] Sign in with Google works; a second account joins with the invite code
- [ ] Upload a phone photo of a real receipt: it reaches "Ready for review" with extracted fields in about 10–30 s
- [ ] A trace shows up in Langfuse
- [ ] Merging a backend change to `main` redeploys it

## Troubleshooting

- **403 from the Function URL:** a permission statement is missing. Re-run step 4 of the workflow, or add both
  `add-permission` commands from the workflow by hand.
- **Request stuck on "Processing":** check CloudWatch logs for `/aws/lambda/docflow-api`. If the self-invoke
  fails, the API falls back to processing inline. Requests always end in a treasurer's queue, and
  "Retry automatic processing" re-runs them.
- **"image manifest media type not supported":** the image was built with attestations; build with
  `--provenance=false`.
- **Cold starts:** the first request after idle takes a few seconds (Lambda start plus Neon waking up). That's
  fine for this workload. Don't pay for provisioned concurrency.
