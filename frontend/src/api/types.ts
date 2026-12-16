// 与后端 schemas.py 对应的类型。
// 后续里程碑用 openapi-typescript 从 /api/openapi.json 生成，替换手写类型。

export interface PageMeta {
  total: number
  page: number
  page_size: number
}

export interface Project {
  id: string
  name: string
  goal: string
  status: 'active' | 'archived'
  revision: number
  created_at: string
  updated_at: string
}

export interface ProjectPage {
  items: Project[]
  meta: PageMeta
}

export type JobStatus =
  | 'queued'
  | 'running'
  | 'waiting_external'
  | 'succeeded'
  | 'failed'
  | 'cancelled'
  | 'needs_attention'

export interface Job {
  id: string
  kind: string
  project_id: string | null
  run_id: string | null
  status: JobStatus
  attempt: number
  cancel_requested: boolean
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface JobPage {
  items: Job[]
  meta: PageMeta
}

export interface StepRun {
  id: string
  seq: number
  name: string
  status: string
  output: Record<string, unknown> | null
  error: string | null
  started_at: string | null
  finished_at: string | null
}

export interface Run {
  id: string
  project_id: string
  kind: string
  status: string
  input_snapshot: Record<string, unknown>
  created_at: string
  finished_at: string | null
  steps: StepRun[]
  jobs: Job[]
}

export interface RunAccepted {
  run_id: string
  job_id: string
  status: JobStatus
}

export interface Health {
  status: string
  app: string
  version: string
  db: string
  worker_kinds: string[]
}

// 非终态任务：需要轮询刷新
export const ACTIVE_JOB_STATUSES: JobStatus[] = ['queued', 'running', 'waiting_external']

export function isJobActive(status: JobStatus): boolean {
  return ACTIVE_JOB_STATUSES.includes(status)
}
