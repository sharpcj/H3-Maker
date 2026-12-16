import type {
  Health,
  Job,
  JobPage,
  JobStatus,
  Project,
  ProjectPage,
  Run,
  RunAccepted,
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

  listProjects: (params: { page?: number; page_size?: number; status?: string } = {}) =>
    request<ProjectPage>(`/projects${qs(params)}`),
  createProject: (body: { name: string; goal?: string }) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify(body) }),
  getProject: (id: string) => request<Project>(`/projects/${id}`),

  submitRun: (projectId: string, body: { kind?: string; input?: Record<string, unknown> } = {}) =>
    request<RunAccepted>(`/projects/${projectId}/runs`, { method: 'POST', body: JSON.stringify(body) }),
  getRun: (runId: string) => request<Run>(`/runs/${runId}`),

  listJobs: (params: { project_id?: string; status?: JobStatus; page?: number; page_size?: number } = {}) =>
    request<JobPage>(`/jobs${qs(params)}`),
  getJob: (jobId: string) => request<Job>(`/jobs/${jobId}`),
  cancelJob: (jobId: string) => request<Job>(`/jobs/${jobId}/cancel`, { method: 'POST' }),
}
