import { useState } from 'react'
import { PlugZapIcon, PlusIcon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAccounts, useProviders } from '@/api/hooks'
import { api } from '@/api/client'
import { PageHeader } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'

const CAPABILITY_LABEL: Record<string, string> = {
  image: '图片生成',
  llm: '大模型',
  audio_analysis: '歌曲分析',
  transcription: '语音识别',
  alignment: '时间对齐',
  video: '视频生成',
  media_import: '媒体导入',
  publish: '发布',
}

export function SettingsPage() {
  const queryClient = useQueryClient()
  const { data: providers } = useProviders()
  const { data: accounts } = useAccounts()
  const [accountName, setAccountName] = useState('')
  const [accountIdentity, setAccountIdentity] = useState('')
  const [healthResults, setHealthResults] = useState<Record<string, { ok: boolean; message: string }>>({})

  const invalidateProviders = () => queryClient.invalidateQueries({ queryKey: ['providers'] })
  const invalidateAccounts = () => queryClient.invalidateQueries({ queryKey: ['accounts'] })

  return (
    <div className="flex flex-col gap-6">
      <PageHeader
        title="设置"
        description="管理服务（Provider）与平台账号。修改配置不改变已有运行的参数快照。"
      />

      <Card>
        <CardHeader>
          <CardTitle>服务配置</CardTitle>
          <CardDescription>
            媒体导入使用 DownloadFactory，音频信息与音量分析在本地完成；其他 AI 与发布能力目前使用模拟适配器。
          </CardDescription>
        </CardHeader>
        <CardContent>
          <ul className="divide-y divide-slate-100 rounded-lg border">
            {(providers?.items ?? []).map((provider) => (
              <li key={provider.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="font-medium">{provider.name}</span>
                  <Badge variant="secondary">
                    {CAPABILITY_LABEL[provider.capability] ?? provider.capability}
                  </Badge>
                  <span className="font-mono text-xs text-slate-400">{provider.adapter_type}</span>
                  {provider.is_default && <Badge>默认</Badge>}
                  {healthResults[provider.id] && (
                    <span
                      className={
                        healthResults[provider.id].ok
                          ? 'text-xs text-emerald-600'
                          : 'text-xs text-red-600'
                      }
                    >
                      {healthResults[provider.id].message}
                    </span>
                  )}
                </div>
                <div className="flex gap-2">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={async () => {
                      const result = await api.healthCheckProvider(provider.id)
                      setHealthResults((prev) => ({ ...prev, [provider.id]: result }))
                    }}
                  >
                    <PlugZapIcon />
                    连接检查
                  </Button>
                  {!provider.is_default && (
                    <SetDefaultButton id={provider.id} onDone={invalidateProviders} />
                  )}
                </div>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>平台账号（抖音）</CardTitle>
          <CardDescription>
            认证遵循所选 CLI 的实际机制；凭据仅保存引用，不在界面与日志中明文出现。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Label className="mb-1.5">账号名称 *</Label>
              <Input
                value={accountName}
                onChange={(event) => setAccountName(event.target.value)}
                placeholder="例如：主账号"
              />
            </div>
            <div className="flex-1">
              <Label className="mb-1.5">身份标识</Label>
              <Input
                value={accountIdentity}
                onChange={(event) => setAccountIdentity(event.target.value)}
                placeholder="抖音号 / UID"
              />
            </div>
            <Button
              disabled={!accountName.trim()}
              onClick={async () => {
                try {
                  await api.createAccount({ name: accountName.trim(), identity: accountIdentity.trim() })
                  setAccountName('')
                  setAccountIdentity('')
                  invalidateAccounts()
                } catch (createError) {
                  alert(errorMessage(createError))
                }
              }}
            >
              <PlusIcon />
              添加账号
            </Button>
          </div>
          {(accounts ?? []).length === 0 ? (
            <p className="rounded-xl border border-dashed px-6 py-8 text-center text-sm text-muted-foreground">
              还没有平台账号
            </p>
          ) : (
            <ul className="divide-y divide-slate-100 rounded-lg border text-sm">
              {(accounts ?? []).map((account) => (
                <li key={account.id} className="flex items-center justify-between px-4 py-2.5">
                  <span>
                    {account.name}
                    {account.identity && (
                      <span className="ml-2 text-xs text-muted-foreground">{account.identity}</span>
                    )}
                  </span>
                  <Badge variant={account.status === 'active' ? 'success' : 'secondary'}>
                    {account.status}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}

function SetDefaultButton({ id, onDone }: { id: string; onDone: () => void }) {
  const [pending, setPending] = useState(false)
  return (
    <Button
      variant="ghost"
      size="sm"
      disabled={pending}
      onClick={async () => {
        setPending(true)
        try {
          await api.setDefaultProvider(id)
          onDone()
        } finally {
          setPending(false)
        }
      }}
    >
      设为默认
    </Button>
  )
}