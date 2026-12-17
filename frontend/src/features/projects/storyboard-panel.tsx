import { useEffect, useState } from 'react'
import { CheckIcon, ClapperboardIcon, FilmIcon, SparklesIcon } from 'lucide-react'
import { useQuery, useQueryClient } from '@tanstack/react-query'

import { errorMessage, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { EmptyState, StatusBadge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Separator } from '@/components/ui/separator'
import { formatDuration } from '@/lib/utils'
import type { Shot } from '@/api/types'

interface PanelProps {
  taskId: string
  onChanged: () => void
}

export function StoryboardPanel({ taskId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const storyboard = workbench?.storyboards?.[0] ?? null
  const [audioJobId, setAudioJobId] = useState('')
  const { data: audioJob } = useQuery({ queryKey: ['job', audioJobId], enabled: Boolean(audioJobId),
    queryFn: () => api.getJob(audioJobId),
    refetchInterval: query => ['queued', 'running', 'waiting_external'].includes(query.state.data?.status ?? '') ? 1000 : false })
  const preparing = Boolean(audioJobId && (!audioJob || ['queued', 'running'].includes(audioJob.status)))

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    onChanged()
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle>分镜规划</CardTitle>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={storyboard?.status !== 'confirmed' || preparing} onClick={async () => {
              try { const job = await api.prepareAudio(taskId); setAudioJobId(job.job_id); invalidate() } catch (error) { alert(errorMessage(error)) }
            }}>{preparing ? '准备音频中…' : '准备全部驱动音频'}</Button>
            <Button
              variant="outline"
              size="sm"
              onClick={async () => {
                try {
                  await api.startStoryboard(taskId)
                  invalidate()
                } catch (storyboardError) {
                  alert(errorMessage(storyboardError))
                }
              }}
            >
              <SparklesIcon />
              生成分镜草案
            </Button>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {audioJob?.error && <p className="text-sm text-destructive">{audioJob.error}</p>}
          {audioJob?.status === 'succeeded' && <a className="text-sm text-primary underline" href={api.audioManifestUrl(audioJobId)}>下载驱动音频分镜记录</a>}
          {storyboard ? (
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={storyboard.status} />
              <span className="text-sm text-muted-foreground">
                {storyboard.shots.length} 个镜头
              </span>
              {storyboard.status === 'draft' && (
                <Button
                  size="sm"
                  onClick={async () => {
                    try {
                      await api.patchStoryboard(storyboard.id, {
                        revision: storyboard.revision,
                        status: 'confirmed',
                      })
                      invalidate()
                    } catch (patchError) {
                      alert(errorMessage(patchError))
                    }
                  }}
                >
                  <CheckIcon />
                  确认分镜
                </Button>
              )}
              {storyboard.note && (
                <span className="w-full text-xs text-muted-foreground">{storyboard.note}</span>
              )}
            </div>
          ) : (
            <EmptyState
              icon={<ClapperboardIcon className="size-5" />}
              title="尚未生成分镜"
              description="完成歌曲与歌词后，可生成分镜草案供人工确认。"
            />
          )}
        </CardContent>
      </Card>

      {(storyboard?.shots ?? []).map((shot) => (
        <ShotCard
          key={shot.id}
          shot={shot}
          confirmed={storyboard!.status === 'confirmed'}
          onChanged={invalidate}
        />
      ))}
    </div>
  )
}

function ShotCard({
  shot,
  confirmed,
  onChanged,
}: {
  shot: Shot
  confirmed: boolean
  onChanged: () => void
}) {
  const [promptText, setPromptText] = useState('')
  const [first, setFirst] = useState(shot.start_frame ?? Math.round(shot.start_ms * 24 / 1000))
  const [last, setLast] = useState(shot.end_frame ?? Math.round(shot.end_ms * 24 / 1000))
  const [generationSeconds, setGenerationSeconds] = useState(shot.generation_duration_seconds?.toString() ?? '')
  useEffect(() => {
    setFirst(shot.start_frame ?? Math.round(shot.start_ms * 24 / 1000))
    setLast(shot.end_frame ?? Math.round(shot.end_ms * 24 / 1000))
    setGenerationSeconds(shot.generation_duration_seconds?.toString() ?? '')
  }, [shot.revision, shot.start_frame, shot.end_frame, shot.start_ms, shot.end_ms, shot.generation_duration_seconds])
  const selected = shot.outputs.find((output) => output.is_selected) ?? null

  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle className="flex items-center gap-2">
          <span className="flex size-6 items-center justify-center rounded-md bg-indigo-50 text-xs font-bold text-indigo-600">
            {shot.seq}
          </span>
          镜头 {shot.seq}
          <span className="text-xs font-normal text-muted-foreground">
            {formatDuration(shot.start_ms)} → {formatDuration(shot.end_ms)}
          </span>
        </CardTitle>
        <div className="flex items-center gap-2">
          {selected && (
            <span className="text-xs text-emerald-600">
              已选 {formatDuration(Number(selected.actual_info.duration_ms ?? 0))}
            </span>
          )}
          <Button
            size="sm"
            disabled={!confirmed}
            onClick={async () => {
              try {
                await api.generateShot(shot.id)
                onChanged()
              } catch (generateError) {
                alert(errorMessage(generateError))
              }
            }}
          >
            <FilmIcon />
            生成镜头
          </Button>
        </div>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        {!confirmed && <p className="text-xs text-amber-600">需先确认分镜才能生成镜头。</p>}
        <div className="flex flex-wrap items-end gap-3">
          <label className="space-y-1 text-xs">开始帧（含）<Input className="w-28" type="number" min={0} step={1} value={first} onChange={e => setFirst(Number(e.target.value))} /></label>
          <label className="space-y-1 text-xs">结束帧（不含）<Input className="w-28" type="number" min={1} step={1} value={last} onChange={e => setLast(Number(e.target.value))} /></label>
          <label className="space-y-1 text-xs">生成时长（秒，留空自动）<Input className="w-40" type="number" min={1} step={1} value={generationSeconds} onChange={e => setGenerationSeconds(e.target.value)} /></label>
          <Button variant="outline" size="sm" disabled={last <= first} onClick={async () => {
            try {
              await api.patchShot(shot.id, { revision: shot.revision, start_frame: first, end_frame: last,
                generation_duration_seconds: generationSeconds ? Number(generationSeconds) : null })
              onChanged()
            } catch (error) { alert(errorMessage(error)) }
          }}>保存时间轴</Button>
          <span className="text-xs text-muted-foreground">24 FPS · 保留 {last - first} 帧 / {((last - first) / 24).toFixed(3)} 秒</span>
        </div>
        <p className="text-xs text-muted-foreground">驱动 WAV 为 32 kHz 双声道；生成时长向上取整，尾部不足补静音。修改时间轴后需重新准备音频并生成镜头。</p>
        {shot.drive_audio_asset_id && <div className="space-y-2">
          <p className="text-xs">驱动音频：{shot.audio_preparation.generation_seconds}s · 最终保留 {shot.audio_preparation.keep_frames} 帧 · 补静音 {shot.audio_preparation.padding_seconds}s</p>
          <audio className="w-full" controls src={api.assetContentUrl(shot.drive_audio_asset_id)} />
        </div>}

        <dl className="grid gap-x-8 gap-y-1.5 text-sm md:grid-cols-2">
          <div className="flex gap-2">
            <dt className="shrink-0 text-muted-foreground">场景</dt>
            <dd className="min-w-0">{shot.scene}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="shrink-0 text-muted-foreground">角色</dt>
            <dd className="min-w-0">{shot.character ?? '—'}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="shrink-0 text-muted-foreground">动作</dt>
            <dd className="min-w-0">{shot.action}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="shrink-0 text-muted-foreground">运镜 / 情绪</dt>
            <dd className="min-w-0">{shot.camera} · {shot.emotion}</dd>
          </div>
          <div className="flex gap-2">
            <dt className="shrink-0 text-muted-foreground">衔接</dt>
            <dd className="min-w-0">{shot.transition}</dd>
          </div>
        </dl>

        {shot.prompt && (
          <>
            <Separator />
            <details className="text-sm">
              <summary className="cursor-pointer text-xs text-muted-foreground">
                提示词草案（{shot.prompt.source === 'manual' ? '人工修改' : '适配器生成'}）
              </summary>
              <pre className="mt-2 overflow-auto rounded-lg bg-slate-50 p-3 text-xs">
                {JSON.stringify(shot.prompt.final_request, null, 2)}
              </pre>
              <div className="mt-2 flex gap-2">
                <input
                  value={promptText}
                  onChange={(event) => setPromptText(event.target.value)}
                  placeholder='人工修改请求 JSON，如 {"prompt": "...", "duration_ms": 4000}'
                  className="h-9 flex-1 rounded-md border border-input bg-white px-3 text-xs outline-none focus-visible:ring-[3px] focus-visible:ring-ring/30"
                />
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!promptText.trim()}
                  onClick={async () => {
                    try {
                      await api.createManualPrompt(shot.id, JSON.parse(promptText))
                      setPromptText('')
                      onChanged()
                    } catch (promptError) {
                      alert(errorMessage(promptError))
                    }
                  }}
                >
                  保存修改
                </Button>
              </div>
            </details>
          </>
        )}

        {selected && <details className="text-xs">
          <summary className="cursor-pointer text-muted-foreground">所选镜头的实际生成参数与音频记录</summary>
          <pre className="mt-2 overflow-auto rounded bg-muted p-3">{JSON.stringify(selected.actual_info, null, 2)}</pre>
        </details>}
        {shot.outputs.length > 0 && (
          <ul className="divide-y divide-slate-100 rounded-lg border text-xs">
            {shot.outputs.map((output) => (
              <li key={output.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <span className="font-mono text-slate-500">{output.id.slice(0, 8)}…</span>
                <StatusBadge status={output.status} />
                {!output.is_selected && output.status === 'succeeded' && (
                  <button
                    className="font-medium text-indigo-600 hover:underline"
                    onClick={async () => {
                      try {
                        await api.selectShotOutput(shot.id, output.id)
                        onChanged()
                      } catch (selectError) {
                        alert(errorMessage(selectError))
                      }
                    }}
                  >
                    选为合成版本
                  </button>
                )}
                {output.is_selected && <span className="font-medium text-emerald-600">合成中选用</span>}
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  )
}