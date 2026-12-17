import type { ReactNode } from 'react'
import { InboxIcon } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'

/** 任务/渲染/发布等状态的统一徽章 */
const STATUS_META: Record<string, { label: string; className: string; dot: string }> = {
  queued: { label: '排队中', className: 'bg-slate-100 text-slate-700', dot: 'bg-slate-400' },
  running: { label: '运行中', className: 'bg-blue-50 text-blue-700', dot: 'bg-blue-500' },
  waiting_external: { label: '等待外部服务', className: 'bg-amber-50 text-amber-700', dot: 'bg-amber-500' },
  succeeded: { label: '成功', className: 'bg-emerald-50 text-emerald-700', dot: 'bg-emerald-500' },
  failed: { label: '失败', className: 'bg-red-50 text-red-700', dot: 'bg-red-500' },
  cancelled: { label: '已取消', className: 'bg-slate-100 text-slate-500', dot: 'bg-slate-400' },
  needs_attention: { label: '需人工核实', className: 'bg-orange-50 text-orange-700', dot: 'bg-orange-500' },
  draft: { label: '草案', className: 'bg-amber-50 text-amber-700', dot: 'bg-amber-500' },
  confirmed: { label: '已确认', className: 'bg-emerald-50 text-emerald-700', dot: 'bg-emerald-500' },
  partial: { label: '部分成功', className: 'bg-amber-50 text-amber-700', dot: 'bg-amber-500' },
}

const ACTIVE_STATUSES = new Set(['queued', 'running', 'waiting_external'])

/** 卡片网格（角色资产 / 项目共用）：自适应列宽 + 统一间距 */
export const cardsGridClass =
  'grid gap-5 [grid-template-columns:repeat(auto-fill,minmax(12.5rem,1fr))]'

/** 卡片外壳（角色资产 / 项目共用） */
export const cardLinkClass =
  'group flex flex-col overflow-hidden rounded-xl border bg-card shadow-sm transition-all hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-md'

export function StatusBadge({
  status,
  label,
  className,
}: {
  status: string
  label?: string
  className?: string
}) {
  const meta = STATUS_META[status] ?? { label: label ?? status, className: 'bg-slate-100 text-slate-700', dot: 'bg-slate-400' }
  return (
    <span
      className={cn(
        'inline-flex w-fit shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium',
        meta.className,
        className,
      )}
    >
      <span
        className={cn('size-1.5 rounded-full', meta.dot, ACTIVE_STATUSES.has(status) && 'animate-pulse')}
      />
      {label ?? meta.label}
    </span>
  )
}

export function EmptyState({
  icon,
  title,
  description,
  action,
  className,
}: {
  icon?: ReactNode
  title: ReactNode
  description?: ReactNode
  action?: ReactNode
  className?: string
}) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-2 rounded-xl border border-dashed px-6 py-14 text-center',
        className,
      )}
    >
      <div className="flex size-11 items-center justify-center rounded-full bg-slate-100 text-slate-400">
        {icon ?? <InboxIcon className="size-5" />}
      </div>
      <p className="text-sm font-medium text-slate-700">{title}</p>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  )
}

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: ReactNode
  description?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0">
        <h1 className="text-xl font-bold tracking-tight">{title}</h1>
        {description && <p className="mt-1 text-sm text-muted-foreground">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  )
}

/** 任务类型的中文标签 */
export const JOB_KIND_LABELS: Record<string, string> = {
  mock_generation: '模拟生成',
  image_generation: '图片生成',
  douyin_import: '抖音导入',
  song_analysis: '歌曲分析',
  lyrics_transcribe: '歌词识别',
  storyboard_generation: '分镜生成',
  shot_generation: '镜头生成',
  composition_render: '合成渲染',
  auto_check: '自动检查',
  publish: '发布',
}

export function jobKindLabel(kind: string): string {
  return JOB_KIND_LABELS[kind] ?? kind
}

/** 简单的字段展示 */
export function FieldRow({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex min-w-0 items-baseline gap-2 text-sm">
      <span className="shrink-0 text-muted-foreground">{label}</span>
      <span className="min-w-0 truncate font-medium">{children}</span>
    </div>
  )
}

export { Badge }