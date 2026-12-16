import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useCharacter, useGenerateCharacterImage } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, Input } from '@/components/ui'

export function CharacterDetailPage() {
  const { characterId } = useParams<{ characterId: string }>()
  const queryClient = useQueryClient()
  const { data: character, error } = useCharacter(characterId)
  const generateImage = useGenerateCharacterImage(characterId!)
  const [prompt, setPrompt] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['character', characterId] })
    queryClient.invalidateQueries({ queryKey: ['characters'] })
  }

  if (error) return <p className="text-sm text-red-600">{errorMessage(error)}</p>
  if (!character) return <p className="text-sm text-slate-400">加载中…</p>

  const handleUpload = async (file: File) => {
    try {
      await api.uploadCharacterImage(character.id, file)
      invalidate()
    } catch (uploadError) {
      alert(errorMessage(uploadError))
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-2 text-sm text-slate-500">
        <Link to="/characters" className="text-blue-700 hover:underline">角色资产</Link>
        <span>/</span>
        <span className="text-slate-900">{character.name}</span>
      </div>

      <Card title="角色信息">
        <p className="text-sm text-slate-600">{character.description || '无描述'}</p>
        {character.tags.length > 0 && (
          <div className="mt-2 flex gap-1">
            {character.tags.map((tag) => (
              <span key={tag} className="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{tag}</span>
            ))}
          </div>
        )}
      </Card>

      <Card title="参考图">
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <input
            ref={fileRef}
            type="file"
            accept="image/*"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) handleUpload(file)
              event.target.value = ''
            }}
          />
          <Button variant="ghost" onClick={() => fileRef.current?.click()}>上传参考图</Button>
          <div className="flex min-w-64 flex-1 items-center gap-2">
            <Input value={prompt} onChange={setPrompt} placeholder="描述要生成的角色图…" />
            <Button
              disabled={!prompt.trim() || generateImage.isPending}
              onClick={() => {
                generateImage.mutate(prompt.trim(), {
                  onSuccess: () => setPrompt(''),
                })
              }}
            >
              生成图片
            </Button>
          </div>
        </div>
        {generateImage.isError && (
          <p className="mb-2 text-sm text-red-600">{errorMessage(generateImage.error)}</p>
        )}
        <p className="mb-2 text-xs text-slate-400">生成由后台 Worker 异步执行，稍后刷新即可看到新参考图。</p>

        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {character.images.map((image) => (
            <div key={image.id} className="rounded-lg border border-slate-200 p-2">
              <img
                src={api.assetContentUrl(image.asset_id)}
                alt="参考图"
                className="aspect-square w-full rounded object-cover"
              />
              <div className="mt-1 flex items-center justify-between text-xs">
                <span className="text-slate-400">
                  {image.source === 'generated' ? '生成' : '上传'}
                  {image.is_primary && <span className="ml-1 text-blue-600">主图</span>}
                </span>
                {!image.is_primary && (
                  <button
                    className="text-blue-600 hover:underline"
                    onClick={async () => {
                      await api.setPrimaryImage(character.id, image.id)
                      invalidate()
                    }}
                  >
                    设为主图
                  </button>
                )}
              </div>
            </div>
          ))}
        </div>
      </Card>
    </div>
  )
}
