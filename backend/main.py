import asyncio
import os
from dotenv import load_dotenv
from fastapi import FastAPI, BackgroundTasks, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import httpx
import time

# Load environment variables from .env (searching in current, parent, and infra dirs)
env_paths = [
    ".env",
    "../infrastructure/.env",
    "../.env"
]
for path in env_paths:
    if os.path.exists(path):
        load_dotenv(path)
        break
from pydantic import BaseModel
from typing import Dict, Any, Optional, List, Union
from models import PRWebhookPayload, PREvent, AnalysisResult, DetailedFix
import json
import dataclasses
from functools import total_ordering

@total_ordering
@dataclasses.dataclass
class SAGETask:
    priority: int # 0=High, 1=Normal, 2=Low
    timestamp: float
    task_type: str # 'pr' or 'idle'
    payload: Any
    
    def __lt__(self, other):
        if self.priority != other.priority:
            return self.priority < other.priority
        return self.timestamp < other.timestamp

    def __eq__(self, other):
        return (self.priority, self.timestamp) == (other.priority, other.timestamp)

class ModelSelector:
    """Intelligently selects Bedrock models based on task priority and complexity."""
    # Updated with valid Bedrock Model IDs for 2026
    MODELS = {
        "premium": "us.amazon.nova-pro-v1:0",      # High intelligence, multi-modal
        "standard": "us.amazon.nova-lite-v1:0",    # Balanced speed/quality
        "fast": "us.amazon.nova-micro-v1:0"        # Ultra-fast, low-latency
    }

    @classmethod
    def select(cls, task: SAGETask) -> str:
        if task.priority == 0: # Emergency/High priority tasks
            return cls.MODELS["premium"]
        
        target = ""
        is_complex = False
        
        if task.task_type == "idle":
            # Payload is a dict for idle tasks
            target = task.payload.get("target_file", "")
        elif task.task_type == "pr":
            # Payload is a PREvent object for pr tasks
            target = getattr(task.payload, "title", "")
            # Check for complexity markers in PR title/diff size
            if hasattr(task.payload, "files_changed") and len(task.payload.files_changed) > 10:
                is_complex = True
            
        if is_complex:
            return cls.MODELS["premium"]
            
        if target:
            from agents.idle_workflow import file_priority
            if file_priority(target) > 100:
                return cls.MODELS["standard"]
            return cls.MODELS["fast"]
            
        return cls.MODELS["standard"]

# Global Task Queue for Scalability
task_queue = asyncio.PriorityQueue()

async def sage_worker():
    """Scalable background worker that processes tasks based on priority."""
    print("👷 SAGE++ Worker started.")
    while True:
        task: SAGETask = await task_queue.get()
        try:
            print(f"🛠️ Processing {task.task_type} task (Priority: {task.priority})")
            
            # Auto-model selection
            selected_model = ModelSelector.select(task)
            
            try:
                if task.task_type == "pr":
                    task.payload.model_id = selected_model
                    await process_pr(task.payload)
                elif task.task_type == "idle":
                    # For idle tasks, the payload is a dict
                    p = task.payload
                    p['model_id'] = selected_model
                    await process_idle_task(
                        p['repo'], p['model_id'], p['region'], 
                        p.get('target_file', ""), p.get('entry_id')
                    )
            except Exception as e:
                err_str = str(e)
                if "ValidationException" in err_str and "model identifier is invalid" in err_str:
                    print(f"⚠️ Model {selected_model} invalid/not available. Falling back to Nova Lite...")
                    fallback_model = "us.amazon.nova-lite-v1:0"
                    if task.task_type == "pr":
                        task.payload.model_id = fallback_model
                        await process_pr(task.payload)
                    elif task.task_type == "idle":
                        p = task.payload
                        p['model_id'] = fallback_model
                        await process_idle_task(p['repo'], p['model_id'], p['region'], p.get('target_file', ""), p.get('entry_id'))
                elif "ExpiredTokenException" in err_str:
                    print(f"🚨 AWS AUTH ERROR: Security token expired. Please refresh your AWS credentials.")
                    # Mark task failed with clear message
                    if task.task_type == "pr":
                        pr_id = task.payload.pr_id
                        if pr_id in pr_status_db:
                            pr_status_db[pr_id]["status"] = "Failed"
                            pr_status_db[pr_id]["error"] = "AWS Session Expired. Please refresh credentials and rescan."
                            save_db()
                    elif task.task_type == "idle":
                        entry_id = task.payload.get("entry_id")
                        if entry_id and entry_id in pr_status_db:
                            pr_status_db[entry_id]["status"] = "Failed"
                            pr_status_db[entry_id]["error"] = "AWS Session Expired. Please refresh credentials and rescan."
                            save_db()
                else:
                    raise e
        except Exception as e:
            print(f"❌ Worker error: {e}")
        finally:
            task_queue.task_done()

from agents.workflow import run_pr_analysis
from agents.idle_workflow import classify_path, extract_fixed_code_from_report, run_idle_analysis, IdleState
import random

app = FastAPI(title="SAGE++ Intelligence API")

class RescanRequest(BaseModel):
    custom_intent: Optional[str] = None

DB_FILE = "sage_data.json"
IDLE_SCAN_TIMEOUT_SECONDS = 180
STALE_TASK_SECONDS = 300

# Persistence logic
def save_db():
    try:
        with open(DB_FILE, "w") as f:
            # Handle non-serializable parts if any, though here it's mostly dicts
            json.dump(pr_status_db, f, indent=2)
    except Exception as e:
        print(f"Persistence error: {e}")

def now_ts() -> float:
    return time.time()

def is_stale_task(record: Dict[str, Any]) -> bool:
    if record.get("status") not in ["Queued", "Scanning"]:
        return False
    updated_at = record.get("updated_at") or record.get("created_at")
    return not updated_at or now_ts() - float(updated_at) > STALE_TASK_SECONDS

def mark_stale_tasks_failed():
    changed = False
    for record in pr_status_db.values():
        if is_stale_task(record):
            record["status"] = "Failed"
            record["progress"] = 100
            record["updated_at"] = now_ts()
            record["error"] = "Scan timed out or was interrupted. Please rescan."
            if record.get("analysis") is None:
                record["analysis"] = {
                    "status": "Failed",
                    "risk_score": 0,
                    "impact_graph": [],
                    "discrepancies": ["Scan timed out or was interrupted. Please rescan."],
                    "issue_groups": {"system": ["Scan timed out or was interrupted. Please rescan."]},
                    "missing_tests": [],
                    "suggested_fixes": [],
                    "detailed_fixes": [],
                    "impact_report": "Scan timed out or was interrupted before SAGE++ could finish analysis."
                }
            changed = True
    if changed:
        save_db()

def load_db():
    global pr_status_db
    if os.path.exists(DB_FILE):
        try:
            with open(DB_FILE, "r") as f:
                data = json.load(f)
                pr_status_db = {}
                needs_save = False
                for key, record in data.items():
                    if not str(key).isdigit():
                        needs_save = True
                        continue

                    numeric_key = int(key)
                    if record.get("id") != numeric_key:
                        record["id"] = numeric_key
                        needs_save = True

                    analysis = record.get("analysis") or {}
                    report = analysis.get("impact_report")
                    if report:
                        clean_report, fixed_code = extract_fixed_code_from_report(report)
                        if clean_report != report:
                            analysis["impact_report"] = clean_report
                            needs_save = True
                        if fixed_code and not analysis.get("detailed_fixes"):
                            analysis["detailed_fixes"] = [{
                                "file": idle_target_file(record, "unknown"),
                                "line": 1,
                                "description": "Autonomous Code Fix generated by SAGE++",
                                "suggested_code": fixed_code[:500] + ("\n... (Full file rewritten and PR created)" if len(fixed_code) > 500 else "")
                            }]
                            needs_save = True

                    pr_status_db[numeric_key] = record
                mark_stale_tasks_failed()
                if needs_save:
                    save_db()
        except Exception as e:
            print(f"Load error: {e}")
            pr_status_db = {}
    else:
        pr_status_db = {}

# Configure CORS for Next.js dashboard
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"], # For dev, restrict in prod
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mock DB for tracking PR analysis status
pr_status_db: Dict[Any, Dict[str, Any]] = {}
app_settings = {
    "model_id": "qwen.qwen3-coder-30b-a3b-v1:0",
    "region": "us-east-1",
    "autonomous_enabled": True,
    "idle_scan_interval_mins": 15
}

def next_numeric_id() -> int:
    """Create a local numeric id for non-GitHub records."""
    while True:
        candidate = random.randint(9000, 9999)
        if candidate not in pr_status_db and str(candidate) not in pr_status_db:
            return candidate

def idle_target_file(record: Optional[Dict[str, Any]], fallback: str = "") -> str:
    if not record:
        return fallback

    fixes = record.get("analysis", {}).get("detailed_fixes", [])
    if fixes:
        return fixes[0].get("file", fallback)

    title = record.get("title", "")
    if title.startswith("[SAGE++ IDLE] "):
        target = title.replace("[SAGE++ IDLE] ", "", 1)
        if target != "Proactive Architecture Scan":
            return target

    return fallback

def recent_idle_targets(limit: int = 50) -> List[str]:
    targets = []
    for record in sorted(
        pr_status_db.values(),
        key=lambda item: item.get("updated_at") or item.get("created_at") or 0,
        reverse=True
    ):
        if record.get("type") != "idle_time":
            continue
        target = idle_target_file(record)
        if target and target not in targets:
            targets.append(target)
        if len(targets) >= limit:
            break
    return targets

def classify_issue(issue: str, file_path: str = "") -> str:
    text = f"{file_path} {issue}".lower()
    if any(token in text for token in ["test", "coverage", "spec", "qa", "assert"]):
        return "qa"
    if any(token in text for token in ["ui", "component", "render", "dom", "css", "tsx", "jsx", "frontend"]):
        return "frontend"
    if any(token in text for token in ["api", "server", "handler", "database", "backend", "service", "controller"]):
        return "backend"
    if any(token in text for token in ["http", "fetch", "webhook", "gateway", "network", "timeout", "retry"]):
        return "network"
    if any(token in text for token in ["auth", "token", "secret", "permission", "validation", "security"]):
        return "security"
    if any(token in text for token in ["config", "env", "terraform", "cdk", "docker", "yaml", "iam"]):
        return "config"
    return classify_path(file_path) if file_path else "backend"

def group_issues(discrepancies: List[str], file_path: str = "") -> Dict[str, List[str]]:
    groups: Dict[str, List[str]] = {}
    for issue in discrepancies:
        groups.setdefault(classify_issue(issue, file_path), []).append(issue)
    return groups

@app.get("/api/settings")
async def get_settings():
    return app_settings

@app.post("/api/settings")
async def update_settings(settings: Dict[str, str]):
    global app_settings
    app_settings.update(settings)
    return app_settings

async def autonomous_idle_loop():
    """Background loop that detects system idle state and triggers proactive scans."""
    print("🌙 Autonomous Idle Engine started.")
    # Wait a bit before starting the loop
    await asyncio.sleep(30)
    while True:
        # Check settings
        if not app_settings.get("autonomous_enabled", True):
            print("💤 Autonomous Engine is DISABLED via settings. Standing by...")
            await asyncio.sleep(60)
            continue

        # Check every 60 seconds for idle state
        await asyncio.sleep(60)
        
        # Check if there are any actively processing PRs
        mark_stale_tasks_failed()
        active_tasks = [pr for pr in pr_status_db.values() if pr.get("status") in ["Queued", "Scanning"] and not is_stale_task(pr)]
        if not active_tasks:
            # System is completely Idle
            print("💤 System is IDLE. Triggering autonomous proactive scan...")
            repo = os.getenv("GITHUB_REPO", "utkarsh-1912/grab-hack-test")
            model_id = app_settings["model_id"]
            region = app_settings["region"]
            
            task = SAGETask(
                priority=2, # Autonomous idle scans are low priority
                timestamp=now_ts(),
                task_type="idle",
                payload={"repo": repo, "model_id": model_id, "region": region}
            )
            await task_queue.put(task)
            
            # Use configurable interval from settings
            interval_mins = app_settings.get("idle_scan_interval_mins", 15)
            print(f"🛏️ Idle scan enqueued. Sleeping for {interval_mins} minutes to prevent spamming GitHub...")
            await asyncio.sleep(interval_mins * 60)
        else:
            print(f"⚡ System is ACTIVE ({len(active_tasks)} tasks). Skipping proactive scan.")

@app.on_event("startup")
async def startup_event():
    load_db()
    # Auto-sync on startup in background
    print("🚀 SAGE++ starting up: Dispatching auto-sync...")
    asyncio.create_task(perform_sync())
    # Start the autonomous Idle Engine loop
    asyncio.create_task(autonomous_idle_loop())
    # Start workers for scalability
    for i in range(2): # Two concurrent workers
        asyncio.create_task(sage_worker())

@app.post("/api/webhooks/github")
async def github_webhook(payload: PRWebhookPayload):
    """
    Receives GitHub PR events.
    In prod, this is triggered via API Gateway -> SQS.
    """
    if payload.action not in ["opened", "synchronize", "reopened"]:
        return {"message": f"Ignored action: {payload.action}"}
    
    pr_id = payload.number
    
    # Initialize state in Mock DB
    pr_status_db[pr_id] = {
        "id": pr_id,
        "title": payload.pull_request.get("title", ""),
        "status": "Queued",
        "progress": 0,
        "type": payload.type,
        "created_at": now_ts(),
        "updated_at": now_ts(),
        "analysis": None
    }
    
    # Extract mock event data
    event = PREvent(
        pr_id=pr_id,
        repo_name=payload.repository.get("full_name", ""),
        title=payload.pull_request.get("title", ""),
        body=payload.pull_request.get("body", ""),
        files_changed=["src/components/PaymentUI.js", "src/styles/payment.css", "backend/api.go"],
        diff_url=payload.pull_request.get("diff_url", ""),
        type=payload.type,
        model_id=app_settings["model_id"],
        region=app_settings["region"]
    )
    
    # Dispatch background task via priority queue
    task = SAGETask(
        priority=1, # PRs are normal priority
        timestamp=now_ts(),
        task_type="pr",
        payload=event
    )
    await task_queue.put(task)
    
    return {"message": "PR received and queued for analysis", "pr_id": pr_id}

async def process_pr(event: PREvent):
    """
    Background worker simulating Sagemaker Compute / FastAPI worker.
    Executes the LangGraph workflow and updates DB progressively.
    """
    pr_id = event.pr_id
    from agents.workflow import app, AgentState
    
    try:
        initial_state = AgentState(event=event)
        
        # We map node names to frontend UI stages and progress %
        stage_map = {
            "pull_changes": {"status": "Pulling Changes", "progress": 15},
            "sandbox_eval": {"status": "Sandbox AST Parser", "progress": 35},
            "test_check": {"status": "Coverage Trace", "progress": 55},
            "error_check": {"status": "Neural Backtracking", "progress": 75},
            "reporting": {"status": "Finalizing", "progress": 95}
        }
        
        final_state_dict = None
        
        # Stream the execution node by node to update the UI progressively
        print(f"🌀 Starting LangGraph stream for PR {pr_id}")
        async for output in app.astream(initial_state):
            print(f"✅ Node execution output: {list(output.keys())}")
            # output is a dict like {'node_name': state}
            for node_name, state in output.items():
                # Capture current state to preserve intermediate results like resolution links
                final_state_dict = state
                state_obj = AgentState(**state) if isinstance(state, dict) else state
                
                if state_obj.resolution_pr_url:
                    pr_status_db[pr_id]["resolution_pr_url"] = state_obj.resolution_pr_url

                if node_name in stage_map:
                    print(f"📍 PR {pr_id} reached stage: {node_name}")
                    # Don't overwrite Merged or Closed status
                    current_status = pr_status_db[pr_id].get("status")
                    if current_status not in ["Merged", "Closed"]:
                        pr_status_db[pr_id]["status"] = stage_map[node_name]["status"]
                        pr_status_db[pr_id]["progress"] = stage_map[node_name]["progress"]
                    
                    pr_status_db[pr_id]["updated_at"] = now_ts()
                    save_db()
                    # Add a small delay so UI can render the stage change smoothly
                    await asyncio.sleep(1) 
        print(f"🏁 LangGraph stream finished for PR {pr_id}")
                
        # Finalize
        if final_state_dict:
            state_obj = AgentState(**final_state_dict) if isinstance(final_state_dict, dict) else final_state_dict
            
            # Use LLM risk score if available, else heuristic
            if state_obj.llm_risk_score >= 0:
                risk_score = state_obj.llm_risk_score
            else:
                risk_score = 88 if state_obj.discrepancies else 15
            
            analysis_result = {
                "status": "Action Needed" if risk_score > 50 else "Completed",
                "risk_score": risk_score,
                "risk_breakdown": state_obj.risk_breakdown,
                "impact_graph": [
                    {"service": "Core Backend API", "impact": "High" if risk_score > 50 else "Low"}
                ],
                "discrepancies": state_obj.discrepancies,
                "issue_groups": group_issues(state_obj.discrepancies),
                "missing_tests": state_obj.missing_tests,
                "suggested_fixes": state_obj.suggested_fixes,
                "detailed_fixes": [f.dict() for f in state_obj.detailed_fixes],
                "impact_report": state_obj.impact_report,
                "resolution_pr_url": state_obj.resolution_pr_url
            }
            
            # Don't overwrite Merged or Closed status if it was set during analysis
            current_status = pr_status_db[pr_id].get("status")
            if current_status not in ["Merged", "Closed"]:
                pr_status_db[pr_id]["status"] = "Action Needed" if risk_score > 50 else "Completed"
                pr_status_db[pr_id]["progress"] = 100

            pr_status_db[pr_id]["updated_at"] = now_ts()
            pr_status_db[pr_id]["analysis"] = analysis_result
            pr_status_db[pr_id]["tags"] = state_obj.detected_languages
            pr_status_db[pr_id]["resolution_pr_url"] = state_obj.resolution_pr_url
            save_db()
        
    except Exception as e:
        # Don't mark as Failed if it's already Merged or Closed
        current_status = pr_status_db[pr_id].get("status")
        if current_status not in ["Merged", "Closed"]:
            pr_status_db[pr_id]["status"] = "Failed"
            pr_status_db[pr_id]["progress"] = 100
            pr_status_db[pr_id]["error"] = str(e)
        
        pr_status_db[pr_id]["updated_at"] = now_ts()
        save_db()



@app.get("/api/prs")
async def get_all_prs():
    """
    Returns the list of PRs for the dashboard.
    """
    mark_stale_tasks_failed()
    return {"prs": list(pr_status_db.values())}

@app.get("/api/prs/{pr_id}")
async def get_pr_details(pr_id: str):
    """
    Returns specific PR details.
    """
    mark_stale_tasks_failed()
    # Try integer lookup first (GitHub), then string (Mock)
    if pr_id.isdigit() and int(pr_id) in pr_status_db:
        return pr_status_db[int(pr_id)]
    elif pr_id in pr_status_db:
        return pr_status_db[pr_id]
        
    raise HTTPException(status_code=404, detail="PR not found")

async def perform_sync():
    """Core sync logic that can be called from API or startup."""
    repo = os.getenv("GITHUB_REPO", "utkarsh-1912/grab-hack-test")
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    
    if not token:
        return {"error": "GITHUB_HACKATHON_TOKEN not configured"}
        
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    
    async with httpx.AsyncClient(timeout=10.0) as client:
        # Fetch latest 10 PRs (both open and closed to see merged ones)
        response = await client.get(
            f"https://api.github.com/repos/{repo}/pulls?state=all&per_page=10",
            headers=headers
        )
        response.raise_for_status()
        github_prs = response.json()
        
        for gh_pr in github_prs:
            pr_id = gh_pr["number"]
            is_merged = gh_pr.get("merged_at") is not None
            state = gh_pr.get("state")

            # Check if PR already exists
            existing = pr_status_db.get(pr_id)
            
            # If it's already analyzed or currently processing, skip if GitHub state hasn't changed to Merged/Closed
            if existing:
                # 1. If GitHub says it's merged, but we don't have it as Merged, we MUST update
                if is_merged and existing.get("status") != "Merged":
                    pass # Proceed to update
                # 2. If GitHub says it's closed, but we don't have it as Closed/Merged, we MUST update
                elif state == "closed" and existing.get("status") not in ["Closed", "Merged"]:
                    pass # Proceed to update
                # 3. If it's already Merged or Closed, skip
                elif existing.get("status") in ["Merged", "Closed"]:
                    continue
                # 4. If it's currently being processed (Scanning, Pulling Changes, etc.), skip to avoid resetting progress
                elif existing.get("status") not in ["Queued", "Completed", "Action Needed", "Failed"]:
                    continue
                # 5. If it's already analyzed and still open, skip
                elif state == "open" and existing.get("analysis") is not None:
                    continue

            # Update or initialize PR record
            status = "Queued"
            if is_merged:
                status = "Merged"
            elif state == "closed":
                status = "Closed"
            
            # Use GitHub creation time if available, otherwise now
            created_at = now_ts()
            if gh_pr.get("created_at"):
                try:
                    from datetime import datetime
                    created_at = datetime.fromisoformat(gh_pr["created_at"].replace('Z', '+00:00')).timestamp()
                except:
                    pass

            # Update instead of full overwrite to preserve autonomous metadata (resolution links, etc.)
            if existing:
                existing.update({
                    "title": gh_pr["title"],
                    "status": status,
                    "progress": 100 if is_merged or state == "closed" else existing.get("progress", 0),
                    "contributor": gh_pr.get("user", {}).get("login", "Unknown"),
                    "contributor_avatar": gh_pr.get("user", {}).get("avatar_url"),
                    "updated_at": now_ts()
                })
            else:
                pr_status_db[pr_id] = {
                    "id": pr_id,
                    "title": gh_pr["title"],
                    "status": status,
                    "progress": 100 if is_merged or state == "closed" else 0,
                    "type": "pr_time",
                    "contributor": gh_pr.get("user", {}).get("login", "Unknown"),
                    "contributor_avatar": gh_pr.get("user", {}).get("avatar_url"),
                    "created_at": created_at,
                    "updated_at": now_ts(),
                    "analysis": None
                }

            # Only run analysis for new open PRs
            if state == "open" and not is_merged and (not existing or existing.get("analysis") is None):
                event = PREvent(
                    pr_id=pr_id,
                    repo_name=repo,
                    title=gh_pr["title"],
                    body=gh_pr.get("body", ""),
                    files_changed=[], # Will be fetched in workflow
                    diff_url=gh_pr.get("diff_url", ""),
                    contributor=gh_pr.get("user", {}).get("login", "Unknown"),
                    contributor_avatar=gh_pr.get("user", {}).get("avatar_url"),
                    type="pr_time",
                    model_id=app_settings["model_id"],
                    region=app_settings["region"]
                )
                print(f"📡 Dispatching background analysis for PR {pr_id}")
                task = SAGETask(
                    priority=1, # Syncing PRs is normal priority
                    timestamp=now_ts(),
                    task_type="pr",
                    payload=event
                )
                await task_queue.put(task)
        
        save_db()
        return {"message": f"Synced {len(github_prs)} PRs from {repo}", "count": len(github_prs)}

async def process_idle_task(repo_name: str, model_id: str, region: str, target_file: str = "", entry_id: Optional[int] = None):
    scan_id = entry_id or next_numeric_id()
    timestamp = now_ts()
    pr_status_db[scan_id] = {
        "id": scan_id,
        "title": f"[SAGE++ IDLE] Neural Backtracking...",
        "status": "Scanning",
        "progress": 30,
        "type": "idle_time",
        "contributor": "SAGE++ Autonomous Agent",
        "contributor_avatar": "https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png",
        "created_at": timestamp,
        "updated_at": timestamp,
        "analysis": None
    }
    save_db()
    
    try:
        state = IdleState(
            repo_name=repo_name,
            target_file=target_file,
            excluded_files=[] if target_file else recent_idle_targets(),
            model_id=model_id,
            region=region
        )
        final_state = await asyncio.wait_for(
            run_idle_analysis.ainvoke(state),
            timeout=IDLE_SCAN_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        message = f"Idle scan timed out after {IDLE_SCAN_TIMEOUT_SECONDS} seconds. Please rescan."
        pr_status_db[scan_id].update({
            "status": "Failed",
            "progress": 100,
            "updated_at": now_ts(),
            "error": message,
            "analysis": {
                "status": "Failed",
                "risk_score": 0,
                "impact_graph": [],
                "discrepancies": [message],
                "issue_groups": {"system": [message]},
                "missing_tests": [],
                "suggested_fixes": [],
                "detailed_fixes": [],
                "impact_report": message
            }
        })
        save_db()
        return
    except Exception as e:
        message = f"Idle scan failed: {e}"
        pr_status_db[scan_id].update({
            "status": "Failed",
            "progress": 100,
            "updated_at": now_ts(),
            "error": message,
            "analysis": {
                "status": "Failed",
                "risk_score": 0,
                "impact_graph": [],
                "discrepancies": [message],
                "issue_groups": {"system": [message]},
                "missing_tests": [],
                "suggested_fixes": [],
                "detailed_fixes": [],
                "impact_report": message
            }
        })
        save_db()
        return
    
    # Skip if no issues found
    if not final_state.get("discrepancies") and not final_state.get("fixed_code_content"):
        print(f"🗑️ No discrepancies found in {final_state.get('target_file')}. Skipping ticket creation.")
        pr_status_db[scan_id].update({
            "title": f"[SAGE++ IDLE] {final_state.get('target_file', target_file or 'Repository')}",
            "status": "Completed",
            "progress": 100,
            "updated_at": now_ts(),
            "analysis": {
                "status": "Completed",
                "risk_score": final_state.get("risk_score", 0),
                "impact_graph": [],
                "discrepancies": [],
                "issue_groups": {},
                "missing_tests": [],
                "suggested_fixes": [],
                "detailed_fixes": [],
                "impact_report": "No discrepancies found during idle scan."
            }
        })
        save_db()
        return

    target_file = final_state.get("target_file", "unknown")
    idle_id = scan_id
    
    report, fixed_code_from_report = extract_fixed_code_from_report(final_state["impact_report"])
    if fixed_code_from_report and not final_state.get("fixed_code_content"):
        final_state["fixed_code_content"] = fixed_code_from_report
    if final_state.get("preventive_pr_url"):
        report += f"\n\n**✅ Autonomous Preventive PR Created!**\n[View on GitHub]({final_state['preventive_pr_url']})"
        
    detailed_fixes = []
    if final_state.get("fixed_code_content"):
        code_preview = final_state["fixed_code_content"]
        # Allow more content for multiline code, but still keep it reasonable for a preview
        if len(code_preview) > 2000:
            code_preview = code_preview[:2000] + "\n... (Full file rewritten and PR created)"
        detailed_fixes.append({
            "file": target_file,
            "line": 1,
            "description": "Autonomous Code Fix generated by SAGE++",
            "suggested_code": code_preview
        })

    issue_groups = group_issues(final_state["discrepancies"], target_file)
        
    pr_status_db[idle_id] = {
        "id": idle_id,
        "title": f"[SAGE++ IDLE] {target_file}",
        "status": "Processed",
        "progress": 100,
        "type": "idle_time",
        "contributor": "SAGE++ Autonomous Agent",
        "contributor_avatar": "https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png",
        "created_at": pr_status_db.get(idle_id, {}).get("created_at", timestamp),
        "updated_at": now_ts(),
        "resolution_pr_url": final_state.get("preventive_pr_url"),
        "analysis": {
            "status": "Action Needed" if final_state["risk_score"] > 40 else "Completed",
            "risk_score": final_state["risk_score"],
            "impact_graph": [],
            "discrepancies": final_state["discrepancies"],
            "issue_groups": issue_groups,
            "scan_category": final_state.get("scan_category") or classify_path(target_file),
            "missing_tests": [],
            "suggested_fixes": [],
            "detailed_fixes": detailed_fixes,
            "impact_report": report,
            "resolution_pr_url": final_state.get("preventive_pr_url")
        }
    }
    save_db()

@app.post("/api/trigger-idle")
async def trigger_idle():
    repo = os.getenv("GITHUB_REPO", "utkarsh-1912/grab-hack-test")
    model_id = app_settings["model_id"]
    region = app_settings["region"]
    
    task = SAGETask(
        priority=2, # Idle scans are low priority
        timestamp=now_ts(),
        task_type="idle",
        payload={"repo": repo, "model_id": model_id, "region": region}
    )
    await task_queue.put(task)
    return {"message": "Idle scanning queued."}

@app.post("/api/sync")
async def sync_github_repo():
    """API endpoint to trigger sync."""
    result = await perform_sync()
    if "error" in result:
        raise HTTPException(status_code=500, detail=result["error"])
    return result

@app.post("/api/rescan/{pr_id}")
async def rescan_pr(pr_id: str, payload: Optional[RescanRequest] = None):
    """Force re-analysis of a specific PR by clearing its analysis and re-running the pipeline."""
    if not pr_id.isdigit():
        raise HTTPException(status_code=404, detail=f"PR {pr_id} not found")

    repo = os.getenv("GITHUB_REPO", "utkarsh-1912/grab-hack-test")
    token = os.getenv("GITHUB_HACKATHON_TOKEN")

    numeric_pr_id = int(pr_id)
    existing = pr_status_db.get(numeric_pr_id) or pr_status_db.get(pr_id)

    if existing and existing.get("type") == "idle_time":
        target_file = idle_target_file(existing)

        pr_status_db[numeric_pr_id] = {
            "id": numeric_pr_id,
            "title": f"[SAGE++ IDLE] {target_file}",
            "status": "Scanning",
            "progress": 30,
            "type": "idle_time",
            "contributor": "SAGE++ Autonomous Agent",
            "contributor_avatar": "https://github.githubassets.com/images/modules/logos_page/GitHub-Mark.png",
            "created_at": now_ts(),
            "updated_at": now_ts(),
            "analysis": None
        }
        save_db()
        task = SAGETask(
            priority=0, # Manual rescans are high priority
            timestamp=now_ts(),
            task_type="idle",
            payload={
                "repo": repo,
                "model_id": app_settings["model_id"],
                "region": app_settings["region"],
                "target_file": target_file,
                "entry_id": numeric_pr_id
            }
        )
        await task_queue.put(task)
        return {"message": f"Idle re-scan started for {target_file or 'repository'}", "pr_id": numeric_pr_id}
    
    headers = {
        "Authorization": f"token {token}",
        "Accept": "application/vnd.github.v3+json"
    }
    
    # Fetch the specific PR from GitHub
    gh_pr = None
    async with httpx.AsyncClient(timeout=10.0) as client:
        if token and pr_id.isdigit():
            res = await client.get(f"https://api.github.com/repos/{repo}/pulls/{pr_id}", headers=headers)
            if res.status_code == 200:
                gh_pr = res.json()

    if gh_pr:
        title = gh_pr["title"]
        body = gh_pr.get("body", "")
        diff_url = gh_pr.get("diff_url", "")
        contributor = gh_pr.get("user", {}).get("login", "Unknown")
        contributor_avatar = gh_pr.get("user", {}).get("avatar_url")
    elif existing and pr_id.isdigit():
        title = existing.get("title", f"PR {pr_id}")
        body = ""
        diff_url = ""
        contributor = existing.get("contributor", "Unknown")
        contributor_avatar = existing.get("contributor_avatar")
    else:
        raise HTTPException(status_code=404, detail=f"PR {pr_id} not found")
    
    # Reset the PR state completely
    numeric_pr_id = int(pr_id)
    pr_status_db[numeric_pr_id] = {
        "id": numeric_pr_id,
        "title": title,
        "status": "Queued",
        "progress": 0,
        "type": "pr_time",
        "contributor": contributor,
        "contributor_avatar": contributor_avatar,
        "created_at": now_ts(),
        "updated_at": now_ts(),
        "analysis": None
    }
    save_db()
    
    # Create fresh event with current settings
    event = PREvent(
        pr_id=numeric_pr_id,
        repo_name=repo,
        title=title,
        body=body,
        files_changed=["README.md"],
        diff_url=diff_url,
        contributor=contributor,
        contributor_avatar=contributor_avatar,
        type="pr_time",
        model_id=app_settings["model_id"],
        region=app_settings["region"],
        custom_intent=payload.custom_intent if payload else None
    )
    
    print(f"🔄 Force re-scan dispatched for PR {pr_id} with model {app_settings['model_id']}")
    task = SAGETask(
        priority=0, # Manual rescans are high priority
        timestamp=now_ts(),
        task_type="pr",
        payload=event
    )
    await task_queue.put(task)
    
    return {"message": f"Re-scan started for PR {pr_id}", "pr_id": numeric_pr_id}
