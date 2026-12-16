import { useState } from 'react'
import { ListChecksIcon } from 'lucide-react'

import { errorMessage, useCancelJob, useJobs } from '@/api/hooks'
import { isJobActive, type JobStatus } from '@/api/types'
import { EmptyState, PageHeader, StatusBadge, jobKindLabel } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatTime, shortId } from '@/lib/utils'

const NONE_VALUE = '__none__'

const STATUS_OPTIONS: Array<{ value: string; label: string }> = [
  { value: NONE_VALUE, label: '全部状态' },
  { value: 'queued', label: '排队中' },
  { value: 'running', label: '运行中' },
  { value: 'waiting_external', label: '等待外部服务' },
  { value: 'succeeded', label: '成功' },
  { value: 'failed', label: '失败' },
  { value: 'cancelled', label: '已取消' },
  { value: 'needs_attention', label: '需人工核实' },
]

export function JobsPage() {
  const [status, setStatus] = useState('')
  const { data, error } = useJobs((status || undefined) as JobStatus | undefined)
  const cancelJob = useCancelJob()

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="任务中心"
        description="所有后台任务（生成、导入、合成、检查、发布）的执行记录。"
        actions={
          <div className="flex items-center gap-2">
            <Select value={status || NONE_VALUE} onValueChange={setStatus}>
              <SelectTrigger className="w-40">
                <SelectValue placeholder="全部状态" />
              </SelectTrigger>
              <SelectContent>
                {STATUS_OPTIONS.map((option) => (
                  <SelectItem key={option.value} value={option.value}>
                    {option.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <span className="text-sm text-muted-foreground">共 {data?.meta.total ?? 0} 条</span>
          </div>
        }
      />

      <Card>
        <CardContent>
          {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
          {data && data.items.length === 0 && (
            <EmptyState
              icon={<ListChecksIcon className="size-5" />}
              title="没有符合条件的任务"
            />
          )}
          {data && data.items.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>任务</TableHead>
                  <TableHead>类型</TableHead>
                  <TableHead>项目</TableHead>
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
                    <TableCell className="font-mono text-xs text-muted-foreground">
                      {job.project_id ? shortId(job.project_id) : '—'}
                    </TableCell>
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
        </CardContent>
      </Card>
    </div>
  )
}