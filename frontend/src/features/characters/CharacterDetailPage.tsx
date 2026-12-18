import { useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowLeftIcon,
  CheckIcon,
  ChevronDownIcon,
  FolderIcon,
  FolderInputIcon,
  FolderPlusIcon,
  GripVerticalIcon,
  ImagePlusIcon,
  PencilIcon,
  SparklesIcon,
  StarIcon,
  Trash2Icon,
  UploadIcon,
} from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useCharacter, useGenerateCharacterImage } from '@/api/hooks'
import { api } from '@/api/client'
import { Badge } from '@/components/common'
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
import { Skeleton } from '@/components/ui/skeleton'
import { cn } from '@/lib/utils'
import type { Character, CharacterImage } from '@/api/types'

export function CharacterDetailPage() {
  const { characterId } = useParams<{ characterId: string }>()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const { data: character, error } = useCharacter(characterId)
  const generateImage = useGenerateCharacterImage(characterId!)
  const [prompt, setPrompt] = useState('')
  const [targetGroup, setTargetGroup] = useState('')
  const fileRef = useRef<HTMLInputElement>(null)
  const [groupDialog, setGroupDialog] = useState<
    null | { mode: 'create' } | { mode: 'rename'; id: string; name: string }
  >(null)
  const [moveTarget, setMoveTarget] = useState<CharacterImage | null>(null)
  const [preview, setPreview] = useState<CharacterImage | null>(null)
  const [renaming, setRenaming] = useState(false)
  const [renameName, setRenameName] = useState('')

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['character', characterId] })
    queryClient.invalidateQueries({ queryKey: ['characters'] })
  }

  if (error) return <p className="text-sm text-red-600">{errorMessage(error)}</p>
  if (!character) return <Skeleton className="h-64 rounded-xl" />

  const ungrouped = character.images.filter((img) => !img.group_id)
  const groupImages = (groupId: string) =>
    character.images.filter((img) => img.group_id === groupId)

  const handleUpload = async (files: FileList) => {
    const failed: string[] = []
    for (const file of Array.from(files)) {
      try {
        await api.uploadCharacterImage(character.id, file, targetGroup || undefined)
      } catch (uploadError) {
        failed.push(`${file.name}：${errorMessage(uploadError)}`)
      }
    }
    invalidate()
    if (failed.length) alert(`部分文件上传失败：\n${failed.join('\n')}`)
  }

  const handleGenerate = () => {
    if (!prompt.trim()) return
    generateImage.mutate(
      { prompt: prompt.trim(), groupId: targetGroup || undefined },
      { onSuccess: () => setPrompt('') },
    )
  }

  const handleDelete = async () => {
    if (!confirm(`删除角色「${character.name}」？该角色及其全部参考图都会被删除，且无法恢复。`)) return
    try {
      await api.deleteCharacter(character.id)
      queryClient.invalidateQueries({ queryKey: ['characters'] })
      navigate('/characters')
    } catch (deleteError) {
      alert(errorMessage(deleteError))
    }
  }

  const handleRenameCharacter = async () => {
    const name = renameName.trim()
    if (!name) return
    try {
      await api.patchCharacter(character.id, { revision: character.revision, name })
      setRenaming(false)
      invalidate()
    } catch (renameError) {
      alert(errorMessage(renameError))
    }
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/characters" className="hover:text-indigo-600 hover:underline">图片素材</Link>
        <span>/</span>
        <span className="font-medium text-foreground">{character.name}</span>
      </div>

      <Card>
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2 text-base">
              {character.name}
              {character.status === 'archived' && <Badge variant="secondary">已归档</Badge>}
            </CardTitle>
            <div className="flex items-center gap-2">
              <Button
                variant="outline"
                size="sm"
                onClick={() => {
                  setRenameName(character.name)
                  setRenaming(true)
                }}
              >
                <PencilIcon className="size-4" />
                重命名
              </Button>
              <Button
                variant="destructive"
                size="sm"
                onClick={handleDelete}
              >
                <Trash2Icon className="size-4" />
                删除角色
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent className="flex flex-wrap items-center gap-x-6 gap-y-1 text-sm text-slate-600">
          <span className="min-w-0 flex-1">{character.description || '无描述'}</span>
          {character.tags.length > 0 && (
            <span className="flex gap-1.5">
              {character.tags.map((tag) => (
                <Badge key={tag} variant="outline">{tag}</Badge>
              ))}
            </span>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2 pb-3">
          <CardTitle className="text-base">参考图（{character.images.length}）</CardTitle>
          <div className="flex flex-wrap items-center gap-2">
            <GroupTargetDropdown
              character={character}
              value={targetGroup}
              onChange={setTargetGroup}
              onReorder={(ids) => run(() => api.reorderCharacterGroups(character.id, ids))}
            />
            <input
              ref={fileRef}
              type="file"
              accept="image/*"
              multiple
              className="hidden"
              onChange={(event) => {
                const files = event.target.files
                if (files?.length) handleUpload(files)
                event.target.value = ''
              }}
            />
            <Button size="sm" variant="outline" onClick={() => fileRef.current?.click()}>
              <UploadIcon />
              上传
            </Button>
            <div className="flex items-center gap-2">
              <Input
                value={prompt}
                onChange={(event) => setPrompt(event.target.value)}
                placeholder="描述要生成的角色图…"
                className="h-9 w-56"
                onKeyDown={(event) => event.key === 'Enter' && handleGenerate()}
              />
              <Button size="sm" disabled={!prompt.trim() || generateImage.isPending} onClick={handleGenerate}>
                <SparklesIcon />
                生成
              </Button>
            </div>
            <Button size="sm" variant="outline" onClick={() => setGroupDialog({ mode: 'create' })}>
              <FolderPlusIcon />
              新建分组
            </Button>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-6">
          {generateImage.isError && (
            <p className="text-sm text-red-600">{errorMessage(generateImage.error)}</p>
          )}
          <p className="-mt-2 text-xs text-muted-foreground">
            生成由后台 Worker 异步执行，稍后刷新即可看到新参考图；上传与生成均可直接落入所选分组。
          </p>

          {character.images.length === 0 && (
            <p className="rounded-xl border border-dashed px-6 py-10 text-center text-sm text-muted-foreground">
              还没有参考图：上传一张，或让 AI 生成一张。
            </p>
          )}

          {character.images.length > 0 && (
            <ImageSection
              title="未分组"
              count={ungrouped.length}
              images={ungrouped}
              onPrimary={(image) => run(() => api.setPrimaryImage(character.id, image.id))}
              onMove={setMoveTarget}
              onDelete={(image) =>
                run(async () => {
                  await api.deleteCharacterImage(character.id, image.id)
                })
              }
              onReorderImages={(ids) => run(() => api.reorderCharacterImages(character.id, null, ids))}
              onPreview={setPreview}
            />
          )}

          {character.groups.map((group) => (
            <ImageSection
              key={group.id}
              title={group.name}
              count={groupImages(group.id).length}
              images={groupImages(group.id)}
              onPrimary={(image) => run(() => api.setPrimaryImage(character.id, image.id))}
              onMove={setMoveTarget}
              onDelete={(image) =>
                run(async () => {
                  await api.deleteCharacterImage(character.id, image.id)
                })
              }
              onReorderImages={(ids) => run(() => api.reorderCharacterImages(character.id, group.id, ids))}
              onPreview={setPreview}
              onRename={() => setGroupDialog({ mode: 'rename', id: group.id, name: group.name })}
              onDeleteGroup={() => {
                if (!confirm(`删除分组「${group.name}」？组内图片会移到未分组，不会被删除。`)) return
                run(async () => {
                  await api.deleteCharacterGroup(character.id, group.id)
                })
              }}
            />
          ))}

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

      {groupDialog && (
        <GroupNameDialog
          character={character}
          mode={groupDialog.mode}
          initialName={groupDialog.mode === 'rename' ? groupDialog.name : ''}
          existingId={groupDialog.mode === 'rename' ? groupDialog.id : undefined}
          onClose={() => setGroupDialog(null)}
          onDone={invalidate}
        />
      )}

      {moveTarget && (
        <MoveImageDialog
          character={character}
          image={moveTarget}
          onClose={() => setMoveTarget(null)}
          onDone={invalidate}
        />
      )}

      {preview && (
        <Dialog open onOpenChange={(open) => !open && setPreview(null)}>
          <DialogContent className="sm:max-w-3xl">
            <DialogHeader>
              <DialogTitle>{character.name} · 参考图</DialogTitle>
            </DialogHeader>
            <img
              src={api.assetContentUrl(preview.asset_id)}
              alt="参考图大图"
              className="max-h-[72vh] w-full rounded-lg bg-slate-100 object-contain"
            />
          </DialogContent>
        </Dialog>
      )}

      <Dialog open={renaming} onOpenChange={setRenaming}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>重命名角色</DialogTitle>
            <DialogDescription>修改角色的显示名称。</DialogDescription>
          </DialogHeader>
          <Input
            value={renameName}
            maxLength={200}
            autoFocus
            onChange={(event) => setRenameName(event.target.value)}
            onKeyDown={(event) => event.key === 'Enter' && handleRenameCharacter()}
            placeholder="输入新名称"
          />
          <DialogFooter>
            <Button variant="outline" onClick={() => setRenaming(false)}>取消</Button>
            <Button onClick={handleRenameCharacter} disabled={!renameName.trim()}>保存</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )

  async function run(action: () => Promise<unknown>) {
    try {
      await action()
      invalidate()
    } catch (actionError) {
      alert(errorMessage(actionError))
    }
  }
}

// ---------- 分组区块 ----------

function ImageSection({
  title,
  count,
  images,
  onPrimary,
  onMove,
  onDelete,
  onReorderImages,
  onPreview,
  onRename,
  onDeleteGroup,
}: {
  title: string
  count: number
  images: CharacterImage[]
  onPrimary: (image: CharacterImage) => void
  onMove: (image: CharacterImage) => void
  onDelete: (image: CharacterImage) => void
  onReorderImages: (ids: string[]) => void
  onPreview: (image: CharacterImage) => void
  onRename?: () => void
  onDeleteGroup?: () => void
}) {
  const [dragImageId, setDragImageId] = useState<string | null>(null)
  const [overImageId, setOverImageId] = useState<string | null>(null)

  const dropImageOn = (targetId: string) => {
    setOverImageId(null)
    const sourceId = dragImageId
    setDragImageId(null)
    if (!sourceId || sourceId === targetId) return
    const ids = images.map((image) => image.id)
    const from = ids.indexOf(sourceId)
    const to = ids.indexOf(targetId)
    if (from < 0 || to < 0) return
    ids.splice(to, 0, ...ids.splice(from, 1))
    onReorderImages(ids)
  }

  return (
    <section className="flex flex-col gap-2.5">
      <div className="flex items-center gap-2">
        <FolderIcon className="size-4 text-slate-400" />
        <h3 className="text-sm font-semibold text-slate-700">{title}</h3>
        <span className="text-xs text-muted-foreground">{count} 张</span>
        {onRename && (
          <Button variant="ghost" size="sm" className="h-7 px-2 text-slate-500" onClick={onRename}>
            <PencilIcon />
            重命名
          </Button>
        )}
        {onDeleteGroup && (
          <Button
            variant="ghost"
            size="sm"
            className="h-7 px-2 text-slate-500 hover:bg-red-50 hover:text-red-600"
            onClick={onDeleteGroup}
          >
            <Trash2Icon />
            删除分组
          </Button>
        )}
      </div>
      {count === 0 ? (
        <p className="rounded-lg border border-dashed px-4 py-6 text-center text-xs text-muted-foreground">
          暂无图片
        </p>
      ) : (
        <div className="grid gap-2.5 [grid-template-columns:repeat(auto-fill,minmax(8.5rem,1fr))]">
          {images.map((image) => (
            <ImageCard
              key={image.id}
              image={image}
              dragging={dragImageId === image.id}
              dragOver={overImageId === image.id && dragImageId !== null && dragImageId !== image.id}
              onDragStart={() => setDragImageId(image.id)}
              onDragEnd={() => { setDragImageId(null); setOverImageId(null) }}
              onDragEnter={() => setOverImageId(image.id)}
              onDrop={() => dropImageOn(image.id)}
              onPrimary={() => onPrimary(image)}
              onMove={() => onMove(image)}
              onDelete={() => onDelete(image)}
              onPreview={() => onPreview(image)}
            />
          ))}
        </div>
      )}
    </section>
  )
}

function ImageCard({
  image,
  dragging,
  dragOver,
  onDragStart,
  onDragEnd,
  onDragEnter,
  onDrop,
  onPrimary,
  onMove,
  onDelete,
  onPreview,
}: {
  image: CharacterImage
  dragging: boolean
  dragOver: boolean
  onDragStart: () => void
  onDragEnd: () => void
  onDragEnter: () => void
  onDrop: () => void
  onPrimary: () => void
  onMove: () => void
  onDelete: () => void
  onPreview: () => void
}) {
  return (
    <div
      draggable
      onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; onDragStart() }}
      onDragEnd={onDragEnd}
      onDragOver={(event) => event.preventDefault()}
      onDragEnter={onDragEnter}
      onDrop={(event) => { event.preventDefault(); onDrop() }}
      onClick={onPreview}
      className={cn(
        'group relative cursor-zoom-in overflow-hidden rounded-lg border bg-slate-50 transition-opacity',
        dragging && 'opacity-40',
        dragOver && 'ring-2 ring-indigo-400',
      )}
    >
      <img
        src={api.assetContentUrl(image.asset_id)}
        alt="参考图"
        loading="lazy"
        draggable={false}
        className="aspect-square w-full object-cover"
      />
      {image.is_primary && (
        <span className="absolute left-1.5 top-1.5">
          <Badge className="bg-amber-400 px-1.5 py-0 text-[10px] text-amber-950">主图</Badge>
        </span>
      )}
      <span className="absolute right-1.5 top-1.5 rounded bg-black/45 px-1.5 py-0.5 text-[10px] text-white">
        {image.source === 'generated' ? '生成' : '上传'}
      </span>
      <div className="absolute inset-x-0 bottom-0 flex justify-center gap-1 bg-gradient-to-t from-black/70 to-transparent px-1.5 pb-1.5 pt-5 opacity-0 transition-opacity group-hover:opacity-100">
        {!image.is_primary && (
          <OverlayButton title="设为主图" onClick={onPrimary}>
            <StarIcon className="size-3.5" />
          </OverlayButton>
        )}
        <OverlayButton title="移动分组" onClick={onMove}>
          <FolderInputIcon className="size-3.5" />
        </OverlayButton>
        <OverlayButton title="删除" onClick={onDelete} danger>
          <Trash2Icon className="size-3.5" />
        </OverlayButton>
      </div>
    </div>
  )
}

function OverlayButton({
  title,
  onClick,
  danger,
  children,
}: {
  title: string
  onClick: () => void
  danger?: boolean
  children: React.ReactNode
}) {
  return (
    <button
      title={title}
      onClick={(event) => { event.stopPropagation(); onClick() }}
      className={cn(
        'flex size-7 items-center justify-center rounded-md bg-white/90 text-slate-600 shadow-sm transition-colors hover:bg-white',
        danger && 'hover:bg-red-50 hover:text-red-600',
      )}
    >
      {children}
    </button>
  )
}

// ---------- 分组下拉（选择上传目标 + 拖拽排序） ----------

function GroupTargetDropdown({
  character,
  value,
  onChange,
  onReorder,
}: {
  character: Character
  value: string
  onChange: (value: string) => void
  onReorder: (ids: string[]) => void
}) {
  const [open, setOpen] = useState(false)
  const [dragId, setDragId] = useState<string | null>(null)
  const [overId, setOverId] = useState<string | null>(null)
  const current = character.groups.find((group) => group.id === value)

  const dropOn = (targetId: string) => {
    setOverId(null)
    const sourceId = dragId
    setDragId(null)
    if (!sourceId || sourceId === targetId) return
    const ids = character.groups.map((group) => group.id)
    const from = ids.indexOf(sourceId)
    const to = ids.indexOf(targetId)
    if (from < 0 || to < 0) return
    ids.splice(to, 0, ...ids.splice(from, 1))
    onReorder(ids)
  }

  return (
    <div className="relative">
      <Button
        size="sm"
        variant="outline"
        className="h-9 w-36 justify-between font-normal"
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="truncate">{current?.name ?? '未分组'}</span>
        <ChevronDownIcon className="size-4 shrink-0 text-slate-400" />
      </Button>
      {open && (
        <>
          <div className="fixed inset-0 z-40" onClick={() => setOpen(false)} />
          <div className="absolute left-0 top-full z-50 mt-1 w-44 rounded-lg border bg-white p-1 shadow-lg">
            <p className="px-2.5 pb-1 pt-1.5 text-[11px] text-muted-foreground">
              点击选择上传目标；拖拽分组可调整顺序
            </p>
            <button
              className={cn(
                'flex w-full items-center gap-1.5 rounded-md px-2 py-1.5 text-left text-sm hover:bg-slate-50',
                value === '' && 'bg-indigo-50 text-indigo-700',
              )}
              onClick={() => { onChange(''); setOpen(false) }}
            >
              <ImagePlusIcon className="size-3.5 shrink-0 text-slate-400" />
              <span className="min-w-0 flex-1 truncate">未分组</span>
              {value === '' && <CheckIcon className="size-4 shrink-0 text-indigo-600" />}
            </button>
            {character.groups.map((group) => (
              <div
                key={group.id}
                draggable
                onDragStart={(event) => { event.dataTransfer.effectAllowed = 'move'; setDragId(group.id) }}
                onDragEnd={() => { setDragId(null); setOverId(null) }}
                onDragOver={(event) => { event.preventDefault(); if (group.id !== dragId) setOverId(group.id) }}
                onDrop={(event) => { event.preventDefault(); dropOn(group.id) }}
                className={cn(
                  'flex cursor-grab items-center gap-1.5 rounded-md px-2 py-1.5 text-sm hover:bg-slate-50 active:cursor-grabbing',
                  value === group.id && 'bg-indigo-50 text-indigo-700',
                  dragId === group.id && 'opacity-40',
                  overId === group.id && dragId !== null && dragId !== group.id && 'ring-2 ring-indigo-300',
                )}
              >
                <GripVerticalIcon className="size-3.5 shrink-0 text-slate-300" />
                <button
                  className="min-w-0 flex-1 truncate text-left"
                  onClick={() => { if (dragId) return; onChange(group.id); setOpen(false) }}
                >
                  {group.name}
                </button>
                {value === group.id && <CheckIcon className="size-4 shrink-0 text-indigo-600" />}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  )
}

// ---------- 对话框 ----------

function GroupNameDialog({
  character,
  mode,
  initialName,
  existingId,
  onClose,
  onDone,
}: {
  character: Character
  mode: 'create' | 'rename'
  initialName: string
  existingId?: string
  onClose: () => void
  onDone: () => void
}) {
  const [name, setName] = useState(initialName)
  const save = async () => {
    if (!name.trim()) return
    try {
      if (mode === 'create') {
        await api.createCharacterGroup(character.id, name.trim())
      } else if (existingId) {
        await api.renameCharacterGroup(character.id, existingId, name.trim())
      }
      onDone()
      onClose()
    } catch (saveError) {
      alert(errorMessage(saveError))
    }
  }
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>{mode === 'create' ? '新建分组' : '重命名分组'}</DialogTitle>
          <DialogDescription>
            用于区分同一角色的不同用途参考图，例如「舞台照」「生活照」。
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="group-name">分组名称</Label>
          <Input
            id="group-name"
            value={name}
            onChange={(event) => setName(event.target.value)}
            placeholder="例如：舞台照"
            autoFocus
            onKeyDown={(event) => event.key === 'Enter' && save()}
          />
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>取消</Button>
          <Button disabled={!name.trim()} onClick={save}>保存</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function MoveImageDialog({
  character,
  image,
  onClose,
  onDone,
}: {
  character: Character
  image: CharacterImage
  onClose: () => void
  onDone: () => void
}) {
  const [target, setTarget] = useState<string | null>(image.group_id)

  const move = async () => {
    try {
      await api.updateCharacterImage(character.id, image.id, target)
      onDone()
      onClose()
    } catch (moveError) {
      alert(errorMessage(moveError))
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-sm">
        <DialogHeader>
          <DialogTitle>移动参考图到分组</DialogTitle>
          <DialogDescription>选择目标分组；「未分组」表示不属于任何分组。</DialogDescription>
        </DialogHeader>
        <ul className="flex flex-col gap-1.5">
          <li>
            <button
              onClick={() => setTarget(null)}
              className={cn(
                'flex w-full items-center gap-2 rounded-lg border px-3 py-2.5 text-sm transition-colors hover:bg-slate-50',
                target === null && image.group_id === null
                  ? 'border-indigo-400 bg-indigo-50'
                  : target === null
                    ? 'border-indigo-300'
                    : 'border-transparent bg-slate-50',
              )}
            >
              <ImagePlusIcon className="size-4 text-slate-400" />
              未分组
              {image.group_id === null && <span className="ml-auto text-xs text-muted-foreground">当前</span>}
            </button>
          </li>
          {character.groups.map((group) => (
            <li key={group.id}>
              <button
                onClick={() => setTarget(group.id)}
                className={cn(
                  'flex w-full items-center gap-2 rounded-lg border px-3 py-2.5 text-sm transition-colors hover:bg-slate-50',
                  target === group.id ? 'border-indigo-400 bg-indigo-50' : 'border-transparent bg-slate-50',
                )}
              >
                <FolderIcon className="size-4 text-slate-400" />
                {group.name}
                {image.group_id === group.id && (
                  <span className="ml-auto text-xs text-muted-foreground">当前</span>
                )}
              </button>
            </li>
          ))}
        </ul>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>取消</Button>
          <Button disabled={target === image.group_id} onClick={move}>移动</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}