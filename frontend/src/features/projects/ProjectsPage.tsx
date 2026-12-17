import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRightIcon, FolderKanbanIcon, ImageIcon, PlusIcon } from 'lucide-react'

import { errorMessage, useCreateProject, useProjects } from '@/api/hooks'
import { api } from '@/api/client'
import {
  EmptyState,
  PageHeader,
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
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { formatTime } from '@/lib/utils'

export function ProjectsPage() {
  const { data, isLoading, error } = useProjects()
  const createProject = useCreateProject()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [coverFile, setCoverFile] = useState<File | null>(null)
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    try {
      // 封面图先上传为素材，再随项目创建带上素材 ID
      let coverAssetId: string | null = null
      if (coverFile) {
        const asset = await api.uploadAsset(coverFile)
        coverAssetId = asset.id
      }
      createProject.mutate(
        { name: name.trim(), description: description.trim(), cover_asset_id: coverAssetId },
        {
          onSuccess: () => {
            setName('')
            setDescription('')
            setCoverFile(null)
            setOpen(false)
          },
        },
      )
    } catch (uploadError) {
      alert(errorMessage(uploadError))
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="项目"
        description="项目是素材与任务的分组容器；在项目下新建视频制作任务来推进 H3 生成流水线。"
        actions={
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>
              <Button>
                <PlusIcon />
                新建项目
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>新建项目</DialogTitle>
                <DialogDescription>创建项目后即可在项目下新建视频制作任务。</DialogDescription>
              </DialogHeader>
              <form onSubmit={handleSubmit} className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-name">项目名称 *</Label>
                  <Input
                    id="project-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如：夏日单曲"
                    autoFocus
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-description">项目描述</Label>
                  <Textarea
                    id="project-description"
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="整体风格、受众、发布计划…"
                    className="min-h-20"
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label>封面图</Label>
                  <div className="flex items-center gap-3">
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      onClick={() => fileInputRef.current?.click()}
                    >
                      <ImageIcon />
                      {coverFile ? '更换图片' : '选择图片'}
                    </Button>
                    {coverFile && (
                      <span className="min-w-0 truncate text-xs text-muted-foreground">
                        {coverFile.name}
                      </span>
                    )}
                    <input
                      ref={fileInputRef}
                      type="file"
                      accept="image/*"
                      className="hidden"
                      onChange={(event) => setCoverFile(event.target.files?.[0] ?? null)}
                    />
                  </div>
                </div>
                {createProject.isError && (
                  <p className="text-sm text-red-600">{errorMessage(createProject.error)}</p>
                )}
                <DialogFooter>
                  <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                    取消
                  </Button>
                  <Button type="submit" disabled={createProject.isPending || !name.trim()}>
                    {createProject.isPending ? '创建中…' : '创建项目'}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        }
      />

      {error && <p className="text-sm text-red-600">{errorMessage(error)}</p>}

      {isLoading && (
        <div className={cardsGridClass}>
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-60 rounded-xl" />
          ))}
        </div>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={<FolderKanbanIcon className="size-5" />}
          title="还没有项目"
          description="创建第一个项目，然后在其下新建视频制作任务。"
        />
      )}

      {data && data.items.length > 0 && (
        <div className={cardsGridClass}>
          {data.items.map((project) => (
            <Link key={project.id} to={`/projects/${project.id}`} className={cardLinkClass}>
              <div className="relative aspect-square w-full overflow-hidden bg-slate-100">
                {project.cover_asset_id ? (
                  <img
                    src={api.assetContentUrl(project.cover_asset_id)}
                    alt={project.name}
                    className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
                  />
                ) : (
                  <div className="flex h-full flex-col items-center justify-center gap-1 text-slate-300">
                    <FolderKanbanIcon className="size-6" />
                    <span className="text-[11px]">暂无封面</span>
                  </div>
                )}
              </div>
              <div className="flex flex-col gap-0.5 p-3">
                <h2 className="truncate text-sm font-semibold group-hover:text-indigo-700">
                  {project.name}
                </h2>
                <p className="line-clamp-2 min-h-8 text-xs text-muted-foreground">
                  {project.description || '暂无项目描述'}
                </p>
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                  <span>创建于 {formatTime(project.created_at)}</span>
                  <ArrowRightIcon className="size-3.5 text-slate-300 transition-all group-hover:translate-x-0.5 group-hover:text-indigo-500" />
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}