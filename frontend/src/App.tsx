import { useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Activity,
  Disc3,
  ExternalLink,
  LayoutDashboard,
  Library,
  PlayCircle,
  Power,
  Radio,
} from 'lucide-react';
import { LibraryCharts } from './components/LibraryCharts';
import { LibraryExplorerView } from './components/LibraryExplorerView';
import { LiveTransfersView } from './components/LiveTransfersView';
import { PIPELINE_STAGES, PipelineRunnerView } from './components/PipelineRunnerView';
import { ToastStack } from './components/ToastStack';
import { useTelemetry } from './hooks/useTelemetry';
import type { StageId, ViewId } from './types';

const VIEW_META: Record<ViewId, { title: string; sub: string }> = {
  overview: {
    title: 'Overview',
    sub: 'Library analytics, lossless coverage, and quick pipeline actions',
  },
  transfers: {
    title: 'Live Transfers',
    sub: 'Real-time Soulseek download queue, peer speeds, and animations',
  },
  runner: {
    title: 'Pipeline Runner',
    sub: 'Animated 5-stage workflow runner with live SSE terminal streaming',
  },
  library: {
    title: 'Library Explorer',
    sub: 'Search and filter tracks from extracted_songs.csv',
  },
};

export function App() {
  const [view, setView] = useState<ViewId>('overview');
  const [selectedStage, setSelectedStage] = useState<StageId>('slskd');
  const [slskdBusy, setSlskdBusy] = useState(false);

  const {
    sseState,
    stats,
    job,
    logs,
    setLogs,
    slskd,
    setSlskd,
    transfers,
    toasts,
    pushToast,
    dismissToast,
    refreshStats,
    refreshTransfers,
  } = useTelemetry();

  const sc = stats?.statusCounts || {};

  async function toggleSlskd() {
    setSlskdBusy(true);
    try {
      const endpoint = slskd.online ? '/api/slskd/stop' : '/api/slskd/start';
      const res = await fetch(endpoint, { method: 'POST' });
      const data = await res.json();
      if (data.slskd) setSlskd(data.slskd);
      pushToast({
        title: data.message || (slskd.online ? 'slskd stopped' : 'slskd started'),
        kind: res.ok ? 'success' : 'error',
      });
    } catch {
      pushToast({ title: 'Failed to toggle slskd', kind: 'error' });
    } finally {
      setSlskdBusy(false);
    }
  }

  async function cancelTransfer(username: string, id: string) {
    try {
      const res = await fetch(
        `/api/slskd/transfers/${encodeURIComponent(username)}/${encodeURIComponent(id)}`,
        { method: 'DELETE' }
      );
      if (res.ok) {
        pushToast({ title: 'Transfer cancelled', kind: 'info' });
        refreshTransfers();
      }
    } catch {
      pushToast({ title: 'Failed to cancel transfer', kind: 'error' });
    }
  }

  async function startJob(payload: {
    action: StageId;
    downloadDir: string;
    limit: number;
    dryRun: boolean;
    allowLossy: boolean;
    retryNotFound: boolean;
  }) {
    const res = await fetch('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      pushToast({
        title: err.detail || err.message || 'Failed to start job',
        kind: 'error',
      });
    }
  }

  async function stopJob() {
    await fetch('/api/stop', { method: 'POST' });
  }

  const navItems: Array<{
    id: ViewId;
    label: string;
    icon: typeof LayoutDashboard;
    badge?: string | number;
    badgeLive?: boolean;
  }> = [
    {
      id: 'overview',
      label: 'Overview',
      icon: LayoutDashboard,
      badge: stats?.total ?? 0,
    },
    {
      id: 'transfers',
      label: 'Live Transfers',
      icon: Activity,
      badge: transfers.summary.active,
      badgeLive: transfers.summary.active > 0,
    },
    {
      id: 'runner',
      label: 'Pipeline Runner',
      icon: PlayCircle,
      badge: job?.running ? 'Live' : 'Idle',
      badgeLive: Boolean(job?.running),
    },
    {
      id: 'library',
      label: 'Library Explorer',
      icon: Library,
    },
  ];

  return (
    <div className="flex min-h-screen flex-col md:flex-row">
      {/* Sidebar */}
      <aside className="flex w-full shrink-0 flex-col border-b border-slate-800/80 bg-slate-950/90 p-4 backdrop-blur-xl md:sticky md:top-0 md:h-screen md:w-64 md:border-r md:border-b-0">
        <div className="mb-5 flex items-center gap-3 border-b border-slate-800/80 pb-4">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400 to-emerald-400 text-slate-950 shadow-[0_0_20px_rgba(34,211,238,0.3)]">
            <Disc3 className="h-5 w-5" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-tight text-white">Music_HiRes</div>
            <div className="text-[11px] text-slate-400">Studio Control v2</div>
          </div>
        </div>

        <nav className="flex flex-1 flex-row flex-wrap gap-1.5 md:flex-col">
          {navItems.map(item => {
            const Icon = item.icon;
            const active = view === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setView(item.id)}
                className={`flex items-center justify-between gap-2 rounded-xl border px-3 py-2.5 text-left text-xs font-medium transition md:w-full md:text-[13px] ${
                  active
                    ? 'border-cyan-400/40 bg-cyan-500/10 font-semibold text-cyan-300'
                    : 'border-transparent text-slate-400 hover:bg-white/5 hover:text-slate-100'
                }`}
              >
                <span className="flex items-center gap-2.5">
                  <Icon className="h-4 w-4" />
                  {item.label}
                </span>
                {item.badge !== undefined && (
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10.5px] font-semibold ${
                      item.badgeLive
                        ? 'bg-emerald-500/20 text-emerald-300'
                        : 'bg-slate-800 text-slate-300'
                    }`}
                  >
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="mt-4 hidden border-t border-slate-800/80 pt-3 md:block">
          <a
            href="/walkthrough"
            target="_blank"
            rel="noreferrer"
            className="flex items-center justify-center gap-1.5 rounded-xl border border-slate-800 px-3 py-2 text-xs text-slate-400 transition hover:border-cyan-400/40 hover:text-cyan-300"
          >
            Backend Walkthrough <ExternalLink className="h-3.5 w-3.5" />
          </a>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-[#080c14]/85 px-6 py-3.5 backdrop-blur-xl">
          <div>
            <h2 className="text-base font-bold text-white">{VIEW_META[view].title}</h2>
            <p className="text-xs text-slate-400">{VIEW_META[view].sub}</p>
          </div>

          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1.5 text-xs text-slate-300">
              <Radio
                className={`h-3.5 w-3.5 ${
                  sseState === 'live'
                    ? 'animate-pulse text-emerald-400'
                    : 'text-amber-400'
                }`}
              />
              <span>{sseState === 'live' ? 'SSE Live' : 'Reconnecting...'}</span>
            </div>

            <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1.5 text-xs text-slate-300">
              <span
                className={`h-2 w-2 rounded-full ${
                  job?.running ? 'animate-pulse bg-cyan-400' : 'bg-slate-500'
                }`}
              />
              <span>
                {job?.running
                  ? `Running: ${job.label || job.action}`
                  : 'Job: Idle'}
              </span>
            </div>

            <div className="inline-flex items-center gap-2 rounded-full border border-slate-800 bg-slate-900/80 px-3 py-1.5 text-xs text-slate-300">
              <span
                className={`h-2 w-2 rounded-full ${
                  slskd.online ? 'bg-emerald-400 shadow-[0_0_8px_#10b981]' : 'bg-rose-500'
                }`}
              />
              <span>{slskd.online ? 'slskd: Online' : 'slskd: Offline'}</span>
            </div>

            <button
              disabled={slskdBusy}
              onClick={toggleSlskd}
              className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-1.5 text-xs font-bold transition disabled:opacity-50 ${
                slskd.online
                  ? 'border border-rose-500/40 bg-rose-500/15 text-rose-200 hover:bg-rose-500/30'
                  : 'bg-gradient-to-r from-cyan-400 to-emerald-400 text-slate-950 hover:brightness-110'
              }`}
            >
              <Power className="h-3.5 w-3.5" />
              {slskd.online ? 'Stop slskd' : 'Start slskd'}
            </button>
          </div>
        </header>

        <main className="flex-1 p-6">
          <AnimatePresence mode="wait">
            <motion.div
              key={view}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.16 }}
              className="flex flex-col gap-5"
            >
              {view === 'overview' && (
                <>
                  <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
                    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4">
                      <div className="text-xs text-slate-400">Total Tracks</div>
                      <div className="mt-1 text-3xl font-extrabold text-white">
                        {stats?.total ?? '—'}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4">
                      <div className="text-xs text-slate-400">Hi-Res</div>
                      <div className="mt-1 text-3xl font-extrabold text-emerald-400">
                        {sc['Hi-Res'] ?? 0}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4">
                      <div className="text-xs text-slate-400">Downloaded</div>
                      <div className="mt-1 text-3xl font-extrabold text-cyan-400">
                        {sc['Downloaded'] ?? 0}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4">
                      <div className="text-xs text-slate-400">Pending</div>
                      <div className="mt-1 text-3xl font-extrabold text-amber-400">
                        {sc['Pending'] ?? 0}
                      </div>
                    </div>
                    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4">
                      <div className="text-xs text-slate-400">Not Found</div>
                      <div className="mt-1 text-3xl font-extrabold text-rose-400">
                        {sc['Not Found'] ?? 0}
                      </div>
                    </div>
                  </div>

                  <LibraryCharts stats={stats} />

                  <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5">
                    <div className="mb-3 flex items-center justify-between">
                      <div>
                        <h3 className="text-sm font-semibold text-white">Quick Stage Launch</h3>
                        <p className="text-xs text-slate-400">
                          Jump directly to any stage in the Pipeline Runner
                        </p>
                      </div>
                    </div>
                    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
                      {PIPELINE_STAGES.map(s => (
                        <button
                          key={s.id}
                          onClick={() => {
                            setSelectedStage(s.id);
                            setView('runner');
                          }}
                          className="rounded-xl border border-slate-700/40 bg-slate-950/60 p-3.5 text-left transition hover:border-cyan-400/50 hover:bg-cyan-950/20"
                        >
                          <div className="text-[11px] font-bold text-cyan-400 uppercase">
                            {s.num}
                          </div>
                          <div className="mt-1 text-sm font-semibold text-slate-100">
                            {s.title}
                          </div>
                          <div className="mt-1 line-clamp-2 text-[11.5px] text-slate-400">
                            {s.desc}
                          </div>
                        </button>
                      ))}
                    </div>
                  </div>
                </>
              )}

              {view === 'transfers' && (
                <LiveTransfersView
                  slskd={slskd}
                  transfers={transfers}
                  onRefresh={refreshTransfers}
                  onCancel={cancelTransfer}
                />
              )}

              {view === 'runner' && (
                <PipelineRunnerView
                  selectedStage={selectedStage}
                  onSelectStage={setSelectedStage}
                  job={job}
                  logs={logs}
                  onClearLogs={() => setLogs([])}
                  onStartJob={startJob}
                  onStopJob={stopJob}
                />
              )}

              {view === 'library' && (
                <LibraryExplorerView
                  onToast={pushToast}
                  onStatsChange={refreshStats}
                />
              )}
            </motion.div>
          </AnimatePresence>
        </main>
      </div>

      <ToastStack toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}

export default App;
