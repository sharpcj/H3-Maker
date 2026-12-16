import { useState } from 'react'
import { Link } from 'react-router-dom'
import { ImagePlusIcon, PlusIcon, UsersRoundIcon } from 'lucide-react'

import { errorMessage, useCharacters, useCreateCharacter } from '@/api/hooks'
import { Badge, EmptyState, PageHeader } from '@/components/common'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Textarea } from '@/components/ui/textarea'
import { api } from '@/api/client'

export function CharactersPage() {
  const { data, isLoading, error } = useCharacters()
  const createCharacter = useCreateCharacter()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    createCharacter.mutate(
      { name: name.trim(), description: description.trim() },
      {
        onSuccess: () => {
          setName('')
          setDescription('')
          setOpen(false)
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="角色资产"
        description="角色参考图用于镜头生成时保持形象一致；支持上传与 AI 生成。"
        actions={
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>
              <Button>
                <PlusIcon />
                新建角色
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>新建角色</DialogTitle>
                <DialogDescription>描述外形与风格，有助于生成一致的参考图。</DialogDescription>
              </DialogHeader>
              <form onSubmit={handleSubmit} className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="character-name">名称 *</Label>
                  <Input
                    id="character-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="角色名称"
                    autoFocus
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="character-desc">描述</Label>
                  <Textarea
                    id="character-desc"
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="外形、风格、定位…"
                  />
                </div>
                {createCharacter.isError && (
                  <p className="text-sm text-red-600">{errorMessage(createCharacter.error)}</p>
                )}
                <DialogFooter>
                  <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                    取消
                  </Button>
                  <Button type="submit" disabled={createCharacter.isPending || !name.trim()}>
                    {createCharacter.isPending ? '创建中…' : '创建角色'}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        }
      />

      {error && <p className="text-sm text-red-600">{errorMessage(error)}</p>}

      {isLoading && (
        <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(11rem,1fr))]">
          {Array.from({ length: 5 }).map((_, index) => (
            <Skeleton key={index} className="h-56 rounded-xl" />
          ))}
        </div>
      )}

      {data && data.length === 0 && (
        <EmptyState
          icon={<UsersRoundIcon className="size-5" />}
          title="还没有角色"
          description="创建角色并添加参考图，镜头生成将保持角色形象一致。"
        />
      )}

      {data && data.length > 0 && (
        <div className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(11rem,1fr))]">
          {data.map((character) => {
            const primary =
              character.images.find((img) => img.is_primary) ?? character.images[0]
            return (
              <Link
                key={character.id}
                to={`/characters/${character.id}`}
                className="group flex flex-col overflow-hidden rounded-xl border bg-card shadow-sm transition-all hover:-translate-y-0.5 hover:border-indigo-300 hover:shadow-md"
              >
                <div className="relative aspect-square w-full overflow-hidden bg-slate-100">
                  {primary ? (
                    <img
                      src={api.assetContentUrl(primary.asset_id)}
                      alt={character.name}
                      className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
                    />
                  ) : (
                    <div className="flex h-full flex-col items-center justify-center gap-1 text-slate-300">
                      <ImagePlusIcon className="size-6" />
                      <span className="text-[11px]">暂无参考图</span>
                    </div>
                  )}
                  {character.status === 'archived' && (
                    <span className="absolute right-1.5 top-1.5">
                      <Badge variant="secondary">已归档</Badge>
                    </span>
                  )}
                </div>
                <div className="flex flex-col gap-0.5 p-3">
                  <h2 className="truncate text-sm font-semibold group-hover:text-indigo-700">
                    {character.name}
                  </h2>
                  <p className="line-clamp-1 text-xs text-muted-foreground">
                    {character.description || '无描述'}
                  </p>
                  <div className="mt-1 flex items-center gap-1.5 text-[11px] text-slate-400">
                    <span>{character.images.length} 张图</span>
                    {character.tags.slice(0, 2).map((tag) => (
                      <Badge key={tag} variant="outline" className="px-1.5 py-0">
                        {tag}
                      </Badge>
                    ))}
                  </div>
                </div>
              </Link>
            )
          })}
        </div>
      )}
    </div>
  )
}