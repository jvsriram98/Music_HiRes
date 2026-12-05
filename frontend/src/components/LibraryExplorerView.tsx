import { useCallback, useEffect, useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  ChevronLeft,
  ChevronRight,
  RefreshCw,
  Search,
} from 'lucide-react';
import type { ToastItem, TrackRow, TracksPageResponse } from '../types';
import { TrackDetailDrawer } from './TrackDetailDrawer';

function statusBadge(status: string) {
  const s = status.toLowerCase();
  if (s === 'hi-res') return 'bg-emerald-500/15 text-emerald-400';
  if (s === 'downloaded') return 'bg-cyan-500/15 text-cyan-300';
  if (s === 'not found') return 'bg-rose-500/15 text-rose-400';
  return 'bg-amber-500/15 text-amber-300';
}

interface LibraryExplorerViewProps {
  onToast: (t: Omit<ToastItem, 'id'>) => void;
  onStatsChange: () => void;
}

export function LibraryExplorerView({
  onToast,
  onStatsChange,
}: LibraryExplorerViewProps) {
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [fmt, setFmt] = useState('ALL');
  const [sortBy, setSortBy] = useState('row');
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc');
  const [page, setPage] = useState(1);
  const [pageSize] = useState(50);

  const [tracks, setTracks] = useState<TrackRow[]>([]);
  const [formats, setFormats] = useState<string[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [loading, setLoading] = useState(false);
  const [selectedRow, setSelectedRow] = useState<number | null>(null);

  const fetchTracks = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({
        status,
        fmt,
        q: query,
        sort_by: sortBy,
        sort_dir: sortDir,
        page: String(page),
        page_size: String(pageSize),
      });
      const res = await fetch(`/api/tracks?${params.toString()}`);
      if (res.ok) {
        const data: TracksPageResponse = await res.json();
        setTracks(data.tracks || []);
        setFormats(data.formats || []);
        setTotal(data.total || 0);
        setTotalPages(data.totalPages || 1);
      }
    } finally {
      setLoading(false);
    }
  }, [fmt, page, pageSize, query, sortBy, sortDir, status]);

  useEffect(() => {
    const timer = setTimeout(fetchTracks, 180);
    return () => clearTimeout(timer);
  }, [fetchTracks]);

  function toggleSort(col: string) {
    setPage(1);
    if (sortBy === col) {
      setSortDir(prev => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(col);
      setSortDir('asc');
    }
  }

  function SortIcon({ col }: { col: string }) {
    if (sortBy !== col) return null;
    return sortDir === 'asc' ? (
      <ArrowUp className="ml-1 inline h-3 w-3 text-cyan-400" />
    ) : (
      <ArrowDown className="ml-1 inline h-3 w-3 text-cyan-400" />
    );
  }

  return (
    <>
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-1 flex-wrap items-center gap-2.5">
            <div className="relative min-w-[220px] flex-1 max-w-sm">
              <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
              <input
                value={query}
                onChange={e => {
                  setPage(1);
                  setQuery(e.target.value);
                }}
                placeholder="Search artist, song, album..."
                className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pr-3 pl-9 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
              />
            </div>

            <select
              value={status}
              onChange={e => {
                setPage(1);
                setStatus(e.target.value);
              }}
              className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
            >
              <option value="all">All Statuses</option>
              <option value="Hi-Res">Hi-Res</option>
              <option value="Downloaded">Downloaded</option>
              <option value="Queued">Queued</option>
              <option value="Pending">Pending</option>
              <option value="Not Found">Not Found</option>
            </select>
          </div>

          <button
            onClick={fetchTracks}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-semibold text-slate-200 transition hover:border-cyan-400/50 hover:text-cyan-300"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} /> Refresh
          </button>
        </div>

        {/* Format Filter Chips */}
        <div className="mb-4 flex flex-wrap items-center gap-1.5">
          {['ALL', ...formats].map(f => (
            <button
              key={f}
              onClick={() => {
                setPage(1);
                setFmt(f);
              }}
              className={`rounded-full px-2.5 py-1 text-[11px] font-semibold transition ${
                fmt === f
                  ? 'bg-cyan-400 text-slate-950'
                  : 'border border-slate-700/70 bg-slate-950/60 text-slate-300 hover:border-cyan-400/40'
              }`}
            >
              {f === 'ALL' ? 'All Formats' : f}
            </button>
          ))}
        </div>

        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-slate-800 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
                {[
                  ['row', '#'],
                  ['Artist', 'Artist'],
                  ['Song', 'Song'],
                  ['Album', 'Album'],
                  ['Format', 'Format'],
                ].map(([col, label]) => (
                  <th
                    key={col}
                    onClick={() => toggleSort(col)}
                    className="cursor-pointer px-3 py-2.5 select-none hover:text-cyan-300"
                  >
                    {label}
                    <SortIcon col={col} />
                  </th>
                ))}
                <th className="px-3 py-2.5">Bitrate / Rate</th>
                <th
                  onClick={() => toggleSort('Status')}
                  className="cursor-pointer px-3 py-2.5 select-none hover:text-cyan-300"
                >
                  Status
                  <SortIcon col="Status" />
                </th>
              </tr>
            </thead>
            <tbody>
              {tracks.length ? (
                tracks.map(t => (
                  <tr
                    key={t.row}
                    onClick={() => setSelectedRow(t.row)}
                    className="cursor-pointer border-b border-slate-800/60 transition hover:bg-cyan-950/20"
                  >
                    <td className="px-3 py-2.5 text-xs text-slate-500">{t.row}</td>
                    <td className="px-3 py-2.5 font-medium text-slate-100">{t.Artist}</td>
                    <td className="px-3 py-2.5 text-slate-200">{t.Song}</td>
                    <td className="px-3 py-2.5 text-xs text-slate-400">{t.Album}</td>
                    <td className="px-3 py-2.5 text-xs font-semibold text-slate-300">
                      {t.Format}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-slate-400">
                      {t.Bitrate} {t['Sample Rate']}
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${statusBadge(
                          t.Status
                        )}`}
                      >
                        {t.Status}
                      </span>
                    </td>
                  </tr>
                ))
              ) : (
                <tr>
                  <td colSpan={7} className="px-3 py-8 text-center text-sm text-slate-500">
                    {loading ? 'Loading tracks...' : 'No matching tracks found.'}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>

        {/* Pagination Footer */}
        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-3 text-xs text-slate-400">
          <span>
            Showing page <strong className="text-slate-200">{page}</strong> of{' '}
            <strong className="text-slate-200">{totalPages}</strong> ({total} matching tracks)
          </span>
          <div className="flex items-center gap-2">
            <button
              disabled={page <= 1}
              onClick={() => setPage(p => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-semibold text-slate-200 hover:border-cyan-400/50 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" /> Prev
            </button>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage(p => Math.min(totalPages, p + 1))}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 font-semibold text-slate-200 hover:border-cyan-400/50 disabled:opacity-40"
            >
              Next <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>
      </div>

      <TrackDetailDrawer
        rowNum={selectedRow}
        onClose={() => setSelectedRow(null)}
        onUpdated={() => {
          fetchTracks();
          onStatsChange();
        }}
        onToast={onToast}
      />
    </>
  );
}
