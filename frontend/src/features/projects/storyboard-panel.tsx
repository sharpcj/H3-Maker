import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useWorkbench } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, EmptyState, StatusBadge } from '@/components/ui'
import type { Shot } from '@/api/types'

interface PanelProps {
  projectId: string
  onChanged: () => void
}

export function StoryboardPanel({ projectId, onChanged }: PanelProps) {
  const queryClient = useQueryClient()
  const { data: workbench } = useWorkbench(projectId)
  const storyboard = workbench?.storyboards?.[0] ?? null

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['workbench', projectId] })
    onChanged()
  }

  return (
    <div className="space-y-4">
      <Card title="分镜规划">
        <div className="flex items-center gap-2">
          <Button
            variant="ghost"
            onClick={async () => {
              try {
                await api.startStoryboard(projectId)
                invalidate()
              } catch (storyboardError) {
                alert(errorMessage(storyboardError))
              }
            }}
          >
            生成分镜草案
          </Button>
          {storyboard && (
            <>
              <StatusBadge status={storyboard.status === 'confirmed' ? 'succeeded' : 'queued'} />
              <span className="text-sm text-slate-600">
                {storyboard.status === 'confirmed' ? '已确认' : '草案'} · {storyboard.shots.length} 个镜头
              </span>
              {storyboard.status === 'draft' && (
                <Button
                  onClick={async () => {
                    try {
                      await api.patchStoryboard(storyboard.id, { revision: storyboard.revision, status: 'confirmed' })
                      invalidate()
                    } catch (patchError) {
                      alert(errorMessage(patchError))
                    }
                  }}
                >
                  确认分镜
                </Button>
              )}
            </>
          )}
        </div>
        {storyboard?.note && <p className="mt-2 text-xs text-slate-400">{storyboard.note}</p>}
      </Card>

      {storyboard && storyboard.shots.length === 0 && <EmptyState>草案为空</EmptyState>}

      {(storyboard?.shots ?? []).map((shot) => (
        <ShotCard key={shot.id} shot={shot} confirmed={storyboard!.status === 'confirmed'} onChanged={invalidate} />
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
  const selected = shot.outputs.find((output) => output.is_selected) ?? null

  return (
    <Card title={`镜头 ${shot.seq}（${(shot.start_ms / 1000).toFixed(1)}s → ${(shot.end_ms / 1000).toFixed(1)}s）`}>
      <div className="grid gap-2 text-sm sm:grid-cols-2">
        <p><span className="text-slate-400">场景：</span>{shot.scene}</p>
        <p><span className="text-slate-400">角色：</span>{shot.character ?? '—'}</p>
        <p><span className="text-slate-400">动作：</span>{shot.action}</p>
        <p><span className="text-slate-400">运镜：</span>{shot.camera} · <span className="text-slate-400">情绪：</span>{shot.emotion}</p>
        <p><span className="text-slate-400">衔接：</span>{shot.transition}</p>
      </div>

      {shot.prompt && (
        <details className="mt-2 text-sm">
          <summary className="cursor-pointer text-xs text-slate-500">
            发送内容（{shot.prompt.source === 'manual' ? '人工修改' : '适配器生成'}）
          </summary>
          <pre className="mt-1 overflow-auto rounded bg-slate-50 p-2 text-xs">
            {JSON.stringify(shot.prompt.final_request, null, 2)}
          </pre>
          <div className="mt-2 flex gap-2">
            <input
              value={promptText}
              onChange={(event) => setPromptText(event.target.value)}
              placeholder='人工修改请求 JSON，如 {"prompt": "...", "duration_ms": 4000}'
              className="flex-1 rounded-md border border-slate-300 px-2 py-1 text-xs"
            />
            <Button
              variant="ghost"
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
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <Button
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
          生成镜头
        </Button>
        {!confirmed && <span className="text-xs text-slate-400">需先确认分镜</span>}
        {selected && (
          <span className="text-xs text-green-600">
            已选版本：{selected.id.slice(0, 8)}…（{(Number(selected.actual_info.duration_ms ?? 0) / 1000).toFixed(1)}s）
          </span>
        )}
      </div>

      {shot.outputs.length > 0 && (
        <ul className="mt-2 divide-y divide-slate-100 text-xs">
          {shot.outputs.map((output) => (
            <li key={output.id} className="flex items-center justify-between py-1.5">
              <span className="font-mono text-slate-500">{output.id.slice(0, 8)}…</span>
              <StatusBadge status={output.status as never} />
              {!output.is_selected && output.status === 'succeeded' && (
                <button
                  className="text-blue-600 hover:underline"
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
              {output.is_selected && <span className="text-green-600">合成中选用</span>}
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}
