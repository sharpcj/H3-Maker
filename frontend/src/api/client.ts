import type {
  AnalysisRevision,
  Asset,
  Character,
  CheckReport,
  CompositionRevision,
  EngineModeId,
  EngineStatus,
  Health,
  ImportRecord,
  Job,
  JobPage,
  JobStatus,
  LyricsRevision,
  PlatformAccount,
  Project,
  ProjectPage,
  ProviderConfig,
  PublishRun,
  QueueStatus,
  Render,
  Run,
  RunAccepted,
  StoryboardRevision,
  Task,
  TaskCreateInput,
  TaskPreset,
  TaskPresetParams,
} from './types'

const BASE = '/api/v1'

export class ApiError extends Error {
  status: number
  code: string

  constructor(status: number, code: string, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
  }
}

interface ErrorBody {
  detail?: { code?: string; message?: string } | string
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
    ...init,
  })
  if (!res.ok) {
    let code = 'http_error'
    let message = res.statusText
    try {
      const body = (await res.json()) as ErrorBody
      if (typeof body.detail === 'object' && body.detail) {
        code = body.detail.code ?? code
        message = body.detail.message ?? message
      }
    } catch {
      // 响应体不是 JSON 时保留默认信息
    }
    throw new ApiError(res.status, code, message)
  }
  // 204 No Content 等无响应体的成功响应（如各类 DELETE 接口）不做 JSON 解析
  if (res.status === 204) return undefined as T
  return (await res.json()) as T
}

async function upload<T>(path: string, file: File, extraFields: Record<string, string> = {}): Promise<T> {
  const form = new FormData()
  form.append('file', file)
  for (const [key, value] of Object.entries(extraFields)) {
    form.append(key, value)
  }
  const res = await fetch(`${BASE}${path}`, { method: 'POST', body: form })
  if (!res.ok) {
    throw new ApiError(res.status, 'upload_failed', `上传失败: ${res.statusText}`)
  }
  return (await res.json()) as T
}

function qs(params: Record<string, string | number | undefined>): string {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export const api = {
  health: () => request<Health>('/health'),

  // ---- 项目（素材与任务的分组容器，无状态） ----
  listProjects: (params: { page?: number; page_size?: number } = {}) =>
    request<ProjectPage>(`/projects${qs(params)}`),
  createProject: (body: { name: string; description?: string; cover_asset_id?: string | null }) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify(body) }),
  getProject: (id: string) => request<Project>(`/projects/${id}`),
  patchProject: (
    id: string,
    body: { revision: number; name?: string; description?: string; cover_asset_id?: string },
  ) => request<Project>(`/projects/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  deleteProject: (id: string) => request<void>(`/projects/${id}`, { method: 'DELETE' }),

  submitRun: (projectId: string, body: { kind?: string; input?: Record<string, unknown> } = {}) =>
    request<RunAccepted>(`/projects/${projectId}/runs`, { method: 'POST', body: JSON.stringify(body) }),
  getRun: (runId: string) => request<Run>(`/runs/${runId}`),

  // ---- 任务（视频制作，状态 = 生成流水线阶段） ----
  listTasks: (params: { project_id?: string; status?: string } = {}) =>
    request<{ items: Task[]; stages: string[] }>(`/tasks${qs(params)}`),
  getTask: (taskId: string) => request<Task>(`/tasks/${taskId}`),
  listProjectTasks: (projectId: string) =>
    request<Task[]>(`/projects/${projectId}/tasks`),
  createTask: (projectId: string, body: TaskCreateInput) =>
    request<Task>(`/projects/${projectId}/tasks`, { method: 'POST', body: JSON.stringify(body) }),
  enqueueDirectVideo: (taskId: string) =>
    request<{ job_id: string; task_id: string; status: string }>(
      `/tasks/${taskId}/direct-generate`,
      { method: 'POST', body: JSON.stringify({}) },
    ),
  deleteTask: (taskId: string) =>
    request<void>(`/tasks/${taskId}`, { method: 'DELETE' }),
  getQueueStatus: () => request<QueueStatus>('/queue/status'),
  startQueue: () => request<QueueStatus>('/queue/start', { method: 'POST', body: JSON.stringify({}) }),
  stopQueue: () => request<QueueStatus>('/queue/stop', { method: 'POST', body: JSON.stringify({}) }),
  generateTaskPrompt: (body: {
    brief: string
    model?: string
    reference_image_ids?: string[]
    reference_audio_asset_id?: string | null
    reference_video_asset_ids?: string[]
  }) => request<{ prompt: string }>('/tasks/prompt-generate', { method: 'POST', body: JSON.stringify(body) }),
  patchTask: (taskId: string, body: Record<string, unknown>) =>
    request<Task>(`/tasks/${taskId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  cancelTask: (taskId: string) =>
    request<{ ok: boolean; cancelled: number }>(`/tasks/${taskId}/cancel`, { method: 'POST' }),

  listJobs: (params: { task_id?: string; status?: JobStatus; page?: number; page_size?: number } = {}) =>
    request<JobPage>(`/jobs${qs(params)}`),
  getJob: (jobId: string) => request<Job>(`/jobs/${jobId}`),
  cancelJob: (jobId: string) => request<Job>(`/jobs/${jobId}/cancel`, { method: 'POST' }),

  // ---- M1 ----
  listCharacters: () => request<Character[]>('/characters'),
  createCharacter: (body: { name: string; description?: string; tags?: string[] }) =>
    request<Character>('/characters', { method: 'POST', body: JSON.stringify(body) }),
  getCharacter: (id: string) => request<Character>(`/characters/${id}`),
  patchCharacter: (
    id: string,
    body: { revision: number; name?: string; description?: string; tags?: string[]; status?: string },
  ) => request<Character>(`/characters/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  uploadCharacterImage: (id: string, file: File, groupId?: string) =>
    upload<{ id: string; asset_id: string }>(
      `/characters/${id}/images`,
      file,
      groupId ? { group_id: groupId } : {},
    ),
  generateCharacterImage: (id: string, prompt: string, groupId?: string) =>
    request<{ job_id: string }>(`/characters/${id}/images/generate`, {
      method: 'POST',
      body: JSON.stringify({ prompt, group_id: groupId ?? null }),
    }),
  setPrimaryImage: (characterId: string, imageId: string) =>
    request<{ ok: boolean }>(`/characters/${characterId}/images/${imageId}/primary`, { method: 'PATCH' }),
  createCharacterGroup: (characterId: string, name: string) =>
    request<{ id: string; name: string }>(`/characters/${characterId}/groups`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  renameCharacterGroup: (characterId: string, groupId: string, name: string) =>
    request<{ id: string; name: string }>(`/characters/${characterId}/groups/${groupId}`, {
      method: 'PATCH',
      body: JSON.stringify({ name }),
    }),
  deleteCharacter: (characterId: string) =>
    request<void>(`/characters/${characterId}`, { method: 'DELETE' }),
  deleteCharacterGroup: (characterId: string, groupId: string) =>
    request<void>(`/characters/${characterId}/groups/${groupId}`, { method: 'DELETE' }),
  reorderCharacterGroups: (characterId: string, groupIds: string[]) =>
    request<{ ok: boolean }>(`/characters/${characterId}/groups/reorder`, {
      method: 'POST',
      body: JSON.stringify({ group_ids: groupIds }),
    }),
  reorderCharacterImages: (characterId: string, groupId: string | null, imageIds: string[]) =>
    request<{ ok: boolean }>(`/characters/${characterId}/images/reorder`, {
      method: 'POST',
      body: JSON.stringify({ group_id: groupId, image_ids: imageIds }),
    }),
  updateCharacterImage: (characterId: string, imageId: string, groupId: string | null) =>
    request<{ id: string; group_id: string | null }>(
      `/characters/${characterId}/images/${imageId}`,
      { method: 'PATCH', body: JSON.stringify({ group_id: groupId }) },
    ),
  deleteCharacterImage: (characterId: string, imageId: string) =>
    request<void>(`/characters/${characterId}/images/${imageId}`, { method: 'DELETE' }),

  listAssets: (params: { kind?: string } = {}) =>
    request<{ items: Asset[]; meta: { total: number } }>(`/assets${qs(params)}`),
  uploadAsset: (file: File) => upload<Asset>('/assets', file),
  renameAsset: (id: string, name: string) =>
    request<Asset>(`/assets/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) }),
  deleteAsset: (id: string) => request<void>(`/assets/${id}`, { method: 'DELETE' }),
  assetContentUrl: (id: string) => `${BASE}/assets/${id}/content`,

  listImports: () => request<ImportRecord[]>('/imports'),
  createImport: (url: string, options: { name: string; kind: string; start?: string; end?: string; fast?: boolean; page?: number }) =>
    request<{ import_job_id: string; import_id: string }>('/imports', { method: 'POST', body: JSON.stringify({ url, ...options }) }),
  retryImport: (id: string) =>
    request<{ import_job_id: string }>(`/imports/${id}/retry`, { method: 'POST' }),

  // ---- M2：分析 / 歌词 / 分镜（挂在任务下） ----
  startAnalysis: (taskId: string, windowSeconds = .25) =>
    request<{ job_id: string }>(`/tasks/${taskId}/analysis?window_seconds=${windowSeconds}`, { method: 'POST' }),
  listAnalysis: (taskId: string) =>
    request<AnalysisRevision[]>(`/tasks/${taskId}/analysis-revisions`),
  startLyrics: (taskId: string, body: { text?: string; word_level?: boolean }) =>
    request<{ job_id: string }>(`/tasks/${taskId}/lyrics`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listLyrics: (taskId: string) =>
    request<LyricsRevision[]>(`/tasks/${taskId}/lyrics-revisions`),
  reviseLyrics: (taskId: string, revisionId: string, body: { text?: string; lines?: unknown[] }) =>
    request<{ id: string }>(`/tasks/${taskId}/lyrics-revisions/${revisionId}/revise`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  startStoryboard: (taskId: string) =>
    request<{ job_id: string }>(`/tasks/${taskId}/storyboard`, { method: 'POST' }),
  listStoryboards: (taskId: string) =>
    request<StoryboardRevision[]>(`/tasks/${taskId}/storyboard-revisions`),
  patchStoryboard: (revisionId: string, body: { revision: number; status?: string }) =>
    request<{ id: string; status: string }>(`/storyboard-revisions/${revisionId}`, {
      method: 'PATCH',
      body: JSON.stringify(body),
    }),
  patchShot: (
    shotId: string,
    body: { revision: number; scene?: string; action?: string; camera?: string; emotion?: string;
      start_frame?: number; end_frame?: number; generation_duration_seconds?: number | null },
  ) => request<unknown>(`/shots/${shotId}`, { method: 'PATCH', body: JSON.stringify(body) }),
  audioManifestUrl: (jobId: string) => `${BASE}/jobs/${jobId}/audio-manifest`,
  renderManifestUrl: (renderId: string) => `${BASE}/renders/${renderId}/manifest`,
  prepareAudio: (taskId: string) =>
    request<{ job_id: string }>(`/tasks/${taskId}/audio-preparations`, { method: 'POST' }),
  generateShot: (shotId: string) =>
    request<{ job_id: string }>(`/shots/${shotId}/generation-runs`, { method: 'POST' }),
  selectShotOutput: (shotId: string, outputId: string) =>
    request<{ ok: boolean }>(`/shots/${shotId}/outputs/${outputId}/select`, { method: 'POST' }),
  createManualPrompt: (shotId: string, finalRequest: Record<string, unknown>) =>
    request<{ id: string }>(`/shots/${shotId}/prompt-revisions`, {
      method: 'POST',
      body: JSON.stringify({ final_request: finalRequest }),
    }),

  // ---- M3：合成 / 渲染 / 检查（挂在任务下） ----
  getComposition: (taskId: string) =>
    request<CompositionRevision | null>(`/tasks/${taskId}/composition`),
  saveComposition: (
    taskId: string,
    body: { timeline: unknown[]; subtitle_style: Record<string, unknown>; output_spec: Record<string, unknown> },
  ) => request<CompositionRevision>(`/tasks/${taskId}/composition-revisions`, {
    method: 'POST',
    body: JSON.stringify(body),
  }),
  createRender: (taskId: string, body: { composition_revision_id: string; preview?: boolean }) =>
    request<{ render_id: string; job_id: string }>(`/tasks/${taskId}/renders`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  listRenders: (taskId: string) => request<Render[]>(`/tasks/${taskId}/renders`),
  startAutoCheck: (renderId: string) =>
    request<{ job_id: string }>(`/renders/${renderId}/checks`, { method: 'POST' }),
  listChecks: (renderId: string) => request<CheckReport[]>(`/renders/${renderId}/check-reports`),
  saveManualCheck: (renderId: string, items: unknown[], humanConfirmed: boolean) =>
    request<{ id: string }>(`/renders/${renderId}/checks/manual`, {
      method: 'POST',
      body: JSON.stringify({ items, human_confirmed: humanConfirmed }),
    }),

  // ---- M4 ----
  listAccounts: () => request<PlatformAccount[]>('/accounts'),
  createAccount: (body: { name: string; identity?: string; auth_ref?: string }) =>
    request<PlatformAccount>('/accounts', { method: 'POST', body: JSON.stringify(body) }),
  listPublishRuns: (params: { render_id?: string } = {}) =>
    request<PublishRun[]>(`/publish-runs${qs(params)}`),
  createPublishRun: (renderId: string, body: { account_id: string; title?: string }) =>
    request<{ publish_id: string }>(`/renders/${renderId}/publish-runs`, {
      method: 'POST',
      body: JSON.stringify(body),
    }),

  // ---- 设置 ----
  listProviders: () =>
    request<{ items: ProviderConfig[]; available_adapters: Array<{ capability: string; adapter_type: string }> }>(
      '/providers',
    ),
  setDefaultProvider: (id: string) =>
    request<{ ok: boolean }>(`/providers/${id}/set-default`, { method: 'POST' }),
  healthCheckProvider: (id: string) =>
    request<{ ok: boolean; message: string }>(`/providers/${id}/health-check`),

  // ---- Tela 引擎控制 ----
  getEngineConfig: () => request<{ base_url: string }>('/engine/config'),
  updateEngineConfig: (baseUrl: string) =>
    request<{ base_url: string }>('/engine/config', {
      method: 'PUT',
      body: JSON.stringify({ base_url: baseUrl }),
    }),
  getEngineStatus: () => request<EngineStatus>('/engine/status'),
  startEngine: (mode: EngineModeId) =>
    request<EngineStatus>('/engine/start', {
      method: 'POST',
      body: JSON.stringify({ mode }),
    }),
  stopEngine: () =>
    request<EngineStatus>('/engine/stop', { method: 'POST', body: JSON.stringify({}) }),
  releaseEngineVram: () =>
    request<EngineStatus>('/engine/release-vram', { method: 'POST', body: JSON.stringify({}) }),

  // ---- 大模型配置（多组保存与切换） ----
  listLlmConfigs: () =>
    request<{
      active_id: string | null
      items: Array<{
        id: string
        name: string
        base_url: string
        model: string
        has_api_key: boolean
        api_key_masked: string
        is_active: boolean
      }>
    }>('/settings/llm'),
  createLlmConfig: (body: { name: string; base_url: string; api_key?: string; model?: string; set_active?: boolean }) =>
    request<{
      active_id: string | null
      items: Array<{
        id: string
        name: string
        base_url: string
        model: string
        has_api_key: boolean
        api_key_masked: string
        is_active: boolean
      }>
    }>('/settings/llm', { method: 'POST', body: JSON.stringify(body) }),
  activateLlmConfig: (id: string) =>
    request<{
      active_id: string | null
      items: Array<{
        id: string
        name: string
        base_url: string
        model: string
        has_api_key: boolean
        api_key_masked: string
        is_active: boolean
      }>
    }>(`/settings/llm/${id}/activate`, { method: 'POST', body: JSON.stringify({}) }),
  updateLlmConfig: (id: string, body: { name: string; base_url: string; api_key?: string; model?: string }) =>
    request<{
      active_id: string | null
      items: Array<{
        id: string
        name: string
        base_url: string
        model: string
        has_api_key: boolean
        api_key_masked: string
        is_active: boolean
      }>
    }>(`/settings/llm/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  deleteLlmConfig: (id: string) =>
    request<{
      active_id: string | null
      items: Array<{
        id: string
        name: string
        base_url: string
        model: string
        has_api_key: boolean
        api_key_masked: string
        is_active: boolean
      }>
    }>(`/settings/llm/${id}`, { method: 'DELETE' }),

  // ---- 任务参数预设 ----
  listTaskPresets: () => request<{ items: TaskPreset[] }>('/settings/task-presets'),
  createTaskPreset: (body: { name: string; params: TaskPresetParams }) =>
    request<{ item: TaskPreset; items: TaskPreset[] }>('/settings/task-presets', {
      method: 'POST',
      body: JSON.stringify(body),
    }),
  deleteTaskPreset: (id: string) =>
    request<{ items: TaskPreset[] }>(`/settings/task-presets/${id}`, { method: 'DELETE' }),
}