import { Link, useParams } from 'react-router-dom'
import {
  CheckIcon,
  CircleDashedIcon,
  FlaskConicalIcon,
} from 'lucide-react'

import {
  errorMessage,
  useCancelJob,
  useProject,
  useProjectJobs,
  useSubmitRun,
  useWorkbench,
} from '@/api/hooks'
import { isJobActive } from '@/api/types'
import { EmptyState, PageHeader, StatusBadge, jobKindLabel } from '@/components/common'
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
import { cn, formatTime } from '@/lib/utils'
import { InputsPanel, LyricsPanel } from './panels'
import { ChecksPanel, ComposePanel, PublishPanel } from './production-panels'
import { StoryboardPanel } from './storyboard-panel'

const TAB_ITEMS = [
  { key: 'overview', label: '概览' },
  { key: 'input', label: '输入' },
  { key: 'lyrics', label: '歌曲与歌词' },
  { key: 'storyboard', label: '分镜' },
  { key: 'compose', label: '合成' },
  { key: 'checks', label: '检查' },
  { key: 'publish', label: '发布' },
] as const

export function ProjectDetailPage() {
  const { projectId } = useParams<{ projectId: string }>()
  const { data: project } = useProject(projectId)
  const { data: workbench } = useWorkbench(projectId)

  const confirmed = (workbench?.storyboards ?? [])[0]?.status === 'confirmed'
  const hasRender = (workbench?.renders ?? []).some((render) => render.status === 'succeeded')

  const steps = [
    { label: '素材与输入', done: Boolean(workbench?.input?.main_audio_asset_id) },
    { label: '歌曲/歌词', done: (workbench?.lyrics ?? []).length > 0 },
    { label: '分镜确认', done: confirmed },
    { label: '生成与合成', done: hasRender },
    { label: '检查与发布', done: hasRender },
  ]

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/" className="hover:text-indigo-600 hover:underline">项目</Link>
        <span>/</span>
        <span className="font-medium text-foreground">{project?.name ?? '…'}</span>
      </div>

      <PageHeader
        title={project?.name ?? '项目工作台'}
        description={project?.goal || '按标签推进：输入 → 歌词 → 分镜 → 合成 → 检查 → 发布'}
      />

      {/* 工作流步骤条 */}
      <Card>
        <CardContent className="flex flex-wrap items-center gap-y-3">
          {steps.map((step, index) => (
            <div key={step.label} className="flex items-center">
              {index > 0 && (
                <span
                  className={cn(
                    'mx-3 h-px w-8 sm:w-12',
                    step.done ? 'bg-indigo-300' : 'bg-slate-200',
                  )}
                />
              )}
              <span
                className={cn(
                  'flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[13px] font-medium',
                  step.done
                    ? 'bg-indigo-50 text-indigo-700'
                    : 'bg-slate-100 text-slate-500',
                )}
              >
                {step.done ? (
                  <CheckIcon className="size-3.5" />
                ) : (
                  <CircleDashedIcon className="size-3.5" />
                )}
                {step.label}
              </span>
            </div>
          ))}
        </CardContent>
      </Card>

      <Tabs defaultValue="overview">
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

        <TabsContent value="overview">
          <OverviewPanel projectId={projectId!} />
        </TabsContent>
        <TabsContent value="input">
          {projectId && <InputsPanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="lyrics">
          {projectId && <LyricsPanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="storyboard">
          {projectId && <StoryboardPanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="compose">
          {projectId && <ComposePanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="checks">
          {projectId && <ChecksPanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
        <TabsContent value="publish">
          {projectId && <PublishPanel projectId={projectId} onChanged={() => undefined} />}
        </TabsContent>
      </Tabs>
    </div>
  )
}

function OverviewPanel({ projectId }: { projectId: string }) {
  const { data: jobPage } = useProjectJobs(projectId)
  const submitRun = useSubmitRun(projectId)
  const cancelJob = useCancelJob()
  const jobs = jobPage?.items ?? []

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <CardTitle>任务记录</CardTitle>
          <Button
            variant="outline"
            size="sm"
            onClick={() => submitRun.mutate({ stages: 3, stage_seconds: 0.4 })}
            disabled={submitRun.isPending}
          >
            <FlaskConicalIcon />
            模拟生成任务
          </Button>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {submitRun.isError && (
            <p className="text-sm text-red-600">{errorMessage(submitRun.error)}</p>
          )}
          {jobs.length === 0 ? (
            <EmptyState title="暂无任务" description="提交任务后，执行进度会实时显示在这里。" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>任务</TableHead>
                  <TableHead>类型</TableHead>
                  <TableHead>状态</TableHead>
                  <TableHead>创建时间</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {jobs.map((job) => (
                  <TableRow key={job.id}>
                    <TableCell className="font-mono text-xs text-slate-500">
                      {job.id.slice(0, 8)}…
                    </TableCell>
                    <TableCell className="text-sm">{jobKindLabel(job.kind)}</TableCell>
                    <TableCell>
                      <StatusBadge status={job.status} />
                      {job.error && (
                        <p className="mt-1 max-w-md truncate text-xs text-red-500" title={job.error}>
                          {job.error}
                        </p>
                      )}
                    </TableCell>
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