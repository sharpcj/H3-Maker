import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { ArrowLeftIcon, SparklesIcon, UploadIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useCharacter, useGenerateCharacterImage } from '@/api/hooks'
import { api } from '@/api/client'
import { Badge } from '@/components/common'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'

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
  if (!character) return <Skeleton className="h-64 rounded-xl" />

  const handleUpload = async (file: File) => {
    try {
      await api.uploadCharacterImage(character.id, file)
      invalidate()
    } catch (uploadError) {
      alert(errorMessage(uploadError))
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/characters" className="hover:text-indigo-600 hover:underline">角色资产</Link>
        <span>/</span>
        <span className="font-medium text-foreground">{character.name}</span>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            {character.name}
            {character.status === 'archived' && <Badge variant="secondary">已归档</Badge>}
          </CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-2">
          <p className="text-sm text-slate-600">{character.description || '无描述'}</p>
          {character.tags.length > 0 && (
            <div className="flex gap-1.5">
              {character.tags.map((tag) => (
                <Badge key={tag} variant="outline">{tag}</Badge>
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>参考图（{character.images.length}）</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2">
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
            <Button variant="outline" onClick={() => fileRef.current?.click()}>
              <UploadIcon />
              上传参考图
            </Button>
            <div className="flex min-w-64 flex-1 items-center gap-2">
              <Input
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                placeholder="描述要生成的角色图…"
                onKeyDown={(event) => {
                  if (event.key === 'Enter' && prompt.trim()) {
                    generateImage.mutate(prompt.trim(), { onSuccess: () => setPrompt('') })
                  }
                }}
              />
              <Button
                disabled={!prompt.trim() || generateImage.isPending}
                onClick={() => generateImage.mutate(prompt.trim(), { onSuccess: () => setPrompt('') })}
              >
                <SparklesIcon />
                生成图片
              </Button>
            </div>
          </div>
          {generateImage.isError && (
            <p className="text-sm text-red-600">{errorMessage(generateImage.error)}</p>
          )}
          <p className="text-xs text-muted-foreground">
            生成由后台 Worker 异步执行，稍后刷新即可看到新参考图。
          </p>

          {character.images.length === 0 ? (
            <p className="rounded-xl border border-dashed px-6 py-10 text-center text-sm text-muted-foreground">
              还没有参考图：上传一张，或让 AI 生成一张。
            </p>
          ) : (
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 xl:grid-cols-4">
              {character.images.map((image) => (
                <div
                  key={image.id}
                  className="group relative overflow-hidden rounded-xl border bg-slate-50"
                >
                  <img
                    src={api.assetContentUrl(image.asset_id)}
                    alt="参考图"
                    className="aspect-square w-full object-cover"
                  />
                  <div className="absolute inset-x-0 bottom-0 flex items-center justify-between gap-2 bg-gradient-to-t from-black/60 to-transparent px-2.5 pb-2 pt-6 text-xs text-white opacity-0 transition-opacity group-hover:opacity-100">
                    <span>
                      {image.source === 'generated' ? '生成' : '上传'}
                      {image.is_primary && <span className="ml-1 text-amber-300">主图</span>}
                    </span>
                    {!image.is_primary && (
                      <button
                        className="font-medium underline-offset-2 hover:underline"
                        onClick={async () => {
                          await api.setPrimaryImage(character.id, image.id)
                          invalidate()
                        }}
                      >
                        设为主图
                      </button>
                    )}
                  </div>
                  {image.is_primary && (
                    <span className="absolute left-2 top-2">
                      <Badge className="bg-amber-400 text-amber-950">主图</Badge>
                    </span>
                  )}
                </div>
              ))}
            </div>
          )}

          <div className="border-t pt-3">
            <Link
              to="/characters"
              className="inline-flex items-center gap-1 text-sm text-muted-foreground hover:text-indigo-600"
            >
              <ArrowLeftIcon className="size-4" />
              返回角色列表
            </Link>
          </div>
        </CardContent>
      </Card>
    </div>
  )
}