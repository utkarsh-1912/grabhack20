import aws_cdk as core
import aws_cdk.assertions as assertions
from sage_ingestion_stack import SageIngestionStack

def test_lambda_function_created():
    app = core.App()
    stack = SageIngestionStack(app, "SageIngestionStack")
    template = assertions.Template.from_stack(stack)

    template.has_resource_properties("AWS::Lambda::Function", {
        "FunctionName": "SageWebhookRouter",
        "Runtime": "python3.11",
        "Timeout": 29
    })

def test_sqs_queue_created():
    app = core.App()
    stack = SageIngestionStack(app, "SageIngestionStack")
    template = assertions.Template.from_stack(stack)

    template.has_resource_properties("AWS::SQS::Queue", {
        "QueueName": "SageJobQueue.fifo",
        "FifoQueue": True,
        "ContentBasedDeduplication": True
    })

def test_dynamodb_table_created():
    app = core.App()
    stack = SageIngestionStack(app, "SageIngestionStack")
    template = assertions.Template.from_stack(stack)

    template.has_resource_properties("AWS::DynamoDB::Table", {
        "TableName": "SageExecutionState",
        "BillingMode": "PAY_PER_REQUEST",
        "KeySchema": [
            {"AttributeName": "ticket_id", "KeyType": "HASH"},
            {"AttributeName": "timestamp", "KeyType": "RANGE"}
        ]
    })

def test_ssm_parameter_resolution():
    app = core.App()
    stack = SageIngestionStack(app, "SageIngestionStack")
    template = assertions.Template.from_stack(stack)

    # Assert environment variables use SSM resolution tokens
    template.has_resource_properties("AWS::Lambda::Function", {
        "Environment": {
            "Variables": {
                "SLACK_WEBHOOK_URL": {
                    "Ref": assertions.Match.string_like_regexp("SsmParameterValue*")
                },
                "GITHUB_HACKATHON_TOKEN": {
                    "Ref": assertions.Match.string_like_regexp("SsmParameterValue*")
                }
            }
        }
    })
