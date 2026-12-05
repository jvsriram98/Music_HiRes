import { useCallback, useEffect, useState } from 'react';
import { RefreshCw, Search } from 'lucide-react';
import type { TrackRow } from '../types';

function statusBadge(status: string) {
  const s = status.toLowerCase();
  if (s === 'hi-res') return 'bg-emerald-500/15 text-emerald-400';
  if (s === 'downloaded') return 'bg-cyan-500/15 text-cyan-300';
  if (s === 'not found') return 'bg-rose-500/15 text-rose-400';
  return 'bg-amber-500/15 text-amber-300';
}

export function LibraryExplorerView() {
  const [query, setQuery] = useState('');
  const [status, setStatus] = useState('all');
  const [tracks, setTracks] = useState<TrackRow[]>([]);
  const [loading, setLoading] = useState(false);

  const fetchTracks = useCallback(async () => {
    setLoading(true);
    try {
      const res = await fetch(
        `/api/tracks?status=${encodeURIComponent(status)}&q=${encodeURIComponent(query)}&limit=150`
      );
      if (res.ok) {
        const data = await res.json();
        setTracks(data.tracks || []);
      }
    } finally {
      setLoading(false);
    }
  }, [query, status]);

  useEffect(() => {
    const timer = setTimeout(fetchTracks, 200);
    return () => clearTimeout(timer);
  }, [fetchTracks]);

  return (
    <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-1 flex-wrap items-center gap-2.5">
          <div className="relative min-w-[220px] flex-1 max-w-sm">
            <Search className="pointer-events-none absolute top-2.5 left-3 h-4 w-4 text-slate-400" />
            <input
              value={query}
              onChange={e => setQuery(e.target.value)}
              placeholder="Search artist, song, album..."
              className="w-full rounded-lg border border-slate-700 bg-slate-950 py-2 pr-3 pl-9 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
            />
          </div>

          <select
            value={status}
            onChange={e => setStatus(e.target.value)}
            className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
          >
            <option value="all">All Statuses</option>
            <option value="Hi-Res">Hi-Res</option>
            <option value="Downloaded">Downloaded</option>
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

      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-slate-800 text-[11px] font-semibold tracking-wider text-slate-400 uppercase">
              <th className="px-3 py-2.5">#</th>
              <th className="px-3 py-2.5">Artist</th>
              <th className="px-3 py-2.5">Song</th>
              <th className="px-3 py-2.5">Album</th>
              <th className="px-3 py-2.5">Format</th>
              <th className="px-3 py-2.5">Bitrate / Rate</th>
              <th className="px-3 py-2.5">Status</th>
            </tr>
          </thead>
          <tbody>
            {tracks.length ? (
              tracks.map(t => (
                <tr
                  key={t.row}
                  className="border-b border-slate-800/60 transition hover:bg-slate-800/30"
                >
                  <td className="px-3 py-2.5 text-xs text-slate-500">{t.row}</td>
                  <td className="px-3 py-2.5 font-medium text-slate-100">{t.Artist}</td>
                  <td className="px-3 py-2.5 text-slate-200">{t.Song}</td>
                  <td className="px-3 py-2.5 text-xs text-slate-400">{t.Album}</td>
                  <td className="px-3 py-2.5 text-xs font-semibold text-slate-300">{t.Format}</td>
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
    </div>
  );
}
