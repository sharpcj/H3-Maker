import { Link, useParams } from 'react-router-dom'
import { errorMessage, useCancelJob, useProject, useProjectJobs, useSubmitRun } from '@/api/hooks'
import { isJobActive } from '@/api/types'
import { Button, Card, EmptyState, StatusBadge } from '@/components/ui'

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const { data: project } = useProject(projectId)
  const { data: jobPage } = useProjectJobs(projectId)
  const submitRun = useSubmitRun(projectId)
  const cancelJob = useCancelJob()

  const jobs = jobPage?.items ?? []

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Link to="/" className="text-blue-700 hover:underline">项目</Link>
        <span>/</span>
        <span className="text-slate-900">{project?.name ?? projectId}</span>
      </div>

      <Card title="M0 验证：提交模拟生成任务">
        <p className="mb-3 text-sm text-slate-500">
          该任务由独立 Worker 异步执行，用于验证「提交 → 执行 → 保存产物 → 状态恢复」链路。
          刷新页面后状态从后端恢复，后台任务不受影响。
        </p>
        <Button
          onClick={() => submitRun.mutate({ stages: 3, stage_seconds: 0.4 })}
          disabled={submitRun.isPending || project?.status !== 'active'}
        >
          {submitRun.isPending ? '提交中…' : '提交模拟生成任务'}
        </Button>
        {submitRun.isError && (
          <p className="mt-2 text-sm text-red-600">{errorMessage(submitRun.error)}</p>
        )}
        {submitRun.data && (
          <p className="mt-2 text-sm text-green-700">
            已提交：任务 {submitRun.data.job_id.slice(0, 8)}…（{submitRun.data.status}）
          </p>
        )}
      </Card>

      <Card title={`任务记录（${jobs.length}）`}>
        {jobs.length === 0 && <EmptyState>暂无任务，点击上方按钮提交</EmptyState>}
        {jobs.length > 0 && (
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-200 text-left text-xs text-slate-400">
                <th className="py-2 pr-3 font-medium">任务</th>
                <th className="py-2 pr-3 font-medium">状态</th>
                <th className="py-2 pr-3 font-medium">尝试</th>
                <th className="py-2 pr-3 font-medium">创建时间</th>
                <th className="py-2 font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {jobs.map((job) => (
                <tr key={job.id}>
                  <td className="py-2 pr-3 font-mono text-xs">{job.id.slice(0, 8)}…</td>
                  <td className="py-2 pr-3">
                    <StatusBadge status={job.status} />
                    {job.cancel_requested && isJobActive(job.status) && (
                      <span className="ml-1 text-xs text-amber-600">取消处理中</span>
                    )}
                    {job.error && (
                      <p className="mt-1 max-w-md truncate text-xs text-red-500" title={job.error}>
                        {job.error}
                      </p>
                    )}
                  </td>
                  <td className="py-2 pr-3 text-slate-500">{job.attempt}</td>
                  <td className="py-2 pr-3 text-xs text-slate-500">
                    {new Date(job.created_at).toLocaleTimeString()}
                  </td>
                  <td className="py-2">
                    {isJobActive(job.status) && !job.cancel_requested && (
                      <Button variant="danger" onClick={() => cancelJob.mutate(job.id)}>
                        取消
                      </Button>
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
