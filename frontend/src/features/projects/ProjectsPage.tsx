import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRightIcon, CheckIcon, FolderKanbanIcon, ImageIcon, PencilIcon, PlusIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useCharacters, useCreateProject, useProjects } from '@/api/hooks'
import { api } from '@/api/client'
import {
  EmptyState,
  PageHeader,
  cardsGridClass,
  cardLinkClass,
} from '@/components/common'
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
import { cn, formatTime } from '@/lib/utils'
import type { Character, CharacterImage, Project } from '@/api/types'

export function ProjectsPage() {
  const { data, isLoading, error } = useProjects()
  const createProject = useCreateProject()
  const { data: characters, isLoading: charactersLoading } = useCharacters()
  const queryClient = useQueryClient()
  const [open, setOpen] = useState(false)
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [coverAssetId, setCoverAssetId] = useState<string | null>(null)
  const [coverEdit, setCoverEdit] = useState<Project | null>(null)
  const [coverChoice, setCoverChoice] = useState<string | null>(null)
  const [savingCover, setSavingCover] = useState(false)

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim() || !coverAssetId) return
    createProject.mutate(
      { name: name.trim(), description: description.trim(), cover_asset_id: coverAssetId },
      {
        onSuccess: () => {
          setName('')
          setDescription('')
          setCoverAssetId(null)
          setOpen(false)
        },
      },
    )
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="项目"
        description="项目是素材与任务的分组容器；在项目下新建视频制作任务来推进 H3 生成流水线。"
        actions={
          <Dialog open={open} onOpenChange={setOpen}>
            <DialogTrigger asChild>
              <Button>
                <PlusIcon />
                新建项目
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogHeader>
                <DialogTitle>新建项目</DialogTitle>
                <DialogDescription>创建项目后即可在项目下新建视频制作任务。</DialogDescription>
              </DialogHeader>
              <form onSubmit={handleSubmit} className="flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-name">项目名称 *</Label>
                  <Input
                    id="project-name"
                    value={name}
                    onChange={(event) => setName(event.target.value)}
                    placeholder="例如：夏日单曲"
                    autoFocus
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label htmlFor="project-description">项目描述</Label>
                  <Textarea
                    id="project-description"
                    value={description}
                    onChange={(event) => setDescription(event.target.value)}
                    placeholder="整体风格、受众、发布计划…"
                    className="min-h-20"
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <Label>封面图 *</Label>
                  <CoverPicker
                    characters={characters ?? []}
                    loading={charactersLoading}
                    value={coverAssetId}
                    onChange={setCoverAssetId}
                  />
                </div>
                {createProject.isError && (
                  <p className="text-sm text-red-600">{errorMessage(createProject.error)}</p>
                )}
                <DialogFooter>
                  <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
                    取消
                  </Button>
                  <Button type="submit" disabled={createProject.isPending || !name.trim() || !coverAssetId}>
                    {createProject.isPending ? '创建中…' : '创建项目'}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        }
      />

      {error && <p className="text-sm text-red-600">{errorMessage(error)}</p>}

      {isLoading && (
        <div className={cardsGridClass}>
          {Array.from({ length: 3 }).map((_, index) => (
            <Skeleton key={index} className="h-60 rounded-xl" />
          ))}
        </div>
      )}

      {data && data.items.length === 0 && (
        <EmptyState
          icon={<FolderKanbanIcon className="size-5" />}
          title="还没有项目"
          description="创建第一个项目，然后在其下新建视频制作任务。"
        />
      )}

      {data && data.items.length > 0 && (
        <div className={cardsGridClass}>
          {data.items.map((project) => (
            <Link key={project.id} to={`/projects/${project.id}`} className={cardLinkClass}>
              <div className="relative aspect-square w-full overflow-hidden bg-slate-100">
                {project.cover_asset_id ? (
                  <img
                    src={api.assetContentUrl(project.cover_asset_id)}
                    alt={project.name}
                    className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
                  />
                ) : (
                  <div className="flex h-full flex-col items-center justify-center gap-1 text-slate-300">
                    <FolderKanbanIcon className="size-6" />
                    <span className="text-[11px]">暂无封面</span>
                  </div>
                )}
                <button
                  type="button"
                  title="更换封面"
                  onClick={(event) => {
                    event.preventDefault()
                    event.stopPropagation()
                    setCoverChoice(project.cover_asset_id)
                    setCoverEdit(project)
                  }}
                  className="absolute right-2 top-2 rounded-full bg-black/45 p-1.5 text-white transition-colors hover:bg-black/70"
                >
                  <PencilIcon className="size-3.5" />
                </button>
              </div>
              <div className="flex flex-col gap-0.5 p-3">
                <h2 className="truncate text-sm font-semibold group-hover:text-indigo-700">
                  {project.name}
                </h2>
                <p className="line-clamp-2 min-h-8 text-xs text-muted-foreground">
                  {project.description || '暂无项目描述'}
                </p>
                <div className="mt-1 flex items-center justify-between text-[11px] text-slate-400">
                  <span>创建于 {formatTime(project.created_at)}</span>
                  <ArrowRightIcon className="size-3.5 text-slate-300 transition-all group-hover:translate-x-0.5 group-hover:text-indigo-500" />
                </div>
              </div>
            </Link>
          ))}
        </div>
      )}

      <Dialog open={Boolean(coverEdit)} onOpenChange={(open) => !open && setCoverEdit(null)}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>更换封面 · {coverEdit?.name}</DialogTitle>
            <DialogDescription>从图片素材中选择一张作为项目封面。</DialogDescription>
          </DialogHeader>
          <div className="flex flex-col gap-1.5">
            <CoverPicker
              characters={characters ?? []}
              loading={charactersLoading}
              value={coverChoice}
              onChange={setCoverChoice}
            />
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setCoverEdit(null)}>取消</Button>
            <Button
              disabled={!coverChoice || savingCover}
              onClick={async () => {
                if (!coverEdit || !coverChoice) return
                setSavingCover(true)
                try {
                  await api.patchProject(coverEdit.id, {
                    revision: coverEdit.revision,
                    cover_asset_id: coverChoice,
                  })
                  setCoverEdit(null)
                  queryClient.invalidateQueries({ queryKey: ['projects'] })
                } catch (coverError) {
                  alert(errorMessage(coverError))
                } finally {
                  setSavingCover(false)
                }
              }}
            >
              {savingCover ? '保存中…' : '保存'}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}

/** 封面选择器：按图片素材层级逐级钻取（角色 → 分组 → 图片）单选一张 */
function CoverPicker({
  characters,
  loading,
  value,
  onChange,
}: {
  characters: Character[]
  loading: boolean
  value: string | null
  onChange: (assetId: string) => void
}) {
  const [characterId, setCharacterId] = useState<string | null>(null)
  // null = 显示分组列表；'ungrouped' 或分组 id = 显示该分组图片
  const [groupId, setGroupId] = useState<string | null>(null)

  const candidates = characters.filter((character) => character.images.length > 0)
  const selChar = candidates.find((character) => character.id === characterId) ?? null

  // 分组入口（含未分组），与图片素材页一致：未分组固定首位
  const groupEntries: { key: string; name: string; images: CharacterImage[] }[] = []
  if (selChar) {
    const ungrouped = selChar.images.filter((image) => !image.group_id)
    if (ungrouped.length) groupEntries.push({ key: 'ungrouped', name: '未分组', images: ungrouped })
    for (const group of selChar.groups) {
      const images = selChar.images.filter((image) => image.group_id === group.id)
      if (images.length) groupEntries.push({ key: group.id, name: group.name, images })
    }
  }

  // 预选封面所在的角色/分组自动钻取到位（更换封面弹窗打开时）
  useEffect(() => {
    if (!value) return
    const char = candidates.find((c) => c.images.some((img) => img.asset_id === value))
    if (!char) return
    const img = char.images.find((i) => i.asset_id === value)
    setCharacterId(char.id)
    setGroupId(img?.group_id ?? 'ungrouped')
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, characters])

  if (loading) return <Skeleton className="h-28 w-full rounded-lg" />
  if (candidates.length === 0) {
    return (
      <p className="rounded-lg border border-dashed px-3 py-4 text-center text-xs text-muted-foreground">
        图片素材还没有参考图，请先到「图片素材」页上传后再选择封面。
      </p>
    )
  }

  const pickCharacter = (char: Character) => {
    setCharacterId(char.id)
    // 角色没有分组时直接进入图片层
    setGroupId(char.groups.length === 0 ? 'ungrouped' : null)
  }

  const currentImages = selChar && groupId
    ? selChar.images.filter((image) => (groupId === 'ungrouped' ? !image.group_id : image.group_id === groupId))
    : []
  const selectedInView = value && currentImages.some((image) => image.asset_id === value)

  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center gap-1 text-xs">
        <button
          type="button"
          onClick={() => {
            setCharacterId(null)
            setGroupId(null)
          }}
          className={cn(
            'transition-colors',
            selChar ? 'text-indigo-600 hover:underline' : 'font-medium text-foreground',
          )}
        >
          全部角色
        </button>
        {selChar && (
          <>
            <span className="text-slate-300">/</span>
            <button
              type="button"
              onClick={() => setGroupId(null)}
              className={cn(
                'transition-colors',
                groupId ? 'text-indigo-600 hover:underline' : 'font-medium text-foreground',
              )}
            >
              {selChar.name}
            </button>
          </>
        )}
        {selChar && groupId && (
          <>
            <span className="text-slate-300">/</span>
            <span className="font-medium text-foreground">
              {groupEntries.find((entry) => entry.key === groupId)?.name ?? '未分组'}
            </span>
          </>
        )}
      </div>

      {!selChar && (
        <div className="grid max-h-52 grid-cols-2 gap-2 overflow-y-auto">
          {candidates.map((character) => (
            <PickTile
              key={character.id}
              name={character.name}
              count={character.images.length}
              thumb={character.images.find((img) => img.is_primary) ?? character.images[0]}
              onClick={() => pickCharacter(character)}
            />
          ))}
        </div>
      )}

      {selChar && !groupId && (
        <div className="grid max-h-52 grid-cols-2 gap-2 overflow-y-auto">
          {groupEntries.map((entry) => (
            <PickTile
              key={entry.key}
              name={entry.name}
              count={entry.images.length}
              thumb={entry.images[0]}
              onClick={() => setGroupId(entry.key)}
            />
          ))}
        </div>
      )}

      {selChar && groupId && (
        <>
          <div className="grid max-h-44 grid-cols-5 gap-2 overflow-y-auto rounded-lg border p-2">
            {currentImages.map((image) => (
              <button
                key={image.id}
                type="button"
                onClick={() => onChange(image.asset_id)}
                className={cn(
                  'relative aspect-square overflow-hidden rounded-md border-2 transition-colors',
                  value === image.asset_id ? 'border-primary' : 'border-transparent hover:border-slate-300',
                )}
              >
                <img
                  src={api.assetContentUrl(image.asset_id)}
                  alt={selChar.name}
                  loading="lazy"
                  className="h-full w-full object-cover"
                />
                {value === image.asset_id && (
                  <CheckIcon className="absolute right-1 top-1 size-4 rounded-full bg-primary p-0.5 text-primary-foreground" />
                )}
              </button>
            ))}
          </div>
          {selectedInView && (
            <p className="text-xs text-muted-foreground">
              已选：{selChar.name} · {groupEntries.find((entry) => entry.key === groupId)?.name ?? '未分组'}
            </p>
          )}
        </>
      )}
    </div>
  )
}

/** 角色/分组层级磁贴：缩略图 + 名称 + 数量 */
function PickTile({
  name,
  count,
  thumb,
  onClick,
}: {
  name: string
  count: number
  thumb: CharacterImage | undefined
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex items-center gap-2.5 rounded-lg border p-2 text-left transition-colors hover:border-primary"
    >
      {thumb ? (
        <img
          src={api.assetContentUrl(thumb.asset_id)}
          alt={name}
          className="size-12 shrink-0 rounded-md object-cover"
        />
      ) : (
        <div className="flex size-12 shrink-0 items-center justify-center rounded-md bg-slate-100 text-slate-300">
          <ImageIcon className="size-5" />
        </div>
      )}
      <div className="min-w-0">
        <p className="truncate text-sm font-medium">{name}</p>
        <p className="text-xs text-muted-foreground">{count} 张</p>
      </div>
    </button>
  )
}