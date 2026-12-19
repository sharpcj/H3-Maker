import { useEffect, useState } from 'react'
import { BotIcon, PencilIcon, PlugZapIcon, PlusIcon, ServerIcon, Trash2Icon } from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { errorMessage, useAccounts, useProviders } from '@/api/hooks'
import { api } from '@/api/client'
import type { EngineStatus } from '@/api/types'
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

  // 全局 Tela 引擎地址配置
  const [engineUrl, setEngineUrl] = useState('')
  const [engineSaving, setEngineSaving] = useState(false)
  const [engineChecking, setEngineChecking] = useState(false)
  const [engineFeedback, setEngineFeedback] = useState<{ ok: boolean; text: string } | null>(null)

  // 全局大模型配置（支持多组保存与切换）
  const [llmItems, setLlmItems] = useState<
    Array<{
      id: string
      name: string
      base_url: string
      model: string
      has_api_key: boolean
      api_key_masked: string
      is_active: boolean
    }>
  >([])
  const [editingLlmId, setEditingLlmId] = useState<string | null>(null)
  const [llmName, setLlmName] = useState('')
  const [llmUrl, setLlmUrl] = useState('')
  const [llmApiKey, setLlmApiKey] = useState('')
  const [llmModel, setLlmModel] = useState('')
  const [llmSaving, setLlmSaving] = useState(false)
  const [llmFeedback, setLlmFeedback] = useState<{ ok: boolean; text: string } | null>(null)

  useEffect(() => {
    void api.getEngineConfig().then((cfg) => setEngineUrl(cfg.base_url)).catch(() => {})
    void api.listLlmConfigs().then((res) => setLlmItems(res.items)).catch(() => {})
  }, [])

  const resetLlmForm = () => {
    setEditingLlmId(null)
    setLlmName('')
    setLlmUrl('')
    setLlmApiKey('')
    setLlmModel('')
  }

  const handleStartEditLlm = (item: (typeof llmItems)[number]) => {
    setEditingLlmId(item.id)
    setLlmName(item.name)
    setLlmUrl(item.base_url)
    setLlmModel(item.model)
    setLlmApiKey('')
    setLlmFeedback(null)
  }

  const handleSaveLlmForm = async () => {
    if (!llmName.trim() || !llmUrl.trim() || llmSaving) return
    setLlmSaving(true)
    setLlmFeedback(null)
    try {
      if (editingLlmId) {
        const res = await api.updateLlmConfig(editingLlmId, {
          name: llmName.trim(),
          base_url: llmUrl.trim(),
          api_key: llmApiKey.trim() || undefined,
          model: llmModel.trim(),
        })
        setLlmItems(res.items)
        resetLlmForm()
        setLlmFeedback({ ok: true, text: '大模型配置已更新' })
      } else {
        const res = await api.createLlmConfig({
          name: llmName.trim(),
          base_url: llmUrl.trim(),
          api_key: llmApiKey.trim(),
          model: llmModel.trim(),
          set_active: true,
        })
        setLlmItems(res.items)
        resetLlmForm()
        setLlmFeedback({ ok: true, text: '已新增并设为当前使用的大模型' })
      }
    } catch (err) {
      setLlmFeedback({ ok: false, text: errorMessage(err) })
    } finally {
      setLlmSaving(false)
    }
  }

  const handleActivateLlm = async (id: string) => {
    try {
      const res = await api.activateLlmConfig(id)
      setLlmItems(res.items)
      setLlmFeedback({ ok: true, text: '已切换当前使用的大模型' })
    } catch (err) {
      setLlmFeedback({ ok: false, text: errorMessage(err) })
    }
  }

  const handleDeleteLlm = async (id: string) => {
    try {
      const res = await api.deleteLlmConfig(id)
      setLlmItems(res.items)
    } catch (err) {
      setLlmFeedback({ ok: false, text: errorMessage(err) })
    }
  }

  const formatEngineStatus = (status: EngineStatus) => {
    if (!status.online) {
      return { ok: false, text: status.last_error || '引擎服务离线，请确认已启动 tela_agent.py' }
    }
    const gpu = status.gpu?.gpus?.[0]
    const gpuText = gpu
      ? ` · ${gpu.name} (${(gpu.memory_used_mb / 1024).toFixed(1)}/${(gpu.memory_total_mb / 1024).toFixed(1)} GB)`
      : ''
    return {
      ok: true,
      text: `连接正常（profile: ${status.profile ?? 'unknown'}${gpuText}）`,
    }
  }

  const handleSaveEngineUrl = async () => {
    if (!engineUrl.trim() || engineSaving) return
    setEngineSaving(true)
    setEngineFeedback(null)
    try {
      const saved = await api.updateEngineConfig(engineUrl.trim())
      setEngineUrl(saved.base_url)
      const status = await api.getEngineStatus()
      setEngineFeedback(formatEngineStatus(status))
    } catch (err) {
      setEngineFeedback({ ok: false, text: errorMessage(err) })
    } finally {
      setEngineSaving(false)
    }
  }

  const handleCheckEngine = async () => {
    if (engineChecking) return
    setEngineChecking(true)
    setEngineFeedback(null)
    try {
      const status = await api.getEngineStatus()
      setEngineFeedback(formatEngineStatus(status))
    } catch (err) {
      setEngineFeedback({ ok: false, text: errorMessage(err) })
    } finally {
      setEngineChecking(false)
    }
  }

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
          <CardTitle className="flex items-center gap-2">
            <ServerIcon className="size-4 text-muted-foreground" />
            Tela 视频生成引擎
          </CardTitle>
          <CardDescription>
            全局统一配置本地 INT4 或 AutoDL 5090 服务器的 <code>tela_agent.py</code> 地址，任务调度与视频生成将自动路由到该节点。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-end">
            <div className="flex-1">
              <Label htmlFor="tela-engine-url" className="mb-1.5">引擎地址</Label>
              <Input
                id="tela-engine-url"
                value={engineUrl}
                onChange={(event) => setEngineUrl(event.target.value)}
                placeholder="例如：http://127.0.0.1:8765 或 http://127.0.0.1:18765"
              />
            </div>
            <div className="flex gap-2">
              <Button
                type="button"
                disabled={engineSaving || !engineUrl.trim()}
                onClick={handleSaveEngineUrl}
              >
                {engineSaving ? '保存中…' : '保存地址'}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={engineChecking}
                onClick={handleCheckEngine}
              >
                <PlugZapIcon />
                {engineChecking ? '检查中…' : '连接检查'}
              </Button>
            </div>
          </div>
          {engineFeedback && (
            <p className={engineFeedback.ok ? 'text-xs text-emerald-600' : 'text-xs text-red-600'}>
              {engineFeedback.text}
            </p>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2">
            <BotIcon className="size-4 text-muted-foreground" />
            大模型配置
          </CardTitle>
          <CardDescription>
            可保存多组 OpenAI 兼容大模型（如本地 Strata Qwen4、DeepSeek 等），并随时切换当前使用的模型。
          </CardDescription>
        </CardHeader>
        <CardContent className="flex flex-col gap-4">
          {llmItems.length > 0 && (
            <ul className="divide-y divide-slate-100 rounded-lg border">
              {llmItems.map((item) => (
                <li
                  key={item.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                >
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <span className="font-medium">{item.name}</span>
                    {item.is_active && <Badge>当前使用</Badge>}
                    {item.model && <Badge variant="secondary">{item.model}</Badge>}
                    <span className="truncate font-mono text-xs text-slate-500">
                      {item.base_url}
                    </span>
                    {item.api_key_masked && (
                      <span className="font-mono text-xs text-slate-400">
                        Key: {item.api_key_masked}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    {!item.is_active && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => handleActivateLlm(item.id)}
                      >
                        使用此配置
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => handleStartEditLlm(item)}
                      title="编辑配置"
                    >
                      <PencilIcon className="size-3.5" />
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="text-muted-foreground hover:text-destructive"
                      onClick={() => handleDeleteLlm(item.id)}
                      title="删除配置"
                    >
                      <Trash2Icon className="size-3.5" />
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          )}

          <div className="grid gap-3 md:grid-cols-2">
            <div>
              <Label htmlFor="llm-name" className="mb-1.5">配置名称 *</Label>
              <Input
                id="llm-name"
                value={llmName}
                onChange={(event) => setLlmName(event.target.value)}
                placeholder="例如：DeepSeek / 本地 Qwen4"
              />
            </div>
            <div>
              <Label htmlFor="llm-base-url" className="mb-1.5">大模型地址（Base URL）*</Label>
              <Input
                id="llm-base-url"
                value={llmUrl}
                onChange={(event) => setLlmUrl(event.target.value)}
                placeholder="例如：https://api.deepseek.com/v1"
              />
            </div>
            <div>
              <Label htmlFor="llm-model" className="mb-1.5">默认模型（选填）</Label>
              <Input
                id="llm-model"
                value={llmModel}
                onChange={(event) => setLlmModel(event.target.value)}
                placeholder="例如：deepseek-chat"
              />
            </div>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <Label htmlFor="llm-api-key" className="mb-1.5">API Key</Label>
                <Input
                  id="llm-api-key"
                  type="password"
                  value={llmApiKey}
                  onChange={(event) => setLlmApiKey(event.target.value)}
                  placeholder={editingLlmId ? '留空则保持原 API Key 不变' : 'sk-...（本地部署可留空）'}
                />
              </div>
              {editingLlmId && (
                <Button type="button" variant="outline" onClick={resetLlmForm}>
                  取消
                </Button>
              )}
              <Button
                type="button"
                disabled={llmSaving || !llmName.trim() || !llmUrl.trim()}
                onClick={handleSaveLlmForm}
              >
                {!editingLlmId && <PlusIcon className="size-4" />}
                {llmSaving ? '保存中…' : editingLlmId ? '保存修改' : '新增'}
              </Button>
            </div>
          </div>

          {llmFeedback && (
            <p className={llmFeedback.ok ? 'text-xs text-emerald-600' : 'text-xs text-red-600'}>
              {llmFeedback.text}
            </p>
          )}
        </CardContent>
      </Card>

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