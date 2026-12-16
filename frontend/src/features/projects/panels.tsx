import { useEffect, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useCharacters, useAssets, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, Input } from '@/components/ui'
import type { AnalysisRevision, LyricsRevision, ProjectInput } from '@/api/types'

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
    <Card title="项目输入">
      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label className="mb-1 block text-xs text-slate-500">角色</label>
          <select
            value={characterId}
            onChange={(event) => { setCharacterId(event.target.value); setImageId('') }}
            className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">未选择</option>
            {(characters ?? []).map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs text-slate-500">参考图</label>
          <select
            value={imageId}
            onChange={(event) => setImageId(event.target.value)}
            disabled={!character}
            className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">未选择</option>
            {(character?.images ?? []).map((img) => (
              <option key={img.id} value={img.id}>
                {img.source === 'generated' ? '生成图' : '上传图'}{img.is_primary ? '（主图）' : ''}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs text-slate-500">主音频</label>
          <select
            value={audioId}
            onChange={(event) => setAudioId(event.target.value)}
            className="w-full rounded-md border border-slate-300 bg-white px-2 py-1.5 text-sm"
          >
            <option value="">未选择</option>
            {(assets?.items ?? []).map((asset) => (
              <option key={asset.id} value={asset.id}>
                {asset.original_name}
                {asset.media_info?.duration_ms != null
                  ? `（${(asset.media_info.duration_ms / 1000).toFixed(1)}s）`
                  : ''}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label className="mb-1 block text-xs text-slate-500">创作目标 / 期望效果</label>
          <Input value={description} onChange={setDescription} placeholder="风格、情绪、画面要求…" />
        </div>
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button onClick={save}>保存输入（生成新版本）</Button>
        {input && <span className="text-xs text-slate-400">当前版本 revision={input.revision}</span>}
      </div>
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
    <div className="space-y-4">
      <Card title="歌曲分析">
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            onClick={async () => {
              try {
                await api.startAnalysis(projectId)
                invalidate()
              } catch (analysisError) {
                alert(errorMessage(analysisError))
              }
            }}
          >
            运行歌曲分析
          </Button>
          {analysis && (
            <span className="text-sm text-slate-600">
              时长 {((analysis.result.duration_ms ?? 0) / 1000).toFixed(1)}s ·
              段落 {(analysis.result.sections ?? []).length} ·
              节奏 {analysis.result.tempo_bpm ?? '—'} BPM
            </span>
          )}
        </div>
      </Card>

      <Card title="歌词识别 / 对齐">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <textarea
            value={manualText}
            onChange={(event) => setManualText(event.target.value)}
            placeholder="可选：粘贴歌词文本（留空则走语音识别）。纯音乐可跳过本步骤。"
            className="h-20 flex-1 rounded-md border border-slate-300 p-2 text-sm"
          />
          <div className="flex flex-col gap-2">
            <label className="flex items-center gap-1 text-xs text-slate-500">
              <input type="checkbox" checked={wordLevel} onChange={(event) => setWordLevel(event.target.checked)} />
              尝试逐字时间
            </label>
            <Button onClick={runRecognition}>识别 / 对齐</Button>
          </div>
        </div>
      </Card>

      {latest && (
        <Card title={`歌词版本（${latest.kind === 'manual' ? '人工' : '识别'} · 精度 ${latest.alignment_precision}）`}>
          {latest.alignment_precision !== 'word' && (
            <p className="mb-2 text-xs text-amber-600">
              当前为句级时间信息，动态逐字字幕仅在具备逐字时间信息时启用。
            </p>
          )}
          <ul className="divide-y divide-slate-100 text-sm">
            {latest.lines.map((line, index) => (
              <li key={index} className="flex items-center gap-3 py-1.5">
                <span className="w-28 shrink-0 font-mono text-xs text-slate-400">
                  {(line.start_ms / 1000).toFixed(1)}s → {(line.end_ms / 1000).toFixed(1)}s
                </span>
                <span className="flex-1">{line.text}</span>
                <button className="text-xs text-blue-600 hover:underline" onClick={() => setEditing(latest)}>
                  修订
                </button>
              </li>
            ))}
          </ul>
          {workbench?.input?.main_audio_asset_id && (
            <audio controls src={api.assetContentUrl(workbench.input.main_audio_asset_id)} className="mt-3 w-full" />
          )}
        </Card>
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
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className="w-full max-w-xl rounded-lg bg-white p-4" onClick={(event) => event.stopPropagation()}>
        <h3 className="mb-2 text-sm font-semibold">修订歌词（创建新版本，不覆盖识别结果）</h3>
        <textarea
          value={text}
          onChange={(event) => setText(event.target.value)}
          className="h-48 w-full rounded-md border border-slate-300 p-2 text-sm"
        />
        <div className="mt-2 flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>取消</Button>
          <Button onClick={save}>保存修订</Button>
        </div>
      </div>
    </div>
  )
}
