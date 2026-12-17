import type { ReactNode } from 'react'
import { CheckIcon, InboxIcon } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { cn } from '@/lib/utils'
import type { TaskStage } from '@/api/types'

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
  media_import: '链接素材导入',
  audio_prepare: '本地驱动音频准备',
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

// ---------- 任务（视频制作）流水线阶段 ----------

export const TASK_STAGE_ORDER: TaskStage[] = [
  'audio_analysis',
  'shot_breakdown',
  'video_generation',
  'video_composition',
  'subtitle_generation',
  'publish',
  'completed',
]

export const TASK_STAGE_LABELS: Record<TaskStage, string> = {
  audio_analysis: '音频分析',
  shot_breakdown: '镜头拆解',
  video_generation: '生成视频',
  video_composition: '视频合成',
  subtitle_generation: '字幕生成',
  publish: '发布',
  completed: '完成',
}

export function taskStageLabel(stage: string): string {
  return TASK_STAGE_LABELS[stage as TaskStage] ?? stage
}

/** 七阶段流水线轨道；video_generation 阶段附带镜头选择进度 x/y */
export function StageTrack({
  stage,
  shots,
  selected,
}: {
  stage: TaskStage
  shots?: number
  selected?: number
}) {
  const current = TASK_STAGE_ORDER.indexOf(stage)
  return (
    <ol className="flex flex-wrap items-center gap-y-1.5">
      {TASK_STAGE_ORDER.map((s, i) => {
        const done = i < current
        const active = i === current
        const label =
          s === 'video_generation' && shots != null
            ? `${TASK_STAGE_LABELS[s]} ${selected ?? 0}/${shots}`
            : TASK_STAGE_LABELS[s]
        return (
          <li key={s} className="flex items-center">
            {i > 0 && (
              <span
                className={cn(
                  'mx-1 h-px w-3 sm:w-5',
                  done || active ? 'bg-indigo-300' : 'bg-slate-200',
                )}
              />
            )}
            <span
              className={cn(
                'flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs',
                done && 'bg-indigo-50 text-indigo-600',
                active && 'bg-indigo-600 font-medium text-white shadow-sm',
                !done && !active && 'bg-slate-100 text-slate-400',
              )}
            >
              {done && <CheckIcon className="size-3" />}
              {label}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export { Badge }