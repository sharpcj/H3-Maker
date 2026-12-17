import { useState } from 'react'
import {
  BadgeCheckIcon,
  CircleAlertIcon,
  ClapperboardIcon,
  PlayIcon,
  ShieldCheckIcon,
  UploadIcon,
} from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAccounts, usePublishRuns, useRendersChecks, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { EmptyState, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { formatDuration } from '@/lib/utils'
import type { Render } from '@/api/types'

const NONE_VALUE = '__none__'

interface PanelProps {
  taskId: string
  onChanged: () => void
}

// ---------- 合成面板 ----------

export function ComposePanel({ taskId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const storyboard = workbench?.storyboards?.[0] ?? null
  const composition = workbench?.composition ?? null
  const renders = workbench?.renders ?? []

  const [subtitleEnabled, setSubtitleEnabled] = useState(true)
  const [font, setFont] = useState('Sans')
  const [fontSize, setFontSize] = useState(24)
  const [color, setColor] = useState('#FFFFFF')
  const [width, setWidth] = useState(1280)
  const [height, setHeight] = useState(720)
  const fps = 24

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    onChanged()
  }

  const buildTimeline = () => {
    const timeline: { shot_output_id: string; start_ms: number; end_ms: number; start_frame?: number; end_frame?: number }[] = []
    for (const shot of storyboard?.shots ?? []) {
      const selected = shot.outputs.find((output) => output.is_selected)
      if (selected) {
        timeline.push({ shot_output_id: selected.id, start_ms: shot.start_ms, end_ms: shot.end_ms,
          ...(shot.start_frame != null && shot.end_frame != null ? { start_frame: shot.start_frame, end_frame: shot.end_frame } : {}) })
      }
    }
    return timeline
  }

  const saveComposition = async (thenRender?: 'full' | 'preview') => {
    const timeline = buildTimeline()
    if (timeline.length === 0) {
      alert('没有已选中的镜头版本，请先生成并选择镜头')
      return
    }
    try {
      const saved = await api.saveComposition(taskId, {
        timeline,
        subtitle_style: { enabled: subtitleEnabled, font, font_size: fontSize, color },
        output_spec: { width, height, fps },
      })
      invalidate()
      if (thenRender) {
        await api.createRender(taskId, {
          composition_revision_id: saved.id,
          preview: thenRender === 'preview',
        })
        invalidate()
      }
    } catch (composeError) {
      alert(errorMessage(composeError))
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>合成配置</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-5">
          <p className="text-xs text-muted-foreground">按 24 FPS 保留帧数裁齐画面，按原曲时间轴拼接；成片使用完整原曲音轨，各镜头自带音频会被替换。完整成片需要覆盖原曲全长。</p>
          <div className="grid gap-4 text-sm md:grid-cols-3">
            <label className="flex cursor-pointer items-center gap-2.5 md:col-span-3">
              <Switch checked={subtitleEnabled} onCheckedChange={setSubtitleEnabled} />
              启用字幕（按句显示）
            </label>
            <div className="flex flex-col gap-1.5">
              <Label>字体</Label>
              <Input value={font} onChange={(event) => setFont(event.target.value)} />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>字号</Label>
              <Input
                type="number"
                value={fontSize}
                onChange={(event) => setFontSize(Number(event.target.value))}
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>颜色</Label>
              <Input
                value={color}
                onChange={(event) => setColor(event.target.value)}
                className="font-mono text-xs"
              />
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>宽 × 高</Label>
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  value={width}
                  onChange={(event) => setWidth(Number(event.target.value))}
                />
                <span className="text-muted-foreground">×</span>
                <Input
                  type="number"
                  value={height}
                  onChange={(event) => setHeight(Number(event.target.value))}
                />
              </div>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>FPS</Label>
              <Input
                type="number"
                value={fps}
                readOnly
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2 border-t pt-4">
            <Button variant="outline" onClick={() => saveComposition()}>保存配置</Button>
            <Button variant="secondary" onClick={() => saveComposition('preview')}>
              <PlayIcon />
              预览渲染
            </Button>
            <Button onClick={() => saveComposition('full')}>
              <ClapperboardIcon />
              完整成片
            </Button>
            {composition && (
              <span className="ml-auto text-xs text-muted-foreground">
                配置 revision={composition.revision} · 时间轴 {composition.timeline.length} 段
              </span>
            )}
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>成片（{renders.length}）</CardTitle>
        </CardHeader>
        <CardContent>
          {renders.length === 0 ? (
            <EmptyState title="暂无成片" description="配置合成参数后点击「完整成片」开始渲染。" />
          ) : (
            <ul className="flex flex-col gap-4">
              {renders.map((render) => (
                <li key={render.id} className="rounded-lg border p-4">
                  <div className="mb-2 flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-slate-500">{render.id.slice(0, 8)}…</span>
                    <StatusBadge status={render.status} />
                    {render.duration_ms != null && (
                      <span className="text-xs text-muted-foreground">
                        {formatDuration(render.duration_ms)}
                      </span>
                    )}
                  </div>
                  {render.status === 'succeeded' && Boolean(render.specs.manifest_path) && <a className="mb-2 block text-xs text-primary underline" href={api.renderManifestUrl(render.id)}>下载合成分镜与校验记录</a>}
                  {render.error && <p className="mb-2 text-xs text-red-500">{render.error}</p>}
                  {render.status === 'succeeded' && render.video_asset_id && (
                    <video
                      controls
                      src={api.assetContentUrl(render.video_asset_id)}
                      className="w-full rounded-lg bg-black"
                    />
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

// ---------- 检查面板 ----------

const MANUAL_ITEMS = [
  { code: 'character_consistency', label: '角色一致性' },
  { code: 'action_quality', label: '动作自然度' },
  { code: 'transition', label: '转场' },
  { code: 'lyrics_correctness', label: '歌词正确性' },
  { code: 'subtitle_readability', label: '字幕可读性' },
  { code: 'av_sync', label: '音画同步' },
]

export function ChecksPanel({ taskId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const renders = (workbench?.renders ?? []).filter((render) => render.status === 'succeeded')
  const [selectedRender, setSelectedRender] = useState<Render | null>(null)
  const [manualChecked, setManualChecked] = useState<Record<string, boolean>>({})

  const activeRender = selectedRender ?? renders[0] ?? null
  const { data: reports } = useRendersChecks(activeRender?.id)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    queryClient.invalidateQueries({ queryKey: ['checks', activeRender?.id] })
    onChanged()
  }

  const latestAuto = (reports ?? []).find((report) => report.kind === 'auto') ?? null
  const latestManual = (reports ?? []).find((report) => report.kind === 'manual') ?? null
  const confirmed = Boolean(latestManual?.human_confirmed)

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle>自动检查</CardTitle>
          {renders.length > 0 && (
            <div className="flex items-center gap-2">
              <Select
                value={activeRender?.id ?? NONE_VALUE}
                onValueChange={(value) =>
                  setSelectedRender(renders.find((render) => render.id === value) ?? null)
                }
              >
                <SelectTrigger className="w-56">
                  <SelectValue placeholder="选择成片" />
                </SelectTrigger>
                <SelectContent>
                  {renders.map((render) => (
                    <SelectItem key={render.id} value={render.id}>
                      成片 {render.id.slice(0, 8)}…（{formatDuration(render.duration_ms)}）
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              <Button
                variant="outline"
                size="sm"
                disabled={!activeRender}
                onClick={async () => {
                  if (!activeRender) return
                  try {
                    await api.startAutoCheck(activeRender.id)
                    invalidate()
                  } catch (checkError) {
                    alert(errorMessage(checkError))
                  }
                }}
              >
                <ShieldCheckIcon />
                运行自动检查
              </Button>
              {latestAuto && <StatusBadge status={latestAuto.passed ? 'succeeded' : 'failed'} />}
            </div>
          )}
        </CardHeader>
        <CardContent>
          {renders.length === 0 ? (
            <EmptyState title="尚无成功成片" description="渲染成功后才能运行自动检查。" />
          ) : latestAuto ? (
            <ul className="flex flex-col gap-1.5">
              {latestAuto.items.map((item, index) => (
                <li
                  key={index}
                  className="flex items-center gap-2.5 rounded-lg bg-slate-50 px-3 py-2 text-sm"
                >
                  <span
                    className={
                      item.level === 'block'
                        ? 'text-red-500'
                        : item.level === 'warn'
                          ? 'text-amber-500'
                          : 'text-emerald-500'
                    }
                  >
                    {item.level === 'block' ? (
                      <CircleAlertIcon className="size-4" />
                    ) : item.level === 'warn' ? (
                      <CircleAlertIcon className="size-4" />
                    ) : (
                      <BadgeCheckIcon className="size-4" />
                    )}
                  </span>
                  <span className="text-slate-700">{item.message}</span>
                  <span className="ml-auto text-xs uppercase text-slate-400">{item.level}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">尚未运行自动检查。</p>
          )}
        </CardContent>
      </Card>

      {activeRender && (
        <Card>
          <CardHeader>
            <CardTitle>人工检查</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-col gap-4">
            <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
              {MANUAL_ITEMS.map((item) => (
                <li key={item.code}>
                  <label className="flex cursor-pointer items-center gap-2.5 rounded-lg border px-3 py-2.5 text-sm hover:bg-slate-50">
                    <Switch
                      checked={manualChecked[item.code] ?? false}
                      onCheckedChange={(checked) =>
                        setManualChecked((prev) => ({ ...prev, [item.code]: checked }))
                      }
                    />
                    {item.label}
                  </label>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-center gap-3 border-t pt-4">
              <Button
                onClick={async () => {
                  const items = MANUAL_ITEMS.filter((item) => manualChecked[item.code]).map(
                    (item) => ({
                      code: item.code,
                      level: 'info' as const,
                      message: `${item.label}：已人工确认`,
                    }),
                  )
                  try {
                    await api.saveManualCheck(activeRender.id, items, true)
                    invalidate()
                  } catch (manualError) {
                    alert(errorMessage(manualError))
                  }
                }}
              >
                <BadgeCheckIcon />
                确认成片（人工检查通过）
              </Button>
              {confirmed && <span className="text-sm text-emerald-600">已确认，可进入发布</span>}
            </div>
            <p className="text-xs text-muted-foreground">
              自动检查不保证艺术质量与内容合规；发布前必须完成必要技术检查并由用户确认成片。
            </p>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

// ---------- 发布面板 ----------

export function PublishPanel({ taskId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const { data: accounts } = useAccounts()
  const renders = (workbench?.renders ?? []).filter((render) => render.status === 'succeeded')
  const [renderId, setRenderId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [title, setTitle] = useState('')

  const activeRender = renderId || renders[0]?.id || ''
  const { data: publishRuns } = usePublishRuns(activeRender || undefined)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    queryClient.invalidateQueries({ queryKey: ['publish-runs', activeRender] })
    onChanged()
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle>发布</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="grid gap-4 text-sm md:grid-cols-3">
            <div className="flex flex-col gap-1.5">
              <Label>成片</Label>
              <Select value={activeRender || NONE_VALUE} onValueChange={setRenderId}>
                <SelectTrigger>
                  <SelectValue placeholder="选择成片" />
                </SelectTrigger>
                <SelectContent>
                  {renders.map((render) => (
                    <SelectItem key={render.id} value={render.id}>
                      成片 {render.id.slice(0, 8)}…（{formatDuration(render.duration_ms)}）
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>目标账号</Label>
              <Select value={accountId || NONE_VALUE} onValueChange={setAccountId}>
                <SelectTrigger>
                  <SelectValue placeholder="选择账号" />
                </SelectTrigger>
                <SelectContent>
                  {(accounts ?? []).map((account) => (
                    <SelectItem key={account.id} value={account.id}>
                      {account.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="flex flex-col gap-1.5">
              <Label>标题</Label>
              <Input value={title} onChange={(event) => setTitle(event.target.value)} />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-3 border-t pt-4">
            <Button disabled={!activeRender || !accountId} onClick={async () => {
              try {
                await api.createPublishRun(activeRender, { account_id: accountId, title })
                invalidate()
              } catch (publishError) {
                alert(errorMessage(publishError))
              }
            }}>
              <UploadIcon />
              发起发布
            </Button>
            <p className="text-xs text-muted-foreground">
              需先通过自动检查并人工确认成片；相同成片与账号重复提交会被拦截。发布由用户手动发起。
            </p>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>发布记录</CardTitle>
        </CardHeader>
        <CardContent>
          {!activeRender ? (
            <EmptyState title="暂无成片" />
          ) : (publishRuns ?? []).length === 0 ? (
            <EmptyState title="暂无发布记录" />
          ) : (
            <ul className="divide-y divide-slate-100 rounded-lg border text-sm">
              {(publishRuns ?? []).map((run) => (
                <li key={run.id} className="flex flex-col gap-1 px-4 py-3">
                  <div className="flex items-center justify-between gap-2">
                    <span className="min-w-0 truncate font-medium">
                      {run.title || `发布 ${run.id.slice(0, 8)}`}
                    </span>
                    <StatusBadge status={run.status} />
                  </div>
                  {run.platform_url && (
                    <a
                      href={run.platform_url}
                      className="truncate text-xs text-indigo-600 hover:underline"
                    >
                      {run.platform_url}
                    </a>
                  )}
                  {run.platform_work_id && (
                    <span className="text-xs text-muted-foreground">
                      作品标识：{run.platform_work_id}
                    </span>
                  )}
                  {run.error && <p className="text-xs text-red-500">{run.error}</p>}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}