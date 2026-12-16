import { useState } from 'react'
import { errorMessage, useCancelJob, useJobs } from '@/api/hooks'
import { isJobActive, type JobStatus } from '@/api/types'
import { Button, Card, EmptyState, StatusBadge } from '@/components/ui'

const STATUS_OPTIONS: Array<{ value: JobStatus | ''; label: string }> = [
  { value: '', label: '全部状态' },
  { value: 'queued', label: '排队中' },
  { value: 'running', label: '运行中' },
  { value: 'waiting_external', label: '等待外部服务' },
  { value: 'succeeded', label: '成功' },
  { value: 'failed', label: '失败' },
  { value: 'cancelled', label: '已取消' },
  { value: 'needs_attention', label: '需人工核实' },
]

export function JobsPage() {
  const [status, setStatus] = useState<JobStatus | ''>('')
  const { data, error } = useJobs(status || undefined)
  const cancelJob = useCancelJob()

  return (
    <Card title="任务中心">
      <div className="mb-3 flex items-center gap-2">
        <label className="text-xs text-slate-500">筛选</label>
        <select
          value={status}
          onChange={(event) => setStatus(event.target.value as JobStatus | '')}
          className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
        >
          {STATUS_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <span className="text-xs text-slate-400">共 {data?.meta.total ?? 0} 条</span>
      </div>

      {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
      {data && data.items.length === 0 && <EmptyState>没有符合条件的任务</EmptyState>}

      {data && data.items.length > 0 && (
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-slate-200 text-left text-xs text-slate-400">
              <th className="py-2 pr-3 font-medium">任务</th>
              <th className="py-2 pr-3 font-medium">类型</th>
              <th className="py-2 pr-3 font-medium">项目</th>
              <th className="py-2 pr-3 font-medium">状态</th>
              <th className="py-2 pr-3 font-medium">尝试</th>
              <th className="py-2 pr-3 font-medium">创建时间</th>
              <th className="py-2 font-medium">操作</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.items.map((job) => (
              <tr key={job.id}>
                <td className="py-2 pr-3 font-mono text-xs">{job.id.slice(0, 8)}…</td>
                <td className="py-2 pr-3 text-xs">{job.kind}</td>
                <td className="max-w-32 truncate py-2 pr-3 text-xs text-slate-500">
                  {job.project_id ? job.project_id.slice(0, 8) + '…' : '—'}
                </td>
                <td className="py-2 pr-3">
                  <StatusBadge status={job.status} />
                  {job.error && (
                    <p className="mt-1 max-w-64 truncate text-xs text-red-500" title={job.error}>
                      {job.error}
                    </p>
                  )}
                </td>
                <td className="py-2 pr-3 text-slate-500">{job.attempt}</td>
                <td className="py-2 pr-3 text-xs text-slate-500">
                  {new Date(job.created_at).toLocaleString()}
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
  )
}
