import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ChevronDownIcon,
  ChevronRightIcon,
  ClapperboardIcon,
  CpuIcon,
  ListOrderedIcon,
  PlayIcon,
  RefreshCwIcon,
  SquareIcon,
  Trash2Icon,
} from 'lucide-react'

import { api } from '@/api/client'
import { errorMessage, useCancelJob, useTaskJobs, useTasks } from '@/api/hooks'
import {
  isJobActive,
  type EngineStatus,
  type QueueOverallStatus,
  type QueueStatus,
  type TaskQueueState,
  type TaskStage,
} from '@/api/types'
import {
  EmptyState,
  PageHeader,
  StageTrack,
  StatusBadge,
  jobKindLabel,
} from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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

const MODE_LABELS: Record<string, string> = {
  ref2va_fast: 'Ref2VA Fast',
  ref2va_hq: 'Ref2VA HQ',
  fl2va_fast: 'FL2VA Fast',
  fl2va_hq: 'FL2VA HQ',
  viggle_swap: 'Viggle Swap',
  viggle_edit: 'Viggle Edit',
}

const QUEUE_STATUS_META: Record<
  QueueOverallStatus,
  { label: string; badgeClass: string }
> = {
  idle: { label: '未启动', badgeClass: 'text-slate-600' },
  running: { label: '执行中', badgeClass: 'bg-indigo-600 text-white hover:bg-indigo-600' },
  completed: { label: '已完成', badgeClass: 'bg-emerald-600 text-white hover:bg-emerald-600' },
}

const TASK_STATE_META: Record<
  TaskQueueState,
  { label: string; className: string }
> = {
  pending: { label: '未执行', className: 'border-slate-300 text-slate-600' },
  running: { label: '执行中', className: 'bg-indigo-600 text-white hover:bg-indigo-600' },
  completed: { label: '已完成', className: 'bg-emerald-600 text-white hover:bg-emerald-600' },
  failed: { label: '失败', className: 'bg-red-600 text-white hover:bg-red-600' },
}

export function JobsPage() {
  const { data, isLoading, error, refetch: refetchTasks } = useTasks()
  const [expandedId, setExpandedId] = useState<string | null>(null)
  const [engineStatus, setEngineStatus] = useState<EngineStatus | null>(null)
  const [engineBusy, setEngineBusy] = useState<'stop' | 'release' | null>(null)
  const [engineError, setEngineError] = useState<string | null>(null)
  const [queueStatus, setQueueStatus] = useState<QueueStatus | null>(null)
  const [queueBusy, setQueueBusy] = useState(false)
  const [queueError, setQueueError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)
  const [previewVideo, setPreviewVideo] = useState<{ title: string; assetId: string } | null>(null)

  const handleDeleteTask = async (taskId: string, taskName: string) => {
    if (deletingId) return
    if (!window.confirm(`确定删除任务「${taskName}」吗？其关联的作业与生成产物也会一并删除（媒体库参考素材会保留）。`)) {
      return
    }
    setDeletingId(taskId)
    setQueueError(null)
    try {
      await api.deleteTask(taskId)
      if (expandedId === taskId) setExpandedId(null)
      await Promise.all([refetchTasks(), fetchQueueStatus()])
    } catch (err) {
      setQueueError(errorMessage(err))
    } finally {
      setDeletingId(null)
    }
  }

  const fetchEngineStatus = async () => {
    try {
      const status = await api.getEngineStatus()
      setEngineStatus(status)
    } catch {
      // 忽略偶发网络抖动
    }
  }

  const fetchQueueStatus = async () => {
    try {
      const q = await api.getQueueStatus()
      setQueueStatus(q)
    } catch {
      // 忽略偶发网络抖动
    }
  }

  useEffect(() => {
    void fetchEngineStatus()
    void fetchQueueStatus()
    const timer = window.setInterval(() => {
      void fetchEngineStatus()
      void fetchQueueStatus()
    }, 4000)
    return () => window.clearInterval(timer)
  }, [])

  const handleToggleQueue = async () => {
    if (queueBusy) return
    setQueueBusy(true)
    setQueueError(null)
    try {
      const next =
        queueStatus?.status === 'running'
          ? await api.stopQueue()
          : await api.startQueue()
      setQueueStatus(next)
      void refetchTasks()
    } catch (err) {
      setQueueError(errorMessage(err))
    } finally {
      setQueueBusy(false)
    }
  }

  const handleStopEngine = async () => {
    if (engineBusy) return
    setEngineBusy('stop')
    setEngineError(null)
    try {
      const status = await api.stopEngine()
      setEngineStatus(status)
    } catch (err) {
      setEngineError(errorMessage(err))
    } finally {
      setEngineBusy(null)
    }
  }

  const handleReleaseVram = async () => {
    if (engineBusy) return
    setEngineBusy('release')
    setEngineError(null)
    try {
      const status = await api.releaseEngineVram()
      setEngineStatus(status)
    } catch (err) {
      setEngineError(errorMessage(err))
    } finally {
      setEngineBusy(null)
    }
  }

  const primaryGpu = engineStatus?.gpu?.gpus?.[0] ?? null
  const vramPct =
    primaryGpu && primaryGpu.memory_total_mb > 0
      ? Math.min(100, Math.round((primaryGpu.memory_used_mb / primaryGpu.memory_total_mb) * 100))
      : 0

  return (
    <div className="flex flex-col gap-5">
      <PageHeader
        title="任务中心"
        description="每个视频制作任务一条生成流水线；展开可查看底层任务明细，并在此监控引擎与显卡状态。"
      />

      {/* Tela 引擎与显卡状态监控面板 */}
      <Card className="p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <CpuIcon className="size-4 text-muted-foreground" />
            <span className="text-sm font-semibold">Tela 引擎与显卡状态</span>
            <Badge
              variant={engineStatus?.online ? 'secondary' : 'outline'}
              className={cn(
                'text-xs',
                engineStatus?.online ? 'text-emerald-700' : 'text-slate-500',
              )}
            >
              {engineStatus?.online ? '在线' : '离线'}
            </Badge>
            {engineStatus?.active_mode && (
              <Badge className="bg-emerald-600 text-xs hover:bg-emerald-600">
                运行中：{MODE_LABELS[engineStatus.active_mode] ?? engineStatus.active_mode}
              </Badge>
            )}
            <span className="text-xs text-muted-foreground">
              {engineStatus?.base_url ?? '未配置'}
            </span>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={engineBusy !== null || !engineStatus?.online}
              onClick={handleStopEngine}
            >
              <SquareIcon className="size-3.5" />
              {engineBusy === 'stop' ? '停止中…' : '停止引擎'}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={engineBusy !== null || !engineStatus?.online}
              onClick={handleReleaseVram}
            >
              <Trash2Icon className="size-3.5" />
              {engineBusy === 'release' ? '释放中…' : '释放显存'}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => void fetchEngineStatus()}
              title="刷新状态"
            >
              <RefreshCwIcon className="size-3.5" />
            </Button>
          </div>
        </div>

        {engineError && <p className="mt-2 text-xs text-red-600">{engineError}</p>}

        {engineStatus?.online && primaryGpu ? (
          <div className="mt-3 grid gap-3 border-t pt-3 text-xs sm:grid-cols-3">
            <div className="flex flex-col gap-1">
              <span className="text-muted-foreground">显卡型号</span>
              <span className="truncate font-medium text-foreground" title={primaryGpu.name}>
                {primaryGpu.name}
              </span>
            </div>
            <div className="flex flex-col gap-1">
              <div className="flex items-center justify-between text-muted-foreground">
                <span>显存占用</span>
                <span>
                  {(primaryGpu.memory_used_mb / 1024).toFixed(1)} /{' '}
                  {(primaryGpu.memory_total_mb / 1024).toFixed(1)} GB ({vramPct}%)
                </span>
              </div>
              <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200">
                <div
                  className={cn(
                    'h-full rounded-full transition-all',
                    vramPct > 85 ? 'bg-red-500' : vramPct > 60 ? 'bg-amber-500' : 'bg-emerald-500',
                  )}
                  style={{ width: `${vramPct}%` }}
                />
              </div>
            </div>
            <div className="flex items-center justify-between sm:justify-end sm:gap-6">
              <div>
                <span className="text-muted-foreground">GPU 利用率：</span>
                <span className="font-medium text-foreground">{primaryGpu.utilization_gpu}%</span>
              </div>
              <div>
                <span className="text-muted-foreground">温度：</span>
                <span className="font-medium text-foreground">{primaryGpu.temperature_c}°C</span>
              </div>
            </div>
          </div>
        ) : (
          <p className="mt-2 text-xs text-muted-foreground">
            {engineStatus?.online
              ? '未检测到 NVIDIA GPU 信息。'
              : '未连接到 Tela 引擎代理，请前往「设置」确认引擎地址并启动 tela_agent.py。'}
          </p>
        )}
      </Card>

      {/* 任务队列控制栏 + 列表 */}
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-card px-4 py-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <ListOrderedIcon className="size-4 text-muted-foreground" />
            <span className="text-sm font-semibold">任务队列</span>
            {(() => {
              const st: QueueOverallStatus = queueStatus?.status ?? 'idle'
              const meta = QUEUE_STATUS_META[st]
              return (
                <Badge
                  variant={st === 'idle' ? 'outline' : 'default'}
                  className={cn('text-xs', meta.badgeClass)}
                >
                  {meta.label}
                </Badge>
              )
            })()}
            {queueStatus && (
              <span className="text-xs text-muted-foreground">
                未执行 {queueStatus.counts.pending} · 执行中 {queueStatus.counts.running} · 已完成{' '}
                {queueStatus.counts.completed}
                {queueStatus.counts.failed > 0 ? ` · 失败 ${queueStatus.counts.failed}` : ''}
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {queueStatus?.status === 'running' ? (
              <Button
                type="button"
                variant="destructive"
                size="sm"
                disabled={queueBusy}
                onClick={handleToggleQueue}
              >
                <SquareIcon className="size-3.5" />
                {queueBusy ? '停止中…' : '停止'}
              </Button>
            ) : (
              <Button
                type="button"
                size="sm"
                disabled={
                  queueBusy ||
                  queueStatus?.status === 'completed' ||
                  (data?.items.length ?? 0) === 0
                }
                onClick={handleToggleQueue}
              >
                <PlayIcon className="size-3.5" />
                {queueBusy
                  ? '启动中…'
                  : queueStatus?.status === 'completed'
                    ? '已全部完成'
                    : '全部启动'}
              </Button>
            )}
          </div>
        </div>

        {queueError && <p className="text-xs text-red-600">{queueError}</p>}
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
            description="在项目下新建视频制作任务后，会自动加入这里的任务队列。"
          />
        )}

        {data && data.items.length > 0 && (
          <div className="flex flex-col gap-3">
            {data.items.map((task) => {
              const taskState: TaskQueueState =
                queueStatus?.task_states?.[task.id] ??
                (task.status === 'completed' ? 'completed' : 'pending')
              const stateMeta = TASK_STATE_META[taskState]
              return (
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
                    <div className="ml-auto flex shrink-0 items-center gap-2">
                      <Badge
                        variant={taskState === 'pending' ? 'outline' : 'default'}
                        className={cn('text-xs', stateMeta.className)}
                      >
                        {stateMeta.label}
                      </Badge>
                      <span className="text-xs text-muted-foreground">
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
                      <Button
                        variant="ghost"
                        size="sm"
                        className="h-7 px-2 text-muted-foreground hover:text-destructive"
                        disabled={deletingId === task.id}
                        onClick={() => void handleDeleteTask(task.id, task.name)}
                        title="删除任务"
                      >
                        <Trash2Icon className="size-3.5" />
                      </Button>
                    </div>
                  </div>

                  <div className="mt-2.5 flex flex-wrap items-center gap-4">
                    <div className="min-w-0 lg:w-[700px] lg:shrink-0">
                      <StageTrack
                        stage={task.status as TaskStage}
                        shots={task.shots}
                        selected={task.selected}
                      />
                    </div>
                    {task.output_video_asset_id && (
                      <button
                        type="button"
                        aria-label="播放生成视频"
                        onClick={() =>
                          setPreviewVideo({ title: task.name, assetId: task.output_video_asset_id! })
                        }
                        className="group/vid relative size-14 shrink-0 overflow-hidden rounded-lg bg-black"
                      >
                        <video
                          src={api.assetContentUrl(task.output_video_asset_id)}
                          preload="metadata"
                          muted
                          className="h-full w-full object-cover"
                        />
                        <span className="absolute inset-0 flex items-center justify-center bg-black/35 transition-colors group-hover/vid:bg-black/50">
                          <span className="flex size-7 items-center justify-center rounded-full bg-white/90 text-slate-900 shadow">
                            <PlayIcon className="ml-0.5 size-3.5 fill-current" />
                          </span>
                        </span>
                      </button>
                    )}
                  </div>

                  {task.render_error && (
                    <p className="mt-2 truncate text-xs text-red-500" title={task.render_error}>
                      合成失败：{task.render_error}
                    </p>
                  )}

                  {expandedId === task.id && <TaskJobs taskId={task.id} />}
                </Card>
              )
            })}
          </div>
        )}
      </div>

      <Dialog open={previewVideo !== null} onOpenChange={(open) => !open && setPreviewVideo(null)}>
        <DialogContent className="max-w-2xl p-4">
          <DialogHeader>
            <DialogTitle>{previewVideo?.title ?? '视频预览'}</DialogTitle>
          </DialogHeader>
          {previewVideo && (
            <div className="overflow-hidden rounded-lg bg-black">
              <video
                key={previewVideo.assetId}
                src={api.assetContentUrl(previewVideo.assetId)}
                controls
                autoPlay
                className="mx-auto max-h-[65vh] w-full object-contain"
              />
            </div>
          )}
        </DialogContent>
      </Dialog>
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