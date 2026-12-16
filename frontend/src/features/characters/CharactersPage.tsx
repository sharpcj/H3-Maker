import { useState } from 'react'
import { Link } from 'react-router-dom'
import { errorMessage, useCharacters, useCreateCharacter } from '@/api/hooks'
import { Button, Card, EmptyState, Input } from '@/components/ui'

export function CharactersPage() {
  const { data, isLoading, error } = useCharacters()
  const createCharacter = useCreateCharacter()
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!name.trim()) return
    createCharacter.mutate(
      { name: name.trim(), description: description.trim() },
      { onSuccess: () => { setName(''); setDescription('') } },
    )
  }

  return (
    <div className="space-y-4">
      <Card title="新建角色">
        <form onSubmit={handleSubmit} className="flex flex-col gap-3 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label className="mb-1 block text-xs text-slate-500">名称 *</label>
            <Input value={name} onChange={setName} placeholder="角色名称" />
          </div>
          <div className="flex-[2]">
            <label className="mb-1 block text-xs text-slate-500">描述</label>
            <Input value={description} onChange={setDescription} placeholder="外形、风格、定位…" />
          </div>
          <Button type="submit" disabled={createCharacter.isPending || !name.trim()}>
            {createCharacter.isPending ? '创建中…' : '创建角色'}
          </Button>
        </form>
        {createCharacter.isError && (
          <p className="mt-2 text-sm text-red-600">{errorMessage(createCharacter.error)}</p>
        )}
      </Card>

      <Card title={`角色列表（${data?.length ?? 0}）`}>
        {isLoading && <p className="py-4 text-sm text-slate-400">加载中…</p>}
        {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
        {data && data.length === 0 && <EmptyState>还没有角色</EmptyState>}
        {data && data.length > 0 && (
          <ul className="divide-y divide-slate-100">
            {data.map((character) => (
              <li key={character.id} className="flex items-center justify-between py-3">
                <div>
                  <Link to={`/characters/${character.id}`} className="font-medium text-blue-700 hover:underline">
                    {character.name}
                  </Link>
                  {character.status === 'archived' && (
                    <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs text-slate-500">已归档</span>
                  )}
                  <p className="text-sm text-slate-500">
                    {character.description || '无描述'} · {character.images.length} 张参考图
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
