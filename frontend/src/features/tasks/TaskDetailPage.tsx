import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ClapperboardIcon, DownloadIcon, Trash2Icon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { api } from '@/api/client'
import { errorMessage, useCancelJob, useTask, useTaskJobs, useWorkbench } from '@/api/hooks'
import { isJobActive, type TaskStage } from '@/api/types'
import {
  EmptyState,
  FieldRow,
  PageHeader,
  StageTrack,
  StatusBadge,
  jobKindLabel,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { formatTime, shortId } from '@/lib/utils'
import { LyricsPanel } from '@/features/projects/panels'
import { ChecksPanel, ComposePanel, PublishPanel } from '@/features/projects/production-panels'
import { StoryboardPanel } from '@/features/projects/storyboard-panel'

const TAB_ITEMS = [
  { key: 'lyrics', label: '音频与字幕' },
  { key: 'storyboard', label: '分镜' },
  { key: 'compose', label: '合成' },
  { key: 'checks', label: '检查' },
  { key: 'publish', label: '发布' },
  { key: 'jobs', label: '任务记录' },
] as const

export function TaskDetailPage() {
  const { taskId } = useParams<{ taskId: string }>()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { data: task } = useTask(taskId)
  const { data: workbench } = useWorkbench(taskId)
  const { data: taskJobs } = useTaskJobs(taskId)
  const [deleting, setDeleting] = useState(false)

  const latestDirectOutput = (() => {
    const jobs = taskJobs?.items ?? []
    for (const job of jobs) {
      if (job.kind === 'direct_video_generation' && job.status === 'succeeded') {
        const assetId = (job as { output?: { asset_id?: string; mode?: string; resolution?: string; duration_seconds?: number } }).output?.asset_id
        if (assetId) {
          return {
            assetId,
            jobId: job.id,
            finishedAt: job.finished_at,
          }
        }
      }
    }
    return null
  })()

  const handleDeleteTask = async () => {
    if (!task || deleting) return
    if (!window.confirm(`确定删除任务「${task.name}」吗？其关联的作业与生成产物也会一并删除（媒体库参考素材会保留）。`)) {
      return
    }
    setDeleting(true)
    try {
      await api.deleteTask(task.id)
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
      queryClient.invalidateQueries({ queryKey: ['project-tasks', task.project_id] })
      navigate(`/projects/${task.project_id}`)
    } catch (err) {
      alert(errorMessage(err))
      setDeleting(false)
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/" className="hover:text-indigo-600 hover:underline">项目</Link>
        <span>/</span>
        {task && (
          <Link
            to={`/projects/${task.project_id}`}
            className="hover:text-indigo-600 hover:underline"
          >
            {task.project_name ?? '项目'}
          </Link>
        )}
        <span>/</span>
        <span className="font-medium text-foreground">任务工作台</span>
      </div>

      <PageHeader
        title={task ? task.name : '任务工作台'}
        description="按阶段推进：音频分析 → 镜头拆解 → 生成视频 → 视频合成 → 字幕生成 → 发布"
        actions={
          task && (
            <Button
              variant="outline"
              className="text-red-600 hover:bg-red-50 hover:text-red-700"
              disabled={deleting}
              onClick={() => void handleDeleteTask()}
            >
              <Trash2Icon />
              {deleting ? '删除中…' : '删除任务'}
            </Button>
          )
        }
      />

      {task && (
        <Card>
          <CardContent className="flex flex-col gap-4">
            <StageTrack
              stage={task.status as TaskStage}
              shots={workbench?.storyboards?.[0]?.shots.length}
              selected={
                (workbench?.storyboards ?? []).flatMap((sb) => sb.shots).filter((shot) =>
                  shot.outputs.some((output) => output.is_selected),
                ).length || undefined
              }
            />
            <div className="grid gap-x-8 gap-y-1.5 border-t pt-3 text-sm md:grid-cols-3 lg:grid-cols-4">
              <FieldRow label="模型">{task.model}</FieldRow>
              <FieldRow label="分辨率">{task.resolution}</FieldRow>
              <FieldRow label="宽高比">{task.aspect_ratio}</FieldRow>
              <FieldRow label="时长">{task.duration_seconds}s</FieldRow>
              <FieldRow label="迭代步数">{task.iteration_steps}</FieldRow>
              <FieldRow label="参考图">{task.reference_image_ids.length} 张</FieldRow>
              <FieldRow label="参考音频">
                {task.reference_audio_asset_id ? '已设置' : '—'}
              </FieldRow>
              <FieldRow label="水印">{task.watermark ? '开' : '关'}</FieldRow>
              {task.brief && (
                <div className="mt-2 flex flex-col gap-1 border-t pt-2 md:col-span-3 lg:col-span-4">
                  <span className="text-xs font-medium text-muted-foreground">创作要求</span>
                  <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground">
                    {task.brief}
                  </p>
                </div>
              )}
              {task.prompt && (
                <div className="mt-2 flex flex-col gap-1 border-t pt-2 md:col-span-3 lg:col-span-4">
                  <span className="text-xs font-medium text-muted-foreground">提示词</span>
                  <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-foreground">
                    {task.prompt}
                  </p>
                </div>
              )}
            </div>
          </CardContent>
        </Card>
      )}

      {latestDirectOutput && (
        <Card>
          <CardHeader className="flex flex-row items-center justify-between gap-2 pb-3">
            <CardTitle className="text-base">生成结果</CardTitle>
            <Button asChild variant="outline" size="sm">
              <a
                href={api.assetContentUrl(latestDirectOutput.assetId)}
                download={`${task?.name ?? 'video'}.mp4`}
              >
                <DownloadIcon className="size-4" />
                下载视频
              </a>
            </Button>
          </CardHeader>
          <CardContent>
            <div className="max-w-md overflow-hidden rounded-lg bg-black">
              <video
                key={latestDirectOutput.assetId}
                src={api.assetContentUrl(latestDirectOutput.assetId)}
                controls
                preload="metadata"
                className="max-h-72 w-full object-contain"
              />
            </div>
          </CardContent>
        </Card>
      )}

      <Tabs defaultValue="lyrics">
        <TabsList>
          {TAB_ITEMS.map((item) => (
            <TabsTrigger key={item.key} value={item.key}>
              {item.label}
              {item.key === 'storyboard' && workbench && workbench.storyboards.length > 0 && (
                <span className="rounded-full bg-slate-200 px-1.5 text-xs text-slate-600">
                  {workbench.storyboards[0].shots.length}
                </span>
              )}
            </TabsTrigger>
          ))}
        </TabsList>

        <TabsContent value="lyrics">
          {taskId && <LyricsPanel taskId={taskId} task={task ?? null} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="storyboard">
          {taskId && <StoryboardPanel taskId={taskId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="compose">
          {taskId && <ComposePanel taskId={taskId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="checks">
          {taskId && <ChecksPanel taskId={taskId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="publish">
          {taskId && <PublishPanel taskId={taskId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="jobs">
          {taskId && <JobsTab taskId={taskId} />}
        </TabsContent>
      </Tabs>
    </div>
  )
}

function JobsTab({ taskId }: { taskId: string }) {
  const { data: jobPage } = useTaskJobs(taskId)
  const cancelJob = useCancelJob()
  const jobs = jobPage?.items ?? []

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <ClapperboardIcon className="size-4" />
          底层任务（{jobs.length}）
        </CardTitle>
      </CardHeader>
      <CardContent>
        {jobs.length === 0 ? (
          <EmptyState title="暂无底层任务" description="在上方各面板提交生成/合成/检查后，执行进度会显示在这里。" />
        ) : (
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
              {jobs.map((job) => (
                <TableRow key={job.id}>
                  <TableCell className="font-mono text-xs text-slate-500">{shortId(job.id)}</TableCell>
                  <TableCell className="text-sm">{jobKindLabel(job.kind)}</TableCell>
                  <TableCell>
                    <StatusBadge status={job.status} />
                    {job.error && (
                      <p className="mt-1 max-w-md truncate text-xs text-red-500" title={job.error}>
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
        {jobs.some((job) => job.status === 'failed') && (
          <p className="mt-3 text-xs text-muted-foreground">
            失败的任务可在「任务中心」取消重试，或检查素材与参数后重新提交。
          </p>
        )}
      </CardContent>
    </Card>
  )
}