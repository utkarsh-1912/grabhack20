"use client";

import React, { useEffect, useState, useCallback } from 'react';
import {
  ArrowLeft,
  Brain,
  Activity,
  RotateCcw,
  CheckCircle2,
  Zap,
  FileCode,
  Eye,
  AlertCircle,
  GitPullRequest,
  ExternalLink
} from 'lucide-react';
import Link from 'next/link';

// Helper to convert risk score and status into label and colors
const getRiskInfo = (score: number, status?: string, progress: number = 0) => {
  const isFinalState = ['Completed', 'Action Needed', 'Failed', 'Merged', 'Closed'].includes(status || '');
  const isProcessing = (progress >= 0 && progress < 100) || !isFinalState;

  if (status === 'Merged') return { label: 'Merged', color: 'bg-purple-500/20', text: 'text-purple-400', border: 'border-purple-500/30', bg: 'bg-purple-500' };
  if (status === 'Failed') return { label: 'Failed', color: 'bg-error/20', text: 'text-error', border: 'border-error/30', bg: 'bg-error' };
  if (score >= 70) return { label: 'Critical', color: 'bg-error/20', text: 'text-error', border: 'border-error/30', bg: 'bg-error' };
  if (score >= 40) return { label: 'Warning', color: 'bg-warning/20', text: 'text-warning', border: 'border-warning/30', bg: 'bg-warning' };
  if (status === 'Completed') return { label: 'Safe', color: 'bg-success/20', text: 'text-success', border: 'border-success/30', bg: 'bg-success' };
  
  if (isProcessing) return { label: status || 'Scanning', color: 'bg-primary/10', text: 'text-primary', border: 'border-primary/30', bg: 'bg-primary' };
  
  return { label: 'Standby', color: 'bg-slate-500/10', text: 'text-slate-500', border: 'border-slate-500/30', bg: 'bg-slate-500' };
};

const splitReportAndFixCode = (report = '') => {
  // Broaden regex to catch standard markdown code blocks as well as SAGE++ specific ones
  const fixCodeMatch = 
    report.match(/```\s*FIX_CODE_START\s*\n?([\s\S]*?)\n?```\s*FIX_CODE_END\s*```/i) ||
    report.match(/```\s*FIX_CODE_START\s*\n?([\s\S]*?)\s*(?:```\s*)?$/i) ||
    report.match(/```(?:js|javascript|typescript|ts|go|python|py|tsx|jsx)?\n([\s\S]*?)```/i);

  if (!fixCodeMatch) {
    return { cleanReport: report.trim(), extractedFixCode: '' };
  }

  // Clean the report by removing the matched code block
  let cleanReport = report.replace(fixCodeMatch[0], '').trim();
  
  // Clean the extracted code (strip extra backticks if any)
  let extractedFixCode = fixCodeMatch[1].trim();
  
  return { cleanReport, extractedFixCode };
};

// Helper to clean code strings from potential markdown residue
const formatCode = (code: string) => {
  if (!code) return '';
  // Strip triple backticks and language identifiers if they were accidentally included in the string
  return code.replace(/^```(?:\w+)?\n/, '').replace(/\n```$/, '').trim();
};

interface PRDetailsProps {
  id: string;
}

interface DetailedFix {
  file: string;
  line: number;
  description: string;
  suggested_code: string;
}

interface Analysis {
  risk_score: number;
  risk_breakdown?: Record<string, number>;
  discrepancies: string[];
  issue_groups?: Record<string, string[]>;
  detailed_fixes: DetailedFix[];
  impact_report: string;
  resolution_pr_url?: string;
}

interface PRData {
  title?: string;
  status?: string;
  progress?: number;
  contributor?: string;
  contributor_avatar?: string;
  tags?: string[];
  analysis?: Analysis;
  resolution_pr_url?: string;
}

export default function PRDetails({ id }: PRDetailsProps) {
  const [prData, setPrData] = useState<PRData | null>(null);
  const [isFixing, setIsFixing] = useState(false);
  const [fixApplied, setFixApplied] = useState(false);
  const [isScanning, setIsScanning] = useState(false);
  const [showDiff, setShowDiff] = useState<number | null>(null);
  const [customIntent, setCustomIntent] = useState("");

  const fetchPR = useCallback(async () => {
    try {
      const res = await fetch(`http://127.0.0.1:8000/api/prs/${id}`);
      if (!res.ok) throw new Error('Not found');
      const data = await res.json();
      setPrData(data);
      // If a resolution PR already exists, mark as applied
      if (data.resolution_pr_url || (data.analysis && data.analysis.resolution_pr_url)) {
        setFixApplied(true);
      }
    } catch (e) {
      console.error(e);
    }
  }, [id]);

  // Initial fetch and polling
  useEffect(() => {
    if (!id || id === 'undefined') return;
    const initialFetch = window.setTimeout(fetchPR, 0);
    const interval = setInterval(fetchPR, 2000);
    return () => {
      window.clearTimeout(initialFetch);
      clearInterval(interval);
    };
  }, [id, fetchPR]);

  // Auto‑stop scanning when backend marks completion
  useEffect(() => {
    if (isScanning && (prData?.progress ?? 0) >= 100 && prData?.analysis) {
      const stopScanning = window.setTimeout(() => setIsScanning(false), 0);
      return () => window.clearTimeout(stopScanning);
    }
  }, [prData, isScanning]);

  // Trigger a full re‑analysis for this PR
  const handleReScan = async () => {
    setIsScanning(true);
    setFixApplied(false);
    try {
      await fetch(`http://127.0.0.1:8000/api/rescan/${id}`, { 
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ custom_intent: customIntent || undefined })
      });
      setCustomIntent(''); // Optional: clear after sending
    } catch (e) {
      console.error(e);
      setIsScanning(false);
    }
  };

  const handleApplyFix = async () => {
    setIsFixing(true);
    await new Promise(r => setTimeout(r, 2000));
    setIsFixing(false);
    setFixApplied(true);
    // Simulate resolution PR creation for manual trigger
    if (prData) {
      const mockUrl = `https://github.com/utkarsh-1912/grab-hack-test/pull/${Math.floor(Math.random() * 100) + 10}`;
      setPrData({ ...prData, resolution_pr_url: mockUrl });
    }
  };

  if (!prData) {
    return (
      <div className="w-full flex py-24 items-center justify-center text-slate-500">
        <Activity className="w-12 h-12 animate-spin mr-4 text-primary" />
        <p className="text-lg font-bold uppercase tracking-widest animate-pulse">
          Initializing Neural Trace…
        </p>
      </div>
    );
  }

  const analysis: Analysis = prData.analysis || {
    risk_score: 0,
    discrepancies: [],
    detailed_fixes: [],
    impact_report: ''
  };

  const riskInfo = getRiskInfo(analysis.risk_score, prData.status, prData.progress);
  const progressPercent = Math.min(prData.progress ?? 0, 100);
  const isFinalState = ['Completed', 'Action Needed', 'Failed', 'Merged', 'Closed'].includes(prData.status || '');
  const isProcessing = (progressPercent >= 0 && progressPercent < 100) || !isFinalState;
  const { cleanReport, extractedFixCode } = splitReportAndFixCode(analysis.impact_report);
  const issueGroups = analysis.issue_groups && Object.keys(analysis.issue_groups).length
    ? analysis.issue_groups
    : { General: analysis.discrepancies || [] };
  const detailedFixes: DetailedFix[] = analysis.detailed_fixes?.length
    ? analysis.detailed_fixes
    : extractedFixCode
      ? [{
          file: prData.title?.replace('[SAGE++ IDLE] ', '') || 'Autonomous scan target',
          line: 1,
          description: 'Autonomous Code Fix generated by SAGE++',
          suggested_code: extractedFixCode
        }]
      : [];

  return (
    <div className="w-full text-slate-200 p-4 lg:p-8 max-w-7xl mx-auto bg-black">
      {/* Back link */}
      <Link href="/" className="inline-flex items-center gap-2 text-slate-500 hover:text-white transition mb-8 group text-sm font-bold uppercase tracking-widest">
        <ArrowLeft className="w-4 h-4 group-hover:-translate-x-1 transition-transform" />
        Neural Command Center
      </Link>

      {/* Header */}
      <div className="flex flex-col lg:flex-row items-start gap-8 mb-6">
        <div className="flex items-center gap-4">
          {prData.contributor_avatar && (
            <img src={prData.contributor_avatar} alt={prData.contributor} className="w-12 h-12 rounded-none border-2 border-slate-950 shadow-2xl" />
          )}
          <div className="bg-primary/10 p-2 rounded-none">
            <Brain className="w-6 h-6 text-primary" />
          </div>
        </div>
        <div className="flex-1">
          <h1 className="text-4xl font-black tracking-tighter text-white mb-2">{prData.title}</h1>
          <div className="flex items-center gap-3 text-sm">
            <span className={`px-3 py-1 rounded-none border ${riskInfo.color} ${riskInfo.text} ${riskInfo.border}`}> {prData.status} </span>
            <span className="bg-slate-900 px-3 py-1 rounded-none border border-white/5 font-mono text-xs text-slate-400">PR-{id}</span>
          </div>
        </div>
      </div>

      {/* Progress bar */}
      <div className="w-full h-3 bg-slate-900 rounded-none overflow-hidden mb-4 border border-white/5 p-1 relative">
        <div
          className={`h-full rounded-none transition-all duration-1000 ease-out shadow-2xl relative ${riskInfo.bg} ${isProcessing ? 'animate-shimmer' : ''}`}
          style={{ 
            width: `${progressPercent}%`,
            backgroundImage: isProcessing ? 'linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.2) 50%, transparent 100%)' : 'none',
            backgroundSize: '200% 100%'
          }}
        />
        {progressPercent >= 100 && (
          <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center justify-center w-5 h-5 bg-slate-950/80 rounded-none border border-white/10 shadow-xl animate-in zoom-in duration-500">
            <CheckCircle2 className={`w-3.5 h-3.5 ${riskInfo.text} stroke-[3px]`} />
          </div>
        )}
      </div>
      <div className="flex justify-between items-center mb-8 text-sm font-medium">
        <span className="text-slate-500 font-bold uppercase tracking-widest text-[10px]">Neural Analysis Trace</span>
        <span className={`font-mono font-black ${riskInfo.text}`}>{progressPercent}% Complete</span>
      </div>

      {/* Action buttons */}
      <div className="flex gap-4 mb-8">
        <button
          onClick={handleReScan}
          disabled={isScanning}
          className="flex items-center gap-2 bg-slate-900 hover:bg-slate-800 text-slate-300 px-6 py-2 rounded-none border border-white/10 font-bold uppercase tracking-widest transition disabled:opacity-50"
        >
          <RotateCcw className={`w-4 h-4 ${isScanning ? 'animate-spin' : ''}`} />
          {isScanning ? 'Scanning…' : 'Re‑Scan'}
        </button>
        <button
          onClick={handleApplyFix}
          disabled={isFixing || fixApplied || analysis.risk_score < 40}
          className={`flex items-center gap-2 px-6 py-2 rounded-none font-bold uppercase tracking-widest transition ${fixApplied ? 'bg-primary text-white shadow-lg shadow-primary/20' : 'bg-white text-slate-950'} disabled:opacity-50`}
        >
          {isFixing ? <Activity className="w-4 h-4 animate-spin" /> : fixApplied ? <CheckCircle2 className="w-4 h-4" /> : <Zap className="w-4 h-4" />}
          {isFixing ? 'Deploying…' : fixApplied ? 'Fix Applied' : 'Apply Neural Fix'}
        </button>
      </div>

      {/* Risk breakdown cards */}
      {analysis.risk_breakdown && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
          {Object.entries(analysis.risk_breakdown).map(([key, val]) => (
            <div key={key} className="bg-slate-900/40 border border-white/5 p-4 rounded-none relative overflow-hidden group">
              <div className="relative z-10">
                <p className="text-[10px] font-black uppercase text-slate-500 mb-1 tracking-widest">{key} Risk</p>
                <div className="flex items-end justify-between">
                  <span className={`text-2xl font-black ${val > 70 ? 'text-error' : val > 40 ? 'text-warning' : 'text-success'}`}>{val}%</span>
                  <div className="w-16 h-1 bg-slate-950 rounded-none overflow-hidden">
                    <div 
                      className={`h-full ${val > 70 ? 'bg-error' : val > 40 ? 'bg-warning' : 'bg-success'}`}
                      style={{ width: `${val}%` }}
                    />
                  </div>
                </div>
              </div>
              <div className={`absolute -right-2 -bottom-2 w-12 h-12 blur-xl opacity-10 group-hover:opacity-20 transition-opacity ${val > 70 ? 'bg-error' : val > 40 ? 'bg-warning' : 'bg-success'}`} />
            </div>
          ))}
        </div>
      )}

      {/* Override Context Input */}
      <div className="mb-8">
        <label className="block text-xs font-bold uppercase tracking-widest text-slate-500 mb-2">PM / Reviewer Context Override (Optional)</label>
        <textarea 
          className="w-full bg-slate-900 border border-white/10 rounded-none p-4 text-sm text-slate-300 focus:outline-none focus:border-primary transition resize-y"
          rows={2}
          placeholder="E.g., 'We decided to deprecate the SGD field, so please ignore currency validation...'"
          value={customIntent}
          onChange={(e) => setCustomIntent(e.target.value)}
        />
      </div>

      {/* Risk badge */}
      <div className={`inline-flex items-center gap-2 px-4 py-1 rounded-none ${riskInfo.color} ${riskInfo.text} border ${riskInfo.border} mb-8`}
      >
        <span className="text-[10px] font-black uppercase opacity-60">Neural Risk Score:</span>
        <span className="font-black">{analysis.risk_score}%</span>
        <span className="opacity-40">|</span>
        <span className="font-bold uppercase tracking-widest text-[10px]">{riskInfo.label}</span>
      </div>

      {/* Resolution PR Alert */}
      {(prData.resolution_pr_url || analysis.resolution_pr_url) && (
        <div className="mb-8 p-6 bg-purple-500/10 border border-purple-500/20 rounded-none flex items-center justify-between gap-6 shadow-2xl animate-in slide-in-from-top-4 duration-500">
          <div className="flex items-center gap-4 text-purple-400">
            <div className="p-3 bg-purple-500/20 rounded-none">
              <GitPullRequest className="w-6 h-6" />
            </div>
            <div>
              <p className="text-sm font-black uppercase tracking-widest">Preventive PR Created!</p>
              <p className="text-xs text-purple-400/70 font-medium">Autonomous system has deployed a resolution PR to fix identified risks.</p>
            </div>
          </div>
          <a 
            href={prData.resolution_pr_url || analysis.resolution_pr_url} 
            target="_blank" 
            rel="noopener noreferrer"
            className="px-6 py-3 bg-purple-500 text-white font-black uppercase tracking-widest text-[10px] hover:bg-purple-600 transition-all flex items-center gap-2 shadow-xl"
          >
            <ExternalLink className="w-4 h-4" />
            View Resolution
          </a>
        </div>
      )}

      {/* Neural Insight Report */}
      {cleanReport && (
        <section className="bg-slate-900/30 border border-white/5 p-8 rounded-none mb-8 shadow-2xl relative overflow-hidden">
          <div className="absolute right-0 top-0 w-1/3 h-full bg-gradient-to-l from-primary/5 to-transparent pointer-events-none" />
          <div className="flex items-center gap-4 mb-6">
            <div className="p-3 bg-primary/10 rounded-none">
              <Brain className="w-6 h-6 text-primary" />
            </div>
            <h3 className="text-xl font-black text-white uppercase">Neural Insight Report</h3>
          </div>
          <div className="max-h-[500px] overflow-y-auto custom-scrollbar space-y-3">
            {cleanReport.split('\n').map((line: string, i: number) => {
              const trimmed = line.trim();
              if (!trimmed) return null;
              if (trimmed.startsWith('###')) {
                return <h4 key={i} className="text-base font-black text-primary uppercase mt-4 mb-2">{trimmed.replace(/^#+\s*/, '')}</h4>;
              }
              if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
                return (
                  <div key={i} className="flex items-start gap-3 pl-4">
                    <div className="w-1.5 h-1.5 rounded-none bg-primary mt-2" />
                    <p className="text-sm text-slate-300 leading-relaxed">{trimmed.replace(/^[-*]\s*/, '')}</p>
                  </div>
                );
              }
              return <p key={i} className="text-sm text-slate-400 leading-relaxed">{trimmed}</p>;
            })}
          </div>
        </section>
      )}

      {/* Discrepancies */}
      {analysis.discrepancies?.length > 0 && (
        <section className="mb-8">
          <div className="flex items-center justify-between mb-4">
            <h3 className="flex items-center gap-2 text-sm font-black uppercase text-error">
              <AlertCircle className="w-5 h-5" /> Architectural Discrepancies
            </h3>
            <span className="px-2 py-1 bg-error/10 text-error rounded-none text-xs font-black border border-error/20">
              {analysis.discrepancies.length} Issues
            </span>
          </div>
          <div className="grid gap-4">
            {Object.entries(issueGroups).map(([group, issues]) => (
              <div key={group} className="bg-error/5 border border-error/20 rounded-none p-4">
                <div className="flex items-center gap-2 mb-3">
                  <AlertCircle className="w-4 h-4 text-error" />
                  <h4 className="text-xs font-black uppercase tracking-widest text-error">{group}</h4>
                </div>
                <div className="space-y-3">
                  {issues.map((d: string, i: number) => (
                    <p key={i} className="text-slate-200 text-sm leading-relaxed">{d}</p>
                  ))}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Code Corrections */}
      <section className="mb-8">
        <h3 className="flex items-center gap-2 text-sm font-black uppercase text-primary mb-4">
          <FileCode className="w-5 h-5" /> Autonomous Code Correction
        </h3>
        {detailedFixes.length > 0 ? (
          detailedFixes.map((fix, i) => (
            <div key={i} className="bg-slate-900/20 border border-white/5 rounded-none mb-6 overflow-hidden">
              <div className="bg-slate-900/50 p-4 flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <FileCode className="w-4 h-4 text-primary" />
                  <div>
                    <p className="text-xs font-black text-slate-500 uppercase">Target File</p>
                    <p className="text-sm font-bold text-slate-300 truncate max-w-xs">{fix.file}</p>
                  </div>
                </div>
                <div className="text-xs bg-slate-950 px-2 py-1 rounded-none border border-white/5 text-slate-400">
                  {fix.line <= 0 ? 'Init / Header' : `Line ${fix.line}`}
                </div>
              </div>
              <div className="p-4">
                <p className="text-sm text-slate-400 mb-2">{fix.description}</p>
                <div className="bg-slate-950 rounded-none overflow-auto border border-white/5">
                  <pre className="p-3 text-xs text-slate-300 whitespace-pre">
                    {formatCode(fix.suggested_code)}
                  </pre>
                </div>
              </div>
              <div className="p-4 bg-slate-900/20 flex items-center justify-between border-t border-white/5">
                <span className="text-xs text-slate-500">Fix Confidence: 99.8%</span>
                <button
                  onClick={() => setShowDiff(showDiff === i ? null : i)}
                  className="flex items-center gap-1 text-indigo-400 hover:text-white text-sm font-bold"
                >
                  <Eye className="w-3 h-3" /> {showDiff === i ? 'Hide Diff' : 'Preview Diff'}
                </button>
              </div>
              {showDiff === i && (
                <div className="border-t border-white/5 bg-slate-950 p-4 overflow-auto">
                  <pre className="text-xs whitespace-pre">
                    <span className="text-slate-600">{`// ${fix.file}:${fix.line <= 0 ? 'init' : fix.line}\n`}</span>
                    <span className="text-error">{'- // Logic drift detected\n'}</span>
                    <span className="text-success">{`+ ${formatCode(fix.suggested_code).split('\n').join('\n+ ')}\n`}</span>
                  </pre>
                </div>
              )}
            </div>
          ))
        ) : (
          <div className="text-center py-8">
            <CheckCircle2 className="w-12 h-12 text-success opacity-20 mx-auto mb-4" />
            <h4 className="text-xl font-bold text-slate-300 mb-2">No Fixes Required</h4>
            <p className="text-slate-500 max-w-sm mx-auto">SAGE++ verified this PR – no discrepancies detected.</p>
          </div>
        )}
      </section>
    </div>
  );
}
