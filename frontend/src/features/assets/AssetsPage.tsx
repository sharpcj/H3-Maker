import { useEffect, useRef, useState } from 'react'
import { FilmIcon, LinkIcon, PencilIcon, Trash2Icon, UploadIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAssets } from '@/api/hooks'
import { api } from '@/api/client'
import { EmptyState, PageHeader } from '@/components/common'
import { Badge } from '@/components/ui/badge'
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
import { Switch } from '@/components/ui/switch'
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
import { formatDuration, formatTime } from '@/lib/utils'

const NONE_VALUE = '__none__'

const KIND_LABELS: Record<string, string> = {
  audio: '音频',
  video: '视频',
  image: '图片',
}

const TIME_VALUES = Array.from({ length: 100 }, (_, value) => String(value).padStart(2, '0'))

/** 导入产物类型标签 */
const RESULT_TYPE_LABELS: Record<string, string> = { video: '视频', audio: '音频' }

/** 与后端 classify_kind 一致的音视频扩展名白名单 */
const MEDIA_EXT = /\.(mp3|wav|m4a|aac|flac|ogg|mp4|mov|mkv|webm|avi)$/i

function timeSeconds(value: string) {
  const [hours, minutes, seconds] = value.split(':').map(Number)
  return hours * 3600 + minutes * 60 + seconds
}

function TimeSelect({ label, value, onChange, disabled = false, invalid = false }: {
  label: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  invalid?: boolean
}) {
  const parts = value.split(':')
  return (
    <fieldset className="min-w-0 space-y-2" disabled={disabled}>
      <legend className="text-sm font-medium">{label}</legend>
      <div className="flex items-center gap-2">
        {['时', '分', '秒'].map((unit, index) => (
          <label key={unit} className="flex min-w-0 items-center gap-1 text-sm text-muted-foreground">
            <select aria-label={`${label}（${unit}）`} value={parts[index]}
              aria-invalid={invalid} aria-describedby={invalid ? 'import-range-error' : undefined}
              className="h-9 min-w-0 rounded-md border border-input bg-background px-2 text-sm text-foreground shadow-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
              onChange={event => {
                const next = [...parts]
                next[index] = event.target.value
                onChange(next.join(':'))
              }}>
              {TIME_VALUES.map(option => <option key={option} value={option}>{option}</option>)}
            </select>
            {unit}
          </label>
        ))}
      </div>
    </fieldset>
  )
}

export function AssetsPage() {
  const queryClient = useQueryClient()
  const [kind, setKind] = useState('')
  const { data, error } = useAssets(kind || undefined)
  const fileRef = useRef<HTMLInputElement>(null)
  const [importUrl, setImportUrl] = useState('')
  const [platform, setPlatform] = useState('douyin')
  const [importName, setImportName] = useState('')
  const [start, setStart] = useState('00:00:00')
  const [end, setEnd] = useState('00:00:15')
  const [douyinClip, setDouyinClip] = useState(false)
  const [douyinStart, setDouyinStart] = useState('00:00:00')
  const [douyinEnd, setDouyinEnd] = useState('00:00:15')
  const [page, setPage] = useState('')
  const [fast, setFast] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [preview, setPreview] = useState<{ id: string; kind: string; name: string } | null>(null)
  const [renaming, setRenaming] = useState<{ id: string; name: string } | null>(null)
  const [pendingImport, setPendingImport] = useState<{ id: string } | null>(null)
  const [importResult, setImportResult] = useState<
    null | { ok: boolean; title: string; lines: string[]; canRetry: boolean; recordId: string }
  >(null)

  const needsClip = platform === 'bilibili' || platform === 'youtube'
  const useRange = needsClip || douyinClip
  const startSeconds = timeSeconds(needsClip ? start : douyinStart)
  const endSeconds = timeSeconds(needsClip ? end : douyinEnd)
  const invalidRange = useRange && endSeconds <= startSeconds
  const canImport = Boolean(importUrl.trim() && importName.trim() && !submitting && !pendingImport && !invalidRange)

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['assets'] })
    queryClient.invalidateQueries({ queryKey: ['imports'] })
  }

  // 轮询导入记录直到解析完成，然后弹窗提示结果（不再常驻显示状态列表）
  useEffect(() => {
    if (!pendingImport) return
    let stopped = false
    const timer = setInterval(async () => {
      if (stopped) return
      try {
        const records = await api.listImports()
        const record = records.find((item) => item.id === pendingImport.id)
        if (!record || stopped) return
        if (record.status === 'queued' || record.status === 'running') return
        stopped = true
        clearInterval(timer)
        setPendingImport(null)
        invalidate()
        const okLines = record.results
          .filter((item) => item.asset_id)
          .map((item) => RESULT_TYPE_LABELS[item.type] ?? (item.type.startsWith('image') ? '图片' : item.type))
        const errors = Array.from(new Set(record.results.flatMap((item) => (item.error ? [item.error] : []))))
        const detail = [
          ...(okLines.length ? [`已登记：${[...new Set(okLines)].join('、')}`] : []),
          ...errors,
        ]
        if (record.status === 'succeeded') {
          setImportResult({ ok: true, title: '导入成功', lines: detail, canRetry: false, recordId: record.id })
        } else if (record.status === 'partial') {
          setImportResult({ ok: false, title: '部分导入成功', lines: detail, canRetry: true, recordId: record.id })
        } else {
          setImportResult({
            ok: false,
            title: record.status === 'cancelled' ? '导入已取消' : '导入失败',
            lines: errors.length ? errors : ['未能获取素材，请检查链接、平台或时间区间。'],
            canRetry: record.status !== 'cancelled',
            recordId: record.id,
          })
        }
      } catch {
        // 轮询期间的瞬时错误忽略，下个周期重试
      }
    }, 1500)
    return () => { stopped = true; clearInterval(timer) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pendingImport])

  const handleUpload = async (files: FileList) => {
    const failed: string[] = []
    for (const file of Array.from(files)) {
      const isMedia = file.type.startsWith('audio/') || file.type.startsWith('video/')
        || MEDIA_EXT.test(file.name)
      if (!isMedia) {
        failed.push(`${file.name}：仅支持音频与视频文件`)
        continue
      }
      try {
        await api.uploadAsset(file)
      } catch (uploadError) {
        failed.push(`${file.name}：${errorMessage(uploadError)}`)
      }
    }
    invalidate()
    if (failed.length) alert(`部分文件上传失败：\n${failed.join('\n')}`)
  }

  const handleRename = async () => {
    if (!renaming?.name.trim()) return
    try {
      await api.renameAsset(renaming.id, renaming.name.trim())
      setRenaming(null)
      invalidate()
    } catch (renameError) {
      alert(errorMessage(renameError))
    }
  }

  const handleImport = async () => {
    if (!canImport) return
    setSubmitting(true)
    try {
      const response = await api.createImport(importUrl.trim(), { name: importName.trim(), kind: platform,
        ...(useRange ? { start: String(startSeconds), end: String(endSeconds), fast: needsClip && fast } : {}),
        ...(page && platform === 'bilibili' ? { page: Number(page) } : {}) })
      // 链接保留到用户确认结果弹窗后再清空
      setPendingImport({ id: response.import_id })
      invalidate()
    } catch (importError) {
      alert(errorMessage(importError))
    } finally {
      setSubmitting(false)
    }
  }

  const closeImportResult = () => {
    setImportResult(null)
    setImportUrl('')
    setImportName('')
  }

  const retryFailed = async () => {
    if (!importResult) return
    try {
      await api.retryImport(importResult.recordId)
      setImportResult(null)
      setPendingImport({ id: importResult.recordId })
      invalidate()
    } catch (retryError) {
      alert(errorMessage(retryError))
    }
  }

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="媒体素材"
        description="上传或导入音频与视频；素材以受管文件保存，供项目输入与合成引用。图片请通过角色参考图上传。"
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
        accept="audio/*,video/*"
        multiple
        className="hidden"
        onChange={(event) => {
          const files = event.target.files
          if (files?.length) handleUpload(files)
          event.target.value = ''
        }}
      />

      <Card>
        <CardHeader>
          <CardTitle>链接导入</CardTitle>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <fieldset className="flex flex-wrap gap-3" aria-label="导入平台">
            {[
              { value: 'douyin', label: '抖音' },
              { value: 'bilibili', label: 'B站' },
              { value: 'youtube', label: 'YouTube' },
            ].map(item => (
              <label key={item.value} className={`flex cursor-pointer items-center gap-2 rounded-lg border px-4 py-2 text-sm transition-colors ${platform === item.value ? 'border-primary bg-primary/5 text-primary' : 'border-border hover:bg-muted'}`}>
                <input type="radio" name="import-platform" value={item.value}
                  checked={platform === item.value} onChange={() => setPlatform(item.value)}
                  className="size-4 accent-primary" />
                {item.label}
              </label>
            ))}
          </fieldset>
          <div className="flex flex-col gap-2 sm:flex-row">
            <div className="relative flex-1">
              <LinkIcon className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
              <Input
                value={importUrl}
                onChange={(event) => setImportUrl(event.target.value)}
                placeholder="粘贴抖音分享文案、B站或 YouTube 链接…"
                className="pl-9"
                onKeyDown={(event) => event.key === 'Enter' && handleImport()}
              />
            </div>
          </div>
          {platform === 'douyin' && <div className="flex items-center gap-2">
            <Switch id="douyin-clip" checked={douyinClip} onCheckedChange={setDouyinClip} />
            <Label htmlFor="douyin-clip">截取片段（关闭时下载完整视频）</Label>
          </div>}
          <div className="grid gap-4 lg:grid-cols-3">
            <TimeSelect label="开始时间" value={needsClip ? start : douyinStart}
              onChange={needsClip ? setStart : setDouyinStart} disabled={!useRange} invalid={invalidRange} />
            <TimeSelect label="结束时间" value={needsClip ? end : douyinEnd}
              onChange={needsClip ? setEnd : setDouyinEnd} disabled={!useRange} invalid={invalidRange} />
            {platform === 'bilibili' && <div className="space-y-2"><Label htmlFor="clip-page">分P（可选）</Label>
              <Input id="clip-page" type="number" min="1" step="1" value={page} onChange={e => setPage(e.target.value)} placeholder="沿用链接中的 p" /></div>}
          </div>
          {invalidRange && <p id="import-range-error" className="text-sm text-destructive" role="alert">结束时间必须大于开始时间，请重新选择。</p>}
          {needsClip && <div className="flex items-center gap-2">
            <Switch id="clip-fast" checked={fast} onCheckedChange={setFast} />
            <Label htmlFor="clip-fast">快速切割（关键帧附近，可能不精确）</Label>
          </div>}
          <p className="text-xs text-muted-foreground">
            抖音默认下载完整视频并分离音频；开启“截取片段”后按所选时间本地剪切，再分离音频并删除原片。B站和 YouTube 默认截取 00:00:00–00:00:15，可修改。视频与分离音频按填写名称分别保存为 .mp4 和 .wav；图集多张图片按名称编号。B站短链请先展开。
          </p>
          <div className="flex items-end gap-3">
            <div className="min-w-0 flex-1 space-y-2">
              <Label htmlFor="import-name">名称（必填，不含扩展名）</Label>
              <Input id="import-name" required maxLength={180} value={importName}
                onChange={e => setImportName(e.target.value)}
                onKeyDown={event => event.key === 'Enter' && handleImport()}
                placeholder="例如：舞台表演，保存为舞台表演.mp4 和舞台表演.wav" />
            </div>
            <Button className="shrink-0" onClick={handleImport} disabled={!canImport}>
              {submitting ? '提交中…' : pendingImport ? '解析中…' : '解析导入'}
            </Button>
          </div>
        </CardContent>
      </Card>

      {importResult && (
        <Dialog open onOpenChange={(open) => !open && closeImportResult()}>
          <DialogContent className="sm:max-w-md">
            <DialogHeader>
              <DialogTitle className={importResult.ok ? 'text-emerald-600' : 'text-destructive'}>
                {importResult.title}
              </DialogTitle>
              <DialogDescription>
                {importResult.ok ? '素材已登记到媒体库。' : '请检查链接、平台或时间区间后重试。'}
              </DialogDescription>
            </DialogHeader>
            {importResult.lines.length > 0 && (
              <div className="flex flex-col gap-1">
                {importResult.lines.map((line, index) => (
                  <p key={index} className="break-words text-sm text-slate-600">{line}</p>
                ))}
              </div>
            )}
            <DialogFooter>
              {importResult.canRetry && (
                <Button variant="outline" onClick={retryFailed}>重试失败项</Button>
              )}
              <Button onClick={closeImportResult}>确定</Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      <Dialog open={Boolean(renaming)} onOpenChange={(open) => !open && setRenaming(null)}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>重命名素材</DialogTitle>
            <DialogDescription>仅修改显示名称，不影响文件内容。</DialogDescription>
          </DialogHeader>
          <Input
            value={renaming?.name ?? ''}
            maxLength={200}
            autoFocus
            onChange={(event) => setRenaming((current) => (current ? { ...current, name: event.target.value } : current))}
            onKeyDown={(event) => event.key === 'Enter' && handleRename()}
            placeholder="输入新名称"
          />
          <DialogFooter>
            <Button variant="outline" onClick={() => setRenaming(null)}>取消</Button>
            <Button onClick={handleRename} disabled={!renaming?.name.trim()}>保存</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle>媒体库（{data?.meta.total ?? 0}）</CardTitle>
          <Select value={kind || NONE_VALUE} onValueChange={(value) => setKind(value === NONE_VALUE ? '' : value)}>
            <SelectTrigger className="w-32">
              <SelectValue placeholder="全部类型" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value={NONE_VALUE}>全部类型</SelectItem>
              <SelectItem value="audio">音频</SelectItem>
              <SelectItem value="video">视频</SelectItem>
            </SelectContent>
          </Select>
        </CardHeader>
        <CardContent>
          {error && <p className="py-4 text-sm text-red-600">{errorMessage(error)}</p>}
          {data && data.items.length === 0 && (
            <EmptyState
              icon={<FilmIcon className="size-5" />}
              title="暂无素材"
              description="上传音频或视频，或通过链接导入抖音、B站、YouTube 素材。"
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
                  <TableHead>创建时间</TableHead>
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
                    <TableCell className="text-xs text-muted-foreground">{formatTime(asset.created_at)}</TableCell>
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
                          onClick={() => setRenaming({ id: asset.id, name: asset.original_name })}
                        >
                          <PencilIcon />
                          重命名
                        </Button>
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