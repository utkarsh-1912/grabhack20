import json
import os
import boto3
import hashlib
import logging

logger = logging.getLogger()
logger.setLevel(logging.INFO)

sqs = boto3.client('sqs')
QUEUE_URL = os.environ.get('QUEUE_URL')

def lambda_handler(event, context):
    logger.info(f"Received event from GitHub: {json.dumps(event)}")
    
    headers = event.get('headers', {})
    github_event = headers.get('X-GitHub-Event') or headers.get('x-github-event')
    
    # We specifically care about pull_request events
    if github_event != 'pull_request':
        logger.info(f"Ignoring non-PR event: {github_event}")
        return {"statusCode": 200, "body": json.dumps({"message": "Ignored non-PR event"})}

    body = event.get('body')
    if not body:
        return {"statusCode": 400, "body": "Missing body"}
        
    try:
        payload = json.loads(body)
        action = payload.get('action')
        pr_number = payload.get('number')
        
        # We process 'opened', 'synchronize' (new commits), and 'reopened'
        if action not in ['opened', 'synchronize', 'reopened']:
            return {"statusCode": 200, "body": json.dumps({"message": f"Action {action} ignored"})}

        # Deduplication key for SQS FIFO (using PR Number)
        message_group_id = f"PR-{pr_number}"
            
        # Send to SQS FIFO for processing by SageMaker/FastAPI Worker
        response = sqs.send_message(
            QueueUrl=QUEUE_URL,
            MessageBody=body,
            MessageGroupId=message_group_id
        )
        
        return {
            "statusCode": 200,
            "body": json.dumps({
                "message": "PR Enqueued",
                "pr": pr_number,
                "action": action
            })
        }
        
    except Exception as e:
        logger.error(f"Failed to process GitHub webhook: {str(e)}")
        return {"statusCode": 500, "body": "Internal Error"}
