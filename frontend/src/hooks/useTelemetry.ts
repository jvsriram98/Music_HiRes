import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  JobSnapshot,
  LibraryStats,
  SlskdStatus,
  ToastItem,
  TransfersResponse,
} from '../types';

const DEFAULT_TRANSFERS: TransfersResponse = {
  online: false,
  summary: {
    total: 0,
    active: 0,
    queued: 0,
    completed: 0,
    errored: 0,
    totalSpeedBytes: 0,
  },
  transfers: [],
};

export function useTelemetry() {
  const [sseState, setSseState] = useState<'connecting' | 'live' | 'reconnecting'>('connecting');
  const [stats, setStats] = useState<LibraryStats | null>(null);
  const [job, setJob] = useState<JobSnapshot | null>(null);
  const [logs, setLogs] = useState<string[]>([]);
  const [slskd, setSlskd] = useState<SlskdStatus>({ online: false, url: 'http://localhost:5030' });
  const [transfers, setTransfers] = useState<TransfersResponse>(DEFAULT_TRANSFERS);
  const [toasts, setToasts] = useState<ToastItem[]>([]);

  const lastSeqRef = useRef(0);
  const prevCompletedCountRef = useRef<number | null>(null);
  const prevRunningRef = useRef<boolean>(false);

  const pushToast = useCallback((toast: Omit<ToastItem, 'id'>) => {
    const id = `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    setToasts(prev => [...prev.slice(-3), { ...toast, id }]);
    setTimeout(() => {
      setToasts(prev => prev.filter(t => t.id !== id));
    }, 4500);
  }, []);

  const dismissToast = useCallback((id: string) => {
    setToasts(prev => prev.filter(t => t.id !== id));
  }, []);

  const refreshStats = useCallback(async () => {
    try {
      const res = await fetch('/api/stats');
      if (res.ok) setStats(await res.json());
    } catch {
      /* ignore transient fetch errors */
    }
  }, []);

  const refreshTransfers = useCallback(async () => {
    try {
      const res = await fetch('/api/slskd/transfers');
      if (res.ok) {
        const data: TransfersResponse = await res.json();
        setTransfers(data);
        setSlskd(prev => ({ ...prev, online: data.online }));
      }
    } catch {
      /* ignore */
    }
  }, []);

  useEffect(() => {
    refreshStats();
  }, [refreshStats]);

  useEffect(() => {
    const es = new EventSource(`/api/stream?after=${lastSeqRef.current}`);

    const handleTransfers = (s: SlskdStatus, t: TransfersResponse) => {
      setSlskd(s);
      setTransfers(t);
      const completed = t?.summary?.completed ?? 0;
      if (
        prevCompletedCountRef.current !== null &&
        completed > prevCompletedCountRef.current
      ) {
        const diff = completed - prevCompletedCountRef.current;
        pushToast({
          title: `${diff} Soulseek download${diff > 1 ? 's' : ''} completed`,
          subtitle: 'Ready in Songs/ — run Scan & Sync to update CSV',
          kind: 'success',
        });
        refreshStats();
      }
      prevCompletedCountRef.current = completed;
    };

    const handleJob = (nextJob: JobSnapshot, replaceLogs: boolean) => {
      setJob(nextJob);
      if (replaceLogs) {
        setLogs(nextJob.logs || []);
      } else if (nextJob.newLogs && nextJob.newLogs.length) {
        setLogs(prev => [...prev, ...nextJob.newLogs!.map(l => l.text)].slice(-400));
      }
      if (typeof nextJob.logSeq === 'number') {
        lastSeqRef.current = nextJob.logSeq;
      }
      if (prevRunningRef.current && !nextJob.running && nextJob.exit_code !== null) {
        pushToast({
          title: nextJob.exit_code === 0 ? `${nextJob.label || 'Job'} finished` : `${nextJob.label || 'Job'} exited (${nextJob.exit_code})`,
          kind: nextJob.exit_code === 0 ? 'success' : 'error',
        });
        refreshStats();
      }
      prevRunningRef.current = Boolean(nextJob.running);
    };

    es.addEventListener('open', () => setSseState('live'));
    es.addEventListener('snapshot', e => {
      const d = JSON.parse((e as MessageEvent).data);
      setSseState('live');
      if (d.job) handleJob(d.job, lastSeqRef.current === 0);
      if (d.slskd && d.transfers) handleTransfers(d.slskd, d.transfers);
    });
    es.addEventListener('job', e => {
      const nextJob: JobSnapshot = JSON.parse((e as MessageEvent).data);
      handleJob(nextJob, false);
    });
    es.addEventListener('transfers', e => {
      const d = JSON.parse((e as MessageEvent).data);
      if (d.slskd && d.transfers) handleTransfers(d.slskd, d.transfers);
    });
    es.onerror = () => setSseState('reconnecting');

    return () => es.close();
  }, [pushToast, refreshStats]);

  return {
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
  };
}
