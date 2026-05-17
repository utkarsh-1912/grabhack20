import os
import httpx
from typing import Dict, Any, List
from langgraph.graph import StateGraph, END
from pydantic import BaseModel
from langchain_aws import ChatBedrock
import random

CODE_EXTENSIONS = ('.go', '.js', '.py', '.ts', '.tsx', '.jsx')
IGNORED_PATH_PARTS = {
    'node_modules', 'dist', 'build', '.next', '.git', '__pycache__',
    'coverage', 'vendor', '.venv', 'venv'
}

def classify_path(path: str) -> str:
    lowered = path.lower()
    if any(part in lowered for part in ['test', 'spec', '__tests__', 'tests/', '/qa/', 'cypress', 'playwright']):
        return 'qa'
    if any(part in lowered for part in ['api', 'backend', 'server', 'handler', 'lambda', 'controller', 'route']):
        return 'backend'
    if any(part in lowered for part in ['frontend', 'src/app', 'src/components', 'pages/', 'ui/', '.tsx', '.jsx']):
        return 'frontend'
    if any(part in lowered for part in ['network', 'http', 'client', 'gateway', 'payment', 'auth', 'webhook']):
        return 'network'
    if any(part in lowered for part in ['infra', 'cdk', 'terraform', 'docker', 'config', '.yml', '.yaml']):
        return 'config'
    return 'backend'

def file_priority(path: str) -> int:
    lowered = path.lower()
    score = 0

    # 1. API / Entry & Endpoints (Highest Priority)
    if any(part in lowered for part in ['/api/', 'api.', 'routes/', 'route.', 'controller', 'handler', 'webhook', 'main.', 'app.', 'server.', 'index.', 'lambda', 'entry', 'bootstrap', 'gateway', 'payment', 'auth', 'checkout', 'order', 'billing']):
        score += 200
    
    # 2. UI / Frontend
    elif any(part in lowered for part in ['frontend', 'src/app', 'src/components', 'pages/', 'ui/', 'component', 'page.', '.tsx', '.jsx']):
        score += 150
    
    # 3. QA / Tests
    elif any(part in lowered for part in ['test', 'spec', '__tests__', '/qa/', 'cypress', 'playwright']):
        score += 100
        
    # 4. Others (Infra, Docs, etc.)
    elif any(part in lowered for part in ['infra', 'cdk', 'terraform', 'docker', 'config', '.yml', '.yaml']):
        score += 50
    
    # Penalize docs
    if any(part in lowered for part in ['readme', 'docs/', '.md']):
        score -= 100

    return score

def scheduled_scan_path(tree_data: List[Dict[str, Any]], excluded_files: List[str]) -> str:
    excluded = set(excluded_files)
    candidates = []

    for entry in tree_data:
        path = entry.get('path', '')
        if entry.get('type') != 'blob':
            continue
        if not path.endswith(CODE_EXTENSIONS):
            continue
        if any(part in path.split('/') for part in IGNORED_PATH_PARTS):
            continue
        candidates.append(path)

    if not candidates:
        return ''

    ranked = sorted(candidates, key=lambda path: (path in excluded, -file_priority(path), len(path), path))
    return ranked[0]

def extract_fixed_code_from_report(report: str) -> tuple[str, str]:
    """Return cleaned report text and generated fixed code, when present."""
    import re

    fixed_code_match = re.search(r'<fixed_code>\s*(.*?)\s*</fixed_code>', report, re.DOTALL | re.IGNORECASE)
    if fixed_code_match:
        clean_report = report[:fixed_code_match.start()] + report[fixed_code_match.end():]
        return clean_report.strip(), fixed_code_match.group(1).strip()

    fix_code_match = re.search(
        r'```\s*FIX_CODE_START\s*\n?(.*?)\n?```\s*FIX_CODE_END\s*```',
        report,
        re.DOTALL | re.IGNORECASE
    )
    if fix_code_match:
        clean_report = report[:fix_code_match.start()] + report[fix_code_match.end():]
        return clean_report.strip(), fix_code_match.group(1).strip()

    loose_fix_code_match = re.search(
        r'```\s*FIX_CODE_START\s*\n?(.*?)\s*(?:```\s*)?$',
        report,
        re.DOTALL | re.IGNORECASE
    )
    if loose_fix_code_match:
        clean_report = report[:loose_fix_code_match.start()]
        return clean_report.strip(), loose_fix_code_match.group(1).strip()

    fallback_match = re.search(r'```(?:.*?)\n(.*?)\n```', report, re.DOTALL)
    if fallback_match and len(fallback_match.group(1)) > 100:
        clean_report = report.replace(fallback_match.group(0), "")
        return clean_report.strip(), fallback_match.group(1).strip()

    return report.strip(), ""

class IdleState(BaseModel):
    repo_name: str
    target_file: str = ""
    excluded_files: List[str] = []
    file_content: str = ""
    risk_score: int = 0
    discrepancies: List[str] = []
    impact_report: str = ""
    scan_category: str = ""
    model_id: str = "qwen.qwen3-coder-30b-a3b-v1:0"
    region: str = "us-east-1"
    fixed_code_content: str = ""
    preventive_pr_url: str = ""
    
async def repo_scanner_node(state: IdleState) -> IdleState:
    """Fetches a scheduled high-priority repository entry point for idle scanning."""
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    if not token or not state.repo_name:
        state.file_content = "Mock Idle Content"
        return state
        
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            branch = "main"
            repo_res = await client.get(f"https://api.github.com/repos/{state.repo_name}", headers=headers)
            if repo_res.status_code == 200:
                branch = repo_res.json().get("default_branch", branch)

            if state.target_file:
                file_url = f"https://raw.githubusercontent.com/{state.repo_name}/{branch}/{state.target_file}"
                file_res = await client.get(file_url, headers={"Authorization": f"token {token}"})
                if file_res.status_code == 200:
                    state.file_content = file_res.text
                    state.scan_category = classify_path(state.target_file)
                    return state

            tree_url = f"https://api.github.com/repos/{state.repo_name}/git/trees/{branch}?recursive=1"
            tree_res = await client.get(tree_url, headers=headers)
                
            if tree_res.status_code == 200:
                tree_data = tree_res.json().get('tree', [])
                state.target_file = scheduled_scan_path(tree_data, state.excluded_files)
                if state.target_file:
                    state.scan_category = classify_path(state.target_file)
                    file_url = f"https://raw.githubusercontent.com/{state.repo_name}/{branch}/{state.target_file}"
                    file_res = await client.get(file_url, headers={"Authorization": f"token {token}"})
                    if file_res.status_code == 200:
                        state.file_content = file_res.text
        except Exception as e:
            print(f"❌ Error in Idle Scanner: {e}")
            
    if not state.file_content:
        state.target_file = "payment/api.go"
        state.scan_category = classify_path(state.target_file)
        state.file_content = "// Legacy SGD Payment Gateway\nfunc Process() {\n  // Deprecated v1 auth used here\n}"
        
    return state

async def analyzer_node(state: IdleState) -> IdleState:
    """Analyzes the chunked file for deprecations and drift using Bedrock + Memory Layer."""
    from memory import sage_memory
    historical_context = sage_memory.search_historical_context(state.target_file)
    
    try:
        llm = ChatBedrock(
            model_id=state.model_id,
            model_kwargs={"temperature": 0.2, "max_tokens": 2048},
            region_name=state.region
        )
        
        prompt = f"""You are SAGE++ Idle Intelligence Agent. Scan this repository file proactively to PREVENT bugs.
Hunt for:
1. Deprecated usage or old API versions
2. Missing test coverage for complex logic
3. Hardcoded values or logical drift

If you find issues, you MUST provide the FULL corrected file content wrapped in <fixed_code> and </fixed_code> tags.
CRITICAL: You MUST include the ENTIRE file content in your response, including all existing functions and UI rendering logic. DO NOT truncate the file or use "..." placeholders. If you truncate the file, the system will delete Grab's production code.

IMPORTANT: Assign a strictly objective RISK_SCORE between 0-100 based on the severity of the findings (e.g., 10-20 for minor style drift, 40-60 for logical inconsistencies, 80-100 for critical security or runtime failures). Do not default to 65.

Format exact output:
RISK_SCORE: <0-100>
DISCREPANCIES:
- <issue>
REPORT:
<paragraph>

<fixed_code>
<full_file_content_with_fixes_DO_NOT_TRUNCATE>
</fixed_code>

HISTORICAL PRECEDENT:
{historical_context}

TARGET FILE: {state.target_file}
SCAN CATEGORY: {state.scan_category or classify_path(state.target_file)}
CONTENT:
{state.file_content[:5000]}"""

        response = await llm.ainvoke(prompt)
        llm_text = response.content if hasattr(response, 'content') else str(response)
        
        import re
        score_match = re.search(r'RISK_SCORE:\s*(\d+)', llm_text)
        if score_match:
            state.risk_score = min(int(score_match.group(1)), 100)
            
        disc_section = re.search(r'DISCREPANCIES:\s*\n((?:- .+\n?)+)', llm_text)
        if disc_section:
            for line in disc_section.group(1).strip().split('\n'):
                line = line.strip().lstrip('- ').strip()
                if line:
                    state.discrepancies.append(line)
                    
        clean_report, fixed_code = extract_fixed_code_from_report(llm_text)
        if fixed_code:
            state.fixed_code_content = fixed_code
        state.impact_report = clean_report.strip()
    except Exception as e:
        state.impact_report = f"LLM Error during Idle Scan: {e}"
        state.risk_score = 45
        state.discrepancies.append("Idle Scan interrupted by LLM error.")
        
    return state

import base64

async def preventive_pr_node(state: IdleState) -> IdleState:
    """Creates a real GitHub PR if discrepancies are found and fix code is generated."""
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    if not token or not state.fixed_code_content or state.risk_score < 40:
        return state
        
    headers = {
        "Authorization": f"token {token}", 
        "Accept": "application/vnd.github.v3+json"
    }
    
    owner_repo = state.repo_name
    owner = owner_repo.split('/')[0] if '/' in owner_repo else owner_repo
    
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            # 1. Get main branch SHA
            ref_res = await client.get(f"https://api.github.com/repos/{owner_repo}/git/ref/heads/main", headers=headers)
            base_branch = "main"
            if ref_res.status_code != 200:
                ref_res = await client.get(f"https://api.github.com/repos/{owner_repo}/git/ref/heads/master", headers=headers)
                base_branch = "master"
            main_sha = ref_res.json()['object']['sha']
            
            # 2. Create new branch
            branch_name = f"sage-preventive-fix-{random.randint(1000, 9999)}"
            branch_res = await client.post(
                f"https://api.github.com/repos/{owner_repo}/git/refs",
                headers=headers,
                json={"ref": f"refs/heads/{branch_name}", "sha": main_sha}
            )
            if branch_res.status_code not in [201, 422]: # 422 means already exists
                raise Exception(f"Branch creation failed: {branch_res.text}")
            
            # 3. Get file SHA for target file
            file_res = await client.get(
                f"https://api.github.com/repos/{owner_repo}/contents/{state.target_file}?ref={branch_name}", 
                headers=headers
            )
            file_data = file_res.json()
            file_sha = file_data['sha'] if file_res.status_code == 200 else None
            
            # Safety Check: Prevent destructive truncation
            if file_res.status_code == 200 and 'content' in file_data:
                import base64
                old_content = base64.b64decode(file_data['content']).decode('utf-8')
                old_lines = len(old_content.split('\n'))
                new_lines = len(state.fixed_code_content.split('\n'))
                
                # If the new file is > 40% shorter than the old one, it's likely a truncation error
                if new_lines < old_lines * 0.6 and old_lines > 10:
                    raise Exception(f"Safety Trigger: Autonomous fix attempted to delete {old_lines - new_lines} lines ({int((1 - new_lines/old_lines)*100)}% of file). PR Aborted to prevent code loss.")

            # 4. Update file
            encoded_content = base64.b64encode(state.fixed_code_content.encode('utf-8')).decode('utf-8')
            update_payload = {
                "message": f"SAGE++ Preventive Fix: {state.target_file}",
                "content": encoded_content,
                "branch": branch_name
            }
            if file_sha:
                update_payload["sha"] = file_sha
                
            put_res = await client.put(
                f"https://api.github.com/repos/{owner_repo}/contents/{state.target_file}",
                headers=headers,
                json=update_payload
            )
            if put_res.status_code not in [200, 201]:
                raise Exception(f"File update failed: {put_res.text}")
                
            # 5. Create PR
            pr_res = await client.post(
                f"https://api.github.com/repos/{owner_repo}/pulls",
                headers=headers,
                json={
                    "title": f"SAGE++ Proactive Fix: {state.target_file}",
                    "body": f"### 🧠 SAGE++ Idle Intelligence\n\nThis is an automated preventive PR.\n\n**Discrepancies Fixed:**\n" + "\n".join([f"- {d}" for d in state.discrepancies]),
                    "head": branch_name,
                    "base": base_branch
                }
            )
            
            if pr_res.status_code == 201:
                pr_data = pr_res.json()
                state.preventive_pr_url = pr_data['html_url']
                pr_number = pr_data['number']
                
                # 6. Assign Reviewer
                await client.post(
                    f"https://api.github.com/repos/{owner_repo}/pulls/{pr_number}/requested_reviewers",
                    headers=headers,
                    json={"reviewers": [owner]}
                )
                print(f"✅ Created Preventive PR: {state.preventive_pr_url}")
            else:
                raise Exception(f"PR creation failed: {pr_res.text}")
                
        except Exception as e:
            err_msg = f"❌ Error creating Preventive PR: {e}"
            print(err_msg)
            state.impact_report += f"\n\n**GitHub Sync Warning:** Could not push autonomous PR to GitHub. (Likely Missing PAT Permissions or exact same file content). Error: `{str(e)[:200]}`"
            
    return state

# Build the Graph
idle_workflow = StateGraph(IdleState)

idle_workflow.add_node("repo_scanner", repo_scanner_node)
idle_workflow.add_node("analyzer", analyzer_node)
idle_workflow.add_node("preventive_pr", preventive_pr_node)

idle_workflow.set_entry_point("repo_scanner")
idle_workflow.add_edge("repo_scanner", "analyzer")
idle_workflow.add_edge("analyzer", "preventive_pr")
idle_workflow.add_edge("preventive_pr", END)

run_idle_analysis = idle_workflow.compile()
