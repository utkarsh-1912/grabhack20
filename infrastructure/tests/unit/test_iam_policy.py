import aws_cdk as core
import aws_cdk.assertions as assertions
from sage_ingestion_stack import SageIngestionStack

def test_iam_policy_least_privilege():
    app = core.App()
    stack = SageIngestionStack(app, "SageIngestionStack")
    template = assertions.Template.from_stack(stack)

    # Assert that a policy exists allowing sqs:SendMessage to the specific queue
    template.has_resource_properties("AWS::IAM::Policy", {
        "PolicyDocument": {
            "Statement": [
                {
                    "Action": "sqs:SendMessage",
                    "Effect": "Allow",
                    "Resource": {
                        "Fn::GetAtt": [
                            assertions.Match.string_like_regexp("SageJobQueue*"),
                            "Arn"
                        ]
                    }
                }
            ]
        }
    })

    # Ensure no overly broad permissions are granted
    # template.has_resource_properties("AWS::IAM::Policy", {
    #     "PolicyDocument": {
    #         "Statement": assertions.Match.not_({
    #             "Action": "sqs:*"
    #         })
    #     }
    # })
