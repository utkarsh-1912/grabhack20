import json
import pytest
from unittest.mock import MagicMock, patch
from lambda_func.handler import lambda_handler

@patch('lambda_func.handler.sqs')
def test_handler_missing_method(mock_sqs):
    event = {'path': '/webhook', 'body': '{"test": "data"}'}
    response = lambda_handler(event, None)
    
    assert response['statusCode'] == 400
    assert "Missing required field" in response['body']
    mock_sqs.send_message.assert_not_called()

@patch('lambda_func.handler.sqs')
def test_handler_valid_event(mock_sqs):
    mock_sqs.send_message.return_value = {'MessageId': '12345'}
    
    body = '{"ticket_id": "PR-123", "data": "hello"}'
    event = {
        'httpMethod': 'POST',
        'path': '/webhook',
        'body': body
    }
    
    response = lambda_handler(event, None)
    
    assert response['statusCode'] == 200
    mock_sqs.send_message.assert_called_once_with(
        QueueUrl=None, # In test env QUEUE_URL is not set unless patched
        MessageBody=body,
        MessageGroupId="PR-123"
    )

@patch('lambda_func.handler.sqs')
def test_handler_sqs_exception(mock_sqs):
    mock_sqs.send_message.side_effect = Exception("SQS Error")
    
    event = {
        'httpMethod': 'POST',
        'path': '/webhook',
        'body': '{"test": "data"}'
    }
    
    response = lambda_handler(event, None)
    
    assert response['statusCode'] == 500
    assert "Failed to enqueue message" in response['body']
