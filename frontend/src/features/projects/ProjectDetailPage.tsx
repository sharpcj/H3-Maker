import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ClapperboardIcon, FlaskConicalIcon, PlayIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import {
  errorMessage,
  useProject,
  useProjectTasks,
  useSubmitRun,
} from '@/api/hooks'
import { api } from '@/api/client'
import {
  EmptyState,
  PageHeader,
  StageTrack,
  cardsGridClass,
  cardLinkClass,
} from '@/components/common'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Skeleton } from '@/components/ui/skeleton'
import { cn, formatTime } from '@/lib/utils'
import type { TaskStage } from '@/api/types'

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const { data: project } = useProject(projectId)
  const { data: tasks, isLoading, error } = useProjectTasks(projectId)
  const submitRun = useSubmitRun(projectId)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const [deletingTaskId, setDeletingTaskId] = useState<string | null>(null)
  const [previewVideo, setPreviewVideo] = useState<{ title: string; assetId: string } | null>(null)

  const handleDeleteTask = async (
    event: React.MouseEvent,
    taskId: string,
    taskName: string,
  ) => {
    event.preventDefault()
    event.stopPropagation()
    if (deletingTaskId) return
    if (!window.confirm(`确定删除任务「${taskName}」吗？其关联的作业与生成产物也会一并删除。`)) {
      return
    }
    setDeletingTaskId(taskId)
    try {
      await api.deleteTask(taskId)
      queryClient.invalidateQueries({ queryKey: ['project-tasks', projectId] })
      queryClient.invalidateQueries({ queryKey: ['tasks'] })
    } catch (deleteError) {
      alert(errorMessage(deleteError))
    } finally {
      setDeletingTaskId(null)
    }
  }

  const handleDeleteProject = async () => {
    if (!projectId) return
    setDeleting(true)
    try {
      await api.deleteProject(projectId)
      queryClient.invalidateQueries({ queryKey: ['projects'] })
      navigate('/')
    } catch (deleteError) {
      alert(errorMessage(deleteError))
      setDeleting(false)
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/" className="hover:text-indigo-600 hover:underline">项目</Link>
        <span>/</span>
        <span className="font-medium text-foreground">{project?.name ?? '…'}</span>
      </div>

      <PageHeader
        title={project?.name ?? '项目'}
        description={project?.description || '项目是素材与任务的分组容器；在下方新建视频制作任务。'}
        actions={
          <div className="flex items-center gap-2">
            <Button
              variant="outline"
              className="text-red-600 hover:bg-red-50 hover:text-red-700"
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2Icon />
              删除项目
            </Button>
            <Button
              variant="outline"
              onClick={() => submitRun.mutate({ stages: 3, stage_seconds: 0.4 })}
              disabled={submitRun.isPending}
            >
              <FlaskConicalIcon />
              模拟生成任务
            </Button>
            <Button onClick={() => navigate(`/projects/${projectId}/tasks/new`)}>
              <PlusIcon />
              新建任务
            </Button>
          </div>
        }
      />

      <Dialog open={deleteOpen} onOpenChange={(open) => !open && !deleting && setDeleteOpen(false)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="text-destructive">删除项目</DialogTitle>
            <DialogDescription>
              此操作无法恢复。将删除项目「{project?.name}」下的全部内容：
            </DialogDescription>
          </DialogHeader>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
            <li>全部视频制作任务（当前 {tasks?.length ?? 0} 个）及其分析、分镜、合成等记录</li>
            <li>任务生成的视频产物（镜头候选、成片）</li>
          </ul>
          <p className="text-xs text-muted-foreground">媒体库中的音频、视频素材不会受影响。</p>
          <DialogFooter>
            <Button variant="outline" disabled={deleting} onClick={() => setDeleteOpen(false)}>
              取消
            </Button>
            <Button variant="destructive" disabled={deleting} onClick={handleDeleteProject}>
              {deleting ? '删除中…' : '确认删除'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      {submitRun.isError && (
        <p className="text-sm text-red-600">{errorMessage(submitRun.error)}</p>
      )}

      {error && <p className="text-sm text-red-600">{errorMessage(error)}</p>}

      {isLoading && (
        <div className={cardsGridClass}>
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-44 rounded-xl" />
          ))}
        </div>
      )}

      {tasks && tasks.length === 0 && (
        <EmptyState
          icon={<ClapperboardIcon className="size-5" />}
          title="还没有视频制作任务"
          description="新建任务并填写 MiniMax H3 生成参数，即可推进生成流水线。"
          action={<Button onClick={() => navigate(`/projects/${projectId}/tasks/new`)}><PlusIcon />新建任务</Button>}
        />
      )}

      {tasks && tasks.length > 0 && (
        <div className="flex flex-col gap-3">
          {tasks.map((task) => (
            <Link key={task.id} to={`/tasks/${task.id}`} className={cn(cardLinkClass, 'p-4')}>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="min-w-0 truncate text-sm font-semibold group-hover:text-indigo-700">
                  {task.name}
                </h2>
                <div className="ml-auto flex shrink-0 items-center gap-2">
                  <span className="text-xs text-muted-foreground">
                    创建于 {formatTime(task.created_at)}
                  </span>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-muted-foreground hover:text-destructive"
                    disabled={deletingTaskId === task.id}
                    onClick={(e) => void handleDeleteTask(e, task.id, task.name)}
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
                    onClick={(e) => {
                      e.preventDefault()
                      e.stopPropagation()
                      setPreviewVideo({ title: task.name, assetId: task.output_video_asset_id! })
                    }}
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
              <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
                <span>{task.model}</span>
                <span>{task.resolution}</span>
                <span>{task.aspect_ratio}</span>
                <span>{task.duration_seconds}s</span>
                <span>迭代 {task.iteration_steps} 步</span>
                {task.reference_image_ids.length > 0 && (
                  <span>参考图 {task.reference_image_ids.length}</span>
                )}
                {task.reference_audio_asset_id && <span>有参考音频</span>}
              </div>
              {task.render_error && (
                <p className="mt-1 truncate text-xs text-red-500" title={task.render_error}>
                  合成失败：{task.render_error}
                </p>
              )}
            </Link>
          ))}
        </div>
      )}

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

