Your stack is a good fit for this workload. Here is what I checked and what I'd do.

Your specific questions

"Event URL" is called a Lambda Function URL. There is no extra charge for it, because it's included in the normal cost of invoking Lambda. The catch is that it has none of API Gateway's features. AWS says Function URLs suit simple single-function endpoints that don't need things like request validation, throttling or custom authorizers, while API Gateway offers JWT authorizers, validation, usage plans and WAF support. 
aws.amazon.com
aws.amazon.com

Is API Gateway free when idle? It costs nothing when idle. You only pay when your APIs are used, with no minimum fees or upfront commitments. HTTP APIs cost about $1.00 per million requests in the launch pricing, and AWS says they can be up to 71% cheaper than REST APIs. The free tier includes one million HTTP API calls a month for up to 12 months. Newer accounts also get up to $200 in free-tier credits (from July 15, 2025). With a few thousand requests a month, you'd pay cents even after the free tier. 
Amazon API Gateway pricing
 +4

My recommendation is an HTTP API with the built-in Cognito JWT authorizer, not a bare Function URL. Invalid tokens are rejected before Lambda runs, so nobody can spam your function and run up the bill. You also get throttling. A Function URL is the "zero extra service" option, but with auth type NONE the function must allow public access, so your own code would have to check the JWT on every call. If you still prefer Function URLs, put CloudFront in front of them, set reserved concurrency on the function, and validate the token as the first step in your handler. 
aws.amazon.com

Cognito works well here. Lite and Essentials both include a free tier of 10,000 monthly active users that doesn't expire. Essentials is the default for new pools, and Plus has no free tier, so avoid Plus. Configure the pool as admin-create-only (no self sign-up) and use groups owner and staff. The group name arrives in the token, and your Lambda enforces the role checks. 
aws.amazon.com
aws.amazon.com

DynamoDB on-demand is the right call. On-demand mode has no free tier for requests, but the 25 GB of free storage still applies. That doesn't matter here, because the on-demand rate is roughly $0.625 per million writes and $0.125 per million reads. Older sources list double those figures, so confirm on the pricing page. Either way, a single shop will cost pennies per month. Turn on point-in-time recovery for backups, which costs $0.20 per GB-month. 
is there a free tier for dynamo db on demand
 +2

Audit trail: Use DynamoDB, not CloudWatch. Write the audit record in the same transaction as the change itself, with who, when, and old and new values. That way an edit can never succeed without an audit entry. CloudWatch is for application logs only (set retention to about 30 days), because it isn't designed for the in-app history view you want.

S3 for the React app: Yes, but put CloudFront in front of it. CloudFront's always-free tier covers 1 TB of data transfer, 10 million requests per month, and free SSL certificates. Keep the bucket private, and serve it as a PWA so staff can add it to their phone's home screen. 
aws.amazon.com

Athena: Not for v1. At one shop's volume (maybe a few hundred sales a day), DynamoDB is enough if you design for it:

Keep daily rollup items (sales, cost, wastage per item per day), updated atomically on each write. The dashboards then read a handful of items.
Use a GSI on date for range queries, and aggregate in Python for anything unusual.
Add Athena later by exporting DynamoDB to S3, if you ever need ad-hoc SQL, or when the Bedrock agent needs it.
Suggested shape

Region ap-south-1 (Mumbai), closest to Sagar. CDK in Python, split into a data stack (DynamoDB, Cognito, with retain-on-delete), an API stack, and a frontend stack.

Python Lambda on ARM64, 256–512 MB, with Powertools for AWS Lambda. Avoid heavy libraries like pandas, which hurt cold starts. One small Lambda running FastAPI, or a few per module, both work.
Cold starts of under a second after idle are acceptable. Don't pay for provisioned concurrency.
Sales deduct stock across batches with a DynamoDB transaction (conditional updates, so stock can't go negative) and write the audit record in the same transaction.
The master item list is a few hundred rows, so the React app loads it once and does the type-ahead locally. You don't need a search service.
Expiry alerts need no scheduler. Query batches by expiry date when the dashboard loads, because alerts are in-app only.
Use SSM Parameter Store for config, not Secrets Manager (that's about $0.40 per secret per month).
Skip WAF, since it has a fixed monthly cost. Rely on the JWT authorizer, throttling and reserved concurrency.
Set up an AWS Budgets alert on day one.
When you'd need something different
Relational database (Aurora PostgreSQL, serverless v2): If you move to multiple outlets with consolidated reports, or need flexible joins, accounting-style ledgers or GST invoicing. This adds VPC complexity and a higher minimum cost, so re-check pricing at that point.
Athena plus S3: For ad-hoc analytics or Bedrock text-to-SQL later.
EventBridge Scheduler: For a nightly rollup job, or a weather and festival data pull for the seasonal analytics.
SES or SNS (and WhatsApp through a third party): If you later add notifications outside the app.
S3 uploads with presigned URLs: For wastage photos or exported reports.
Textract or Bedrock vision: To read vendor bill photos and pre-fill buy entries. That would be a strong first Bedrock feature, since he already shares bills on WhatsApp.
OpenSearch: Probably never, for this app.
Decisions I need from you
Are you happy with an HTTP API plus JWT authorizer, or do you want to stay with Function URLs plus CloudFront?
Do you want a custom domain (about $0.50 per month for Route 53 plus the domain fee), or is a cloudfront.net address fine to start?
Do you want one dev and one prod environment from the start, in the same account?

After you decide, I can add a Technical Requirements section to the Claude Doc, including the data model and CDK stack layout.

Yes, HTTP API is pay-as-you-go, so you can use it. Here are the proof and the answers to your other questions.

## Proof that HTTP API costs $0 at zero requests

- AWS says you only pay when your APIs are in use, with no minimum fees or upfront commitments.
- For HTTP APIs and REST APIs you pay only for the API calls you receive and the data transferred out.
- There is no hourly or monthly charge for the API itself. Idle days cost nothing.

The whole stack won't be exactly $0.00, because a few things are billed for stored data: DynamoDB storage and backups, S3 files, and CloudWatch log storage. At this size those are cents, and the always-free tiers cover most of it. So HTTP API plus the JWT authorizer is a go.

## Your other questions

**VPC: not needed, and I'd avoid it.** Lambda reaches DynamoDB and Cognito over AWS's public endpoints, secured by IAM. Putting Lambda in a VPC usually means paying for a NAT gateway or VPC endpoints, which is exactly the always-on cost you're trying to avoid.

**How the pieces connect:**
1. The React app is served by CloudFront from a private S3 bucket.
2. The user logs in with username and password through Cognito and gets tokens.
3. React calls the HTTP API (a public HTTPS URL) with `Authorization: Bearer <token>`.
4. The JWT authorizer checks the token against your user pool, and invalid tokens never reach Lambda.
5. Lambda reads the user's group (`owner` or `staff`) from the token claims and enforces role rules.

You'll need to set CORS on the API to allow your CloudFront URL.

**Single environment:** That's fine, but treat it as production. Set DynamoDB and Cognito to retain-on-delete, turn on deletion protection and point-in-time recovery, and take stage names from a CDK parameter, so a second environment later is a config change rather than a rewrite.

**Anything else needed beyond Lambda, DynamoDB, S3 and CloudWatch?** Only the pieces already in the plan, plus a few that cost nothing extra:
- Cognito, HTTP API and CloudFront, as discussed.
- IAM roles, which CDK creates automatically.
- An AWS Budgets alert and a couple of CloudWatch alarms for cost and error safety. The first few are free or very cheap, but check the current terms.
- Nothing else for v1. Later additions like EventBridge Scheduler or Bedrock can be added without redesign.

**Lambda settings:**
- **Timeout:** 10 seconds is fine. HTTP API allows up to 30 seconds, so there's no conflict.
- **Memory:** 128 MB is the minimum and is allowed. Lambda's CPU scales with memory, so at 128 MB cold starts with boto3 can take a second or two. The always-free tier includes 1 million requests and 400,000 GB-seconds a month, so even 256 MB would cost nothing at your volume. I'd start at 128 MB as you asked, check real timings, and raise it only if the cold starts annoy staff.
- **Runtime:** Python on ARM64 (the latest runtime Lambda supports, 3.13 or newer). boto3 is already included, so you don't need to package it. The authorizer validates tokens, so you don't need any JWT or crypto libraries.

**Plain Lambda with no FastAPI:** Good choice. In CDK, define each route explicitly (for example `POST /sales`, `GET /batches/{id}`), all attached to the JWT authorizer. Each event arrives with a `routeKey` and parsed `pathParameters`, so your router can be a simple dictionary mapping `routeKey` to a handler function, about 30 lines.

**One Lambda or many?** I'd use two:
1. **`api`:** Every normal route (items, vendors, buy, sell, stock, wastage, complaints, expiry, reports, audit). With one function, the first request warms everything, while separate functions per module would each have their own cold start. With 20 to 50 requests spread over a few hours, that matters. It also means one deploy, one log group, and shared code for auth checks, audit writes and DynamoDB helpers.

Owner-only routes (reports, profit and loss) are enforced by checking the token's group in code. If reports become heavy later, they can be split out into their own function.

The stack is then: CloudFront, S3, Cognito, HTTP API, two Lambdas, DynamoDB, CloudWatch, plus Budgets. I think that's complete for the business requirements as written.
