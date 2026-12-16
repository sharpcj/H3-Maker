import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from './client'
import { isJobActive, type JobStatus } from './types'

// 服务端状态统一交给 TanStack Query（技术方案第 9 节）；
// 界面卸载只停止轮询，不取消后台任务。

const ACTIVE_REFRESH_MS = 1000
const IDLE_REFRESH_MS = 10000

export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: api.health,
    refetchInterval: 15000,
  })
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
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['jobs'] })
    },
  })
}

export function useProjectJobs(projectId: string | undefined) {
  return useQuery({
    queryKey: ['jobs', { project_id: projectId }],
    queryFn: () => api.listJobs({ project_id: projectId, page: 1, page_size: 50 }),
    enabled: Boolean(projectId),
    // 存在非终态任务时加快轮询；全部终态后降频
    refetchInterval: (query) => {
      const items = query.state.data?.items
      if (!items || items.length === 0) return IDLE_REFRESH_MS
      return items.some((job) => isJobActive(job.status)) ? ACTIVE_REFRESH_MS : false
    },
  })
}

export function useJobs(status: JobStatus | undefined) {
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

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return `${error.message}（${error.code}）`
  if (error instanceof Error) return error.message
  return String(error)
}
