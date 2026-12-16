import { useRef, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useAssets, useImports } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, EmptyState, Input, StatusBadge } from '@/components/ui'
import type { JobStatus } from '@/api/types'

const IMPORT_STATUS: Record<string, JobStatus> = {
  queued: 'queued',
  succeeded: 'succeeded',
  partial: 'needs_attention',
  failed: 'failed',
}

export function AssetsPage() {
  const queryClient = useQueryClient()
  const [kind, setKind] = useState<'' | 'audio' | 'video' | 'image'>('')
  const { data, error } = useAssets(kind || undefined)
  const { data: imports } = useImports()
  const fileRef = useRef<HTMLInputElement>(null)
  const [importUrl, setImportUrl] = useState('')
  const [preview, setPreview] = useState<{ id: string; kind: string } | null>(null)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['assets'] })
    queryClient.invalidateQueries({ queryKey: ['imports'] })
  }

  const handleUpload = async (file: File) => {
    try {
      await api.uploadAsset(file)
      invalidate()
    } catch (uploadError) {
      alert(errorMessage(uploadError))
    }
  }

  const handleImport = async () => {
    if (!importUrl.trim()) return
    try {
      await api.createImport(importUrl.trim())
      setImportUrl('')
      invalidate()
    } catch (importError) {
      alert(errorMessage(importError))
    }
  }

  return (
    <div className="space-y-4">
      <Card title="导入与上传">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center">
          <input
            ref={fileRef}
            type="file"
            className="hidden"
            onChange={(event) => {
              const file = event.target.files?.[0]
              if (file) handleUpload(file)
              event.target.value = ''
            }}
          />
          <Button variant="ghost" onClick={() => fileRef.current?.click()}>上传音频 / 视频 / 图片</Button>
          <div className="flex flex-1 items-center gap-2">
            <Input value={importUrl} onChange={setImportUrl} placeholder="粘贴抖音链接…" />
            <Button onClick={handleImport} disabled={!importUrl.trim()}>链接导入</Button>
          </div>
        </div>
        <p className="mt-2 text-xs text-slate-400">
          链接导入通过媒体导入适配器解析（当前为模拟实现），视频与音频分别登记，失败项可单独重试。
        </p>
      </Card>

      {imports && imports.length > 0 && (
        <Card title="链接导入记录">
          <ul className="divide-y divide-slate-100 text-sm">
            {imports.map((record) => (
              <li key={record.id} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="truncate text-slate-600">{record.url}</p>
                  <p className="text-xs text-slate-400">
                    {record.results.map((item) =>
                      item.error
                        ? `${item.type}: ${item.error}`
                        : `${item.type}: 已登记`,
                    ).join(' · ')}
                  </p>
                </div>
                <div className="flex shrink-0 items-center gap-2">
                  <StatusBadge status={IMPORT_STATUS[record.status] ?? 'queued'} />
                  {record.results.some((item) => item.error) && (
                    <Button
                      variant="ghost"
                      onClick={async () => {
                        await api.retryImport(record.id)
                        invalidate()
                      }}
                    >
                      重试失败项
                    </Button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title={`媒体素材（${data?.meta.total ?? 0}）`}>
        <div className="mb-3 flex gap-1 text-sm">
          {(['', 'audio', 'video', 'image'] as const).map((value) => (
            <button
              key={value || 'all'}
              onClick={() => setKind(value)}
              className={`rounded-md px-2.5 py-1 ${kind === value ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-100'}`}
            >
              {value === '' ? '全部' : value === 'audio' ? '音频' : value === 'video' ? '视频' : '图片'}
            </button>
          ))}
        </div>
        {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
        {data && data.items.length === 0 && <EmptyState>暂无素材</EmptyState>}
        {data && (
          <ul className="divide-y divide-slate-100">
            {data.items.map((asset) => (
              <li key={asset.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                <div className="min-w-0 flex-1">
                  <p className="truncate">{asset.original_name}</p>
                  <p className="text-xs text-slate-400">
                    {asset.kind} · {(asset.size_bytes / 1024 / 1024).toFixed(2)}MB
                    {asset.media_info?.duration_ms != null && ` · ${(asset.media_info.duration_ms / 1000).toFixed(1)}s`}
                    {asset.media_info?.width != null && ` · ${asset.media_info.width}x${asset.media_info.height}`}
                    {asset.source === 'douyin_import' && ' · 抖音导入'}
                    {asset.media_info?.probe_error && <span className="text-red-500"> · {asset.media_info.probe_error}</span>}
                  </p>
                </div>
                {(asset.kind === 'audio' || asset.kind === 'video') && (
                  <Button variant="ghost" onClick={() => setPreview({ id: asset.id, kind: asset.kind })}>
                    预览
                  </Button>
                )}
                <Button
                  variant="danger"
                  onClick={async () => {
                    try {
                      await api.deleteAsset(asset.id)
                      invalidate()
                    } catch (deleteError) {
                      alert(errorMessage(deleteError))
                    }
                  }}
                >
                  删除
                </Button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      {preview && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => setPreview(null)}>
          <div className="max-h-full w-full max-w-2xl overflow-auto rounded-lg bg-white p-4" onClick={(event) => event.stopPropagation()}>
            {preview.kind === 'audio' ? (
              <audio controls src={api.assetContentUrl(preview.id)} className="w-full" />
            ) : (
              <video controls src={api.assetContentUrl(preview.id)} className="w-full" />
            )}
            <div className="mt-2 text-right">
              <Button variant="ghost" onClick={() => setPreview(null)}>关闭</Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
