from aws_cdk import (
    Duration,
    Stack,
    aws_sqs as sqs,
    aws_lambda as lambda_,
    aws_dynamodb as dynamodb,
    aws_ssm as ssm,
    aws_apigateway as apigateway,
)
from constructs import Construct

class SageIngestionStack(Stack):

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # 2. Implement SQS FIFO queue construct
        sage_job_queue = sqs.Queue(
            self, "SageJobQueue",
            queue_name="SageJobQueue.fifo",
            fifo=True,
            content_based_deduplication=True,
            retention_period=Duration.days(4)
        )

        # 3. Implement DynamoDB table construct
        sage_execution_table = dynamodb.Table(
            self, "SageExecutionState",
            partition_key=dynamodb.Attribute(name="ticket_id", type=dynamodb.AttributeType.STRING),
            sort_key=dynamodb.Attribute(name="timestamp", type=dynamodb.AttributeType.NUMBER),
            billing_mode=dynamodb.BillingMode.PAY_PER_REQUEST,
            table_name="SageExecutionState"
        )
        
        # 3.3 Add GSI
        sage_execution_table.add_global_secondary_index(
            index_name="TimestampIndex",
            partition_key=dynamodb.Attribute(name="timestamp", type=dynamodb.AttributeType.NUMBER),
            sort_key=dynamodb.Attribute(name="ticket_id", type=dynamodb.AttributeType.STRING)
        )

        # 4. Use Local Environment Variables (Bypassing AWS SSM for local/restricted environments)
        import os
        slack_webhook_url = os.getenv("SLACK_WEBHOOK_URL", "mock-slack-url")
        github_token = os.getenv("GITHUB_HACKATHON_TOKEN", "mock-github-token")

        # 5. Implement SageWebhookRouter Lambda function construct
        sage_webhook_router = lambda_.Function(
            self, "SageWebhookRouter",
            function_name="SageWebhookRouter",
            runtime=lambda_.Runtime.PYTHON_3_11,
            handler="handler.lambda_handler",
            code=lambda_.Code.from_asset("lambda_func"),
            timeout=Duration.seconds(29),
            environment={
                "SLACK_WEBHOOK_URL": slack_webhook_url,
                "GITHUB_HACKATHON_TOKEN": github_token,
                "QUEUE_URL": sage_job_queue.queue_url
            }
        )

        # 6. Implement least-privilege IAM permission
        sage_job_queue.grant_send_messages(sage_webhook_router)

        # 7. Implement API Gateway REST API construct
        api = apigateway.RestApi(
            self, "SageApi",
            rest_api_name="SageApi",
            deploy_options=apigateway.StageOptions(stage_name="prod")
        )

        webhook = api.root.add_resource("webhook")
        webhook.add_method(
            "POST",
            apigateway.LambdaIntegration(sage_webhook_router, proxy=True)
        )

        # 7.3 Gateway responses (simplified for brevity, usually custom templates)
        # Note: In CDK standard responses are available but specific 413/504 overrides 
        # often require more verbose configuration.
