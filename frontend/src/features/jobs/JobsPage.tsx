import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  CheckIcon,
  ChevronDownIcon,
  ChevronRightIcon,
  ClapperboardIcon,
} from 'lucide-react'

import { errorMessage, useCancelJob, useProjectJobs, useVideoTasks } from '@/api/hooks'
import { isJobActive, type VideoTaskStage } from '@/api/types'
import {
  EmptyState,
  PageHeader,
  StatusBadge,
  jobKindLabel,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { cn, formatTime, shortId } from '@/lib/utils'

// 任务 = 视频生成；状态 = 生成流水线阶段
export const VIDEO_STAGE_ORDER: VideoTaskStage[] = [
  'audio_analysis',
  'shot_breakdown',
  'video_generation',
  'video_composition',
  'subtitle_generation',
  'publish',
  'completed',
]

export const VIDEO_STAGE_LABELS: Record<VideoTaskStage, string> = {
  audio_analysis: '音频分析',
  shot_breakdown: '镜头拆解',
  video_generation: '视频生成',
  video_composition: '视频合成',
  subtitle_generation: '字幕生成',
  publish: '发布',
  completed: '完成',
}

function StageTrack({ stage }: { stage: VideoTaskStage }) {
  const current = VIDEO_STAGE_ORDER.indexOf(stage)
  return (
    <ol className="flex flex-wrap items-center gap-y-1.5">
      {VIDEO_STAGE_ORDER.map((s, i) => {
        const done = i < current
        const active = i === current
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
              {VIDEO_STAGE_LABELS[s]}
            </span>
          </li>
        )
      })}
    </ol>
  )
}

export function JobsPage() {
  const { data, isLoading, error } = useVideoTasks()
  const [expandedId, setExpandedId] = useState<string | null>(null)

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="任务中心"
        description="每个项目一条视频生成任务，状态为生成流水线的当前阶段；展开可查看底层任务明细。"
      />

      {error && <p className="text-sm text-red-600">{errorMessage(error)}</p>}

      {isLoading && (
        <div className="flex flex-col gap-3">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-24 rounded-xl" />
          ))}
        </div>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={<ClapperboardIcon className="size-5" />}
          title="还没有视频生成任务"
          description="创建项目并完善输入后，这里会显示每个项目的生成进度。"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="flex flex-col gap-3">
          {data.items.map((task) => (
            <Card key={task.project_id} className="p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Link
                  to={`/projects/${task.project_id}`}
                  className="min-w-0 truncate text-sm font-semibold hover:text-indigo-700 hover:underline"
                >
                  {task.project_name}
                </Link>
                <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-xs font-medium text-white">
                  {VIDEO_STAGE_LABELS[task.stage]}
                </span>
                {task.shots != null && (
                  <span className="text-xs text-muted-foreground">
                    镜头 {task.selected ?? 0}/{task.shots}
                  </span>
                )}
                <span className="ml-auto text-xs text-muted-foreground">
                  {formatTime(task.updated_at)}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-slate-500"
                  onClick={() =>
                    setExpandedId((prev) => (prev === task.project_id ? null : task.project_id))
                  }
                >
                  {expandedId === task.project_id ? (
                    <ChevronDownIcon className="size-4" />
                  ) : (
                    <ChevronRightIcon className="size-4" />
                  )}
                  底层任务
                </Button>
              </div>

              <div className="mt-3">
                <StageTrack stage={task.stage} />
              </div>

              {task.render_error && (
                <p className="mt-2 truncate text-xs text-red-500" title={task.render_error}>
                  合成失败：{task.render_error}
                </p>
              )}

              {expandedId === task.project_id && (
                <ProjectJobs projectId={task.project_id} />
              )}
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}

function ProjectJobs({ projectId }: { projectId: string }) {
  const { data, isLoading, error } = useProjectJobs(projectId)
  const cancelJob = useCancelJob()

  return (
    <div className="mt-3 border-t pt-3">
      {error && <p className="py-2 text-sm text-red-600">{errorMessage(error)}</p>}
      {isLoading && <Skeleton className="h-16 rounded-lg" />}
      {data && data.items.length === 0 && (
        <p className="py-2 text-sm text-muted-foreground">该项目暂无底层任务。</p>
      )}
      {data && data.items.length > 0 && (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>任务</TableHead>
              <TableHead>类型</TableHead>
              <TableHead>状态</TableHead>
              <TableHead>尝试</TableHead>
              <TableHead>创建时间</TableHead>
              <TableHead className="text-right">操作</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {data.items.map((job) => (
              <TableRow key={job.id}>
                <TableCell className="font-mono text-xs text-slate-500">
                  {shortId(job.id)}
                </TableCell>
                <TableCell className="text-sm">{jobKindLabel(job.kind)}</TableCell>
                <TableCell>
                  <StatusBadge status={job.status} />
                  {job.error && (
                    <p className="mt-1 max-w-72 truncate text-xs text-red-500" title={job.error}>
                      {job.error}
                    </p>
                  )}
                </TableCell>
                <TableCell className="text-xs text-muted-foreground">{job.attempt}</TableCell>
                <TableCell className="text-xs text-muted-foreground">
                  {formatTime(job.created_at)}
                </TableCell>
                <TableCell className="text-right">
                  {isJobActive(job.status) && !job.cancel_requested && (
                    <Button
                      variant="ghost"
                      size="sm"
                      className="text-red-600 hover:bg-red-50 hover:text-red-700"
                      onClick={() => cancelJob.mutate(job.id)}
                    >
                      取消
                    </Button>
                  )}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}