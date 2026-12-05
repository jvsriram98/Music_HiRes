import { useEffect, useState } from 'react';
import { AnimatePresence, motion } from 'framer-motion';
import {
  Disc3,
  FileAudio,
  FolderOpen,
  Loader2,
  RotateCw,
  Save,
  X,
} from 'lucide-react';
import type { ToastItem, TrackDetail } from '../types';

interface TrackDetailDrawerProps {
  rowNum: number | null;
  onClose: () => void;
  onUpdated: () => void;
  onToast: (t: Omit<ToastItem, 'id'>) => void;
}

export function TrackDetailDrawer({
  rowNum,
  onClose,
  onUpdated,
  onToast,
}: TrackDetailDrawerProps) {
  const [detail, setDetail] = useState<TrackDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [retrying, setRetrying] = useState(false);

  const [artist, setArtist] = useState('');
  const [song, setSong] = useState('');
  const [album, setAlbum] = useState('');

  useEffect(() => {
    if (!rowNum) {
      setDetail(null);
      return;
    }
    let cancelled = false;
    setLoading(true);
    fetch(`/api/tracks/${rowNum}`)
      .then(res => (res.ok ? res.json() : null))
      .then((data: TrackDetail | null) => {
        if (cancelled || !data) return;
        setDetail(data);
        setArtist(data.Artist || '');
        setSong(data.Song || '');
        setAlbum(data.Album || '');
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [rowNum]);

  async function handleSave() {
    if (!rowNum) return;
    setSaving(true);
    try {
      const res = await fetch(`/api/tracks/${rowNum}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ Artist: artist, Song: song, Album: album }),
      });
      if (res.ok) {
        onToast({ title: 'Track metadata saved to CSV', kind: 'success' });
        onUpdated();
      } else {
        onToast({ title: 'Failed to save metadata', kind: 'error' });
      }
    } finally {
      setSaving(false);
    }
  }

  async function handleRetry() {
    if (!rowNum) return;
    setRetrying(true);
    try {
      const res = await fetch(`/api/tracks/${rowNum}/retry`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        onToast({
          title: data.queued ? 'Queued on Soulseek' : 'Track marked Pending',
          subtitle: data.message,
          kind: data.queued ? 'success' : 'info',
        });
        setDetail(prev => (prev ? { ...prev, Status: data.Status || 'Pending' } : prev));
        onUpdated();
      } else {
        onToast({ title: data.detail || 'Retry failed', kind: 'error' });
      }
    } finally {
      setRetrying(false);
    }
  }

  return (
    <AnimatePresence>
      {rowNum !== null && (
        <>
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 z-40 bg-black/60 backdrop-blur-xs"
          />

          <motion.aside
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ type: 'spring', stiffness: 320, damping: 32 }}
            className="fixed top-0 right-0 z-50 flex h-full w-full max-w-md flex-col border-l border-slate-700/60 bg-[#0b1019] p-6 shadow-2xl"
          >
            <div className="flex items-center justify-between border-b border-slate-800 pb-4">
              <div className="flex items-center gap-2.5">
                <Disc3 className="h-5 w-5 text-cyan-400" />
                <div>
                  <h3 className="text-sm font-bold text-white">Track Inspector</h3>
                  <p className="text-[11px] text-slate-400">CSV Row #{rowNum}</p>
                </div>
              </div>
              <button
                onClick={onClose}
                className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-800 hover:text-white"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            {loading || !detail ? (
              <div className="flex flex-1 items-center justify-center text-sm text-slate-400">
                <Loader2 className="mr-2 h-4 w-4 animate-spin" /> Loading track details...
              </div>
            ) : (
              <div className="mt-5 flex flex-1 flex-col gap-5 overflow-y-auto pr-1">
                {/* Audio Specs Card */}
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="mb-2 flex items-center justify-between">
                    <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-300">
                      <FileAudio className="h-3.5 w-3.5 text-cyan-400" /> Audio Specs
                    </span>
                    <span className="rounded-full bg-cyan-500/15 px-2.5 py-0.5 text-[11px] font-semibold text-cyan-300">
                      {detail.Status}
                    </span>
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-xs">
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      <div className="text-[10px] text-slate-500">Format</div>
                      <div className="font-semibold text-slate-100">{detail.Format || '—'}</div>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      <div className="text-[10px] text-slate-500">Bitrate</div>
                      <div className="font-semibold text-slate-100">{detail.Bitrate || '—'}</div>
                    </div>
                    <div className="rounded-lg bg-slate-950/70 p-2">
                      <div className="text-[10px] text-slate-500">Sample Rate</div>
                      <div className="font-semibold text-slate-100">
                        {detail['Sample Rate'] || '—'}
                      </div>
                    </div>
                  </div>
                </div>

                {/* Local Audio Preview Player */}
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-300">
                    <FolderOpen className="h-3.5 w-3.5 text-emerald-400" /> Local File & Preview
                  </div>
                  {detail.hasAudio ? (
                    <>
                      <div className="mb-2.5 truncate text-[11px] text-slate-400" title={detail.localFile || ''}>
                        {detail.localFile}
                      </div>
                      <audio
                        key={detail.row}
                        controls
                        preload="none"
                        src={`/api/tracks/${detail.row}/audio`}
                        className="w-full"
                      />
                    </>
                  ) : (
                    <div className="text-xs text-slate-500">
                      No matching local audio file found in Songs/ or Music/.
                    </div>
                  )}
                </div>

                {/* Inline Metadata Editor */}
                <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                  <div className="mb-3 text-xs font-semibold text-slate-300">
                    Edit Metadata (extracted_songs.csv)
                  </div>
                  <div className="space-y-2.5">
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Artist</label>
                      <input
                        value={artist}
                        onChange={e => setArtist(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Song</label>
                      <input
                        value={song}
                        onChange={e => setSong(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="mb-1 block text-[11px] text-slate-400">Album</label>
                      <input
                        value={album}
                        onChange={e => setAlbum(e.target.value)}
                        className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-1.5 text-sm text-slate-100 focus:border-cyan-400 focus:outline-none"
                      />
                    </div>
                  </div>
                  <button
                    disabled={saving}
                    onClick={handleSave}
                    className="mt-3.5 inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-cyan-500/20 px-3 py-2 text-xs font-semibold text-cyan-300 transition hover:bg-cyan-500/30 disabled:opacity-50"
                  >
                    {saving ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
                    Save Metadata
                  </button>
                </div>

                {/* Single-Track Soulseek Retry */}
                <button
                  disabled={retrying}
                  onClick={handleRetry}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-cyan-400 to-emerald-400 px-4 py-2.5 text-xs font-bold text-slate-950 transition hover:brightness-110 disabled:opacity-50"
                >
                  {retrying ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <RotateCw className="h-4 w-4" />
                  )}
                  Search & Queue on Soulseek Now
                </button>
              </div>
            )}
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  );
}
