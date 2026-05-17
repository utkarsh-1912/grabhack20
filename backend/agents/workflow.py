import asyncio
import os
import httpx
from typing import Dict, Any, List
from langgraph.graph import StateGraph, END
from pydantic import BaseModel
from models import PREvent, AnalysisResult, DetailedFix
from langchain_aws import ChatBedrock
import ast
from agents.parsers import ParserRegistry

# Define State for the LangGraph
class AgentState(BaseModel):
    event: PREvent
    raw_diff: str = ""
    ast_context: str = ""
    impact_report: str = ""
    llm_risk_score: int = -1  # -1 means no LLM score available
    risk_breakdown: Dict[str, int] = {} # security, logic, architecture, coverage
    discrepancies: List[str] = []
    missing_tests: List[str] = []
    suggested_fixes: List[str] = []
    detailed_fixes: List[DetailedFix] = []
    slack_status: str = "Pending"
    github_comment_url: str = ""
    resolution_pr_url: str = ""
    repository_tree: str = ""
    detected_languages: List[str] = []
    workspace_registry: Dict[str, Any] = {}
    pr_metadata: str = ""

def truncate_diff(diff: str, max_chars: int = 12000) -> str:
    """
    Intelligently truncates a diff to fit within LLM context windows.
    Prioritizes file headers and functional changes over large deletions or assets.
    """
    if len(diff) <= max_chars:
        return diff
    
    lines = diff.split('\n')
    truncated_lines = []
    current_chars = 0
    
    # Files to deprioritize in a long diff
    deprioritized_extensions = ['.json', '.lock', '.md', '.txt', '.yaml', '.yml']
    
    important_sections = []
    current_section = []
    is_important = True
    
    for line in lines:
        if line.startswith('diff --git'):
            if current_section:
                important_sections.append((is_important, current_section))
            current_section = [line]
            is_important = not any(line.endswith(ext) for ext in deprioritized_extensions)
        else:
            current_section.append(line)
            
    if current_section:
        important_sections.append((is_important, current_section))
        
    # Build truncated diff: Important files first, then others if space permits
    for imp, section in important_sections:
        if imp:
            section_text = '\n'.join(section)
            if current_chars + len(section_text) < max_chars * 0.8:
                truncated_lines.extend(section)
                current_chars += len(section_text)
            else:
                truncated_lines.append(f"\n... [File {section[0].split('/')[-1]} truncated] ...")
                break

    return '\n'.join(truncated_lines) + f"\n\n... [Total Diff Truncated from {len(diff)} to {current_chars} chars] ..."

# Node 1: Ingestion (Pulls actual PR Diff)
async def pull_changes_node(state: AgentState) -> AgentState:
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    if not token or not state.event.diff_url:
        state.raw_diff = "Mock Diff: Added new fields but missing backend sync."
        return state
        
    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3.diff"}
    async with httpx.AsyncClient(timeout=10.0) as client:
        try:
            # We use the PR API to fetch the diff
            diff_url = f"https://api.github.com/repos/{state.event.repo_name}/pulls/{state.event.pr_id}"
            print(f"📥 Fetching diff from: {diff_url}")
            res = await client.get(diff_url, headers=headers)
            res.raise_for_status()
            state.raw_diff = res.text
            print(f"✅ Diff fetched successfully ({len(state.raw_diff)} chars)")
            
            # Fetch repository tree context
            tree_headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
            
            # Fetch PR details for mergeability & conflicts
            pr_res = await client.get(diff_url, headers=tree_headers)
            if pr_res.status_code == 200:
                pr_data = pr_res.json()
                if pr_data.get("mergeable") is False:
                    state.discrepancies.append("🚨 MERGE CONFLICT: This PR has conflicts that must be resolved before analysis can be fully trusted.")
                if pr_data.get("changed_files", 0) > 20:
                    state.discrepancies.append(f"📦 LARGE PR: {pr_data.get('changed_files')} files changed. Diff may be truncated for neural analysis.")
            
            # Detect languages from diff
            langs = set()
            for line in state.raw_diff.split('\n'):
                if line.startswith('diff --git'):
                    if '.py' in line: langs.add('Python')
                    elif '.go' in line: langs.add('Go')
                    elif '.ts' in line: langs.add('TypeScript')
                    elif '.js' in line: langs.add('JavaScript')
                    elif '.tsx' in line or '.jsx' in line: langs.add('React')
                    elif '.rs' in line: langs.add('Rust')
                    elif '.java' in line: langs.add('Java')
                    elif '.cpp' in line or '.cc' in line: langs.add('C++')
                    elif '.c' in line: langs.add('C')
            state.detected_languages = list(langs) if langs else ["Neural Trace"]
            
            tree_url = f"https://api.github.com/repos/{state.event.repo_name}/git/trees/main?recursive=1"
            tree_res = await client.get(tree_url, headers=tree_headers)
            if tree_res.status_code == 404:
                # Fallback to master
                tree_url = f"https://api.github.com/repos/{state.event.repo_name}/git/trees/master?recursive=1"
                tree_res = await client.get(tree_url, headers=tree_headers)
                
            if tree_res.status_code == 200:
                tree_data = tree_res.json().get('tree', [])
                paths = [t['path'] for t in tree_data if t['type'] == 'blob']
                state.repository_tree = "\n".join(paths)
                print(f"✅ Repository tree fetched successfully ({len(paths)} files)")
            else:
                state.repository_tree = "Failed to fetch repository tree context."
                
            # Fetch commits for developer intent context
            commits_url = f"https://api.github.com/repos/{state.event.repo_name}/pulls/{state.event.pr_id}/commits"
            commits_res = await client.get(commits_url, headers=tree_headers)
            commit_messages = []
            if commits_res.status_code == 200:
                for commit_obj in commits_res.json():
                    msg = commit_obj.get("commit", {}).get("message", "")
                    if msg:
                        commit_messages.append(msg)
            
            body_text = state.event.body or "No description provided."
            commits_text = "\n- ".join(commit_messages)
            state.pr_metadata = f"Title: {state.event.title}\nDescription: {body_text}\nCommits:\n- {commits_text}"
            
            if state.event.custom_intent:
                state.pr_metadata += f"\n\n🚨 PM/REVIEWER OVERRIDE INTENT:\n{state.event.custom_intent}"
            
        except Exception as e:
            print(f"❌ Error fetching diff/tree: {e}")
            state.raw_diff = f"Error fetching diff: {e}"
    return state

# Node 2: Sandbox & Polymorphic Parser
def sandbox_eval_node(state: AgentState) -> AgentState:
    if not state.raw_diff:
        return state
        
    registry = ParserRegistry()
    registry_output = registry.parse(state.raw_diff)
    
    state.workspace_registry = registry_output
    langs = registry_output.get("detected_languages", [])
    has_tests = registry_output.get("has_tests", False)
    deps = registry_output.get("resolved_dependencies", [])
    
    state.ast_context = f"✅ Polymorphic Parse Complete. Languages: {langs}. Deps: {len(deps)}. Has Tests: {has_tests}"
    
    # Keep some minimal Python AST validation if python is detected
    if 'python' in langs or 'py' in langs:
        python_blocks = []
        in_python = False
        for line in state.raw_diff.split('\n'):
            if line.startswith('+++ b/') and line.endswith('.py'):
                in_python = True
                continue
            if line.startswith('---') or line.startswith('+++'):
                in_python = False
                continue
            if in_python and line.startswith('+') and not line.startswith('+++'):
                python_blocks.append(line[1:])
        
        if python_blocks:
            code = "\n".join(python_blocks)
            try:
                ast.parse(code)
            except SyntaxError as e:
                state.discrepancies.append(f"Syntax error in Python AST sandbox: {e.msg}")
                
    return state

# Node 3: Test Coverage Analysis
def test_check_node(state: AgentState) -> AgentState:
    if not state.workspace_registry.get("has_tests", False):
        state.missing_tests.append("No testing blocks found in the diff. Consider adding unit tests for modified functional code.")
    return state

# Node 4: Decision Engine (AWS Bedrock + Heuristics)
async def error_check_node(state: AgentState) -> AgentState:
    # 1. AWS Bedrock LLM Integration
    bedrock_model = state.event.model_id or "qwen.qwen3-coder-30b-a3b-v1:0"
    region = state.event.region or "us-east-1"
    print(f"DEBUG: Using Bedrock Model: {bedrock_model} in {region}")
    
    from memory import sage_memory
    historical_context = sage_memory.search_historical_context(state.raw_diff[:200] + " " + state.pr_metadata)
    
    try:
        llm = ChatBedrock(
            model_id=bedrock_model,
            model_kwargs={"temperature": 0.1, "max_tokens": 4096},
            region_name=region
        )
        
        prompt = f"""You are SAGE++, Grab's autonomous code intelligence system. Analyze this GitHub PR diff for:
1. Architectural drift (new patterns that violate existing conventions)
2. Cross-Language Consistency (e.g., Frontend JS payloads correctly matching Backend Go structs)
3. Test Coverage (Flag any modified functional code that lacks corresponding test files or test changes)
4. Security and Logic bugs
5. Complex Structure Analysis (Identify deeply nested logic, circular dependencies, or overly complex functions)
6. Commit Pattern Analysis (Evaluate if the commit history suggests rushed work, fragmentation, or logic regressions)

Provide your analysis in this exact format:

RISK_SCORE: <number 0-100>
RISK_BREAKDOWN: Security: <0-100>, Logic: <0-100>, Architecture: <0-100>, Coverage: <0-100>

DISCREPANCIES:
- <issue 1>
- <issue 2>

FIXES:
- FILE: <filepath> | LINE: <line_number> | DESC: <description> | CODE: <suggested_code>

REPORT:
<detailed analysis paragraph focusing on scalability and structural integrity>

---
DEVELOPER INTENT (PR Metadata & Commits):
{state.pr_metadata}

---
HISTORICAL PRECEDENT (Memory Layer):
{historical_context}

---
PROJECT CONTEXT (Repository File Tree):
{state.repository_tree[:3000]}

DETECTED WORKSPACE CONTEXT:
Languages: {state.workspace_registry.get('detected_languages', [])}
Dependencies: {state.workspace_registry.get('resolved_dependencies', [])}
Contains Test Changes: {state.workspace_registry.get('has_tests', False)}

---
PR DIFF:

{truncate_diff(state.raw_diff)}"""
        
        response = await llm.ainvoke(prompt)
        llm_text = response.content if hasattr(response, 'content') else str(response)
        
        # Store full report (no truncation)
        state.impact_report = llm_text
        
        # Extract numeric risk score from LLM response
        import re
        score_match = re.search(r'RISK_SCORE:\s*(\d+)', llm_text)
        if score_match:
            state.llm_risk_score = min(int(score_match.group(1)), 100)
        
        # Extract risk breakdown
        breakdown_match = re.search(r'RISK_BREAKDOWN:\s*Security:\s*(\d+),\s*Logic:\s*(\d+),\s*Architecture:\s*(\d+),\s*Coverage:\s*(\d+)', llm_text)
        if breakdown_match:
            state.risk_breakdown = {
                "security": int(breakdown_match.group(1)),
                "logic": int(breakdown_match.group(2)),
                "architecture": int(breakdown_match.group(3)),
                "coverage": int(breakdown_match.group(4))
            }
        else:
            # Heuristic fallback if LLM fails format
            state.risk_breakdown = {
                "security": state.llm_risk_score if "security" in llm_text.lower() else 10,
                "logic": state.llm_risk_score if "logic" in llm_text.lower() else 20,
                "architecture": state.llm_risk_score if "drift" in llm_text.lower() else 15,
                "coverage": 80 if not state.workspace_registry.get("has_tests") else 10
            }
        
        # Extract LLM-generated discrepancies
        disc_section = re.search(r'DISCREPANCIES:\s*\n((?:- .+\n?)+)', llm_text)
        if disc_section:
            for line in disc_section.group(1).strip().split('\n'):
                line = line.strip().lstrip('- ').strip()
                if line and line not in state.discrepancies:
                    state.discrepancies.append(line)
        
        # Extract LLM-generated fixes with multiline support for CODE: section
        # We look for FILE: up to the next FILE: or the end of the FIXES/REPORT section
        fix_section = re.search(r'FIXES:\s*\n(.*?)\n\n(?:REPORT:|---)', llm_text, re.DOTALL)
        if fix_section:
            fixes_raw = fix_section.group(1)
            # Find each fix entry starting with "- FILE:"
            individual_fixes = re.split(r'\n- FILE:', '\n' + fixes_raw)[1:]
            for fix_entry in individual_fixes:
                # Re-add the "FILE:" prefix for matching
                fix_entry = "FILE:" + fix_entry
                file_match = re.search(r'FILE:\s*(.+?)\s*\|', fix_entry)
                line_match = re.search(r'LINE:\s*(\d+)\s*\|', fix_entry)
                desc_match = re.search(r'DESC:\s*(.+?)\s*\|', fix_entry)
                code_match = re.search(r'CODE:\s*(.*)', fix_entry, re.DOTALL)
                
                if file_match and line_match and desc_match and code_match:
                    state.detailed_fixes.append(DetailedFix(
                        file=file_match.group(1).strip(),
                        line=int(line_match.group(1)),
                        description=desc_match.group(1).strip(),
                        suggested_code=code_match.group(1).strip()
                    ))
        else:
            # Fallback for simpler format
            fix_matches = re.findall(r'FILE:\s*(.+?)\s*\|\s*LINE:\s*(\d+)\s*\|\s*DESC:\s*(.+?)\s*\|\s*CODE:\s*(.+?)(?:\n|$)', llm_text)
            for fix_match in fix_matches:
                state.detailed_fixes.append(DetailedFix(
                    file=fix_match[0].strip(),
                    line=int(fix_match[1]),
                    description=fix_match[2].strip(),
                    suggested_code=fix_match[3].strip()
                ))
        
        print(f"✅ LLM analysis complete. Risk: {state.llm_risk_score}, Discrepancies: {len(state.discrepancies)}")
    except Exception as e:
        print(f"❌ LLM Error: {e}")
        state.impact_report = f"LLM Offline: {str(e)}\n\nCould not perform neural trace."

    return state

# Node 5: Reporting & Notifications
async def reporting_node(state: AgentState) -> AgentState:
    # 1. Post to Slack
    slack_url = os.getenv("SLACK_WEBHOOK_URL")
    risk_score = state.llm_risk_score if state.llm_risk_score >= 0 else (88 if state.discrepancies else 15)
    
    dashboard_url = f"http://localhost:3000/pr/{state.event.pr_id}"
    github_url = f"https://github.com/{state.event.repo_name}/pull/{state.event.pr_id}"
    
    report_text = f"*SAGE++ Analysis Complete*\n*PR:* <{github_url}|#{state.event.pr_id}> by @{state.event.contributor} in `{state.event.repo_name}`\n*Risk Score:* {risk_score}%\n*Analysis Dashboard:* <{dashboard_url}|View>"
    if slack_url:
        async with httpx.AsyncClient() as client:
            await client.post(slack_url, json={"text": report_text})
            state.slack_status = "Sent"
            
    # Save to Memory Layer
    from memory import sage_memory
    if state.detailed_fixes:
        for fix in state.detailed_fixes:
            sage_memory.store_resolution(
                context_keywords=f"{state.event.repo_name} {fix.file} {fix.description}",
                issue_description=fix.description,
                resolution=fix.suggested_code
            )
            
    # 2. Post to GitHub PR
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    if token and state.event.repo_name and state.event.pr_id:
        headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
        
        # Build comprehensive report as requested by user
        precedent = sage_memory.search_historical_context(f"{state.event.repo_name} {state.event.title}")
        
        comment_body = f"""### 🧠 SAGE++ Neural Trace Complete
**🔗 [View Detailed Analysis on SAGE++ Dashboard]({dashboard_url})**

---

**RISK_SCORE:** {risk_score}%

**DISCREPANCIES:**
{'\n'.join([f"- {d}" for d in state.discrepancies]) if state.discrepancies else "No major discrepancies found."}

**FIXES:**
{'\n'.join([f"**FILE:** `{f.file}` | **LINE:** {f.line} | **DESC:** {f.description}\n**CODE:**\n```\n{f.suggested_code}\n```" for f in state.detailed_fixes]) if state.detailed_fixes else "No fixes suggested."}

**REPORT:**
{state.impact_report if state.impact_report else "Analysis shows nominal risk. No architectural drift detected."}

---

**DEVELOPER INTENT (PR Metadata & Commits):**
{state.pr_metadata}

---

**HISTORICAL PRECEDENT (Memory Layer):**
{precedent}

---

**PROJECT CONTEXT (Repository File Tree):**
```
{state.repository_tree[:2000] if state.repository_tree else "Tree not available"}
```

**DETECTED WORKSPACE CONTEXT:**
**Languages:** {state.detected_languages}
**Contains Test Changes:** {any('test' in f.lower() for f in state.event.files_changed)}

---

**PR DIFF:**
```diff
{truncate_diff(state.raw_diff, max_chars=4000)}
```
"""
        
        if state.resolution_pr_url:
            comment_body = f"### 🛠️ Continuous CI: Autonomous Resolution\nSAGE++ has generated a resolution PR to fix identified discrepancies: **[View Resolution PR]({state.resolution_pr_url})**\n\nCC: @{state.event.contributor} - please review the proposed fixes.\n\n" + comment_body

        url = f"https://api.github.com/repos/{state.event.repo_name}/issues/{state.event.pr_id}/comments"
        async with httpx.AsyncClient() as client:
            res = await client.post(url, headers=headers, json={"body": comment_body})
            if res.status_code == 201:
                state.github_comment_url = res.json().get("html_url", "")
                
    return state


# Node 6: Auto-PR Generation (Self-Healing CI)
async def auto_pr_node(state: AgentState) -> AgentState:
    token = os.getenv("GITHUB_HACKATHON_TOKEN")
    if not token or not state.detailed_fixes or not state.event.repo_name:
        return state
    
    # We only auto-fix if risk score is high and we have a concrete fix
    if state.llm_risk_score < 40:
        return state

    headers = {"Authorization": f"token {token}", "Accept": "application/vnd.github.v3+json"}
    repo = state.event.repo_name
    
    async with httpx.AsyncClient(timeout=20.0) as client:
        try:
            # 1. Get PR Mergeability and Info
            pr_info = await client.get(f"https://api.github.com/repos/{repo}/pulls/{state.event.pr_id}", headers=headers)
            pr_data = pr_info.json()
            mergeable = pr_data.get("mergeable")
            
            if mergeable is False:
                print(f"🚨 Merge conflict detected for PR #{state.event.pr_id}. Triggering Neural Conflict Resolution...")
                state.discrepancies.append("CRITICAL: Merge conflict detected. Manual rebase or Neural Resolution required.")
                # We can add more logic here to suggest a resolution
                
            # Get default branch SHA
            repo_info = await client.get(f"https://api.github.com/repos/{repo}", headers=headers)
            repo_info.raise_for_status()
            base_branch = repo_info.json().get("default_branch", "main")
            
            ref_res = await client.get(f"https://api.github.com/repos/{repo}/git/refs/heads/{base_branch}", headers=headers)
            ref_res.raise_for_status()
            base_sha = ref_res.json()["object"]["sha"]
            
            # 2. Create new branch for the fix
            fix_branch = f"sage-fix-{state.event.pr_id}-{os.urandom(2).hex()}"
            create_ref_res = await client.post(
                f"https://api.github.com/repos/{repo}/git/refs",
                headers=headers,
                json={"ref": f"refs/heads/{fix_branch}", "sha": base_sha}
            )
            
            if create_ref_res.status_code != 201:
                print(f"⚠️ Could not create fix branch: {create_ref_res.text}")
                return state

            # 3. Apply first fix (for simplicity, we fix the first one found)
            fix = state.detailed_fixes[0]
            file_path = fix.file
            
            # Get file content and SHA
            file_res = await client.get(f"https://api.github.com/repos/{repo}/contents/{file_path}?ref={base_branch}", headers=headers)
            if file_res.status_code != 200:
                print(f"⚠️ Could not find file {file_path}")
                return state
                
            file_data = file_res.json()
            current_content = bytes.fromhex(file_data["content"].replace("\n", "")).decode("utf-8") if file_data["encoding"] == "base64" else ""
            # Note: GitHub API sometimes returns base64 content with newlines
            import base64
            current_content = base64.b64decode(file_data["content"]).decode("utf-8")
            
            # Simple line replacement for the fix
            lines = current_content.split('\n')
            if 0 < fix.line <= len(lines):
                # Safety: If the suggested code looks like a full file but we're replacing one line,
                # it might be an LLM error. However, we'll trust the explicit line index for now
                # but ensure we don't accidentally wipe the rest of the lines.
                lines[fix.line - 1] = fix.suggested_code
                new_content = '\n'.join(lines)
                
                # 4. Commit change
                commit_res = await client.put(
                    f"https://api.github.com/repos/{repo}/contents/{file_path}",
                    headers=headers,
                    json={
                        "message": f"🤖 SAGE++ Auto-Resolution for PR #{state.event.pr_id}\n\nFixes: {fix.description}",
                        "content": base64.b64encode(new_content.encode("utf-8")).decode("utf-8"),
                        "sha": file_data["sha"],
                        "branch": fix_branch
                    }
                )
                
                if commit_res.status_code == 200:
                    # 5. Create Pull Request
                    pr_res = await client.post(
                        f"https://api.github.com/repos/{repo}/pulls",
                        headers=headers,
                        json={
                            "title": f"🛠️ SAGE++ Resolution: Fix for PR #{state.event.pr_id}",
                            "body": f"### 🤖 Autonomous Resolution PR\nThis PR was automatically generated by SAGE++ to resolve discrepancies found in PR #{state.event.pr_id} by @{state.event.contributor}.\n\n**Issue:** {fix.description}\n**File:** `{fix.file}` (Line {fix.line})\n\nCC: @{state.event.contributor}",
                            "head": fix_branch,
                            "base": base_branch
                        }
                    )
                    
                    if pr_res.status_code == 201:
                        state.resolution_pr_url = pr_res.json().get("html_url", "")
                        print(f"🚀 Resolution PR created: {state.resolution_pr_url}")
                        
        except Exception as e:
            print(f"❌ Auto-PR Error: {e}")
            
    return state

# Build the Graph
workflow = StateGraph(AgentState)

workflow.add_node("pull_changes", pull_changes_node)
workflow.add_node("sandbox_eval", sandbox_eval_node)
workflow.add_node("test_check", test_check_node)
workflow.add_node("error_check", error_check_node)
workflow.add_node("auto_pr", auto_pr_node)
workflow.add_node("reporting", reporting_node)

# Define edges
workflow.set_entry_point("pull_changes")
workflow.add_edge("pull_changes", "sandbox_eval")
workflow.add_edge("sandbox_eval", "test_check")
workflow.add_edge("test_check", "error_check")
workflow.add_edge("error_check", "auto_pr")
workflow.add_edge("auto_pr", "reporting")
workflow.add_edge("reporting", END)

# Compile graph
app = workflow.compile()

async def run_pr_analysis(event: PREvent) -> AnalysisResult:
    """
    Executes the LangGraph workflow for a given PR event.
    """
    initial_state = AgentState(event=event)
    
    # Run graph
    # LangGraph returns dict representation of state
    final_state_dict = await app.ainvoke(initial_state)
    state = AgentState(**final_state_dict) if isinstance(final_state_dict, dict) else final_state_dict
        
    risk_score = state.llm_risk_score if state.llm_risk_score >= 0 else (88 if state.discrepancies else 15)
    
    return AnalysisResult(
        status="Action Needed" if risk_score > 50 else "Completed",
        risk_score=risk_score,
        impact_graph=[
            {"service": "Core App", "impact": "High" if risk_score > 50 else "Low"}
        ],
        discrepancies=state.discrepancies,
        missing_tests=state.missing_tests,
        suggested_fixes=state.suggested_fixes,
        detailed_fixes=state.detailed_fixes,
        impact_report=state.impact_report
    )

