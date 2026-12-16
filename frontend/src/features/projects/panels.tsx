import { useEffect, useState } from 'react'
import { MusicIcon, SparklesIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAssets, useCharacters, useWorkbench } from '@/api/hooks'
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
import { Textarea } from '@/components/ui/textarea'
import { formatDuration } from '@/lib/utils'
import type { AnalysisRevision, LyricsRevision, ProjectInput } from '@/api/types'

const NONE_VALUE = '__none__'

interface PanelProps {
  projectId: string
  onChanged: () => void
}

// ---------- 输入面板 ----------

export function InputsPanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const { data: characters } = useCharacters()
  const { data: assets } = useAssets('audio')

  const [characterId, setCharacterId] = useState('')
  const [imageId, setImageId] = useState('')
  const [audioId, setAudioId] = useState('')
  const [description, setDescription] = useState('')
  const [initialized, setInitialized] = useState(false)

  const input: ProjectInput | null = workbench?.input ?? null

  useEffect(() => {
    if (initialized || !workbench) return
    setInitialized(true)
    if (workbench.input) {
      setCharacterId(workbench.input.character_id ?? '')
      setImageId(workbench.input.character_image_id ?? '')
      setAudioId(workbench.input.main_audio_asset_id ?? '')
      setDescription(workbench.input.description ?? '')
    }
  }, [workbench, initialized])

  const character = (characters ?? []).find((c) => c.id === characterId)

  const save = async () => {
    try {
      await api.saveProjectInput(projectId, {
        character_id: characterId || null,
        character_image_id: imageId || null,
        main_audio_asset_id: audioId || null,
        description,
      })
      queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
      onChanged()
    } catch (saveError) {
      alert(errorMessage(saveError))
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>项目输入</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <Label>角色</Label>
            <Select
              value={characterId || NONE_VALUE}
              onValueChange={(value) => {
                setCharacterId(value === NONE_VALUE ? '' : value)
                setImageId('')
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder="未选择" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NONE_VALUE}>未选择</SelectItem>
                {(characters ?? []).map((c) => (
                  <SelectItem key={c.id} value={c.id}>{c.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>参考图</Label>
            <Select
              value={imageId || NONE_VALUE}
              onValueChange={(value) => setImageId(value === NONE_VALUE ? '' : value)}
              disabled={!character}
            >
              <SelectTrigger>
                <SelectValue placeholder={character ? '未选择' : '先选择角色'} />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NONE_VALUE}>未选择</SelectItem>
                {(character?.images ?? []).map((img) => (
                  <SelectItem key={img.id} value={img.id}>
                    {img.source === 'generated' ? '生成图' : '上传图'}
                    {img.is_primary ? '（主图）' : ''}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>主音频</Label>
            <Select
              value={audioId || NONE_VALUE}
              onValueChange={(value) => setAudioId(value === NONE_VALUE ? '' : value)}
            >
              <SelectTrigger>
                <SelectValue placeholder="未选择" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={NONE_VALUE}>未选择</SelectItem>
                {(assets?.items ?? []).map((asset) => (
                  <SelectItem key={asset.id} value={asset.id}>
                    {asset.original_name}
                    {asset.media_info?.duration_ms != null
                      ? `（${formatDuration(asset.media_info.duration_ms)}）`
                      : ''}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label>创作目标 / 期望效果</Label>
            <Input
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="风格、情绪、画面要求…"
            />
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-3 border-t pt-4">
          <Button onClick={save}>保存输入（生成新版本）</Button>
          {input && (
            <span className="text-xs text-muted-foreground">当前版本 revision={input.revision}</span>
          )}
        </div>
      </CardContent>
    </Card>
  )
}

// ---------- 歌词面板 ----------

export function LyricsPanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const [manualText, setManualText] = useState('')
  const [wordLevel, setWordLevel] = useState(false)
  const [editing, setEditing] = useState<LyricsRevision | null>(null)

  const lyrics: LyricsRevision[] = workbench?.lyrics ?? []
  const latest = lyrics[0] ?? null
  const analysis: AnalysisRevision | undefined = workbench?.analysis?.[0]

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
    onChanged()
  }

  const runRecognition = async () => {
    try {
      await api.startLyrics(projectId, manualText.trim() ? { text: manualText.trim(), word_level: wordLevel } : { word_level: wordLevel })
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
          <CardTitle>歌曲分析</CardTitle>
          <Button
            variant="outline"
            size="sm"
            onClick={async () => {
              try {
                await api.startAnalysis(projectId)
                invalidate()
              } catch (analysisError) {
                alert(errorMessage(analysisError))
              }
            }}
          >
            <SparklesIcon />
            运行歌曲分析
          </Button>
        </CardHeader>
        <CardContent>
          {analysis ? (
            <div className="flex flex-wrap gap-x-8 gap-y-2">
              <FieldRow label="时长">{formatDuration(analysis.result.duration_ms)}</FieldRow>
              <FieldRow label="段落">{(analysis.result.sections ?? []).length}</FieldRow>
              <FieldRow label="节奏">{analysis.result.tempo_bpm ?? '—'} BPM</FieldRow>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">尚未运行分析。</p>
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
            {workbench?.input?.main_audio_asset_id && (
              <audio
                controls
                src={api.assetContentUrl(workbench.input.main_audio_asset_id)}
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
          projectId={projectId}
          revision={editing}
          onClose={() => setEditing(null)}
          onSaved={invalidate}
        />
      )}
    </div>
  )
}

function EditLyricsModal({
  projectId,
  revision,
  onClose,
  onSaved,
}: {
  projectId: string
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
      await api.reviseLyrics(projectId, revision.id, { text, lines })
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