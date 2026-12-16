import { useRef, useState } from 'react'
import { FilmIcon, LinkIcon, RefreshCwIcon, Trash2Icon, UploadIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAssets, useImports } from '@/api/hooks'
import { api } from '@/api/client'
import { EmptyState, PageHeader, StatusBadge } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'
import { formatDuration } from '@/lib/utils'

const NONE_VALUE = '__none__'

const KIND_LABELS: Record<string, string> = {
  audio: '音频',
  video: '视频',
  image: '图片',
}

const IMPORT_STATUS: Record<string, string> = {
  queued: 'queued',
  running: 'running',
  succeeded: 'succeeded',
  partial: 'partial',
  failed: 'failed',
}

export function AssetsPage() {
  const queryClient = useQueryClient()
  const [kind, setKind] = useState('')
  const { data, error } = useAssets(kind || undefined)
  const { data: imports } = useImports()
  const fileRef = useRef<HTMLInputElement>(null)
  const [importUrl, setImportUrl] = useState('')
  const [preview, setPreview] = useState<{ id: string; kind: string; name: string } | null>(null)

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
    <div className="flex flex-col gap-6">
      <PageHeader
        title="媒体素材"
        description="上传或导入音频、视频与图片；素材以受管文件保存，供项目输入与合成引用。"
        actions={
          <Button onClick={() => fileRef.current?.click()}>
            <UploadIcon />
            上传素材
          </Button>
        }
      />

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

      <Card>
        <CardHeader>
          <CardTitle>链接导入</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <LinkIcon className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={importUrl}
                onChange={(event) => setImportUrl(event.target.value)}
                placeholder="粘贴抖音链接…"
                className="pl-9"
                onKeyDown={(event) => event.key === 'Enter' && handleImport()}
              />
            </div>
            <Button onClick={handleImport} disabled={!importUrl.trim()}>
              链接导入
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            链接导入通过媒体导入适配器解析（当前为模拟实现），视频与音频分别登记，失败项可单独重试。
          </p>

          {imports && imports.length > 0 && (
            <ul className="divide-y divide-slate-100 rounded-lg border text-sm">
              {imports.map((record) => (
                <li key={record.id} className="flex items-center justify-between gap-3 px-4 py-2.5">
                  <div className="min-w-0">
                    <p className="truncate text-slate-600">{record.url}</p>
                    <p className="text-xs text-slate-400">
                      {record.results
                        .map((item) => (item.error ? `${item.type}: ${item.error}` : `${item.type}: 已登记`))
                        .join(' · ')}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    <StatusBadge status={IMPORT_STATUS[record.status] ?? 'queued'} />
                    {record.results.some((item) => item.error) && (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={async () => {
                          await api.retryImport(record.id)
                          invalidate()
                        }}
                      >
                        <RefreshCwIcon />
                        重试失败项
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle>素材库（{data?.meta.total ?? 0}）</CardTitle>
          <Select value={kind || NONE_VALUE} onValueChange={(value) => setKind(value === NONE_VALUE ? '' : value)}>
            <SelectTrigger className="w-32">
              <SelectValue placeholder="全部类型" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE_VALUE}>全部类型</SelectItem>
              <SelectItem value="audio">音频</SelectItem>
              <SelectItem value="video">视频</SelectItem>
              <SelectItem value="image">图片</SelectItem>
            </SelectContent>
          </Select>
        </CardHeader>
        <CardContent>
          {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
          {data && data.items.length === 0 && (
            <EmptyState
              icon={<FilmIcon className="size-5" />}
              title="暂无素材"
              description="上传音频或视频，或通过链接导入抖音内容。"
            />
          )}
          {data && data.items.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>名称</TableHead>
                  <TableHead>类型</TableHead>
                  <TableHead>大小</TableHead>
                  <TableHead>时长 / 分辨率</TableHead>
                  <TableHead>来源</TableHead>
                  <TableHead className="text-right">操作</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.items.map((asset) => (
                  <TableRow key={asset.id}>
                    <TableCell className="max-w-64 truncate font-medium">{asset.original_name}</TableCell>
                    <TableCell>
                      <Badge variant="secondary">{KIND_LABELS[asset.kind] ?? asset.kind}</Badge>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {(asset.size_bytes / 1024 / 1024).toFixed(2)} MB
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {asset.media_info?.duration_ms != null && formatDuration(asset.media_info.duration_ms)}
                      {asset.media_info?.width != null &&
                        ` · ${asset.media_info.width}×${asset.media_info.height}`}
                      {asset.media_info?.probe_error && (
                        <span className="text-red-500"> · {asset.media_info.probe_error}</span>
                      )}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {asset.source === 'douyin_import' ? '抖音导入' : asset.source === 'upload' ? '上传' : asset.source}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex justify-end gap-1">
                        {(asset.kind === 'audio' || asset.kind === 'video') && (
                          <Button
                            variant="ghost"
                            size="sm"
                            onClick={() =>
                              setPreview({ id: asset.id, kind: asset.kind, name: asset.original_name })
                            }
                          >
                            预览
                          </Button>
                        )}
                        <Button
                          variant="ghost"
                          size="sm"
                          className="text-red-600 hover:bg-red-50 hover:text-red-700"
                          onClick={async () => {
                            try {
                              await api.deleteAsset(asset.id)
                              invalidate()
                            } catch (deleteError) {
                              alert(errorMessage(deleteError))
                            }
                          }}
                        >
                          <Trash2Icon />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={Boolean(preview)} onOpenChange={(open) => !open && setPreview(null)}>
        <DialogContent className="sm:max-w-2xl">
          <DialogHeader>
            <DialogTitle>{preview?.name}</DialogTitle>
            <DialogDescription>素材预览（支持 Range 请求，可拖动进度）</DialogDescription>
          </DialogHeader>
          {preview?.kind === 'audio' ? (
            <audio controls src={api.assetContentUrl(preview.id)} className="w-full" autoFocus />
          ) : (
            preview && (
              <video controls src={api.assetContentUrl(preview.id)} className="w-full rounded-lg bg-black" />
            )
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}