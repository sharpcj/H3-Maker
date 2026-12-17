import { useRef, useState } from 'react'
import { MusicIcon, SparklesIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { EmptyState, FieldRow } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Switch } from '@/components/ui/switch'
import { Input } from '@/components/ui/input'
import { Textarea } from '@/components/ui/textarea'
import { formatDuration } from '@/lib/utils'
import type { LyricsRevision, Task } from '@/api/types'

interface PanelProps {
  taskId: string
  task: Task | null
  onChanged: () => void
}

// ---------- 歌词面板（歌曲分析 + 识别/对齐 + 修订） ----------

export function LyricsPanel({ taskId, task, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const [windowSeconds, setWindowSeconds] = useState(.25)
  const audioRef = useRef<HTMLAudioElement>(null)
  const [manualText, setManualText] = useState('')
  const [wordLevel, setWordLevel] = useState(false)
  const [editing, setEditing] = useState<LyricsRevision | null>(null)

  const lyrics: LyricsRevision[] = workbench?.lyrics ?? []
  const latest = lyrics[0] ?? null
  const analysis = workbench?.analysis?.[0]

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    onChanged()
  }

  const runRecognition = async () => {
    try {
      await api.startLyrics(taskId, manualText.trim() ? { text: manualText.trim(), word_level: wordLevel } : { word_level: wordLevel })
      setManualText('')
      invalidate()
    } catch (lyricsError) {
      alert(errorMessage(lyricsError))
    }
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader className="flex-row items-center justify-between">
          <CardTitle>本地音频分析</CardTitle>
          <label className="flex items-center gap-2 text-xs">窗口（秒）
            <Input className="w-24" type="number" min={.02} max={2} step={.01}
              value={windowSeconds} onChange={event => setWindowSeconds(Number(event.target.value))} />
          </label>
          <Button
            variant="outline"
            size="sm"
            onClick={async () => {
              try {
                await api.startAnalysis(taskId, windowSeconds)
                invalidate()
              } catch (analysisError) {
                alert(errorMessage(analysisError))
              }
            }}
          >
            <SparklesIcon />
            分析信息与音量
          </Button>
        </CardHeader>
        <CardContent>
          {analysis ? (
            <div className="flex flex-wrap gap-x-8 gap-y-2">
              <FieldRow label="时长">{formatDuration(analysis.result.duration_ms)}</FieldRow>
              <FieldRow label="段落">{(analysis.result.sections ?? []).length}</FieldRow>
              <FieldRow label="解码">{analysis.result.decode_check?.passed ? '完整解码通过' : '未检查'}</FieldRow>
              <FieldRow label="编码">{analysis.result.metadata?.codec_audio ?? '—'}</FieldRow>
              <FieldRow label="采样率 / 声道">{analysis.result.metadata?.sample_rate ?? '—'} Hz / {analysis.result.metadata?.channels ?? '—'}</FieldRow>
              <FieldRow label="大小">{((analysis.result.metadata?.size_bytes ?? 0) / 1024 / 1024).toFixed(2)} MB</FieldRow>
              {analysis.result.volume && <div className="w-full space-y-3">
                <p className="text-xs text-muted-foreground">{analysis.result.notice}</p>
                <p className="text-xs">窗口 {analysis.result.volume.window_seconds}s · RMS {analysis.result.volume.rms_dbfs} dBFS · 峰值 {analysis.result.volume.peak_dbfs} dBFS</p>
                <svg viewBox="0 0 800 100" className="h-28 w-full rounded border bg-muted/30" role="img" aria-label="音量变化参考图">
                  <polyline fill="none" stroke="currentColor" strokeWidth="1" className="text-primary"
                    points={analysis.result.volume.points.filter((_, i) => i % Math.max(1, Math.ceil(analysis.result.volume!.points.length / 1000)) === 0)
                      .map(point => `${point.start_ms / Math.max(1, analysis.result.duration_ms ?? 1) * 800},${Math.min(100, Math.max(0, -point.dbfs / 60 * 100))}`).join(' ')} />
                </svg>
                <div className="flex flex-wrap gap-2">
                  {analysis.result.volume.quiet_candidates.slice(0, 20).map(point => <Button key={point.frame} size="sm" variant="outline"
                    onClick={() => { if (audioRef.current) audioRef.current.currentTime = point.frame / 24 }}>
                    第 {point.frame} 帧 · {(point.frame / 24).toFixed(2)}s
                  </Button>)}
                </div>
                {task?.reference_audio_asset_id && <audio ref={audioRef} controls className="w-full" src={api.assetContentUrl(task.reference_audio_asset_id)} />}
              </div>}
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">
              尚未运行分析。纯音乐可直接在下方粘贴歌词跳过本阶段。
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>歌词识别 / 对齐</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <Textarea
            value={manualText}
            onChange={(event) => setManualText(event.target.value)}
            placeholder="可选：粘贴歌词文本（留空则走语音识别）。纯音乐可跳过本步骤。"
            className="min-h-24"
          />
          <div className="flex flex-wrap items-center gap-4">
            <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
              <Switch checked={wordLevel} onCheckedChange={setWordLevel} />
              尝试逐字时间
            </label>
            <Button onClick={runRecognition} className="ml-auto">
              <MusicIcon />
              识别 / 对齐
            </Button>
          </div>
        </CardContent>
      </Card>

      {latest && (
        <Card>
          <CardHeader className="flex-row items-center justify-between">
            <CardTitle>
              歌词版本
              <span className="ml-2 text-xs font-normal text-muted-foreground">
                {latest.kind === 'manual' ? '人工' : '识别'} · 精度{' '}
                {latest.alignment_precision === 'word' ? '逐字' : latest.alignment_precision === 'sentence' ? '句级' : '无'}
              </span>
            </CardTitle>
            <Button variant="outline" size="sm" onClick={() => setEditing(latest)}>
              修订
            </Button>
          </CardHeader>
          <CardContent className="flex flex-col gap-3">
            {latest.alignment_precision !== 'word' && (
              <p className="rounded-md bg-amber-50 px-3 py-2 text-xs text-amber-700">
                当前为句级时间信息，动态逐字字幕仅在具备逐字时间信息时启用。
              </p>
            )}
            <ul className="divide-y divide-slate-100 rounded-lg border">
              {latest.lines.map((line, index) => (
                <li key={index} className="flex items-center gap-3 px-3 py-2 text-sm">
                  <span className="w-32 shrink-0 font-mono text-xs text-slate-400">
                    {formatDuration(line.start_ms)} → {formatDuration(line.end_ms)}
                  </span>
                  <span className="min-w-0 flex-1">{line.text}</span>
                </li>
              ))}
            </ul>
            {task?.reference_audio_asset_id && (
              <audio
                controls
                src={api.assetContentUrl(task.reference_audio_asset_id)}
                className="w-full"
              />
            )}
          </CardContent>
        </Card>
      )}

      {!latest && (
        <EmptyState title="尚无歌词" description="识别或粘贴歌词文本后，这里会显示逐句时间轴。" />
      )}

      {editing && (
        <EditLyricsModal
          taskId={taskId}
          revision={editing}
          onClose={() => setEditing(null)}
          onSaved={invalidate}
        />
      )}
    </div>
  )
}

function EditLyricsModal({
  taskId,
  revision,
  onClose,
  onSaved,
}: {
  taskId: string
  revision: LyricsRevision
  onClose: () => void
  onSaved: () => void
}) {
  const [text, setText] = useState(revision.text)
  const save = async () => {
    try {
      const lines = text.split('\n').filter((line) => line.trim()).map((line, index) => ({
        start_ms: revision.lines[index]?.start_ms ?? index * 2000,
        end_ms: revision.lines[index]?.end_ms ?? (index + 1) * 2000,
        text: line.trim(),
      }))
      await api.reviseLyrics(taskId, revision.id, { text, lines })
      onSaved()
      onClose()
    } catch (saveError) {
      alert(errorMessage(saveError))
    }
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>修订歌词</DialogTitle>
          <DialogDescription>创建新版本，不覆盖识别结果。</DialogDescription>
        </DialogHeader>
        <Textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="min-h-48"
        />
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>取消</Button>
          <Button onClick={save}>保存修订</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}