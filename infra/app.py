"""CDK app: one stack, one environment (treated as production), us-east-1."""

import sys
from pathlib import Path

import aws_cdk as cdk
from aws_cdk import (
    aws_apigatewayv2 as apigw,
    aws_apigatewayv2_authorizers as authorizers,
    aws_apigatewayv2_integrations as integrations,
    aws_cloudfront as cloudfront,
    aws_cloudfront_origins as origins,
    aws_cognito as cognito,
    aws_dynamodb as dynamodb,
    aws_iam as iam,
    aws_lambda as lambda_,
    aws_logs as logs,
    aws_s3 as s3,
)
from constructs import Construct

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from backend.app import ROUTES  # noqa: E402
from backend.routes import PUBLIC_ROUTES  # noqa: E402

TABLE_PREFIX = "gujarati-sweets"


class ShopStack(cdk.Stack):
    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        def entity_table(construct_id: str, name: str) -> dynamodb.TableV2:
            return dynamodb.TableV2(
                self,
                construct_id,
                table_name=f"{TABLE_PREFIX}-{name}",
                partition_key=dynamodb.Attribute(name="id", type=dynamodb.AttributeType.STRING),
                billing=dynamodb.Billing.on_demand(),
                deletion_protection=True,
                removal_policy=cdk.RemovalPolicy.RETAIN,
            )

        items_table = entity_table("ItemsTable", "items")
        vendors_table = entity_table("VendorsTable", "vendors")
        purchases_table = entity_table("PurchasesTable", "purchases")
        # Batches: one row per purchase line, keyed by id like every entity table. Finding one
        # item and pack size's stock is a scan with a filter (see backend/purchases.py).
        batches_table = entity_table("BatchesTable", "batches")
        # Sales: one row per bill. A void is a Put with deleted=true, so the Lambda never deletes sales.
        sales_table = entity_table("SalesTable", "sales")
        # Wastage: one row per loss or stock count, per batch. A void is a Put with deleted=true.
        wastage_table = entity_table("WastageTable", "wastage")
        # Complaints: one row per customer complaint. Resolved, never deleted; edits are Puts with a version guard.
        complaints_table = entity_table("ComplaintsTable", "complaints")
        audit_table = dynamodb.TableV2(
            self,
            "AuditTable",
            table_name=f"{TABLE_PREFIX}-audit",
            partition_key=dynamodb.Attribute(name="pk", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="sk", type=dynamodb.AttributeType.STRING),
            billing=dynamodb.Billing.on_demand(),
            deletion_protection=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )

        user_pool = cognito.UserPool(
            self,
            "UserPool",
            user_pool_name="gujarati-sweets-users",
            feature_plan=cognito.FeaturePlan.ESSENTIALS,
            self_sign_up_enabled=False,
            sign_in_aliases=cognito.SignInAliases(username=True),
            sign_in_case_sensitive=False,
            account_recovery=cognito.AccountRecovery.NONE,
            password_policy=cognito.PasswordPolicy(min_length=8, require_symbols=False, require_uppercase=False),
            deletion_protection=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        for group in ("owner", "staff"):
            cognito.CfnUserPoolGroup(self, f"Group-{group}", user_pool_id=user_pool.user_pool_id, group_name=group)
        client = user_pool.add_client(
            "WebClient",
            auth_flows=cognito.AuthFlow(user_password=True),
            generate_secret=False,
            prevent_user_existence_errors=True,
            access_token_validity=cdk.Duration.hours(1),
            id_token_validity=cdk.Duration.hours(1),
            refresh_token_validity=cdk.Duration.days(7),
        )

        log_group = logs.LogGroup(
            self, "ApiLogs", retention=logs.RetentionDays.ONE_MONTH, removal_policy=cdk.RemovalPolicy.DESTROY
        )
        function = lambda_.Function(
            self,
            "ApiFunction",
            runtime=lambda_.Runtime.PYTHON_3_15,
            architecture=lambda_.Architecture.ARM_64,
            handler="backend.app.lambda_handler",
            code=lambda_.Code.from_asset(
                str(REPO_ROOT), exclude=["*", ".*", "!backend", "!backend/*.py", "**/__pycache__"]
            ),
            memory_size=128,
            timeout=cdk.Duration.seconds(10),
            log_group=log_group,
            environment={
                "ITEMS_TABLE": items_table.table_name,
                "VENDORS_TABLE": vendors_table.table_name,
                "PURCHASES_TABLE": purchases_table.table_name,
                "BATCHES_TABLE": batches_table.table_name,
                "SALES_TABLE": sales_table.table_name,
                "WASTE_TABLE": wastage_table.table_name,
                "COMPLAINTS_TABLE": complaints_table.table_name,
                "AUDIT_TABLE": audit_table.table_name,
            },
        )
        # Items, vendors, buys, sales and wastage: no DeleteItem, and no BatchWriteItem, which would skip the audit
        # transaction (AUD-1, AUD-2). Nothing is hard-deleted.
        function.add_to_role_policy(
            iam.PolicyStatement(
                actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:Scan"],
                resources=[
                    items_table.table_arn,
                    vendors_table.table_arn,
                    purchases_table.table_arn,
                    sales_table.table_arn,
                    wastage_table.table_arn,
                    complaints_table.table_arn,
                ],
            )
        )
        # Only items use a ConditionCheck (a merge checks the target item inside the transaction).
        function.add_to_role_policy(
            iam.PolicyStatement(actions=["dynamodb:ConditionCheckItem"], resources=[items_table.table_arn])
        )
        # Batches change stock (UpdateItem) and are soft-deleted with their buy, never removed.
        function.add_to_role_policy(
            iam.PolicyStatement(
                actions=["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem", "dynamodb:Scan"],
                resources=[batches_table.table_arn],
            )
        )
        # Audit is append-only for the API: no UpdateItem or DeleteItem (AUD-2). Reads use Query only.
        function.add_to_role_policy(
            iam.PolicyStatement(actions=["dynamodb:PutItem", "dynamodb:Query"], resources=[audit_table.table_arn])
        )

        http_api = apigw.HttpApi(self, "HttpApi", create_default_stage=False)
        apigw.HttpStage(
            self,
            "DefaultStage",
            http_api=http_api,
            stage_name="$default",
            auto_deploy=True,
            throttle=apigw.ThrottleSettings(rate_limit=20, burst_limit=40),
        )
        jwt = authorizers.HttpJwtAuthorizer(
            "CognitoJwt",
            f"https://cognito-idp.{self.region}.amazonaws.com/{user_pool.user_pool_id}",
            jwt_audience=[client.user_pool_client_id],
        )
        integration = integrations.HttpLambdaIntegration("ApiIntegration", function)
        for route_key in ROUTES:
            method, path = route_key.split(" ", 1)
            http_api.add_routes(
                path=path,
                methods=[apigw.HttpMethod(method)],
                integration=integration,
                authorizer=apigw.HttpNoneAuthorizer() if route_key in PUBLIC_ROUTES else jwt,
            )

        site_bucket = s3.Bucket(
            self,
            "SiteBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            removal_policy=cdk.RemovalPolicy.RETAIN,
        )
        api_domain = f"{http_api.api_id}.execute-api.{self.region}.amazonaws.com"
        # SPA fallback: extensionless paths (client-side routes) get index.html. /api/* does not
        # use this, so API errors reach the browser unchanged.
        spa_fallback = cloudfront.Function(
            self,
            "SpaFallback",
            runtime=cloudfront.FunctionRuntime.JS_2_0,
            code=cloudfront.FunctionCode.from_inline(
                "function handler(event) {\n"
                "  var request = event.request;\n"
                "  if (request.uri.split('/').pop().indexOf('.') === -1) request.uri = '/index.html';\n"
                "  return request;\n"
                "}\n"
            ),
        )
        distribution = cloudfront.Distribution(
            self,
            "Site",
            default_root_object="index.html",
            price_class=cloudfront.PriceClass.PRICE_CLASS_ALL,
            default_behavior=cloudfront.BehaviorOptions(
                origin=origins.S3BucketOrigin.with_origin_access_control(site_bucket),
                viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
                function_associations=[
                    cloudfront.FunctionAssociation(
                        function=spa_fallback, event_type=cloudfront.FunctionEventType.VIEWER_REQUEST
                    )
                ],
            ),
            additional_behaviors={
                "/api/*": cloudfront.BehaviorOptions(
                    origin=origins.HttpOrigin(api_domain),
                    viewer_protocol_policy=cloudfront.ViewerProtocolPolicy.HTTPS_ONLY,
                    allowed_methods=cloudfront.AllowedMethods.ALLOW_ALL,
                    cache_policy=cloudfront.CachePolicy.CACHING_DISABLED,
                    origin_request_policy=cloudfront.OriginRequestPolicy.ALL_VIEWER_EXCEPT_HOST_HEADER,
                )
            },
        )

        for name, value in {
            "ItemsTableName": items_table.table_name,
            "VendorsTableName": vendors_table.table_name,
            "PurchasesTableName": purchases_table.table_name,
            "BatchesTableName": batches_table.table_name,
            "SalesTableName": sales_table.table_name,
            "WastageTableName": wastage_table.table_name,
            "ComplaintsTableName": complaints_table.table_name,
            "AuditTableName": audit_table.table_name,
            "UserPoolId": user_pool.user_pool_id,
            "UserPoolClientId": client.user_pool_client_id,
            "ApiUrl": http_api.api_endpoint,
            "SiteBucketName": site_bucket.bucket_name,
            "SiteUrl": f"https://{distribution.distribution_domain_name}",
            "DistributionId": distribution.distribution_id,
        }.items():
            cdk.CfnOutput(self, name, value=value)


app = cdk.App()
ShopStack(app, "GujaratiSweets", env=cdk.Environment(region="us-east-1"))
app.synth()
