"use client";

import React from 'react';
import Link from 'next/link';
import { 
  ArrowLeft, 
  Book, 
  Zap, 
  Shield, 
  Activity, 
  Code, 
  Globe, 
  Server, 
  Database, 
  AlertTriangle,
  Cpu,
  Layers,
  Network
} from 'lucide-react';

export default function DocsPage() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-8 lg:p-16">
      <div className="max-w-5xl mx-auto">
        <header className="mb-16">
          <Link 
            href="/" 
            className="inline-flex items-center gap-2 text-slate-500 hover:text-primary transition-colors mb-8 group"
          >
            <ArrowLeft className="w-4 h-4 group-hover:-translate-x-1 transition-transform" />
            <span className="text-xs font-black uppercase tracking-widest">Back to Dashboard</span>
          </Link>
          
          <div className="flex items-center gap-6">
            <div className="p-5 bg-primary/10 rounded-none border border-primary/20 shadow-2xl">
              <Book className="w-10 h-10 text-primary" />
            </div>
            <div>
              <h1 className="text-5xl font-black tracking-tighter uppercase leading-none mb-4">
                System <span className="text-primary">Intelligence</span> Manual
              </h1>
              <p className="text-slate-500 text-sm font-medium italic">Architectural Flow & API Documentation</p>
            </div>
          </div>
        </header>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-12">
          {/* Main Content */}
          <div className="lg:col-span-2 space-y-16">
            {/* Core Flows */}
            <section id="flows">
              <h2 className="text-2xl font-black uppercase tracking-tighter mb-8 flex items-center gap-3">
                <Network className="w-6 h-6 text-primary" />
                Autonomous Flows
              </h2>
              
              <div className="space-y-8">
                <div className="glass-panel p-8 rounded-none border-white/5 bg-slate-900/40">
                  <h3 className="text-lg font-black text-white mb-4 uppercase tracking-tight flex items-center gap-2">
                    <Zap className="w-4 h-4 text-warning" /> PR-Time Protocol
                  </h3>
                  <ol className="space-y-4 text-sm text-slate-400 font-medium">
                    <li className="flex gap-4">
                      <span className="text-primary font-black">01.</span>
                      <span>Webhook Interception: SAGE++ detects new PRs via GitHub API sync.</span>
                    </li>
                    <li className="flex gap-4">
                      <span className="text-primary font-black">02.</span>
                      <span>Polymorphic Parsing: AST-level analysis across Python, Go, and JS/TS.</span>
                    </li>
                    <li className="flex gap-4">
                      <span className="text-primary font-black">03.</span>
                      <span>Neural Trace: Bedrock LLM analyzes diffs for architectural drift and security bugs.</span>
                    </li>
                    <li className="flex gap-4">
                      <span className="text-primary font-black">04.</span>
                      <span>Resolution Sync: Findings are posted back to GitHub and Slack instantly.</span>
                    </li>
                  </ol>
                </div>

                <div className="glass-panel p-8 rounded-none border-white/5 bg-slate-900/40">
                  <h3 className="text-lg font-black text-white mb-4 uppercase tracking-tight flex items-center gap-2">
                    <Cpu className="w-4 h-4 text-success" /> Idle-Time Protocol
                  </h3>
                  <p className="text-sm text-slate-400 mb-4 leading-relaxed">
                    When engineers are away, SAGE++ performs proactive scans of the repository to identify latent technical debt.
                  </p>
                  <ul className="space-y-2 text-xs text-slate-500 font-bold uppercase tracking-widest">
                    <li className="flex items-center gap-2">
                      <div className="w-1 h-1 bg-success rounded-none" />
                      Randomized File Selection
                    </li>
                    <li className="flex items-center gap-2">
                      <div className="w-1 h-1 bg-success rounded-none" />
                      Refactoring Suggestion Engine
                    </li>
                    <li className="flex items-center gap-2">
                      <div className="w-1 h-1 bg-success rounded-none" />
                      Auto-PR Creation for Minor Fixes
                    </li>
                  </ul>
                </div>
              </div>
            </section>

            {/* API Reference */}
            <section id="apis">
              <h2 className="text-2xl font-black uppercase tracking-tighter mb-8 flex items-center gap-3">
                <Server className="w-6 h-6 text-primary" />
                Neural API Gateway
              </h2>
              
              <div className="space-y-4">
                {[
                  { method: 'GET', path: '/api/prs', desc: 'Retrieve all synchronized PRs and analysis history.' },
                  { method: 'POST', path: '/api/sync', desc: 'Trigger manual sync with GitHub repository.' },
                  { method: 'POST', path: '/api/rescan/{id}', desc: 'Force clear and re-run neural trace for a PR.' },
                  { method: 'POST', path: '/api/trigger-idle', desc: 'Manually launch a proactive architectural scan.' },
                  { method: 'GET', path: '/api/settings', desc: 'Fetch current LLM model and region configuration.' }
                ].map((api, i) => (
                  <div key={i} className="flex items-center gap-6 p-5 bg-slate-900/60 rounded-none border border-white/5 hover:border-white/10 transition-all group">
                    <span className={`text-[10px] font-black px-3 py-1.5 rounded-none border ${
                      api.method === 'GET' ? 'bg-blue-500/10 text-blue-400 border-blue-500/20' : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                    }`}>
                      {api.method}
                    </span>
                    <div className="flex-1">
                      <code className="text-xs font-mono text-slate-200">{api.path}</code>
                      <p className="text-[11px] text-slate-500 mt-1 font-medium">{api.desc}</p>
                    </div>
                  </div>
                ))}
              </div>
            </section>
          </div>

          {/* Sidebar Info */}
          <div className="space-y-12">
            {/* Supported Languages */}
            <div className="glass-panel p-8 rounded-none border-white/5 bg-primary/5">
              <h3 className="text-sm font-black uppercase tracking-widest text-primary mb-6 flex items-center gap-2">
                <Code className="w-4 h-4" /> Languages Supported
              </h3>
              <div className="flex flex-wrap gap-2">
                {['Python', 'Go', 'JavaScript', 'TypeScript', 'React (JSX/TSX)'].map((lang, i) => (
                  <span key={i} className="px-4 py-2 bg-slate-950 border border-white/10 rounded-none text-[10px] font-black uppercase tracking-tighter text-slate-400">
                    {lang}
                  </span>
                ))}
              </div>
            </div>

            {/* System Limits */}
            <div className="glass-panel p-8 rounded-none border-white/5 bg-slate-900/40">
              <h3 className="text-sm font-black uppercase tracking-widest text-white mb-6 flex items-center gap-2">
                <AlertTriangle className="w-4 h-4 text-warning" /> Intelligence Limits
              </h3>
              <div className="space-y-6">
                <div>
                  <p className="text-[10px] text-slate-500 font-black uppercase mb-1">Max Diff Analysis</p>
                  <p className="text-lg font-black text-white tracking-tighter">12,000 Chars</p>
                  <p className="text-[10px] text-slate-600 mt-1 italic">Intelligent truncation prioritizes functional code</p>
                </div>
                <div>
                  <p className="text-[10px] text-slate-500 font-black uppercase mb-1">Scan Timeout</p>
                  <p className="text-lg font-black text-white tracking-tighter">180 Seconds</p>
                </div>
                <div>
                  <p className="text-[10px] text-slate-500 font-black uppercase mb-1">Stale Task Buffer</p>
                  <p className="text-lg font-black text-white tracking-tighter">300 Seconds</p>
                </div>
              </div>
            </div>

            {/* Architecture Snapshot */}
            <div className="glass-panel p-8 rounded-none border-white/5 bg-slate-900/40">
              <h3 className="text-sm font-black uppercase tracking-widest text-white mb-6 flex items-center gap-2">
                <Layers className="w-4 h-4 text-primary" /> Stack Snapshot
              </h3>
              <ul className="space-y-4">
                <li className="flex items-center gap-3">
                  <Globe className="w-4 h-4 text-slate-600" />
                  <span className="text-xs text-slate-400 font-medium">Next.js 16 + Tailwind v4</span>
                </li>
                <li className="flex items-center gap-3">
                  <Database className="w-4 h-4 text-slate-600" />
                  <span className="text-xs text-slate-400 font-medium">FastAPI + LangGraph</span>
                </li>
                <li className="flex items-center gap-3">
                  <Shield className="w-4 h-4 text-slate-600" />
                  <span className="text-xs text-slate-400 font-medium">AWS Bedrock (Qwen/DeepSeek)</span>
                </li>
              </ul>
            </div>
          </div>
        </div>

        <footer className="mt-32 pt-12 border-t border-white/5 flex justify-between items-center opacity-40 grayscale hover:grayscale-0 hover:opacity-100 transition-all duration-700">
          <div className="flex items-center gap-3">
            <Shield className="w-5 h-5" />
            <span className="text-[10px] font-black uppercase tracking-widest">SAGE++ Grab Intelligence</span>
          </div>
          <span className="text-[10px] font-medium">v1.2.0-Alpha • Neural Sync Enabled</span>
        </footer>
      </div>
    </div>
  );
}
