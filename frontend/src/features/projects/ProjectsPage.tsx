import { useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage, useCreateProject, useProjects } from '@/api/hooks'
import { Button, Card, EmptyState, Input } from '@/components/ui'

export function ProjectsPage() {
  const { data, isLoading, error } = useProjects()
  const createProject = useCreateProject()
  const [name, setName] = useState('')
  const [goal, setGoal] = useState('')

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    createProject.mutate(
      { name: name.trim(), goal: goal.trim() },
      { onSuccess: () => { setName(''); setGoal('') } },
    )
  }

  return (
    <div className="space-y-4">
      <Card title="新建项目">
        <form onSubmit={handleSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label className="mb-1 block text-xs text-slate-500">项目名称 *</label>
            <Input value={name} onChange={setName} placeholder="例如：夏日单曲 MV" />
          </div>
          <div className="flex-[2]">
            <label className="mb-1 block text-xs text-slate-500">创作目标</label>
            <Input value={goal} onChange={setGoal} placeholder="风格、画幅、期望效果…" />
          </div>
          <Button type="submit" disabled={createProject.isPending || !name.trim()}>
            {createProject.isPending ? '创建中…' : '创建项目'}
          </Button>
        </form>
        {createProject.isError && (
          <p className="mt-2 text-sm text-red-600">{errorMessage(createProject.error)}</p>
        )}
      </Card>

      <Card title={`项目列表（${data?.meta.total ?? 0}）`}>
        {isLoading && <p className="py-4 text-sm text-slate-400">加载中…</p>}
        {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
        {data && data.items.length === 0 && <EmptyState>还没有项目，先创建一个吧</EmptyState>}
        {data && data.items.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {data.items.map((project) => (
              <li key={project.id} className="flex items-center justify-between gap-4 py-3">
                <div className="min-w-0">
                  <Link
                    to={`/projects/${project.id}`}
                    className="font-medium text-blue-700 hover:underline"
                  >
                    {project.name}
                  </Link>
                  {project.goal && (
                    <p className="truncate text-sm text-slate-500">{project.goal}</p>
                  )}
                </div>
                <div className="shrink-0 text-right text-xs text-slate-400">
                  {project.status === 'archived' && (
                    <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5">已归档</span>
                  )}
                  {new Date(project.created_at).toLocaleString()}
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
