import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

/** 毫秒 → "m:ss.s" 显示 */
export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  const total = ms / 1000
  const minutes = Math.floor(total / 60)
  const seconds = total - minutes * 60
  return minutes > 0 ? `${minutes}:${seconds.toFixed(1).padStart(4, '0')}` : `${seconds.toFixed(1)}s`
}

/** ISO 时间 → 本地短格式 */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleString(undefined, {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  })
}

/** 截短 ID 显示 */
export function shortId(id: string | null | undefined, length = 8): string {
  if (!id) return '—'
  return id.length > length ? `${id.slice(0, length)}…` : id
}