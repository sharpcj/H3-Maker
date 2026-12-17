import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from './client'
import { isJobActive, type Job } from './types'

// 服务端状态统一交给 TanStack Query（技术方案第 9 节）；
// 界面卸载只停止轮询，不取消后台任务。

const ACTIVE_REFRESH_MS = 1000
const IDLE_REFRESH_MS = 8000

export function useHealth() {
  return useQuery({ queryKey: ['health'], queryFn: api.health, refetchInterval: 15000 })
}

export function useProjects() {
  return useQuery({
    queryKey: ['projects'],
    queryFn: () => api.listProjects({ page: 1, page_size: 50 }),
  })
}

export function useProject(id: string | undefined) {
  return useQuery({
    queryKey: ['project', id],
    queryFn: () => api.getProject(id!),
    enabled: Boolean(id),
  })
}

export function useCreateProject() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: api.createProject,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['projects'] }),
  })
}

export function useSubmitRun(projectId: string | undefined) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (input: Record<string, unknown> = {}) => {
      if (!projectId) throw new Error('缺少项目 ID')
      return api.submitRun(projectId, { input })
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['jobs'] }),
  })
}

export function useProjectJobs(projectId: string | undefined) {
  return useQuery({
    queryKey: ['jobs', { project_id: projectId }],
    queryFn: () => api.listJobs({ project_id: projectId, page: 1, page_size: 50 }),
    enabled: Boolean(projectId),
    refetchInterval: (query) => {
      const items = query.state.data?.items
      if (!items || items.length === 0) return IDLE_REFRESH_MS
      return items.some((job) => isJobActive(job.status)) ? ACTIVE_REFRESH_MS : false
    },
  })
}

export function useJobs(status: Job['status'] | undefined) {
  return useQuery({
    queryKey: ['jobs', { status }],
    queryFn: () => api.listJobs({ status, page: 1, page_size: 50 }),
    refetchInterval: (query) => {
      const items = query.state.data?.items
      if (!items || items.length === 0) return IDLE_REFRESH_MS
      return items.some((job) => isJobActive(job.status)) ? ACTIVE_REFRESH_MS : false
    },
  })
}

export function useCancelJob() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (jobId: string) => api.cancelJob(jobId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['jobs'] }),
  })
}

// ---------- 视频生成任务（任务中心） ----------

export function useVideoTasks() {
  return useQuery({
    queryKey: ['video-tasks'],
    queryFn: api.listVideoTasks,
    refetchInterval: ACTIVE_REFRESH_MS,
  })
}

// ---------- M1 ----------

export function useCharacters() {
  return useQuery({ queryKey: ['characters'], queryFn: api.listCharacters })
}

export function useCharacter(id: string | undefined) {
  return useQuery({
    queryKey: ['character', id],
    queryFn: () => api.getCharacter(id!),
    enabled: Boolean(id),
  })
}

export function useCreateCharacter() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: api.createCharacter,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['characters'] }),
  })
}

export function useGenerateCharacterImage(characterId: string) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (vars: { prompt: string; groupId?: string }) =>
      api.generateCharacterImage(characterId, vars.prompt, vars.groupId),
    onSuccess: () => {
      // 生成是异步任务：先刷新任务，由轮询带动角色刷新
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

export function useAssets(kind?: string) {
  return useQuery({ queryKey: ['assets', kind ?? 'all'], queryFn: () => api.listAssets({ kind }) })
}

export function useImports() {
  return useQuery({ queryKey: ['imports'], queryFn: api.listImports, refetchInterval: 2000 })
}

// ---------- M2/M3/M4 工作台 ----------

export function useWorkbench(projectId: string | undefined) {
  return useQuery({
    queryKey: ['workbench', projectId],
    enabled: Boolean(projectId),
    queryFn: async () => {
      if (!projectId) throw new Error('缺少项目 ID')
      const [input, analysis, lyrics, storyboards, composition, renders] = await Promise.all([
        api.getProjectInput(projectId).catch(() => null),
        api.listAnalysis(projectId).catch(() => []),
        api.listLyrics(projectId).catch(() => []),
        api.listStoryboards(projectId).catch(() => []),
        api.getComposition(projectId).catch(() => null),
        api.listRenders(projectId).catch(() => []),
      ])
      return { input, analysis, lyrics, storyboards, composition, renders }
    },
    // 工作台聚合数据：固定短轮询，后台任务完成后界面自动跟进
    refetchInterval: 2500,
  })
}

export function useRendersChecks(renderId: string | undefined) {
  return useQuery({
    queryKey: ['checks', renderId],
    queryFn: () => api.listChecks(renderId!),
    enabled: Boolean(renderId),
    refetchInterval: 3000,
  })
}

export function usePublishRuns(renderId: string | undefined) {
  return useQuery({
    queryKey: ['publish-runs', renderId],
    queryFn: () => api.listPublishRuns({ render_id: renderId }),
    enabled: Boolean(renderId),
    refetchInterval: 3000,
  })
}

export function useAccounts() {
  return useQuery({ queryKey: ['accounts'], queryFn: api.listAccounts })
}

export function useProviders() {
  return useQuery({ queryKey: ['providers'], queryFn: api.listProviders })
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return `${error.message}（${error.code}）`
  if (error instanceof Error) return error.message
  return String(error)
}
