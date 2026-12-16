import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRightIcon, FolderKanbanIcon, PlusIcon } from 'lucide-react'

import { errorMessage, useCreateProject, useProjects } from '@/api/hooks'
import { Badge, EmptyState, PageHeader } from '@/components/common'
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
import { formatTime } from '@/lib/utils'

export function ProjectsPage() {
  const { data, isLoading, error } = useProjects()
  const createProject = useCreateProject()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [goal, setGoal] = useState('')

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    createProject.mutate(
      { name: name.trim(), goal: goal.trim() },
      {
        onSuccess: () => {
          setName('')
          setGoal('')
          setOpen(false)
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="项目"
        description="每个项目对应一支完整的 H3 视频：素材 → 歌词 → 分镜 → 生成 → 合成 → 发布。"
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
                <DialogDescription>创建后即可在工作台中提交素材并推进工作流。</DialogDescription>
              </DialogHeader>
              <form onSubmit={handleSubmit} className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-name">项目名称 *</Label>
                  <Input
                    id="project-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如：夏日单曲 MV"
                    autoFocus
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-goal">创作目标</Label>
                  <Input
                    id="project-goal"
                    value={goal}
                    onChange={(event) => setGoal(event.target.value)}
                    placeholder="风格、画幅、期望效果…"
                  />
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
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(16rem,1fr))]">
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-36 rounded-xl" />
          ))}
        </div>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={<FolderKanbanIcon className="size-5" />}
          title="还没有项目"
          description="创建第一个项目，开始你的 H3 视频创作。"
        />
      )}

      {data && data.items.length > 0 && (
        <div className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(16rem,1fr))]">
          {data.items.map((project) => (
            <Link
              key={project.id}
              to={`/projects/${project.id}`}
              className="group flex flex-col gap-3 rounded-xl border bg-card p-5 shadow-sm transition-all hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-md"
            >
              <div className="flex items-start justify-between gap-2">
                <h2 className="min-w-0 truncate text-base font-semibold group-hover:text-indigo-700">
                  {project.name}
                </h2>
                {project.status === 'archived' ? (
                  <Badge variant="secondary">已归档</Badge>
                ) : (
                  <Badge variant="success">进行中</Badge>
                )}
              </div>
              <p className="line-clamp-2 min-h-10 text-sm text-muted-foreground">
                {project.goal || '暂无创作目标'}
              </p>
              <div className="mt-auto flex items-center justify-between border-t pt-3 text-xs text-slate-400">
                <span>创建于 {formatTime(project.created_at)}</span>
                <ArrowRightIcon className="size-4 text-slate-300 transition-all group-hover:translate-x-0.5 group-hover:text-indigo-500" />
              </div>
            </Link>
          ))}
        </div>
      )}
    </div>
  )
}