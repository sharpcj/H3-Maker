import { useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ChevronDownIcon,
  ChevronRightIcon,
  ClapperboardIcon,
} from 'lucide-react'

import { errorMessage, useCancelJob, useTaskJobs, useTasks } from '@/api/hooks'
import { isJobActive, type TaskStage } from '@/api/types'
import {
  EmptyState,
  PageHeader,
  StageTrack,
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
import { formatTime, shortId } from '@/lib/utils'

export function JobsPage() {
  const { data, isLoading, error } = useTasks()
  const [expandedId, setExpandedId] = useState<string | null>(null)

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="任务中心"
        description="每个视频制作任务一条生成流水线；展开可查看底层任务明细。"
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
          title="还没有视频制作任务"
          description="在项目下新建视频制作任务后，这里会显示每个任务的生成进度。"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="flex flex-col gap-3">
          {data.items.map((task) => (
            <Card key={task.id} className="p-4">
              <div className="flex flex-wrap items-center gap-2">
                <Link
                  to={`/tasks/${task.id}`}
                  className="min-w-0 truncate text-sm font-semibold hover:text-indigo-700 hover:underline"
                >
                  {task.name}
                </Link>
                <span className="text-xs text-muted-foreground">
                  项目：
                  <Link
                    to={`/projects/${task.project_id}`}
                    className="hover:text-indigo-600 hover:underline"
                  >
                    {task.project_name ?? '—'}
                  </Link>
                </span>
                <span className="ml-auto text-xs text-muted-foreground">
                  {formatTime(task.updated_at)}
                </span>
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 px-2 text-slate-500"
                  onClick={() =>
                    setExpandedId((prev) => (prev === task.id ? null : task.id))
                  }
                >
                  {expandedId === task.id ? (
                    <ChevronDownIcon className="size-4" />
                  ) : (
                    <ChevronRightIcon className="size-4" />
                  )}
                  底层任务
                </Button>
              </div>

              <div className="mt-3">
                <StageTrack
                  stage={task.status as TaskStage}
                  shots={task.shots}
                  selected={task.selected}
                />
              </div>

              {task.render_error && (
                <p className="mt-2 truncate text-xs text-red-500" title={task.render_error}>
                  合成失败：{task.render_error}
                </p>
              )}

              {expandedId === task.id && <TaskJobs taskId={task.id} />}
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}

function TaskJobs({ taskId }: { taskId: string }) {
  const { data, isLoading, error } = useTaskJobs(taskId)
  const cancelJob = useCancelJob()

  return (
    <div className="mt-3 border-t pt-3">
      {error && <p className="py-2 text-sm text-red-600">{errorMessage(error)}</p>}
      {isLoading && <Skeleton className="h-16 rounded-lg" />}
      {data && data.items.length === 0 && (
        <p className="py-2 text-sm text-muted-foreground">该任务暂无底层任务。</p>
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