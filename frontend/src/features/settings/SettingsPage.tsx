import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { errorMessage, useAccounts, useProviders } from '@/api/hooks'
import { api } from '@/api/client'
import { Button, Card, Input } from '@/components/ui'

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

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ['providers'] })
    queryClient.invalidateQueries({ queryKey: ['accounts'] })
  }

  return (
    <div className="space-y-4">
      <Card title="服务配置">
        <p className="mb-3 text-xs text-slate-400">
          按能力管理服务。当前注册了模拟适配器；真实服务接入后在此新增配置并切换默认。
          修改配置不改变已有运行的参数快照。
        </p>
        <ul className="divide-y divide-slate-100 text-sm">
          {(providers?.items ?? []).map((provider) => (
            <li key={provider.id} className="flex items-center justify-between gap-3 py-2">
              <div>
                <span className="font-medium">{provider.name}</span>
                <span className="ml-2 text-xs text-slate-400">
                  {CAPABILITY_LABEL[provider.capability] ?? provider.capability} · {provider.adapter_type}
                </span>
                {provider.is_default && (
                  <span className="ml-2 rounded bg-blue-100 px-1.5 py-0.5 text-xs text-blue-700">默认</span>
                )}
                {healthResults[provider.id] && (
                  <span className={`ml-2 text-xs ${healthResults[provider.id].ok ? 'text-green-600' : 'text-red-600'}`}>
                    {healthResults[provider.id].message}
                  </span>
                )}
              </div>
              <div className="flex gap-2">
                <Button
                  variant="ghost"
                  onClick={async () => {
                    const result = await api.healthCheckProvider(provider.id)
                    setHealthResults((prev) => ({ ...prev, [provider.id]: result }))
                  }}
                >
                  连接检查
                </Button>
                {!provider.is_default && (
                  <Button
                    variant="ghost"
                    onClick={async () => {
                      await api.setDefaultProvider(provider.id)
                      invalidate()
                    }}
                  >
                    设为默认
                  </Button>
                )}
              </div>
            </li>
          ))}
        </ul>
      </Card>

      <Card title="平台账号（抖音）">
        <div className="mb-3 flex flex-col gap-2 sm:flex-row sm:items-end">
          <div className="flex-1">
            <label className="mb-1 block text-xs text-slate-500">账号名称 *</label>
            <Input value={accountName} onChange={setAccountName} placeholder="例如：主账号" />
          </div>
          <div className="flex-1">
            <label className="mb-1 block text-xs text-slate-500">身份标识</label>
            <Input value={accountIdentity} onChange={setAccountIdentity} placeholder="抖音号 / UID" />
          </div>
          <Button
            disabled={!accountName.trim()}
            onClick={async () => {
              try {
                await api.createAccount({ name: accountName.trim(), identity: accountIdentity.trim() })
                setAccountName('')
                setAccountIdentity('')
                invalidate()
              } catch (createError) {
                alert(errorMessage(createError))
              }
            }}
          >
            添加账号
          </Button>
        </div>
        <ul className="divide-y divide-slate-100 text-sm">
          {(accounts ?? []).map((account) => (
            <li key={account.id} className="flex items-center justify-between py-2">
              <span>
                {account.name}
                {account.identity && <span className="ml-2 text-xs text-slate-400">{account.identity}</span>}
              </span>
              <span
                className={`rounded px-2 py-0.5 text-xs ${
                  account.status === 'active' ? 'bg-green-100 text-green-700' : 'bg-slate-100 text-slate-500'
                }`}
              >
                {account.status}
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-xs text-slate-400">
          认证遵循所选 CLI 的实际机制；凭据仅保存引用，不在界面与日志中明文出现。
        </p>
      </Card>
    </div>
  )
}
