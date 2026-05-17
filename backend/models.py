from pydantic import BaseModel
from typing import List, Optional, Dict, Any

class PRWebhookPayload(BaseModel):
    action: str
    number: int
    repository: Dict[str, Any]
    pull_request: Dict[str, Any]
    type: str = "pr_time"

class PREvent(BaseModel):
    pr_id: int
    repo_name: str
    title: str
    body: Optional[str] = None
    files_changed: List[str]
    diff_url: str
    contributor: str = "Unknown"
    contributor_avatar: Optional[str] = None
    type: str = "pr_time"
    model_id: Optional[str] = "qwen.qwen3-coder-30b-a3b-v1:0"
    region: Optional[str] = "us-east-1"
    custom_intent: Optional[str] = None

class DetailedFix(BaseModel):
    file: str
    line: int
    description: str
    suggested_code: str

class AnalysisResult(BaseModel):
    status: str
    risk_score: int
    impact_graph: List[Dict[str, str]]
    discrepancies: List[str]
    missing_tests: List[str]
    suggested_fixes: List[str]
    detailed_fixes: List[DetailedFix] = []
    impact_report: Optional[str] = None
