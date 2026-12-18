import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ClapperboardIcon, FlaskConicalIcon, PlusIcon, Trash2Icon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import {
  errorMessage,
  useAssets,
  useCharacters,
  useCreateTask,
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
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { cn, formatDuration, formatTime } from '@/lib/utils'
import type { TaskStage } from '@/api/types'

const NONE_VALUE = '__none__'

const RESOLUTIONS = ['480P', '768P', '2K'] as const
const ASPECT_RATIOS = ['adaptive', '21:9', '16:9', '4:3', '1:1', '3:4', '9:16'] as const
const MODELS = ['MiniMax-H3', 'MiniMax-H3-Max'] as const

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const { data: project } = useProject(projectId)
  const { data: tasks, isLoading, error } = useProjectTasks(projectId)
  const submitRun = useSubmitRun(projectId)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [createOpen, setCreateOpen] = useState(false)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deleting, setDeleting] = useState(false)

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
            <Button onClick={() => setCreateOpen(true)}>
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

      {projectId && (
        <CreateTaskDialog
          projectId={projectId}
          open={createOpen}
          onOpenChange={setCreateOpen}
        />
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
          action={<Button onClick={() => setCreateOpen(true)}><PlusIcon />新建任务</Button>}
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
                <span className="ml-auto text-xs text-muted-foreground">
                  创建于 {formatTime(task.created_at)}
                </span>
              </div>
              <div className="mt-3">
                <StageTrack
                  stage={task.status as TaskStage}
                  shots={task.shots}
                  selected={task.selected}
                />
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
    </div>
  )
}

// ---------- 新建任务（MiniMax H3 参数） ----------

function CreateTaskDialog({
  projectId,
  open,
  onOpenChange,
}: {
  projectId: string
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const createTask = useCreateTask(projectId)
  const { data: characters } = useCharacters()
  const { data: assets } = useAssets()

  const [name, setName] = useState('')
  const [prompt, setPrompt] = useState('')
  const [imageIds, setImageIds] = useState<string[]>([])
  const [audioId, setAudioId] = useState('')
  const [videoIds, setVideoIds] = useState<string[]>([])
  const [model, setModel] = useState<string>('MiniMax-H3')
  const [resolution, setResolution] = useState<string>('768P')
  const [aspectRatio, setAspectRatio] = useState<string>('16:9')
  const [duration, setDuration] = useState(10)
  const [iterationSteps, setIterationSteps] = useState(1)
  const [watermark, setWatermark] = useState(false)

  const audioAssets = (assets?.items ?? []).filter((asset) => asset.kind === 'audio')
  const videoAssets = (assets?.items ?? []).filter((asset) => asset.kind === 'video')
  const characterImages = (characters ?? []).flatMap((character) =>
    character.images.map((image) => ({ character, image })),
  )

  const toggleId = (list: string[], id: string, max: number): string[] => {
    if (list.includes(id)) return list.filter((item) => item !== id)
    if (list.length >= max) return list
    return [...list, id]
  }

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    createTask.mutate(
      {
        name: name.trim(),
        prompt: prompt.trim(),
        reference_image_ids: imageIds,
        reference_audio_asset_id: audioId || null,
        reference_video_asset_ids: videoIds,
        model,
        resolution,
        aspect_ratio: aspectRatio,
        duration_seconds: duration,
        iteration_steps: iterationSteps,
        watermark,
      },
      {
        onSuccess: () => {
          setName('')
          setPrompt('')
          setImageIds([])
          setAudioId('')
          setVideoIds([])
          onOpenChange(false)
        },
      },
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>新建视频制作任务</DialogTitle>
          <DialogDescription>
            一个任务对应一支视频的完整制作流水线；参数对齐 MiniMax H3 视频生成。
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={handleSubmit} className="flex flex-col gap-5">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="task-name">任务名称 *</Label>
              <Input
                id="task-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：夏日单曲 MV"
                autoFocus
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>模型</Label>
              <Select value={model} onValueChange={setModel}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {MODELS.map((item) => (
                    <SelectItem key={item} value={item}>{item}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="flex flex-col gap-1.5">
            <Label htmlFor="task-prompt">提示词 / 创作要求（H3 text）</Label>
            <Textarea
              id="task-prompt"
              value={prompt}
              onChange={(event) => setPrompt(event.target.value)}
              placeholder="画面风格、情绪、运镜要求…"
              className="min-h-20"
            />
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <div className="flex flex-col gap-1.5">
              <Label>分辨率</Label>
              <Select value={resolution} onValueChange={setResolution}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {RESOLUTIONS.map((item) => (
                    <SelectItem key={item} value={item}>{item}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>宽高比</Label>
              <Select value={aspectRatio} onValueChange={setAspectRatio}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {ASPECT_RATIOS.map((item) => (
                    <SelectItem key={item} value={item}>{item}</SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="flex flex-col gap-1.5">
                <Label>时长（秒）</Label>
                <Input
                  type="number"
                  min={4}
                  max={15}
                  value={duration}
                  onChange={(event) => setDuration(Number(event.target.value))}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label>迭代步数</Label>
                <Input
                  type="number"
                  min={1}
                  max={10}
                  value={iterationSteps}
                  onChange={(event) => setIterationSteps(Number(event.target.value))}
                />
              </div>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <Label>参考图（最多 9 张）</Label>
            {characterImages.length === 0 ? (
              <p className="text-xs text-muted-foreground">
                还没有角色参考图，可先到「图片素材」上传或生成。
              </p>
            ) : (
              <ul className="grid max-h-40 gap-1.5 overflow-y-auto sm:grid-cols-2">
                {characterImages.map(({ character, image }) => (
                  <li key={image.id}>
                    <label className="flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm hover:bg-slate-50">
                      <input
                        type="checkbox"
                        checked={imageIds.includes(image.id)}
                        onChange={() => setImageIds((prev) => toggleId(prev, image.id, 9))}
                      />
                      <span className="min-w-0 truncate">
                        {character.name} · {image.source === 'generated' ? '生成图' : '上传图'}
                        {image.is_primary ? '（主图）' : ''}
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <div className="flex flex-col gap-1.5">
              <Label>参考音频</Label>
              <Select
                value={audioId || NONE_VALUE}
                onValueChange={(value) => setAudioId(value === NONE_VALUE ? '' : value)}
              >
                <SelectTrigger><SelectValue placeholder="未选择" /></SelectTrigger>
                <SelectContent>
                  <SelectItem value={NONE_VALUE}>未选择</SelectItem>
                  {audioAssets.map((asset) => (
                    <SelectItem key={asset.id} value={asset.id}>
                      {asset.original_name}
                      {asset.media_info?.duration_ms != null
                        ? `（${formatDuration(asset.media_info.duration_ms)}）`
                        : ''}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>参考视频（最多 3 段）</Label>
              {videoAssets.length === 0 ? (
                <p className="text-xs text-muted-foreground">媒体库暂无视频。</p>
              ) : (
                <ul className="max-h-28 space-y-1 overflow-y-auto">
                  {videoAssets.map((asset) => (
                    <li key={asset.id}>
                      <label className="flex cursor-pointer items-center gap-2 rounded-lg border px-2.5 py-1.5 text-sm hover:bg-slate-50">
                        <input
                          type="checkbox"
                          checked={videoIds.includes(asset.id)}
                          onChange={() => setVideoIds((prev) => toggleId(prev, asset.id, 3))}
                        />
                        <span className="min-w-0 truncate">{asset.original_name}</span>
                      </label>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </div>

          <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
            <Switch checked={watermark} onCheckedChange={setWatermark} />
            添加水印
          </label>

          {createTask.isError && (
            <p className="text-sm text-red-600">{errorMessage(createTask.error)}</p>
          )}
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>
              取消
            </Button>
            <Button type="submit" disabled={createTask.isPending || !name.trim()}>
              {createTask.isPending ? '创建中…' : '创建任务'}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}