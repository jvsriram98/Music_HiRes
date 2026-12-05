import { AnimatePresence, motion } from 'framer-motion';
import { RefreshCw, Trash2, User, Zap } from 'lucide-react';
import type { SlskdStatus, TransfersResponse } from '../types';

interface LiveTransfersViewProps {
  slskd: SlskdStatus;
  transfers: TransfersResponse;
  onRefresh: () => void;
  onCancel: (username: string, id: string) => void;
}

function fmtSpeed(bytesPerSec: number): string {
  if (bytesPerSec >= 1024 * 1024) {
    return `${(bytesPerSec / (1024 * 1024)).toFixed(2)} MB/s`;
  }
  return `${Math.round(bytesPerSec / 1024)} KB/s`;
}

function fmtBytes(bytes: number): string {
  if (!bytes) return '0 MB';
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function Equalizer({ active }: { active: boolean }) {
  const delays = ['0ms', '140ms', '280ms', '90ms', '220ms'];
  return (
    <div className="flex h-5 items-end gap-0.5" title={active ? 'Downloading live' : 'Idle'}>
      {delays.map((delay, i) => (
        <span
          key={i}
          className={`w-1 rounded-full ${
            active ? 'eq-bar bg-cyan-400' : 'h-1.5 bg-slate-600'
          }`}
          style={active ? { height: '100%', animationDelay: delay } : undefined}
        />
      ))}
    </div>
  );
}

export function LiveTransfersView({
  slskd,
  transfers,
  onRefresh,
  onCancel,
}: LiveTransfersViewProps) {
  const sum = transfers.summary;
  const items = transfers.transfers || [];

  return (
    <div className="flex flex-col gap-5">
      {/* KPI strip */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4 backdrop-blur-md">
          <div className="flex items-center justify-between">
            <span className="text-xs text-slate-400">Active Downloads</span>
            <Equalizer active={sum.active > 0} />
          </div>
          <div className="mt-1 text-3xl font-bold text-cyan-400">{sum.active}</div>
        </div>
        <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4 backdrop-blur-md">
          <div className="text-xs text-slate-400">Queued</div>
          <div className="mt-1 text-3xl font-bold text-amber-400">{sum.queued}</div>
        </div>
        <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4 backdrop-blur-md">
          <div className="text-xs text-slate-400">Completed</div>
          <div className="mt-1 text-3xl font-bold text-emerald-400">{sum.completed}</div>
        </div>
        <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-4 backdrop-blur-md">
          <div className="flex items-center gap-1.5 text-xs text-slate-400">
            <Zap className="h-3.5 w-3.5 text-cyan-400" /> Aggregate Speed
          </div>
          <div className="mt-1 text-3xl font-bold text-slate-100">
            {fmtSpeed(sum.totalSpeedBytes)}
          </div>
        </div>
      </div>

      {/* Animated Transfer Cards */}
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
        <div className="mb-4 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">
              Live Soulseek Queue ({items.length})
            </h3>
            <p className="text-xs text-slate-400">
              Real-time peer transfers streamed from slskd
            </p>
          </div>
          <button
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-semibold text-slate-200 transition hover:border-cyan-400/50 hover:text-cyan-300"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>

        {!items.length ? (
          <div className="rounded-xl border border-dashed border-slate-700/60 py-12 text-center text-sm text-slate-400">
            {slskd.online
              ? 'No active or queued Soulseek transfers right now.'
              : 'slskd is offline. Click "Start slskd" in the top bar to connect.'}
          </div>
        ) : (
          <div className="flex flex-col gap-3">
            <AnimatePresence initial={false}>
              {items.map(t => {
                const isActive = t.state.toLowerCase().includes('inprogress');
                const isDone = t.state.toLowerCase().includes('succeeded');
                return (
                  <motion.div
                    key={`${t.username}-${t.id}`}
                    layout
                    initial={{ opacity: 0, y: 10 }}
                    animate={{ opacity: 1, y: 0 }}
                    exit={{ opacity: 0, x: 24 }}
                    transition={{ duration: 0.22 }}
                    className={`rounded-xl border p-3.5 transition ${
                      isActive
                        ? 'border-cyan-500/40 bg-cyan-950/20'
                        : 'border-slate-700/40 bg-slate-950/50'
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <Equalizer active={isActive} />
                          <span
                            className="truncate text-sm font-semibold text-slate-100"
                            title={t.filename}
                          >
                            {t.shortName || t.filename}
                          </span>
                        </div>
                        <div className="mt-1 flex flex-wrap items-center gap-3 text-xs text-slate-400">
                          <span className="inline-flex items-center gap-1">
                            <User className="h-3 w-3" /> {t.username}
                          </span>
                          <span>{fmtBytes(t.bytesTransferred)} / {fmtBytes(t.size)}</span>
                          <span className={isDone ? 'text-emerald-400' : 'text-cyan-300'}>
                            {t.state}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center gap-3">
                        <div className="text-right">
                          <div className="text-sm font-bold text-slate-100">
                            {t.percentComplete}%
                          </div>
                          <div className="text-[11px] text-slate-400">
                            {fmtSpeed(t.averageSpeed)}
                          </div>
                        </div>
                        <button
                          onClick={() => onCancel(t.username, t.id)}
                          title="Cancel / remove transfer"
                          className="rounded-lg border border-rose-500/30 bg-rose-500/10 p-2 text-rose-300 transition hover:bg-rose-500/25 hover:text-white"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </div>

                    <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
                      <motion.div
                        className={`h-full rounded-full ${
                          isDone
                            ? 'bg-emerald-400'
                            : 'bg-gradient-to-r from-cyan-400 to-emerald-400'
                        }`}
                        initial={{ width: 0 }}
                        animate={{ width: `${Math.min(100, Math.max(0, t.percentComplete))}%` }}
                        transition={{ duration: 0.35 }}
                      />
                    </div>
                  </motion.div>
                );
              })}
            </AnimatePresence>
          </div>
        )}
      </div>
    </div>
  );
}
