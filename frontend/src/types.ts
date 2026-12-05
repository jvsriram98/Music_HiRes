export type ViewId = 'overview' | 'transfers' | 'runner' | 'library';

export type StageId =
  | 'music_csv'
  | 'clean_metadata'
  | 'slskd'
  | 'hybrid'
  | 'sync_status';

export interface LibraryStats {
  total: number;
  statusCounts: Record<string, number>;
  formatCounts: Record<string, number>;
}

export interface JobProgress {
  current: number;
  total: number;
  pct: number;
  detail: string;
}

export interface LogEntry {
  seq: number;
  text: string;
}

export interface JobSnapshot {
  running: boolean;
  action: string | null;
  label: string | null;
  started_at: number | null;
  exit_code: number | null;
  progress: JobProgress;
  logs: string[];
  newLogs?: LogEntry[];
  logSeq: number;
  version: number;
}

export interface SlskdStatus {
  online: boolean;
  url: string;
  managed?: boolean;
}

export interface SlskdTransfer {
  id: string;
  username: string;
  filename: string;
  shortName: string;
  size: number;
  bytesTransferred: number;
  percentComplete: number;
  averageSpeed: number;
  state: string;
  remainingTime?: string | null;
}

export interface TransfersSummary {
  total: number;
  active: number;
  queued: number;
  completed: number;
  errored: number;
  totalSpeedBytes: number;
}

export interface TransfersResponse {
  online: boolean;
  error?: string;
  summary: TransfersSummary;
  transfers: SlskdTransfer[];
}

export interface TrackRow {
  row: number;
  Artist: string;
  Song: string;
  Album: string;
  Format: string;
  Bitrate: string;
  'Sample Rate': string;
  Status: string;
}

export interface TracksPageResponse {
  tracks: TrackRow[];
  total: number;
  page: number;
  pageSize: number;
  totalPages: number;
  formats: string[];
}

export interface TrackDetail extends TrackRow {
  localFile: string | null;
  hasAudio: boolean;
}

export interface ToastItem {
  id: string;
  title: string;
  subtitle?: string;
  kind: 'success' | 'info' | 'error';
}
