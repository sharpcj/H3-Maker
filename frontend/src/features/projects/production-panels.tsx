import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useAccounts, usePublishRuns, useRendersChecks, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, EmptyState, StatusBadge } from '@/components/ui'
import type { Render } from '@/api/types'

interface PanelProps {
  projectId: string
  onChanged: () => void
}

// ---------- 合成面板 ----------

export function ComposePanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const storyboard = workbench?.storyboards?.[0] ?? null
  const composition = workbench?.composition ?? null
  const renders = workbench?.renders ?? []

  const [subtitleEnabled, setSubtitleEnabled] = useState(true)
  const [font, setFont] = useState('Sans')
  const [fontSize, setFontSize] = useState(24)
  const [color, setColor] = useState('#FFFFFF')
  const [width, setWidth] = useState(1280)
  const [height, setHeight] = useState(720)
  const [fps, setFps] = useState(30)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
    onChanged()
  }

  const buildTimeline = () => {
    const timeline: { shot_output_id: string; start_ms: number; end_ms: number }[] = []
    for (const shot of storyboard?.shots ?? []) {
      const selected = shot.outputs.find((output) => output.is_selected)
      if (selected) {
        timeline.push({ shot_output_id: selected.id, start_ms: shot.start_ms, end_ms: shot.end_ms })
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
      const saved = await api.saveComposition(projectId, {
        timeline,
        subtitle_style: { enabled: subtitleEnabled, font, font_size: fontSize, color },
        output_spec: { width, height, fps },
      })
      invalidate()
      if (thenRender) {
        await api.createRender(projectId, { composition_revision_id: saved.id, preview: thenRender === 'preview' })
        invalidate()
      }
    } catch (composeError) {
      alert(errorMessage(composeError))
    }
  }

  return (
    <div className="space-y-4">
      <Card title="合成配置">
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <label className="flex items-center gap-2">
            <input type="checkbox" checked={subtitleEnabled} onChange={(event) => setSubtitleEnabled(event.target.checked)} />
            启用字幕（按句显示）
          </label>
          <label className="flex items-center gap-2">
            字体
            <input value={font} onChange={(event) => setFont(event.target.value)} className="w-24 rounded border border-slate-300 px-2 py-1" />
          </label>
          <label className="flex items-center gap-2">
            字号
            <input type="number" value={fontSize} onChange={(event) => setFontSize(Number(event.target.value))} className="w-20 rounded border border-slate-300 px-2 py-1" />
          </label>
          <label className="flex items-center gap-2">
            颜色
            <input value={color} onChange={(event) => setColor(event.target.value)} className="w-24 rounded border border-slate-300 px-2 py-1 font-mono text-xs" />
          </label>
          <label className="flex items-center gap-2">
            宽
            <input type="number" value={width} onChange={(event) => setWidth(Number(event.target.value))} className="w-20 rounded border border-slate-300 px-2 py-1" />
          </label>
          <label className="flex items-center gap-2">
            高 <input type="number" value={height} onChange={(event) => setHeight(Number(event.target.value))} className="w-20 rounded border border-slate-300 px-2 py-1" />
            FPS <input type="number" value={fps} onChange={(event) => setFps(Number(event.target.value))} className="w-16 rounded border border-slate-300 px-2 py-1" />
          </label>
        </div>
        <div className="mt-3 flex gap-2">
          <Button variant="ghost" onClick={() => saveComposition()}>保存配置</Button>
          <Button onClick={() => saveComposition('preview')}>预览渲染（短片段）</Button>
          <Button onClick={() => saveComposition('full')}>完整成片</Button>
        </div>
        {composition && (
          <p className="mt-2 text-xs text-slate-400">
            当前配置 revision={composition.revision} · 时间轴 {composition.timeline.length} 段
          </p>
        )}
      </Card>

      <Card title={`成片（${renders.length}）`}>
        {renders.length === 0 && <EmptyState>暂无成片</EmptyState>}
        <ul className="divide-y divide-slate-100 text-sm">
          {renders.map((render) => (
            <li key={render.id} className="py-2">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs text-slate-500">{render.id.slice(0, 8)}…</span>
                <StatusBadge status={render.status as never} />
              </div>
              {render.error && <p className="mt-1 text-xs text-red-500">{render.error}</p>}
              {render.status === 'succeeded' && render.video_asset_id && (
                <video controls src={api.assetContentUrl(render.video_asset_id)} className="mt-2 w-full rounded" />
              )}
            </li>
          ))}
        </ul>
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

export function ChecksPanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const renders = (workbench?.renders ?? []).filter((render) => render.status === 'succeeded')
  const [selectedRender, setSelectedRender] = useState<Render | null>(null)
  const [manualChecked, setManualChecked] = useState<Record<string, boolean>>({})

  const activeRender = selectedRender ?? renders[0] ?? null
  const { data: reports } = useRendersChecks(activeRender?.id)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
    queryClient.invalidateQueries({ queryKey: ['checks', activeRender?.id] })
    onChanged()
  }

  const latestAuto = (reports ?? []).find((report) => report.kind === 'auto') ?? null
  const latestManual = (reports ?? []).find((report) => report.kind === 'manual') ?? null
  const confirmed = Boolean(latestManual?.human_confirmed)

  return (
    <div className="space-y-4">
      <Card title="自动检查">
        {renders.length === 0 ? (
          <EmptyState>尚无成功成片</EmptyState>
        ) : (
          <>
            <select
              value={activeRender?.id ?? ''}
              onChange={(event) => setSelectedRender(renders.find((render) => render.id === event.target.value) ?? null)}
              className="mb-2 rounded-md border border-slate-300 bg-white px-2 py-1 text-sm"
            >
              {renders.map((render) => (
                <option key={render.id} value={render.id}>
                  成片 {render.id.slice(0, 8)}…（{(render.duration_ms ?? 0) / 1000 | 0}s）
                </option>
              ))}
            </select>
            <div className="flex items-center gap-2">
              <Button
                variant="ghost"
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
                运行自动检查
              </Button>
              {latestAuto && <StatusBadge status={latestAuto.passed ? 'succeeded' : 'failed'} />}
            </div>
            {latestAuto && (
              <ul className="mt-2 divide-y divide-slate-100 text-sm">
                {latestAuto.items.map((item, index) => (
                  <li key={index} className="flex items-center gap-2 py-1.5">
                    <span
                      className={`rounded px-1.5 py-0.5 text-xs ${
                        item.level === 'block'
                          ? 'bg-red-100 text-red-700'
                          : item.level === 'warn'
                            ? 'bg-amber-100 text-amber-700'
                            : 'bg-slate-100 text-slate-600'
                      }`}
                    >
                      {item.level}
                    </span>
                    <span className="text-slate-700">{item.message}</span>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </Card>

      {activeRender && (
        <Card title="人工检查">
          <ul className="divide-y divide-slate-100 text-sm">
            {MANUAL_ITEMS.map((item) => (
              <li key={item.code} className="flex items-center gap-2 py-1.5">
                <input
                  type="checkbox"
                  checked={manualChecked[item.code] ?? false}
                  onChange={(event) => setManualChecked((prev) => ({ ...prev, [item.code]: event.target.checked }))}
                />
                <span>{item.label}</span>
              </li>
            ))}
          </ul>
          <div className="mt-2 flex items-center gap-2">
            <Button
              onClick={async () => {
                const items = MANUAL_ITEMS.filter((item) => manualChecked[item.code]).map((item) => ({
                  code: item.code,
                  level: 'info' as const,
                  message: `${item.label}：已人工确认`,
                }))
                try {
                  await api.saveManualCheck(activeRender.id, items, true)
                  invalidate()
                } catch (manualError) {
                  alert(errorMessage(manualError))
                }
              }}
            >
              确认成片（人工检查通过）
            </Button>
            {confirmed && <span className="text-xs text-green-600">已确认，可进入发布</span>}
          </div>
          <p className="mt-2 text-xs text-slate-400">
            自动检查不保证艺术质量与内容合规；发布前必须完成必要技术检查并由用户确认成片。
          </p>
        </Card>
      )}
    </div>
  )
}

// ---------- 发布面板 ----------

export function PublishPanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const { data: accounts } = useAccounts()
  const renders = (workbench?.renders ?? []).filter((render) => render.status === 'succeeded')
  const [renderId, setRenderId] = useState('')
  const [accountId, setAccountId] = useState('')
  const [title, setTitle] = useState('')

  const activeRender = renderId || renders[0]?.id || ''
  const { data: publishRuns } = usePublishRuns(activeRender || undefined)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
    queryClient.invalidateQueries({ queryKey: ['publish-runs', activeRender] })
    onChanged()
  }

  return (
    <div className="space-y-4">
      <Card title="发布">
        <div className="grid gap-3 text-sm sm:grid-cols-3">
          <div>
            <label className="mb-1 block text-xs text-slate-500">成片</label>
            <select value={activeRender} onChange={(event) => setRenderId(event.target.value)} className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5">
              {renders.map((render) => (
                <option key={render.id} value={render.id}>成片 {render.id.slice(0, 8)}…</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-500">目标账号</label>
            <select value={accountId} onChange={(event) => setAccountId(event.target.value)} className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5">
              <option value="">选择账号</option>
              {(accounts ?? []).map((account) => (
                <option key={account.id} value={account.id}>{account.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-500">标题</label>
            <input value={title} onChange={(event) => setTitle(event.target.value)} className="w-full rounded-md border border-slate-300 px-2 py-1.5" />
          </div>
        </div>
        <div className="mt-3">
          <Button
            disabled={!activeRender || !accountId}
            onClick={async () => {
              try {
                await api.createPublishRun(activeRender, { account_id: accountId, title })
                invalidate()
              } catch (publishError) {
                alert(errorMessage(publishError))
              }
            }}
          >
            发起发布
          </Button>
          <p className="mt-2 text-xs text-slate-400">
            需先通过自动检查并人工确认成片；相同成片与账号重复提交会被拦截。发布由用户手动发起。
          </p>
        </div>
      </Card>

      <Card title="发布记录">
        {!activeRender && <EmptyState>暂无成片</EmptyState>}
        {activeRender && (publishRuns ?? []).length === 0 && <EmptyState>暂无发布记录</EmptyState>}
        {activeRender && (
          <ul className="divide-y divide-slate-100 text-sm">
            {(publishRuns ?? []).map((run) => (
              <li key={run.id} className="py-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate">{run.title || run.id.slice(0, 8)}</span>
                  <StatusBadge status={run.status as never} />
                </div>
                {run.platform_url && (
                  <a href={run.platform_url} className="text-xs text-blue-600 hover:underline">
                    {run.platform_url}
                  </a>
                )}
                {run.platform_work_id && (
                  <span className="ml-2 text-xs text-slate-400">作品标识：{run.platform_work_id}</span>
                )}
                {run.error && <p className="mt-1 text-xs text-red-500">{run.error}</p>}
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
