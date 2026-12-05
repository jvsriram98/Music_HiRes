import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Copy, Play, Square, Terminal, Trash2 } from 'lucide-react';
import type { JobSnapshot, StageId } from '../types';

export interface StageDef {
  id: StageId;
  num: string;
  title: string;
  desc: string;
  opts: Array<'limit' | 'dryRun' | 'allowLossy' | 'retryNotFound'>;
}

export const PIPELINE_STAGES: StageDef[] = [
  {
    id: 'music_csv',
    num: 'Stage 1',
    title: 'Scan & Merge CSV',
    desc: 'Scan music directories and merge updated formats/bitrates into extracted_songs.csv.',
    opts: [],
  },
  {
    id: 'clean_metadata',
    num: 'Stage 2',
    title: 'Clean Metadata',
    desc: 'Normalize tags and enrich missing artist/album info via iTunes Search API.',
    opts: ['limit', 'dryRun'],
  },
  {
    id: 'slskd',
    num: 'Stage 3',
    title: 'Soulseek Primary',
    desc: 'Search Soulseek peers via slskd and download lossless FLAC/Hi-Res upgrades.',
    opts: ['limit', 'dryRun', 'allowLossy', 'retryNotFound'],
  },
  {
    id: 'hybrid',
    num: 'Stage 4',
    title: 'Telegram Fallback',
    desc: 'Search Telegram channels/bots for tracks still missing after Soulseek.',
    opts: ['limit', 'dryRun', 'retryNotFound'],
  },
  {
    id: 'sync_status',
    num: 'Stage 5',
    title: 'Sync CSV Status',
    desc: 'Reconcile extracted_songs.csv Status column against local Songs/ files.',
    opts: [],
  },
];

interface PipelineRunnerViewProps {
  selectedStage: StageId;
  onSelectStage: (id: StageId) => void;
  job: JobSnapshot | null;
  logs: string[];
  onClearLogs: () => void;
  onStartJob: (payload: {
    action: StageId;
    downloadDir: string;
    limit: number;
    dryRun: boolean;
    allowLossy: boolean;
    retryNotFound: boolean;
  }) => void;
  onStopJob: () => void;
}

export function PipelineRunnerView({
  selectedStage,
  onSelectStage,
  job,
  logs,
  onClearLogs,
  onStartJob,
  onStopJob,
}: PipelineRunnerViewProps) {
  const [downloadDir, setDownloadDir] = useState('Songs');
  const [limit, setLimit] = useState(0);
  const [dryRun, setDryRun] = useState(false);
  const [allowLossy, setAllowLossy] = useState(false);
  const [retryNotFound, setRetryNotFound] = useState(false);
  const [autoScroll, setAutoScroll] = useState(true);

  const consoleRef = useRef<HTMLDivElement>(null);
  const stage = PIPELINE_STAGES.find(s => s.id === selectedStage) || PIPELINE_STAGES[2];
  const running = Boolean(job?.running);
  const pct = Math.max(0, Math.min(100, Number(job?.progress?.pct) || 0));

  const ringRadius = 22;
  const ringCirc = 2 * Math.PI * ringRadius;
  const ringOffset = ringCirc - (pct / 100) * ringCirc;

  useEffect(() => {
    if (autoScroll && consoleRef.current) {
      consoleRef.current.scrollTop = consoleRef.current.scrollHeight;
    }
  }, [logs, autoScroll]);

  return (
    <div className="flex flex-col gap-5">
      {/* Animated 5-Stage Pipeline Stepper */}
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4 backdrop-blur-md">
        <div className="mb-3 text-xs text-slate-400">
          Select a pipeline stage to configure and run:
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-5">
          {PIPELINE_STAGES.map(s => {
            const isSelected = s.id === selectedStage;
            const isRunningStage = running && job?.action === s.id;
            return (
              <button
                key={s.id}
                onClick={() => onSelectStage(s.id)}
                className={`relative overflow-hidden rounded-xl border p-3.5 text-left transition ${
                  isSelected
                    ? 'border-cyan-400/70 bg-cyan-950/30 shadow-[0_0_24px_rgba(34,211,238,0.14)]'
                    : 'border-slate-700/40 bg-slate-950/50 hover:border-slate-600'
                }`}
              >
                {isSelected && (
                  <motion.div
                    layoutId="activeStageGlow"
                    className="pointer-events-none absolute inset-0 rounded-xl ring-1 ring-cyan-400/40"
                    transition={{ type: 'spring', stiffness: 360, damping: 30 }}
                  />
                )}
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-bold tracking-wider text-cyan-400 uppercase">
                    {s.num}
                  </span>
                  {isRunningStage && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-500/20 px-2 py-0.5 text-[10px] font-semibold text-emerald-300">
                      <span className="h-1.5 w-1.5 animate-ping rounded-full bg-emerald-400" />
                      Live
                    </span>
                  )}
                </div>
                <div className="mt-1 text-sm font-semibold text-slate-100">{s.title}</div>
                <div className="mt-1 line-clamp-2 text-[11.5px] text-slate-400">{s.desc}</div>
              </button>
            );
          })}
        </div>
      </div>

      {/* Config + Live Progress Ring & SSE Console */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md lg:col-span-4">
          <h3 className="text-base font-semibold text-slate-100">
            {stage.num}: {stage.title}
          </h3>
          <p className="mt-1 mb-4 text-xs text-slate-400">{stage.desc}</p>

          <div className="space-y-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">
                Download / Music Directory
              </label>
              <input
                value={downloadDir}
                onChange={e => setDownloadDir(e.target.value)}
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
              />
            </div>

            {stage.opts.includes('limit') && (
              <div>
                <label className="mb-1 block text-xs text-slate-400">
                  Track Limit (0 = all pending)
                </label>
                <input
                  type="number"
                  min={0}
                  value={limit}
                  onChange={e => setLimit(Number(e.target.value) || 0)}
                  className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
                />
              </div>
            )}

            {stage.opts.includes('dryRun') && (
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
                <input
                  type="checkbox"
                  checked={dryRun}
                  onChange={e => setDryRun(e.target.checked)}
                  className="accent-cyan-400"
                />
                Dry Run (preview only, no writes)
              </label>
            )}

            {stage.opts.includes('allowLossy') && (
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
                <input
                  type="checkbox"
                  checked={allowLossy}
                  onChange={e => setAllowLossy(e.target.checked)}
                  className="accent-cyan-400"
                />
                Allow Lossy Fallback (320kbps MP3/M4A)
              </label>
            )}

            {stage.opts.includes('retryNotFound') && (
              <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-200">
                <input
                  type="checkbox"
                  checked={retryNotFound}
                  onChange={e => setRetryNotFound(e.target.checked)}
                  className="accent-cyan-400"
                />
                Retry Not Found Tracks
              </label>
            )}
          </div>

          <div className="mt-5 flex gap-2.5">
            <button
              disabled={running}
              onClick={() =>
                onStartJob({
                  action: stage.id,
                  downloadDir: downloadDir.trim() || 'Songs',
                  limit,
                  dryRun,
                  allowLossy,
                  retryNotFound,
                })
              }
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-xs font-bold text-slate-950 transition hover:brightness-110 disabled:cursor-not-allowed disabled:opacity-45"
            >
              <Play className="h-3.5 w-3.5 fill-current" /> Run Stage
            </button>
            <button
              disabled={!running}
              onClick={onStopJob}
              className="inline-flex items-center gap-1.5 rounded-xl border border-rose-500/40 bg-rose-500/15 px-4 py-2.5 text-xs font-semibold text-rose-200 transition hover:bg-rose-500/30 disabled:cursor-not-allowed disabled:opacity-40"
            >
              <Square className="h-3.5 w-3.5 fill-current" /> Stop
            </button>
          </div>
        </div>

        <div className="flex flex-col gap-3 rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md lg:col-span-8">
          {/* Live Progress Ring + Bar */}
          <div className="flex items-center gap-4 rounded-xl border border-slate-700/50 bg-slate-950/70 p-3.5">
            <div className="relative flex h-14 w-14 shrink-0 items-center justify-center">
              <svg className="h-14 w-14 -rotate-90" viewBox="0 0 56 56">
                <circle
                  cx="28"
                  cy="28"
                  r={ringRadius}
                  fill="none"
                  stroke="rgba(148,163,184,0.16)"
                  strokeWidth="5"
                />
                <motion.circle
                  cx="28"
                  cy="28"
                  r={ringRadius}
                  fill="none"
                  stroke="#22d3ee"
                  strokeWidth="5"
                  strokeLinecap="round"
                  strokeDasharray={ringCirc}
                  animate={{ strokeDashoffset: ringOffset }}
                  transition={{ duration: 0.3 }}
                />
              </svg>
              <span className="absolute text-xs font-bold text-slate-100">{pct}%</span>
            </div>

            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between text-xs">
                <span className="font-semibold text-slate-100">
                  {job?.label || 'Ready'}
                </span>
                <span className="text-slate-400">
                  {job?.progress?.total ? `${job.progress.current} / ${job.progress.total}` : ''}
                </span>
              </div>
              <div className="mt-2 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                <motion.div
                  className="h-full rounded-full bg-gradient-to-r from-cyan-400 to-emerald-400"
                  animate={{ width: `${pct}%` }}
                  transition={{ duration: 0.25 }}
                />
              </div>
              <div className="mt-1.5 truncate text-[11.5px] text-slate-400">
                {job?.progress?.detail || (running ? 'Working...' : 'Idle')}
              </div>
            </div>
          </div>

          {/* SSE Console */}
          <div className="flex h-80 flex-col overflow-hidden rounded-xl border border-slate-700/50 bg-[#05080e]">
            <div className="flex items-center justify-between border-b border-slate-800 px-3.5 py-2 text-xs text-slate-400">
              <span className="inline-flex items-center gap-1.5 font-medium text-slate-300">
                <Terminal className="h-3.5 w-3.5 text-cyan-400" /> Live SSE Console
              </span>
              <div className="flex items-center gap-2.5">
                <label className="flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={autoScroll}
                    onChange={e => setAutoScroll(e.target.checked)}
                    className="accent-cyan-400"
                  />
                  Auto-scroll
                </label>
                <button
                  onClick={() => navigator.clipboard.writeText(logs.join('\n'))}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-0.5 hover:border-cyan-400/50 hover:text-cyan-300"
                >
                  <Copy className="h-3 w-3" /> Copy
                </button>
                <button
                  onClick={onClearLogs}
                  className="inline-flex items-center gap-1 rounded border border-slate-700 px-2 py-0.5 hover:border-rose-400/50 hover:text-rose-300"
                >
                  <Trash2 className="h-3 w-3" /> Clear
                </button>
              </div>
            </div>
            <div
              ref={consoleRef}
              className="flex-1 overflow-y-auto p-3 font-mono text-xs leading-relaxed"
            >
              {logs.length ? (
                logs.map((line, idx) => {
                  let cls = 'text-slate-300';
                  if (line.startsWith('$ ')) cls = 'text-cyan-400';
                  else if (line.startsWith('[DONE]')) cls = 'text-emerald-400';
                  else if (line.includes('ERROR') || line.startsWith('[STOP]')) cls = 'text-rose-400';
                  return (
                    <div key={idx} className={`whitespace-pre-wrap break-words ${cls}`}>
                      {line}
                    </div>
                  );
                })
              ) : (
                <div className="text-slate-600">Waiting for pipeline output...</div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
