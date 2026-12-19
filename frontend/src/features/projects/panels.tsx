import { useEffect, useRef, useState } from 'react'
import { MusicIcon, SaveIcon, SparklesIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useTaskJobs, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { isJobActive, type LyricsRevision, type Task } from '@/api/types'
import { EmptyState, FieldRow } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { formatDuration } from '@/lib/utils'

interface PanelProps {
  taskId: string
  task: Task | null
  onChanged: () => void
}

// ---------- 歌词面板（歌曲分析 + 识别/对齐 + 修订） ----------

export function LyricsPanel({ taskId, task, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(taskId)
  const { data: taskJobs } = useTaskJobs(taskId)
  const [windowSeconds, setWindowSeconds] = useState(.25)
  const audioRef = useRef<HTMLAudioElement>(null)
  const [recognizing, setRecognizing] = useState(false)
  const [pendingJobId, setPendingJobId] = useState<string | null>(null)
  const [savingLines, setSavingLines] = useState(false)
  const [savedNotice, setSavedNotice] = useState<string | null>(null)

  const lyrics: LyricsRevision[] = workbench?.lyrics ?? []
  const latest = lyrics[0] ?? null
  const analysis = workbench?.analysis?.[0]

  const activeTranscribeJob = (taskJobs?.items ?? []).find(
    (j) => j.kind === 'lyrics_transcribe' && isJobActive(j.status),
  )
  const pendingJobRow = pendingJobId
    ? (taskJobs?.items ?? []).find((j) => j.id === pendingJobId)
    : null
  const isTranscribing =
    recognizing ||
    Boolean(activeTranscribeJob) ||
    Boolean(pendingJobId && (!pendingJobRow || isJobActive(pendingJobRow.status)))

  const [draftLines, setDraftLines] = useState<Array<{ start_ms: number; end_ms: number; text: string }>>([])

  useEffect(() => {
    setDraftLines((latest?.lines ?? []).map((l) => ({ ...l })))
  }, [latest?.id])

  // 当 pendingJobId 对应的作业结束时，立即清理锁定并刷新歌词
  useEffect(() => {
    if (pendingJobId && pendingJobRow && !isJobActive(pendingJobRow.status)) {
      setPendingJobId(null)
      queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
      setSavedNotice(
        pendingJobRow.status === 'succeeded' ? '字幕识别已完成并已自动刷新' : '字幕识别失败，请查看任务记录',
      )
    }
  }, [pendingJobId, pendingJobRow, queryClient, taskId])

  // 识别进行中时每 2 秒自动轮询
  useEffect(() => {
    if (!isTranscribing) return
    const timer = window.setInterval(() => {
      queryClient.invalidateQueries({ queryKey: ['jobs', { task_id: taskId }] })
      queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    }, 2000)
    return () => window.clearInterval(timer)
  }, [isTranscribing, queryClient, taskId])

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['jobs', { task_id: taskId }] })
    queryClient.invalidateQueries({ queryKey: ['workbench', taskId] })
    queryClient.invalidateQueries({ queryKey: ['task', taskId] })
    onChanged()
  }

  const runRecognition = async () => {
    if (isTranscribing) return
    setRecognizing(true)
    setSavedNotice('WhisperX 正在识别中，完成后会自动刷新结果…')
    try {
      const res = await api.startLyrics(taskId, { word_level: false })
      setPendingJobId(res.job_id)
      invalidate()
    } catch (lyricsError) {
      setSavedNotice(null)
      alert(errorMessage(lyricsError))
    } finally {
      setRecognizing(false)
    }
  }

  const handleSaveLines = async () => {
    if (!latest || savingLines) return
    setSavingLines(true)
    setSavedNotice(null)
    try {
      const cleaned = draftLines
        .map((l) => ({ ...l, text: l.text.trim() }))
        .filter((l) => l.text.length > 0)
      await api.reviseLyrics(taskId, latest.id, {
        text: cleaned.map((l) => l.text).join('\n'),
        lines: cleaned,
      })
      invalidate()
      setSavedNotice('字幕修改已保存')
    } catch (err) {
      alert(errorMessage(err))
    } finally {
      setSavingLines(false)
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
        <CardHeader className="flex-row items-center justify-between gap-2">
          <div>
            <CardTitle>字幕识别</CardTitle>
            <p className="mt-0.5 text-xs text-muted-foreground">
              音频分析阶段默认自动识别并逐句切分；可直接修改任意一句字幕后点击保存。
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={isTranscribing} onClick={runRecognition}>
              <MusicIcon className="size-4" />
              {isTranscribing ? '识别中…' : latest ? '重新识别' : '开始识别'}
            </Button>
            {latest && (
              <Button size="sm" disabled={savingLines} onClick={handleSaveLines}>
                <SaveIcon className="size-4" />
                {savingLines ? '保存中…' : '保存修改'}
              </Button>
            )}
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {savedNotice && <p className="text-xs text-emerald-600">{savedNotice}</p>}
          {latest && draftLines.length > 0 ? (
            <ul className="divide-y divide-slate-100 rounded-lg border">
              {draftLines.map((line, index) => (
                <li key={index} className="flex items-center gap-3 px-3 py-2 text-sm">
                  <button
                    type="button"
                    title="点击跳转到该时间点试听"
                    onClick={() => {
                      if (audioRef.current) {
                        audioRef.current.currentTime = line.start_ms / 1000
                        void audioRef.current.play()
                      }
                    }}
                    className="w-32 shrink-0 text-left font-mono text-xs text-slate-500 hover:text-primary"
                  >
                    {formatDuration(line.start_ms)} → {formatDuration(line.end_ms)}
                  </button>
                  <Input
                    value={line.text}
                    onChange={(e) => {
                      const val = e.target.value
                      setDraftLines((prev) =>
                        prev.map((item, i) => (i === index ? { ...item, text: val } : item)),
                      )
                    }}
                    className="h-8 flex-1 text-sm"
                  />
                </li>
              ))}
            </ul>
          ) : (
            <EmptyState
              title="尚无识别字幕"
              description="点击右上角「开始识别」自动通过本机 WhisperX 识别逐句字幕。"
            />
          )}
        </CardContent>
      </Card>
    </div>
  )
}