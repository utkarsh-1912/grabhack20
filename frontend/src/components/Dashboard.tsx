"use client";

import React, { useEffect, useState, useRef } from 'react';
import Link from 'next/link';
import {
  Shield,
  GitPullRequest,
  Activity,
  CheckCircle,
  AlertTriangle,
  PlayCircle,
  ExternalLink,
  Zap,
  Info,
  X,
  RefreshCw,
  User,
  ChevronRight,
  CheckCircle2,
  Settings,
  Database,
  Search,
  ArrowUp,
  ArrowDown,
  ChevronUp,
  ChevronDown,
  Key,
  LayoutGrid,
  List
} from 'lucide-react';

interface AnalysisResult {
  status: string;
  discrepancies: string[];
  missing_tests: string[];
  suggested_fixes: string[];
  risk_score: number;
}

interface PR {
  id: number;
  title: string;
  status: string;
  progress: number;
  type: 'pr_time' | 'idle_time';
  contributor?: string;
  contributor_avatar?: string;
  tags?: string[];
  analysis: AnalysisResult | null;
}

export default function Dashboard() {
  const [prs, setPrs] = useState<PR[]>([]);
  const [loading, setLoading] = useState(true);
  const [connectionError, setConnectionError] = useState(false);
  const [authError, setAuthError] = useState(false);
  const [activeTab, setActiveTab] = useState<'all' | 'queued' | 'processing' | 'processed' | 'merged'>('all');
  const [activeMode, setActiveMode] = useState<'all' | 'pr_time' | 'idle_time'>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [statFilter, setStatFilter] = useState<'all' | 'active' | 'critical' | 'drift' | 'secured'>('all');
  const [viewMode, setViewMode] = useState<'card' | 'table'>('card');
  const previousPrCount = useRef<number>(-1);
  const [showSettingsModal, setShowSettingsModal] = useState(false);
  const [settings, setSettings] = useState({
    model_id: 'us.amazon.nova-lite-v1:0',
    region: 'us-east-1',
    autonomous_enabled: true,
    idle_scan_interval_mins: 15
  });

  const models = [
    { id: 'us.amazon.nova-pro-v1:0', name: 'Amazon Nova Pro' },
    { id: 'us.amazon.nova-lite-v1:0', name: 'Amazon Nova Lite' },
    { id: 'us.amazon.nova-micro-v1:0', name: 'Amazon Nova Micro' },
    { id: 'anthropic.claude-3-5-sonnet-20240620-v1:0', name: 'Claude 3.5 Sonnet' },
    { id: 'meta.llama3-1-8b-instruct-v1:0', name: 'Llama 3.1 (8B)' }
  ];

  const fetchSettings = async () => {
    try {
      const res = await fetch('http://localhost:8000/api/settings');
      if (res.ok) {
        const data = await res.json();
        setSettings(data);
      }
    } catch (e) { console.error(e); }
  };

  const updateSettings = async (newSettings: typeof settings) => {
    try {
      const res = await fetch('http://127.0.0.1:8000/api/settings', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(newSettings)
      });
      if (res.ok) {
        setSettings(newSettings);
        setShowSettingsModal(false);
      }
    } catch (e) { console.error(e); }
  };

  const fetchPRs = async () => {
    try {
      const res = await fetch('http://127.0.0.1:8000/api/prs');
      if (!res.ok) throw new Error('Backend offline');
      const data = await res.json();
      const currentPrs = data.prs || [];

      if (previousPrCount.current !== -1 && currentPrs.length > previousPrCount.current) {
        const newCount = currentPrs.length - previousPrCount.current;
        alert(`Autonomous System Alert: Detected ${newCount} new PR scans since last check!`);
      }
      previousPrCount.current = currentPrs.length;

      setPrs(currentPrs);
      setConnectionError(false);

      // Check for AWS auth errors in any active/failed scans
      const hasAuthError = currentPrs.some((p: any) =>
        p.error?.includes("AWS Session Expired") ||
        p.status === "Failed" && p.error?.includes("ExpiredTokenException")
      );
      setAuthError(hasAuthError);
    } catch (e) {
      setConnectionError(true);
      console.error("Backend unreachable. Ensure FastAPI is running on port 8000.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchPRs();
    fetchSettings();
    // Auto-sync on load
    syncRepo();
    const interval = setInterval(fetchPRs, 2000);
    return () => clearInterval(interval);
  }, []);

  const filteredPrs = prs.filter(pr => {
    // Search filter
    if (searchQuery) {
      const query = searchQuery.toLowerCase();
      const matchesSearch =
        pr.title.toLowerCase().includes(query) ||
        pr.id.toString().includes(query) ||
        pr.contributor?.toLowerCase().includes(query);
      if (!matchesSearch) return false;
    }

    // Date range filter
    const prTimestamp = (pr as any).created_at * 1000;
    if (startDate) {
      const start = new Date(startDate).getTime();
      if (prTimestamp < start) return false;
    }
    if (endDate) {
      const end = new Date(endDate).getTime() + (24 * 60 * 60 * 1000); // End of day
      if (prTimestamp > end) return false;
    }

    if (activeMode !== 'all' && pr.type !== activeMode) return false;

    // Stat card filters
    if (statFilter === 'active' && pr.progress >= 100) return false;
    if (statFilter === 'critical' && (!pr.analysis || pr.analysis.risk_score <= 70)) return false;
    if (statFilter === 'drift' && (!pr.analysis || pr.analysis.discrepancies.length === 0)) return false;
    if (statFilter === 'secured' && (!pr.analysis || pr.analysis.risk_score > 15)) return false;

    if (activeTab === 'all') return true;
    if (activeTab === 'queued') return pr.status === 'Queued' || (pr.progress === 0 && pr.status !== 'Merged' && pr.status !== 'Closed');
    if (activeTab === 'processing') return pr.progress > 0 && pr.progress < 100 && pr.status !== 'Merged' && pr.status !== 'Closed';
    if (activeTab === 'processed') return pr.progress >= 100 && pr.status !== 'Merged' && pr.status !== 'Closed';
    if (activeTab === 'merged') return pr.status === 'Merged';
    return true;
  }).sort((a, b) => {
    const timeA = (a as any).created_at || 0;
    const timeB = (b as any).created_at || 0;
    return sortOrder === 'desc' ? timeB - timeA : timeA - timeB;
  });

  const triggerMockPR = async () => {
    // Redirecting 'Autonomous Scan' to perform a real sync instead of mock data
    await syncRepo();
  };

  const syncRepo = async () => {
    setLoading(true);
    try {
      const res = await fetch('http://127.0.0.1:8000/api/sync', { method: 'POST' });
      if (!res.ok) {
        const errorData = await res.json();
        throw new Error(errorData.detail || 'Sync failed');
      }
      fetchPRs();
    } catch (e: any) {
      console.error(e);
      alert(`Sync Error: ${e.message}`);
    } finally {
      setLoading(false);
    }
  };

  const reScanPR = async (id: number | string) => {
    try {
      await fetch(`http://127.0.0.1:8000/api/rescan/${id}`, { method: 'POST' });
      fetchPRs();
    } catch (e) {
      console.error(e);
    }
  };

  const stages = ["Queued", "Pulling Changes", "Sandbox AST Parser", "Coverage Trace", "Neural Backtracking", "Finalizing", "Completed", "Action Needed"];


  const isAnyActiveScan = prs.some(pr => {
    const isFinalState = ['Completed', 'Action Needed', 'Failed', 'Merged', 'Closed'].includes(pr.status);
    return pr.progress < 100 && !isFinalState;
  });

  const agentStatus = isAnyActiveScan
    ? 'PR-Time'
    : (settings.autonomous_enabled ? 'Idle-Time' : 'Sleep');

  return (
    <div className="w-full p-4 lg:p-8 text-slate-100">
      <header className="flex flex-col lg:flex-row justify-between lg:items-center gap-8 mb-16">
        <div className="flex items-center gap-6">
          <div className="relative group">
            <div className="absolute inset-0 bg-primary/20 blur-2xl group-hover:bg-primary/40 transition-all" />
            <div className="relative p-5 bg-slate-900 rounded-none border border-white/10 shadow-2xl">
              <Shield className="w-10 h-10 text-primary" />
              <div className="absolute -top-1 -right-1 w-4 h-4 bg-success rounded-none border-4 border-slate-950 animate-pulse" />
            </div>
          </div>
          <div>
            <h1 className="text-4xl font-black tracking-tighter uppercase leading-none mb-2">
              SAGE++ <span className="text-slate-500 text-2xl">Code Guardian</span>
            </h1>
            <div className="flex flex-col sm:flex-row items-start sm:items-center gap-4">
              <div className="flex items-center gap-4">
                <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-900/50 rounded-none border border-white/5 shadow-inner">
                  <div className={`w-2 h-2 rounded-none ${connectionError ? 'bg-error animate-pulse' : 'bg-primary shadow-[0_0_8px_rgba(0,177,79,0.5)]'}`} />
                  <span className={`text-[10px] font-black uppercase tracking-widest ${connectionError ? 'text-error' : 'text-primary'}`}>
                    {connectionError ? 'Standby' : 'Optimal'}
                  </span>
                </div>
                <div className="flex items-center gap-2 px-3 py-1.5 bg-slate-900/50 rounded-none border border-white/5 shadow-inner">
                  <div className={`w-2 h-2 rounded-none ${agentStatus === 'PR-Time' ? 'bg-primary animate-pulse shadow-[0_0_12px_rgba(0,177,79,0.8)]' :
                      agentStatus === 'Idle-Time' ? 'bg-primary shadow-[0_0_8px_rgba(0,177,79,0.5)]' :
                        'bg-slate-700'
                    }`} />
                  <span className={`text-[10px] font-black uppercase tracking-widest ${agentStatus === 'Sleep' ? 'text-slate-600' : 'text-primary'}`}>
                    {agentStatus}
                  </span>
                </div>
              </div>
              <p className="hidden md:block text-slate-500 text-[10px] font-bold uppercase tracking-widest italic opacity-40">Protecting the Grab Ecosystem</p>
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 w-full lg:w-auto">
          <div className="flex items-center gap-3 w-full sm:w-auto">
            <Link
              href="/docs"
              className="flex-1 sm:flex-none flex items-center justify-center p-4 bg-slate-900 rounded-none border border-white/5 text-slate-500 hover:text-primary transition-all shadow-xl group"
              title="System Documentation"
            >
              <Info className="w-5 h-5 group-hover:scale-110 transition-all" />
            </Link>
            <button
              onClick={() => setShowSettingsModal(true)}
              className="flex-1 sm:flex-none flex items-center justify-center p-4 bg-slate-900 rounded-none border border-white/5 text-slate-500 hover:text-primary transition-all shadow-xl group"
            >
              <Settings className="w-5 h-5 group-hover:rotate-90 transition-transform duration-500" />
            </button>
          </div>
          <button
            onClick={syncRepo}
            className="flex-1 lg:flex-none flex items-center justify-center gap-3 bg-slate-900 hover:bg-slate-800 text-slate-300 px-6 py-4 rounded-none border border-white/10 font-black uppercase tracking-widest text-[10px] transition-all active:scale-95 group shadow-2xl"
          >
            <RefreshCw className={`w-4 h-4 group-hover:rotate-180 transition-transform duration-700 ${loading ? 'animate-spin' : ''}`} />
            <span className="hidden sm:inline">Sync Pulse</span>
            <span className="sm:hidden">Sync</span>
          </button>
          <button
            onClick={triggerMockPR}
            className="flex-1 lg:flex-none flex items-center justify-center gap-3 bg-white text-slate-950 px-6 py-4 rounded-none font-black uppercase tracking-widest text-[10px] transition-all active:scale-95 shadow-2xl shadow-primary/20 border border-white/10"
          >
            <PlayCircle className="w-5 h-5" />
            <span className="hidden sm:inline">Autonomous Scan</span>
            <span className="sm:hidden">Scan</span>
          </button>
        </div>
      </header>

      {authError && (
        <div className="mb-12 p-6 bg-warning/10 border border-warning/30 rounded-none flex flex-col md:flex-row items-center justify-between gap-6 shadow-2xl animate-in slide-in-from-top-4 duration-500">
          <div className="flex items-center gap-5 text-warning">
            <div className="p-3 bg-warning/20 rounded-none">
              <Key className="w-6 h-6 animate-bounce" />
            </div>
            <div className="flex flex-col">
              <span className="text-sm font-black uppercase tracking-widest mb-0.5">AWS Session Expired</span>
              <span className="text-sm text-warning/70 font-medium">Neural Trace requires active AWS credentials. Please refresh your token and restart the engine.</span>
            </div>
          </div>
          <button
            onClick={() => window.location.reload()}
            className="px-6 py-3 bg-warning/20 hover:bg-warning/30 text-warning font-black uppercase tracking-widest text-[10px] transition-all border border-warning/30 shadow-xl"
          >
            Retry Connection
          </button>
        </div>
      )}

      {connectionError && (
        <div className="mb-12 p-6 bg-error/5 border border-error/20 rounded-none flex flex-col md:flex-row items-center justify-between gap-6 shadow-2xl">
          <div className="flex items-center gap-5 text-error">
            <div className="p-3 bg-error/10 rounded-none">
              <Activity className="w-6 h-6 animate-pulse" />
            </div>
            <div className="flex flex-col">
              <span className="text-sm font-black uppercase tracking-widest mb-0.5">Neural Trace Standby</span>
              <span className="text-sm text-error/70 font-medium">Dashboard is running in local sandbox mode. Check server connectivity.</span>
            </div>
          </div>
          <code className="text-[11px] font-mono bg-black/60 px-6 py-3 rounded-none text-slate-300 border border-white/5 shadow-inner">
            python -m uvicorn main:app --reload --port 8000
          </code>
        </div>
      )}

      <section className="grid grid-cols-2 md:grid-cols-4 gap-6 mb-16">
        {[
          { id: 'active', label: "Active Traces", value: prs.filter(p => p.progress < 100).length, icon: Activity, color: "text-primary", bg: "bg-primary/5", gradient: "from-primary/20 to-slate-900/60" },
          { id: 'critical', label: "Critical Risks", value: prs.filter(p => p.analysis && p.analysis.risk_score > 70).length, icon: AlertTriangle, color: "text-error", bg: "bg-error/5", gradient: "from-red-950/40 to-slate-900/60" },
          { id: 'drift', label: "Drift Detected", value: prs.reduce((acc, p) => acc + (p.analysis?.discrepancies.length || 0), 0), icon: Zap, color: "text-warning", bg: "bg-warning/5", gradient: "from-warning/20 to-slate-900/60" },
          { id: 'secured', label: "PRs Secured", value: prs.filter(p => p.analysis && p.analysis.risk_score <= 15).length, icon: CheckCircle, color: "text-primary", bg: "bg-primary/5", gradient: "from-primary/40 to-slate-900/60" }
        ].map((stat, i) => (
          <button
            key={i}
            onClick={() => {
              setStatFilter(statFilter === stat.id ? 'all' : stat.id as any);
            }}
            className={`glass-panel p-8 rounded-none border-white/5 transition-all group relative overflow-hidden text-left bg-gradient-to-br ${stat.gradient} ${statFilter === stat.id
                ? 'border-primary/60 ring-2 ring-primary/30 shadow-[0_0_50px_rgba(99,102,241,0.2)] bg-slate-900/40'
                : 'hover:border-primary/20 bg-slate-900/10 hover:bg-slate-900/30'
              }`}
          >
            <div className="relative z-10">
              <div className="flex justify-between items-start mb-6">
                <div className="flex flex-col">
                  <span className="text-[10px] font-black text-slate-500 uppercase tracking-widest">{stat.label}</span>
                  {statFilter === stat.id && (
                    <div className="flex items-center gap-1.5 mt-2 animate-in fade-in slide-in-from-left-2 duration-300">
                      <div className="flex items-center justify-center w-4 h-4 rounded-none bg-primary shadow-lg shadow-primary/20">
                        <CheckCircle2 className="w-3 h-3 text-white" />
                      </div>
                      <span className="text-[9px] font-black uppercase text-primary tracking-tighter">Active Filter</span>
                    </div>
                  )}
                </div>
                <div className={`p-3 ${stat.bg} rounded-none border border-white/5 group-hover:scale-110 transition-all ${statFilter === stat.id ? 'border-primary/30 bg-primary/20' : ''
                  }`}>
                  <stat.icon className={`w-4 h-4 ${stat.color}`} />
                </div>
              </div>
              <div className="text-4xl font-black tracking-tighter text-white">{stat.value}</div>
            </div>
            <div className={`absolute -right-4 -bottom-4 w-24 h-24 bg-white/[0.02] rounded-none blur-2xl transition-opacity ${statFilter === stat.id ? 'opacity-40' : 'opacity-100'
              }`} />
            {statFilter === stat.id && (
              <div className="absolute top-0 right-0 w-16 h-16 bg-primary/10 blur-3xl animate-pulse" />
            )}
          </button>
        ))}
      </section>

      <div className="flex flex-col xl:flex-row items-stretch xl:items-center justify-between mb-10 px-2 gap-6">
        <div className="flex flex-wrap items-center gap-4 lg:gap-6 w-full xl:w-auto">
          {/* Tab Filter */}
          <div className="flex-1 min-w-[280px] md:flex-none order-1">
            <div className="flex gap-1 p-1 bg-slate-900 rounded-none border border-white/5 shadow-inner overflow-x-auto no-scrollbar">
              {[
                { id: 'all', label: 'Global Feed' },
                { id: 'queued', label: 'Enqueued' },
                { id: 'processing', label: 'Processing' },
                { id: 'processed', label: 'Processed' },
                { id: 'merged', label: 'Merged' }
              ].map(tab => (
                <button
                  key={tab.id}
                  onClick={() => setActiveTab(tab.id as any)}
                  className={`px-4 md:px-6 py-3 rounded-none text-[9px] md:text-[10px] font-black uppercase tracking-widest transition-all whitespace-nowrap ${activeTab === tab.id
                    ? 'bg-slate-800 text-white shadow-xl border border-white/5'
                    : 'text-slate-500 hover:text-slate-300'
                    }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>
          </div>

          <div className="hidden lg:block h-8 w-px bg-white/10 order-2" />

          {/* Date Range Selector */}
          <div className="flex-1 min-w-[250px] md:flex-none order-3">
            <div className="flex items-center gap-2 p-4 bg-slate-900 rounded-none border border-white/5 shadow-inner w-full">
              <div className="flex items-center gap-2 px-3 w-full justify-between">
                <span className="text-[9px] font-black uppercase text-slate-500 tracking-widest whitespace-nowrap">Range:</span>
                <div className="flex items-center gap-2">
                  <input
                    type="date"
                    value={startDate}
                    onChange={(e) => setStartDate(e.target.value)}
                    className="bg-transparent border-none text-[9px] md:text-[10px] font-black uppercase text-slate-100 focus:ring-0 cursor-pointer p-0 w-24 md:w-auto"
                    title="Start Date"
                  />
                  <span className="text-slate-700 text-[10px]">—</span>
                  <input
                    type="date"
                    value={endDate}
                    onChange={(e) => setEndDate(e.target.value)}
                    className="bg-transparent border-none text-[9px] md:text-[10px] font-black uppercase text-slate-100 focus:ring-0 cursor-pointer p-0 w-24 md:w-auto"
                    title="End Date"
                  />
                </div>
                {(startDate || endDate) && (
                  <button
                    onClick={() => { setStartDate(''); setEndDate(''); }}
                    className="p-1 hover:bg-white/10 rounded-none transition-colors text-slate-500 ml-2"
                    title="Clear Range"
                  >
                    <X className="w-3 h-3" />
                  </button>
                )}
              </div>
            </div>
          </div>

          <div className="hidden lg:block h-8 w-px bg-white/10 order-4" />

          {/* Mode Selector */}
          <div className="flex-1 min-w-[250px] md:flex-none order-5">
            <div className="flex gap-1 p-1 bg-slate-900 rounded-none border border-white/5 shadow-inner w-full">
              {[
                { id: 'all', label: 'All Modes' },
                { id: 'pr_time', label: 'PR-Time' },
                { id: 'idle_time', label: 'Idle-Time' }
              ].map(mode => (
                <button
                  key={mode.id}
                  onClick={() => setActiveMode(mode.id as any)}
                  className={`flex-1 px-4 py-3 rounded-none text-[9px] md:text-[10px] font-black uppercase tracking-widest transition-all whitespace-nowrap ${activeMode === mode.id
                    ? 'bg-primary/20 text-primary shadow-xl border border-primary/20'
                    : 'text-slate-500 hover:text-slate-300'
                    }`}
                >
                  {mode.label}
                </button>
              ))}
            </div>
          </div>

          <div className="hidden lg:block h-8 w-px bg-white/10 order-6" />

          {/* View Toggle & Sort Toggle */}
          <div className="flex items-center gap-2 p-1.5 bg-slate-900 rounded-none border border-white/5 shadow-inner order-7">
            <div className="flex items-center bg-slate-950 p-1 rounded-none border border-white/5 mr-1">
              <button
                onClick={() => setViewMode('card')}
                className={`p-2 rounded-none transition-all ${viewMode === 'card' ? 'bg-primary/20 text-primary' : 'text-slate-600 hover:text-slate-400'}`}
                title="Card View"
              >
                <LayoutGrid className="w-4 h-4" />
              </button>
              <button
                onClick={() => setViewMode('table')}
                className={`p-2 rounded-none transition-all ${viewMode === 'table' ? 'bg-primary/20 text-primary' : 'text-slate-600 hover:text-slate-400'}`}
                title="Table View"
              >
                <List className="w-4 h-4" />
              </button>
            </div>
            <button
              onClick={() => setSortOrder(sortOrder === 'desc' ? 'asc' : 'desc')}
              className="flex items-center gap-2 px-4 py-3 rounded-none text-[9px] md:text-[10px] font-black uppercase tracking-widest transition-all text-white shadow-xl hover:bg-slate-700"
              title={sortOrder === 'desc' ? 'Newest First (LIFO)' : 'Oldest First (FIFO)'}
            >
              {sortOrder === 'desc' ? (
                <>
                  <ArrowDown className="w-3 h-3 text-primary" />
                </>
              ) : (
                <>
                  <ArrowUp className="w-3 h-3 text-primary" />
                </>
              )}
            </button>
          </div>

        </div>


        {/* Search Bar */}
        <div className="flex items-center gap-4 w-full xl:w-80 mt-2 xl:mt-0 order-last lg:order-8">
          <div className="relative w-full">
            <div className="absolute left-4 top-1/2 -translate-y-1/2 text-slate-600">
              <Search className="w-4 h-4" />
            </div>
            <input
              type="text"
              placeholder="Search PRs, contributors..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full bg-slate-900 border border-white/10 rounded-none pl-11 pr-5 py-4 text-sm text-slate-100 focus:outline-none focus:border-primary/50 transition-all placeholder:text-slate-600 shadow-inner"
            />
          </div>
        </div>
      </div>

      {filteredPrs.length === 0 && !loading ? (
        <div className="flex flex-col items-center justify-center py-32 text-slate-700 bg-slate-900/20 rounded-none border border-dashed border-white/5">
          <GitPullRequest className="w-20 h-20 mb-6 opacity-20" />
          <p className="text-xl font-bold uppercase tracking-widest opacity-40">Awaiting Neural Signal...</p>
        </div>
      ) : viewMode === 'card' ? (
        <div className="space-y-8">
          {filteredPrs.map((pr) => {
            const risk = pr.analysis?.risk_score || 0;
            const isFinalState = ['Completed', 'Action Needed', 'Failed', 'Merged', 'Closed'].includes(pr.status);
            const isScanning = pr.progress < 100 && !isFinalState;
            const isProcessing = (pr.progress >= 0 && pr.progress < 100) || !isFinalState;

            // Resolve Color Scheme
            const themeColor =
              pr.status === 'Merged' ? 'text-purple-400' :
                pr.status === 'Failed' || risk > 70 ? 'text-error' :
                  pr.status === 'Action Needed' || risk > 40 ? 'text-warning' :
                    pr.status === 'Closed' ? 'text-slate-500' :
                      pr.status === 'Completed' ? 'text-success' :
                        isProcessing ? 'text-primary' :
                          'text-slate-500';

            const themeBg =
              pr.status === 'Merged' ? 'bg-purple-500' :
                pr.status === 'Failed' || risk > 70 ? 'bg-error' :
                  pr.status === 'Action Needed' || risk > 40 ? 'bg-warning' :
                    pr.status === 'Closed' ? 'bg-slate-700' :
                      pr.status === 'Completed' ? 'bg-success' :
                        isProcessing ? 'bg-primary' :
                          'bg-slate-800';

            const gradientBg = 
              pr.status === 'Merged' ? 'from-purple-950/30 to-slate-900/40' :
              pr.status === 'Failed' || risk > 70 ? 'from-red-950/30 to-slate-900/40' :
              pr.status === 'Action Needed' || risk > 40 ? 'from-warning/20 to-slate-900/40' :
              pr.status === 'Closed' ? 'from-slate-900/40 to-slate-950/60' :
              pr.status === 'Completed' ? 'from-primary/30 to-slate-900/40' :
              isProcessing ? 'from-primary/20 to-slate-900/40' :
              'from-slate-900/40 to-slate-950/60';

            // Resolve Card Styling
            const cardStyles = 
              pr.status === 'Merged' ? 'border-purple-500/30 shadow-purple-500/10' :
              pr.status === 'Failed' || risk > 70 ? 'border-red-500/30 shadow-red-500/10' :
              pr.status === 'Action Needed' || risk > 40 ? 'border-warning/30 shadow-warning/10' :
              pr.status === 'Closed' ? 'border-slate-500/10 opacity-75' :
              pr.status === 'Completed' ? 'border-primary/30 shadow-primary/10' :
              isProcessing ? 'border-primary/40 shadow-primary/10' :
              'border-white/5';

            return (
              <Link href={`/pr/${pr.id}`} key={pr.id} className="block group">
                <div className={`glass-panel p-10 rounded-none border-white/5 hover:border-primary/30 transition-all duration-500 relative overflow-hidden flex flex-col lg:flex-row lg:items-center gap-12 shadow-2xl bg-gradient-to-br ${gradientBg} ${cardStyles}`}>
                  <div className={`absolute -right-40 -top-40 w-80 h-80 blur-[120px] opacity-10 transition-all duration-700 group-hover:opacity-20 ${themeBg}`} />

                  <div className="flex flex-col lg:w-[28%] space-y-8 relative z-10">
                    <div className="flex items-center gap-5">
                      <div className="relative">
                        {pr.contributor_avatar ? (
                          <img src={pr.contributor_avatar} alt={pr.contributor} className="w-16 h-16 rounded-none border-2 border-white/10 shadow-2xl transition-transform group-hover:scale-105" />
                        ) : (
                          <div className="w-16 h-16 rounded-none bg-slate-800 flex items-center justify-center border-2 border-white/10 shadow-2xl text-slate-500">
                            <User className="w-8 h-8" />
                          </div>
                        )}
                        <div className={`absolute -bottom-1 -right-1 w-5 h-5 ${themeBg} rounded-none border-4 border-slate-950 shadow-xl`} />
                      </div>
                      <div>
                        <p className="text-[9px] text-slate-500 font-black uppercase tracking-widest mb-1.5">Contributor</p>
                        <p className="text-lg font-black text-white tracking-tight leading-none group-hover:text-primary transition-colors">@{pr.contributor}</p>
                        <p className="text-[10px] text-slate-500 font-bold mt-2 uppercase tracking-tighter italic">
                          {new Date((pr as any).created_at * 1000).toLocaleString('en-US', {
                            month: 'short',
                            day: 'numeric',
                            hour: '2-digit',
                            minute: '2-digit'
                          })}
                        </p>
                      </div>
                    </div>

                    <div className="space-y-3">
                      <div className="flex items-center gap-3">
                        <span className="text-slate-500 font-mono text-[10px] font-black tracking-widest bg-slate-950 px-2.5 py-1 rounded-none border border-white/5">
                          PR-{pr.id}
                        </span>
                        <span className={`text-[8px] font-black uppercase tracking-widest px-3 py-1.5 rounded-none border ${pr.type === 'pr_time'
                          ? 'bg-primary/10 text-primary border-primary/20 shadow-[0_0_15px_rgba(var(--primary),0.1)]'
                          : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                          }`}>
                          {pr.type === 'pr_time' ? 'PR-Time Protocol' : 'Idle-Time Protocol'}
                        </span>
                      </div>
                      <h2 className="text-2xl font-black text-white leading-[1.1] tracking-tighter group-hover:tracking-normal transition-all duration-500">
                        {pr.title}
                      </h2>
                    </div>
                  </div>

                  <div className="flex flex-col lg:w-[35%] space-y-8 relative z-10 lg:border-l lg:border-white/5 lg:pl-12">
                    <div className="grid grid-cols-2 gap-8">
                      <div className="flex items-center gap-5">
                        <div className="p-4 bg-slate-950 rounded-none border border-white/5 shadow-inner">
                          <Activity className={`w-5 h-5 ${themeColor} ${isScanning ? 'animate-spin' : ''}`} />
                        </div>
                        <div>
                          <p className="text-[9px] text-slate-500 font-black uppercase tracking-widest mb-1">State</p>
                          <p className={`text-base font-black ${themeColor}`}>{pr.status}</p>
                        </div>
                      </div>
                      {pr.analysis && (
                        <div>
                          <p className="text-[9px] text-slate-500 font-black uppercase tracking-widest mb-1">Neural Risk</p>
                          <p className={`text-base font-black uppercase tracking-tight ${themeColor}`}>
                            {pr.analysis.risk_score}% <span className="text-slate-500 mx-1">—</span> {risk > 70 ? 'Critical' : risk > 40 ? 'Warning' : 'Safe'}
                          </p>
                        </div>
                      )}
                    </div>

                    <div className="space-y-4">
                      <div className="flex justify-between items-end">
                        <div className="flex items-center gap-2">
                          <span className="text-[9px] font-black text-slate-500 uppercase tracking-widest">Neural Analysis Trace</span>
                          <div className={`w-1.5 h-1.5 rounded-none ${isProcessing ? 'animate-pulse' : ''} ${themeBg}`} />
                        </div>
                        <span className={`text-xs font-mono font-black tracking-tighter ${themeColor}`}>{pr.progress}% Complete</span>
                      </div>
                      <div className="w-full h-3 bg-slate-950 rounded-none overflow-hidden border border-white/5 p-1 relative">
                        <div
                          className={`h-full rounded-none transition-all duration-1000 ease-out shadow-2xl relative ${themeBg} ${isProcessing ? 'animate-shimmer' : ''}`}
                          style={{
                            width: `${pr.progress}%`,
                            backgroundImage: isProcessing ? 'linear-gradient(90deg, transparent 0%, rgba(255,255,255,0.2) 50%, transparent 100%)' : 'none',
                            backgroundSize: '200% 100%'
                          }}
                        />
                        {pr.progress >= 100 && (
                          <div className="absolute right-2 top-1/2 -translate-y-1/2 flex items-center justify-center w-5 h-5 bg-slate-950/80 rounded-none border border-white/10 shadow-xl animate-in zoom-in duration-500">
                            <CheckCircle2 className={`w-3.5 h-3.5 ${themeColor} stroke-[3px]`} />
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-col lg:w-[30%] lg:items-end justify-between space-y-8 relative z-10 lg:border-l lg:border-white/5 lg:pl-12 h-full">
                    <div className="flex flex-wrap gap-2 lg:justify-end">
                      {(pr.tags || ['Neural', 'LLM', 'AST', 'System Agents']).map((tag, i) => (
                        <span key={i} className="text-[8px] font-black uppercase tracking-widest px-3 py-1.5 rounded-none bg-slate-950 border border-white/10 text-slate-500 group-hover:text-primary group-hover:border-primary/30 transition-all shadow-inner">
                          {tag}
                        </span>
                      ))}
                    </div>

                    <div className="flex items-center gap-4 w-full lg:w-auto">
                      <div className="flex flex-col items-end hidden lg:block">
                        <span className="text-[9px] font-black uppercase tracking-widest text-slate-500 group-hover:text-white transition-colors">Inspect Intelligence</span>
                        <p className="text-[8px] font-bold text-slate-600 mt-1">Full Dependency Audit Available</p>
                      </div>
                      <div className="flex items-center gap-3">
                        {pr.progress >= 100 && (
                          <button
                            onClick={(e) => { e.preventDefault(); reScanPR(pr.id); }}
                            title="Force Neural Re-Scan"
                            className="flex items-center justify-center w-16 h-16 bg-slate-950 rounded-none border border-white/10 hover:border-primary/50 text-primary hover:text-white transition-all duration-500 shadow-2xl relative overflow-hidden group/btn-rescan z-20"
                          >
                            <div className="absolute inset-0 bg-primary translate-y-16 group-hover/btn-rescan:translate-y-0 transition-transform duration-500 opacity-20" />
                            <RefreshCw className={`w-6 h-6 relative z-10 stroke-[3px] ${loading ? 'animate-spin' : ''}`} />
                          </button>
                        )}
                        <div className="flex-1 lg:flex-none flex items-center justify-center w-16 h-16 bg-slate-950 rounded-none border border-white/10 transition-all duration-500 shadow-2xl relative overflow-hidden group/btn">
                          <div className="absolute inset-0 bg-white/20 translate-y-16 group-hover/btn:translate-y-0 transition-transform duration-500" />
                          <ChevronRight className="w-6 h-6 relative z-10 stroke-[3px]" />
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </Link>
            );
          })}
        </div>
      ) : (
        <div className="overflow-x-auto glass-panel rounded-none border-white/5 shadow-2xl">
          <table className="w-full text-left border-collapse min-w-[1000px]">
            <thead>
              <tr className="bg-slate-900/50 border-b border-white/5">
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">ID</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">PR Intelligence</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">Contributor</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">Protocol</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">State</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">Risk</th>
                <th className="p-6 text-[10px] font-black uppercase tracking-widest text-slate-500">Trace</th>
                <th className="p-6"></th>
              </tr>
            </thead>
            <tbody>
              {filteredPrs.map((pr) => {
                const risk = pr.analysis?.risk_score || 0;
                const isFinalState = ['Completed', 'Action Needed', 'Failed', 'Merged', 'Closed'].includes(pr.status);
                const isScanning = pr.progress < 100 && !isFinalState;
                const isProcessing = (pr.progress >= 0 && pr.progress < 100) || !isFinalState;

                const themeColor =
                  pr.status === 'Merged' ? 'text-purple-400' :
                    pr.status === 'Failed' || risk > 70 ? 'text-error' :
                      pr.status === 'Action Needed' || risk > 40 ? 'text-warning' :
                        pr.status === 'Closed' ? 'text-slate-500' :
                          pr.status === 'Completed' ? 'text-success' :
                            isProcessing ? 'text-primary' :
                              'text-slate-500';

                const themeBg =
                  pr.status === 'Merged' ? 'bg-purple-500' :
                    pr.status === 'Failed' || risk > 70 ? 'bg-error' :
                      pr.status === 'Action Needed' || risk > 40 ? 'bg-warning' :
                        pr.status === 'Closed' ? 'bg-slate-700' :
                          pr.status === 'Completed' ? 'bg-success' :
                            isProcessing ? 'bg-primary' :
                              'bg-slate-800';

                return (
                  <tr key={pr.id} className="border-b border-white/5 hover:bg-white/[0.02] transition-colors group">
                    <td className="p-6 font-mono text-[10px] font-black tracking-widest text-slate-500 group-hover:text-primary transition-colors">
                      PR-{pr.id}
                    </td>
                    <td className="p-6">
                      <Link href={`/pr/${pr.id}`} className="block group/link">
                        <div className="font-black text-white text-sm tracking-tight group-hover/link:text-primary transition-colors mb-1">{pr.title}</div>
                        <div className="text-[10px] text-slate-500 font-bold italic">
                          {new Date((pr as any).created_at * 1000).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })}
                        </div>
                      </Link>
                    </td>
                    <td className="p-6">
                      <div className="flex items-center gap-3">
                        {pr.contributor_avatar ? (
                          <img src={pr.contributor_avatar} alt={pr.contributor} className="w-8 h-8 rounded-none border border-white/10" />
                        ) : (
                          <div className="w-8 h-8 rounded-none bg-slate-800 flex items-center justify-center border border-white/10 text-slate-500">
                            <User className="w-4 h-4" />
                          </div>
                        )}
                        <span className="text-sm font-black text-slate-300">@{pr.contributor}</span>
                      </div>
                    </td>
                    <td className="p-6">
                      <span className={`text-[8px] font-black uppercase tracking-widest px-2 py-1 rounded-none border ${pr.type === 'pr_time'
                        ? 'bg-primary/10 text-primary border-primary/20'
                        : 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20'
                        }`}>
                        {pr.type === 'pr_time' ? 'PR-Time' : 'Idle-Time'}
                      </span>
                    </td>
                    <td className="p-6">
                      <div className="flex items-center gap-2">
                        <div className={`w-1.5 h-1.5 rounded-none ${themeBg} ${isProcessing ? 'animate-pulse' : ''}`} />
                        <span className={`text-[10px] font-black uppercase tracking-widest ${themeColor}`}>{pr.status}</span>
                      </div>
                    </td>
                    <td className="p-6">
                      {pr.analysis ? (
                        <div className={`text-xs font-black uppercase tracking-tight ${themeColor}`}>
                          {pr.analysis.risk_score}% <span className="text-slate-600">/</span> {risk > 70 ? 'Crit' : risk > 40 ? 'Warn' : 'Safe'}
                        </div>
                      ) : (
                        <span className="text-slate-700 font-black text-[10px]">--</span>
                      )}
                    </td>
                    <td className="p-6">
                      <div className="w-32 h-1.5 bg-slate-950 rounded-none overflow-hidden border border-white/5 relative">
                        <div
                          className={`h-full rounded-none transition-all duration-1000 ease-out ${themeBg}`}
                          style={{ width: `${pr.progress}%` }}
                        />
                      </div>
                    </td>
                    <td className="p-6 text-right">
                      <Link href={`/pr/${pr.id}`} className="inline-flex items-center justify-center w-8 h-8 bg-slate-900 border border-white/10 hover:border-primary/50 text-slate-500 hover:text-primary transition-all">
                        <ChevronRight className="w-4 h-4" />
                      </Link>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {showSettingsModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-6 bg-slate-950/90 backdrop-blur-xl animate-in fade-in duration-500">
          <div className="glass-panel w-full max-w-lg p-12 rounded-none border-white/10 relative shadow-2xl bg-slate-900/80">
            <button
              onClick={() => setShowSettingsModal(false)}
              className="absolute top-10 right-10 text-slate-500 hover:text-white p-2 bg-slate-950 rounded-none transition-all"
            >
              <X className="w-6 h-6" />
            </button>
            <h2 className="text-4xl font-black mb-10 tracking-tighter uppercase">
              System <span className="text-primary">Configuration</span>
            </h2>
            <div className="space-y-8">
              <div className="flex items-center justify-between p-8 bg-slate-950/50 rounded-none border border-white/5 group/toggle">
                <div>
                  <label className="block text-[10px] font-black uppercase tracking-widest text-slate-500 mb-1">Autonomous Engine</label>
                  <p className="text-[10px] text-slate-600 font-bold">Background drift detection & self-healing</p>
                </div>
                <button
                  onClick={() => setSettings(prev => ({ ...prev, autonomous_enabled: !prev.autonomous_enabled }))}
                  className={`w-14 h-8 rounded-none border transition-all relative flex items-center px-1 ${settings.autonomous_enabled ? 'bg-primary/20 border-primary/50' : 'bg-slate-900 border-white/10'}`}
                >
                  <div className={`w-6 h-6 rounded-none transition-all ${settings.autonomous_enabled ? 'translate-x-6 bg-primary shadow-lg shadow-primary/40' : 'translate-x-0 bg-slate-700'}`} />
                </button>
              </div>

              <div className={`p-8 bg-slate-950/50 rounded-none border border-white/5 transition-all ${!settings.autonomous_enabled ? 'opacity-30 pointer-events-none grayscale' : ''}`}>
                <div className="flex justify-between items-end mb-4">
                  <label className="block text-[10px] font-black uppercase tracking-widest text-slate-500">Idle Scan Interval</label>
                  <span className="text-xs font-mono font-black text-primary">{settings.idle_scan_interval_mins} Minutes</span>
                </div>
                <input
                  type="range"
                  min="5"
                  max="120"
                  step="5"
                  value={settings.idle_scan_interval_mins}
                  onChange={(e) => setSettings({ ...settings, idle_scan_interval_mins: parseInt(e.target.value) })}
                  className="w-full h-1 bg-slate-900 appearance-none rounded-none cursor-pointer accent-primary"
                />
                <div className="flex justify-between mt-3 text-[8px] font-black uppercase text-slate-700 tracking-tighter">
                  <span>Fast (5m)</span>
                  <span>Conservative (2h)</span>
                </div>
              </div>

              <div className="p-8 bg-slate-950/50 rounded-none border border-white/5">
                <label className="block text-[10px] font-black uppercase tracking-widest text-slate-500 mb-4">Neural Model Selection</label>
                <select
                  value={settings.model_id}
                  onChange={(e) => setSettings({ ...settings, model_id: e.target.value })}
                  className="w-full bg-slate-950 border border-white/10 rounded-none px-5 py-4 text-sm font-bold text-slate-100 focus:outline-none focus:border-primary/50 transition-all appearance-none"
                >
                  {models.map(m => (
                    <option key={m.id} value={m.id}>{m.name}</option>
                  ))}
                </select>
              </div>
              <div className="p-8 bg-slate-950/50 rounded-none border border-white/5">
                <label className="block text-[10px] font-black uppercase tracking-widest text-slate-500 mb-4">AWS Intelligence Region</label>
                <select
                  value={settings.region}
                  onChange={(e) => setSettings({ ...settings, region: e.target.value })}
                  className="w-full bg-slate-950 border border-white/10 rounded-none px-5 py-4 text-sm font-bold text-slate-100 focus:outline-none focus:border-primary/50 transition-all appearance-none"
                >
                  <option value="us-east-1">US East (N. Virginia)</option>
                  <option value="us-west-2">US West (Oregon)</option>
                  <option value="ap-southeast-1">AP Southeast (Singapore)</option>
                </select>
              </div>
            </div>
            <button
              onClick={() => updateSettings(settings)}
              className="w-full mt-12 bg-white text-slate-950 py-5 rounded-none font-black uppercase tracking-widest text-xs transition-all shadow-2xl shadow-primary/20 border border-white/10 active:scale-[0.98]"
            >
              Apply Protocols
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
