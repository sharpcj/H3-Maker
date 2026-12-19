// 与后端 schemas / 路由响应对应的类型。
// 后续里程碑用 openapi-typescript 从 /api/openapi.json 生成，替换手写类型。

export interface PageMeta {
  total: number
  page: number
  page_size: number
}

export interface Project {
  id: string
  name: string
  description: string
  cover_asset_id: string | null
  revision: number
  created_at: string
  updated_at: string
}

// ---------- 任务（视频制作） ----------

export type TaskStage =
  | 'audio_analysis'
  | 'shot_breakdown'
  | 'video_generation'
  | 'video_composition'
  | 'subtitle_generation'
  | 'publish'
  | 'completed'

export interface Task {
  id: string
  project_id: string
  name: string
  status: TaskStage
  reference_image_ids: string[]
  reference_audio_asset_id: string | null
  reference_video_asset_ids: string[]
  brief: string
  prompt: string
  model: string
  resolution: string
  aspect_ratio: string
  duration_seconds: number
  iteration_steps: number
  watermark: boolean
  created_at: string
  updated_at: string
  // 列表接口附带
  project_name?: string
  shots?: number
  selected?: number
  render_status?: string
  render_error?: string | null
  output_video_asset_id?: string | null
}

export interface SubtitleStyle {
  enabled: boolean
  font_name: string
  font_size: number
  primary_color: string
  outline_enabled: boolean
  outline_color: string
  bold: boolean
  italic: boolean
  pos_x: number
  pos_y: number
}

export interface TaskPresetParams {
  model: EngineModeId
  size_preset: string
  duration: number
  keep_reference_audio: boolean
  watermark: boolean
  subtitle_style: SubtitleStyle
}

export interface TaskPreset {
  id: string
  name: string
  params: TaskPresetParams
}

export interface TaskCreateInput {
  name: string
  reference_image_ids?: string[]
  reference_audio_asset_id?: string | null
  reference_video_asset_ids?: string[]
  brief?: string
  prompt?: string
  model?: string
  resolution?: string
  aspect_ratio?: string
  duration_seconds?: number
  iteration_steps?: number
  watermark?: boolean
  subtitle_style?: SubtitleStyle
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
  task_id: string | null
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
  task_id: string | null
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

export const ACTIVE_JOB_STATUSES: JobStatus[] = ['queued', 'running', 'waiting_external']

export function isJobActive(status: JobStatus): boolean {
  return ACTIVE_JOB_STATUSES.includes(status)
}

// ---------- M1：角色 / 素材 / 导入 ----------

export interface CharacterImageGroup {
  id: string
  name: string
  created_at: string
}

export interface CharacterImage {
  id: string
  asset_id: string
  is_primary: boolean
  source: string
  group_id: string | null
  created_at: string
}

export interface Character {
  id: string
  name: string
  description: string
  tags: string[]
  status: 'active' | 'archived'
  revision: number
  created_at: string
  updated_at: string
  groups: CharacterImageGroup[]
  images: CharacterImage[]
}

export interface MediaInfo {
  duration_ms?: number | null
  width?: number | null
  height?: number | null
  fps?: string
  has_audio?: boolean
  format_name?: string
  probe_error?: string
}

export interface Asset {
  id: string
  kind: 'audio' | 'video' | 'image'
  original_name: string
  size_bytes: number
  checksum: string
  media_info: MediaInfo | null
  source: string
  source_url: string | null
  created_at: string
}

export interface ImportResultItem {
  type: string
  asset_id?: string
  error?: string
}

export interface ImportRecord {
  id: string
  kind: string
  url: string
  status: string
  results: ImportResultItem[]
  created_at: string
}

// ---------- M2：分析 / 歌词 / 分镜 ----------

export interface AnalysisRevision {
  id: string
  result: { duration_ms?: number; sections?: Array<Record<string, unknown>>; tempo_bpm?: number;
    metadata?: { codec_audio?: string; sample_rate?: string; channels?: number; size_bytes?: number };
    decode_check?: { passed: boolean }; notice?: string;
    volume?: { window_seconds: number; rms_dbfs: number; peak_dbfs: number;
      points: Array<{ start_ms: number; dbfs: number }>;
      quiet_candidates: Array<{ time_ms: number; frame: number; dbfs: number }> } }
  provider_config_snapshot: Record<string, unknown>
  created_at: string
}

export interface LyricsLine {
  start_ms: number
  end_ms: number
  text: string
  word_times?: Array<{ char: string; start_ms: number; end_ms: number }>
}

export interface LyricsRevision {
  id: string
  kind: 'recognized' | 'manual'
  text: string
  lines: LyricsLine[]
  alignment_precision: 'sentence' | 'word' | 'none'
  source: string
  based_on_revision_id: string | null
  revision: number
  created_at: string
}

export interface ShotOutput {
  id: string
  status: string
  is_selected: boolean
  actual_info: Record<string, unknown>
  video_asset_id: string | null
  created_at: string
}

export interface ShotPrompt {
  id: string
  internal: Record<string, unknown>
  final_request: Record<string, unknown>
  source: string
  revision: number
}

export interface Shot {
  id: string
  start_frame: number | null
  end_frame: number | null
  generation_duration_seconds: number | null
  drive_audio_asset_id: string | null
  audio_preparation: { generation_seconds?: number; keep_frames?: number; padding_seconds?: number }
  seq: number
  start_ms: number
  end_ms: number
  target_duration_ms: number
  scene: string
  character: string | null
  action: string
  camera: string
  emotion: string
  asset_refs: string[]
  transition: string
  revision: number
  prompt: ShotPrompt | null
  outputs: ShotOutput[]
}

export interface StoryboardRevision {
  id: string
  status: 'draft' | 'confirmed'
  note: string
  revision: number
  created_at: string
  shots: Shot[]
}

// ---------- M3：合成 / 渲染 / 检查 ----------

export interface TimelineSegment {
  shot_output_id: string
  start_ms: number
  end_ms: number
  start_frame?: number
  end_frame?: number
  volume?: number
}

export interface CompositionRevision {
  id: string
  task_id: string
  timeline: TimelineSegment[]
  subtitle_style: Record<string, unknown>
  output_spec: Record<string, unknown>
  revision: number
  created_at: string
}

export interface Render {
  id: string
  status: string
  duration_ms: number | null
  specs: Record<string, unknown>
  video_asset_id: string | null
  error: string | null
  composition_revision_id: string | null
  created_at: string
}

export interface CheckItem {
  code: string
  level: 'block' | 'warn' | 'info'
  message: string
  time_ms?: number
}

export interface CheckReport {
  id: string
  kind: 'auto' | 'manual'
  passed: boolean
  items: CheckItem[]
  human_confirmed: boolean
  created_at: string
}

// ---------- M4：账号 / 发布 ----------

export interface PlatformAccount {
  id: string
  platform: string
  name: string
  identity: string
  auth_ref: string
  status: string
  created_at: string
}

export interface PublishRun {
  id: string
  account_id: string
  render_id: string
  title: string
  status: string
  platform_work_id: string | null
  platform_url: string | null
  output_summary: Record<string, unknown> | null
  error: string | null
  created_at: string
  finished_at: string | null
}

// ---------- 设置 ----------

export interface ProviderConfig {
  id: string
  capability: string
  adapter_type: string
  name: string
  config: Record<string, unknown>
  is_default: boolean
}

// ---------- Tela 引擎控制 ----------

export type EngineModeId =
  | 'ref2va_fast'
  | 'ref2va_hq'
  | 'fl2va_fast'
  | 'fl2va_hq'
  | 'viggle_swap'
  | 'viggle_edit'

export interface GpuInfo {
  index: number
  name: string
  memory_used_mb: number
  memory_total_mb: number
  utilization_gpu: number
  temperature_c: number
}

export interface EngineStatus {
  online: boolean
  base_url: string
  profile: string | null
  state: 'offline' | 'stopped' | 'starting' | 'running' | 'error'
  active_mode: EngineModeId | null
  pid: number | null
  last_error: string | null
  supported_modes: string[]
  gpu: {
    available: boolean
    error?: string
    gpus: GpuInfo[]
  }
}

export type QueueOverallStatus = 'idle' | 'running' | 'completed'
export type TaskQueueState = 'pending' | 'running' | 'completed' | 'failed'

export interface QueueStatus {
  status: QueueOverallStatus
  running: boolean
  counts: {
    pending: number
    running: number
    completed: number
    failed: number
  }
  task_states: Record<string, TaskQueueState>
}
