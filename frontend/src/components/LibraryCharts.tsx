import { motion } from 'framer-motion';
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { LibraryStats } from '../types';

const STATUS_COLORS: Record<string, string> = {
  'Hi-Res': '#10b981',
  Downloaded: '#22d3ee',
  Pending: '#f59e0b',
  'Not Found': '#f43f5e',
  Queued: '#a78bfa',
};

interface LibraryChartsProps {
  stats: LibraryStats | null;
}

export function LibraryCharts({ stats }: LibraryChartsProps) {
  const total = stats?.total || 0;
  const sc = stats?.statusCounts || {};
  const fc = stats?.formatCounts || {};

  const statusData = Object.entries(sc).map(([name, value]) => ({
    name,
    value,
    color: STATUS_COLORS[name] || '#64748b',
  }));

  const formatData = Object.entries(fc).map(([name, count]) => ({
    name,
    count,
  }));

  const losslessCount = (sc['Hi-Res'] || 0) + (sc['Downloaded'] || 0);
  const ratioPct = total > 0 ? Math.round((losslessCount / total) * 100) : 0;
  const radius = 54;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (ratioPct / 100) * circumference;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      {/* Hi-Res Lossless Ratio Gauge */}
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
        <div className="mb-3 flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-100">Lossless Coverage</h3>
            <p className="text-xs text-slate-400">Hi-Res + Downloaded vs Total</p>
          </div>
          <span className="rounded-full bg-emerald-500/15 px-2.5 py-0.5 text-xs font-semibold text-emerald-400">
            {losslessCount} / {total}
          </span>
        </div>

        <div className="flex h-52 flex-col items-center justify-center">
          <div className="relative flex items-center justify-center">
            <svg className="h-36 w-36 -rotate-90" viewBox="0 0 132 132">
              <circle
                cx="66"
                cy="66"
                r={radius}
                fill="none"
                stroke="rgba(148,163,184,0.14)"
                strokeWidth="12"
              />
              <motion.circle
                cx="66"
                cy="66"
                r={radius}
                fill="none"
                stroke="url(#hiresGrad)"
                strokeWidth="12"
                strokeLinecap="round"
                strokeDasharray={circumference}
                initial={{ strokeDashoffset: circumference }}
                animate={{ strokeDashoffset }}
                transition={{ duration: 0.9, ease: 'easeOut' }}
              />
              <defs>
                <linearGradient id="hiresGrad" x1="0%" y1="0%" x2="100%" y2="0%">
                  <stop offset="0%" stopColor="#22d3ee" />
                  <stop offset="100%" stopColor="#10b981" />
                </linearGradient>
              </defs>
            </svg>
            <div className="absolute text-center">
              <div className="text-3xl font-extrabold tracking-tight text-white">
                {ratioPct}%
              </div>
              <div className="text-[11px] font-medium text-slate-400">Lossless</div>
            </div>
          </div>
        </div>
      </div>

      {/* Status Breakdown Donut */}
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
        <div className="mb-2">
          <h3 className="text-sm font-semibold text-slate-100">Status Distribution</h3>
          <p className="text-xs text-slate-400">Live breakdown from extracted_songs.csv</p>
        </div>
        <div className="h-52 w-full">
          {statusData.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={statusData}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={48}
                  outerRadius={76}
                  paddingAngle={3}
                  stroke="none"
                >
                  {statusData.map(entry => (
                    <Cell key={entry.name} fill={entry.color} />
                  ))}
                </Pie>
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0b1019',
                    borderColor: 'rgba(148,163,184,0.25)',
                    borderRadius: '10px',
                    fontSize: '12px',
                    color: '#f1f5f9',
                  }}
                />
              </PieChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              No status data yet
            </div>
          )}
        </div>
        <div className="flex flex-wrap justify-center gap-3 text-xs">
          {statusData.map(item => (
            <div key={item.name} className="flex items-center gap-1.5 text-slate-300">
              <span
                className="h-2.5 w-2.5 rounded-full"
                style={{ backgroundColor: item.color }}
              />
              <span>{item.name}</span>
              <span className="font-semibold text-slate-100">({item.value})</span>
            </div>
          ))}
        </div>
      </div>

      {/* Format Breakdown Bar Chart */}
      <div className="rounded-2xl border border-slate-700/40 bg-slate-900/70 p-5 backdrop-blur-md">
        <div className="mb-2">
          <h3 className="text-sm font-semibold text-slate-100">Top Audio Formats</h3>
          <p className="text-xs text-slate-400">Tracks per codec in library</p>
        </div>
        <div className="h-56 w-full">
          {formatData.length ? (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={formatData} margin={{ top: 10, right: 8, left: -18, bottom: 0 }}>
                <XAxis
                  dataKey="name"
                  tick={{ fill: '#94a3b8', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <YAxis
                  tick={{ fill: '#64748b', fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                />
                <Tooltip
                  cursor={{ fill: 'rgba(34,211,238,0.08)' }}
                  contentStyle={{
                    backgroundColor: '#0b1019',
                    borderColor: 'rgba(148,163,184,0.25)',
                    borderRadius: '10px',
                    fontSize: '12px',
                    color: '#f1f5f9',
                  }}
                />
                <Bar dataKey="count" fill="#22d3ee" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          ) : (
            <div className="flex h-full items-center justify-center text-xs text-slate-500">
              No format data yet
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
