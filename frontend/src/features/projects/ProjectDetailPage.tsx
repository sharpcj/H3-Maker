import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { errorMessage, useCancelJob, useProject, useProjectJobs, useSubmitRun, useWorkbench } from '@/api/hooks'
import { isJobActive } from '@/api/types'
import { Button, Card, EmptyState, StatusBadge } from '@/components/ui'
import { InputsPanel, LyricsPanel } from './panels'
import { StoryboardPanel } from './storyboard-panel'
import { ChecksPanel, ComposePanel, PublishPanel } from './production-panels'

const TABS = [
  { key: 'overview', label: '概览' },
  { key: 'input', label: '输入' },
  { key: 'lyrics', label: '歌曲与歌词' },
  { key: 'storyboard', label: '分镜' },
  { key: 'compose', label: '合成' },
  { key: 'checks', label: '检查' },
  { key: 'publish', label: '发布' },
] as const

type TabKey = (typeof TABS)[number]['key']

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const [tab, setTab] = useState<TabKey>('overview')
  const { data: project } = useProject(projectId)
  const { data: workbench } = useWorkbench(projectId)

  const confirmed = (workbench?.storyboards ?? [])[0]?.status === 'confirmed'
  const hasRender = (workbench?.renders ?? []).some((render) => render.status === 'succeeded')

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Link to="/" className="text-blue-700 hover:underline">项目</Link>
        <span>/</span>
        <span className="text-slate-900">{project?.name ?? projectId}</span>
      </div>

      <div className="flex flex-wrap gap-1">
        {TABS.map((item) => (
          <button
            key={item.key}
            onClick={() => setTab(item.key)}
            className={`rounded-md px-3 py-1.5 text-sm font-medium ${
              tab === item.key ? 'bg-blue-600 text-white' : 'bg-white text-slate-600 hover:bg-slate-100'
            }`}
          >
            {item.label}
            {item.key === 'storyboard' && workbench && workbench.storyboards.length > 0 && `（${workbench.storyboards[0].shots.length}）`}
          </button>
        ))}
      </div>

      {tab === 'overview' && <OverviewPanel projectId={projectId!} confirmed={confirmed} hasRender={hasRender} />}
      {tab === 'input' && projectId && <InputsPanel projectId={projectId} onChanged={() => undefined} />}
      {tab === 'lyrics' && projectId && <LyricsPanel projectId={projectId} onChanged={() => undefined} />}
      {tab === 'storyboard' && projectId && <StoryboardPanel projectId={projectId} onChanged={() => undefined} />}
      {tab === 'compose' && projectId && <ComposePanel projectId={projectId} onChanged={() => undefined} />}
      {tab === 'checks' && projectId && <ChecksPanel projectId={projectId} onChanged={() => undefined} />}
      {tab === 'publish' && projectId && <PublishPanel projectId={projectId} onChanged={() => undefined} />}
    </div>
  )
}

function OverviewPanel({
  projectId,
  confirmed,
  hasRender,
}: {
  projectId: string
  confirmed: boolean
  hasRender: boolean
}) {
  const { data: project } = useProject(projectId)
  const { data: jobPage } = useProjectJobs(projectId)
  const submitRun = useSubmitRun(projectId)
  const cancelJob = useCancelJob()
  const jobs = jobPage?.items ?? []

  const steps = [
    { label: '输入与素材', done: true },
    { label: '歌曲/歌词', done: true },
    { label: '分镜确认', done: confirmed },
    { label: '成片', done: hasRender },
  ]

  return (
    <div className="space-y-4">
      <Card title="工作流">
        <ol className="flex flex-wrap gap-2 text-sm">
          {steps.map((step, index) => (
            <li key={step.label} className="flex items-center gap-2">
              <span
                className={`rounded-full px-2 py-0.5 text-xs ${
                  step.done ? 'bg-green-100 text-green-700' : 'bg-slate-100 text-slate-500'
                }`}
              >
                {index + 1}. {step.label}
              </span>
            </li>
          ))}
        </ol>
      </Card>

      <Card title="M0 验证：提交模拟生成任务">
        <Button
          onClick={() => submitRun.mutate({ stages: 3, stage_seconds: 0.4 })}
          disabled={submitRun.isPending || project?.status !== 'active'}
        >
          {submitRun.isPending ? '提交中…' : '提交模拟生成任务'}
        </Button>
        {submitRun.isError && <p className="mt-2 text-sm text-red-600">{errorMessage(submitRun.error)}</p>}
      </Card>

      <Card title={`任务记录（${jobs.length}）`}>
        {jobs.length === 0 && <EmptyState>暂无任务</EmptyState>}
        {jobs.length > 0 && (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs text-slate-400">
                <th className="py-2 pr-3 font-medium">任务</th>
                <th className="py-2 pr-3 font-medium">类型</th>
                <th className="py-2 pr-3 font-medium">状态</th>
                <th className="py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.map((job) => (
                <tr key={job.id}>
                  <td className="py-2 pr-3 font-mono text-xs">{job.id.slice(0, 8)}…</td>
                  <td className="py-2 pr-3 text-xs">{job.kind}</td>
                  <td className="py-2 pr-3">
                    <StatusBadge status={job.status} />
                    {job.error && (
                      <p className="mt-1 max-w-md truncate text-xs text-red-500" title={job.error}>{job.error}</p>
                    )}
                  </td>
                  <td className="py-2">
                    {isJobActive(job.status) && !job.cancel_requested && (
                      <Button variant="danger" onClick={() => cancelJob.mutate(job.id)}>取消</Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  )
}
