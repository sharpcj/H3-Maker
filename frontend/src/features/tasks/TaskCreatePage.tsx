import { Fragment, useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import {
  ArrowRightIcon,
  BookmarkIcon,
  CheckIcon,
  ImageIcon,
  MusicIcon,
  PlusIcon,
  SaveIcon,
  SparklesIcon,
  Trash2Icon,
  XIcon,
} from 'lucide-react'

import { errorMessage, useAssets, useCharacters, useCreateTask, useProject } from '@/api/hooks'
import { api } from '@/api/client'
import type {
  Asset,
  Character,
  CharacterImage,
  EngineModeId,
  SubtitleStyle,
  TaskPreset,
} from '@/api/types'
import { PageHeader } from '@/components/common'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent } from '@/components/ui/card'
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
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectLabel,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { Textarea } from '@/components/ui/textarea'
import { cn, formatDuration } from '@/lib/utils'

interface SizePreset {
  value: string // 例如 "1280x704"
  aspectRatio: '16:9' | '9:16' | '1:1' | '4:3' | '3:4'
  label: string // 例如 "1280 × 704 · 高配 · 0.90MP"
}

interface SizePresetGroup {
  groupLabel: string
  items: SizePreset[]
}

const SIZE_PRESET_GROUPS: SizePresetGroup[] = [
  {
    groupLabel: '16:9 横屏',
    items: [
      { value: '640x352', aspectRatio: '16:9', label: '640 × 352 · 低配 · 0.23MP' },
      { value: '864x480', aspectRatio: '16:9', label: '864 × 480 · 标准 · 0.41MP' },
      { value: '1024x576', aspectRatio: '16:9', label: '1024 × 576 · 标准 · 0.59MP' },
      { value: '1280x704', aspectRatio: '16:9', label: '1280 × 704 · 高配 · 0.90MP' },
      { value: '1312x736', aspectRatio: '16:9', label: '1312 × 736 · 高配 · 0.97MP' },
    ],
  },
  {
    groupLabel: '9:16 竖屏',
    items: [
      { value: '352x640', aspectRatio: '9:16', label: '352 × 640 · 低配 · 0.23MP' },
      { value: '480x864', aspectRatio: '9:16', label: '480 × 864 · 标准 · 0.41MP' },
      { value: '576x1024', aspectRatio: '9:16', label: '576 × 1024 · 标准 · 0.59MP' },
      { value: '704x1280', aspectRatio: '9:16', label: '704 × 1280 · 高配 · 0.90MP' },
      { value: '736x1312', aspectRatio: '9:16', label: '736 × 1312 · 高配 · 0.97MP' },
    ],
  },
  {
    groupLabel: '1:1 方形',
    items: [
      { value: '512x512', aspectRatio: '1:1', label: '512 × 512 · 低配 · 0.26MP' },
      { value: '640x640', aspectRatio: '1:1', label: '640 × 640 · 标准 · 0.41MP' },
      { value: '768x768', aspectRatio: '1:1', label: '768 × 768 · 标准 · 0.59MP' },
      { value: '1024x1024', aspectRatio: '1:1', label: '1024 × 1024 · 高配 · 1.05MP' },
    ],
  },
  {
    groupLabel: '4:3 横屏',
    items: [
      { value: '576x448', aspectRatio: '4:3', label: '576 × 448 · 低配 · 0.26MP' },
      { value: '768x576', aspectRatio: '4:3', label: '768 × 576 · 标准 · 0.44MP' },
      { value: '896x672', aspectRatio: '4:3', label: '896 × 672 · 标准 · 0.60MP' },
      { value: '1152x864', aspectRatio: '4:3', label: '1152 × 864 · 高配 · 1.00MP' },
    ],
  },
  {
    groupLabel: '3:4 竖屏',
    items: [
      { value: '448x576', aspectRatio: '3:4', label: '448 × 576 · 低配 · 0.26MP' },
      { value: '576x768', aspectRatio: '3:4', label: '576 × 768 · 标准 · 0.44MP' },
      { value: '672x896', aspectRatio: '3:4', label: '672 × 896 · 标准 · 0.60MP' },
      { value: '864x1152', aspectRatio: '3:4', label: '864 × 1152 · 高配 · 1.00MP' },
    ],
  },
]

const ALL_SIZE_PRESETS: SizePreset[] = SIZE_PRESET_GROUPS.flatMap((g) => g.items)
const MAX_REFERENCE_IMAGES = 9

const SUBTITLE_FONTS = [
  { value: 'default', label: '系统默认', css: 'sans-serif' },
  { value: 'Noto Sans CJK SC', label: '思源黑体', css: '"Noto Sans CJK SC", sans-serif' },
  { value: 'Noto Serif CJK SC', label: '思源宋体', css: '"Noto Serif CJK SC", serif' },
  { value: 'KaiTi', label: '楷体', css: 'KaiTi, STKaiti, serif' },
  { value: 'SimHei', label: '黑体', css: 'SimHei, sans-serif' },
] as const

const TEXT_COLOR_PRESETS = ['#FFFFFF', '#FFE600', '#FF6B6B', '#4ADE80', '#38BDF8', '#000000']
const OUTLINE_COLOR_PRESETS = ['#000000', '#FFFFFF', '#1E293B', '#7C2D12', '#1E3A8A']
const DEMO_SUBTITLE_TEXT = '这是一段实时字幕样式预览效果'

interface WorkModeMeta {
  id: EngineModeId
  label: string
  subtitle: string
  defaultSteps: number
  maxImages: number
  imageLabel: string
  imageHint: string
  imageRequired?: boolean
  mediaMode: 'none' | 'audio_or_video' | 'video_only'
  mediaRequired?: boolean
  mediaLabel: string
  mediaHint: string
  showDuration: boolean
  showWatermark: boolean
  briefPlaceholder: string
}

const WORK_MODES: WorkModeMeta[] = [
  {
    id: 'ref2va_fast',
    label: 'Ref2VA Fast',
    subtitle: '4 步 · 多参考图 / 音频 / 视频参考',
    defaultSteps: 4,
    maxImages: 3,
    imageLabel: '参考图（最多 3 张）',
    imageHint: '选择角色参考图以保持主体一致性（最多 3 张）。',
    mediaMode: 'audio_or_video',
    mediaLabel: '参考媒体（音频 / 视频）',
    mediaHint: '可选：从媒体库选择 1 个参考音频（驱动口型/唱歌）或参考视频。',
    showDuration: true,
    showWatermark: true,
    briefPlaceholder: '例如：使用选择的参考音频驱动，生成参考图一中人物唱歌的视频。',
  },
  {
    id: 'ref2va_hq',
    label: 'Ref2VA HQ',
    subtitle: '8 步 · 高质量多模态参考视频',
    defaultSteps: 8,
    maxImages: 3,
    imageLabel: '参考图（最多 3 张）',
    imageHint: '选择角色参考图以保持主体一致性（最多 3 张，8 步高质量生成）。',
    mediaMode: 'audio_or_video',
    mediaLabel: '参考媒体（音频 / 视频）',
    mediaHint: '可选：从媒体库选择 1 个参考音频或参考视频。',
    showDuration: true,
    showWatermark: true,
    briefPlaceholder: '例如：高质量电影感画面，使用参考音频驱动人物演唱。',
  },
  {
    id: 'fl2va_fast',
    label: 'FL2VA Fast',
    subtitle: '4 步 · 文生 / 图生 / 首尾帧视频',
    defaultSteps: 4,
    maxImages: 2,
    imageLabel: '首尾帧参考图（最多 2 张）',
    imageHint: '可选：第 1 张作为首帧，第 2 张作为尾帧；留空则为纯文生视频。',
    mediaMode: 'none',
    mediaLabel: '',
    mediaHint: '',
    showDuration: true,
    showWatermark: true,
    briefPlaceholder: '例如：镜头缓慢推进，画面从首帧自然过渡到尾帧，光影柔和。',
  },
  {
    id: 'fl2va_hq',
    label: 'FL2VA HQ',
    subtitle: '8 步 · 高质量首尾帧视频',
    defaultSteps: 8,
    maxImages: 2,
    imageLabel: '首尾帧参考图（最多 2 张）',
    imageHint: '可选：第 1 张作为首帧，第 2 张作为尾帧（8 步高质量生成）。',
    mediaMode: 'none',
    mediaLabel: '',
    mediaHint: '',
    showDuration: true,
    showWatermark: true,
    briefPlaceholder: '例如：高细节电影级过渡镜头，保持首尾帧构图与人物特征一致。',
  },
  {
    id: 'viggle_swap',
    label: 'Viggle Swap',
    subtitle: '6 步 · 视频换人',
    defaultSteps: 6,
    maxImages: 1,
    imageLabel: '目标人物参考图 *（1 张）',
    imageHint: '必选：选择要替换到源视频中的目标人物图片。',
    imageRequired: true,
    mediaMode: 'video_only',
    mediaRequired: true,
    mediaLabel: '源视频 *（提供动作与场景）',
    mediaHint: '必选：从媒体库选择 1 个源视频，模型将其中的人物替换为目标人物。',
    showDuration: false,
    showWatermark: false,
    briefPlaceholder: '例如：将源视频中的主角替换为参考图中的人物，保留原有动作与背景光线。',
  },
  {
    id: 'viggle_edit',
    label: 'Viggle Edit',
    subtitle: '6 步 · 视频编辑',
    defaultSteps: 6,
    maxImages: 3,
    imageLabel: '编辑参考图（选填，最多 3 张）',
    imageHint: '可选：提供风格、服装或道具参考图辅助视频编辑。',
    mediaMode: 'video_only',
    mediaRequired: true,
    mediaLabel: '源视频 *（待编辑视频）',
    mediaHint: '必选：从媒体库选择 1 个待编辑的源视频。',
    showDuration: false,
    showWatermark: false,
    briefPlaceholder: '例如：将视频背景替换为赛博朋克夜景，人物服装改为银色机甲风。',
  },
]

/** 多选切换：超过上限时忽略新增 */
function toggleId(list: string[], id: string, max: number): string[] {
  if (list.includes(id)) return list.filter((item) => item !== id)
  if (list.length >= max) return list
  return [...list, id]
}

/** 新建视频制作任务：单栏表单，按所选工作模式动态渲染参数 */
export function TaskCreatePage() {
  const { projectId } = useParams<{ projectId: string }>()
  const navigate = useNavigate()
  const { data: project, error: projectError } = useProject(projectId)
  const createTask = useCreateTask(projectId)
  const { data: characters } = useCharacters()
  const { data: assets } = useAssets()

  const [selectedMode, setSelectedMode] = useState<EngineModeId>('ref2va_fast')
  const [name, setName] = useState('')
  const [brief, setBrief] = useState('')
  const [prompt, setPrompt] = useState('')
  const [generatingPrompt, setGeneratingPrompt] = useState(false)
  const [imageIds, setImageIds] = useState<string[]>([])
  const [mediaId, setMediaId] = useState('')
  const [sizePreset, setSizePreset] = useState<string>('1280x704')
  const [duration, setDuration] = useState(10)
  const [keepReferenceAudio, setKeepReferenceAudio] = useState(true)
  const [iterationSteps, setIterationSteps] = useState(4)
  const [watermark, setWatermark] = useState(false)
  const [subtitleStyle, setSubtitleStyle] = useState<SubtitleStyle>({
    enabled: true,
    font_name: '',
    font_size: 22,
    primary_color: '#FFFFFF',
    outline_enabled: true,
    outline_color: '#000000',
    bold: false,
    italic: false,
    pos_x: 50,
    pos_y: 88,
  })
  const [pickerOpen, setPickerOpen] = useState(false)
  const [mediaPickerOpen, setMediaPickerOpen] = useState(false)
  const [previewImage, setPreviewImage] = useState<{ src: string; alt: string } | null>(null)

  // 参数预设
  const [presets, setPresets] = useState<TaskPreset[]>([])
  const [activePresetId, setActivePresetId] = useState<string>('')
  const [savingPreset, setSavingPreset] = useState(false)
  const [presetMsg, setPresetMsg] = useState<string | null>(null)

  useEffect(() => {
    void api.listTaskPresets().then((res) => setPresets(res.items)).catch(() => {})
  }, [])

  const applyPreset = (presetId: string) => {
    setActivePresetId(presetId)
    const found = presets.find((p) => p.id === presetId)
    if (!found) return
    const p = found.params
    const targetMode = WORK_MODES.find((m) => m.id === p.model)
    if (targetMode) {
      handleSelectMode(targetMode)
    }
    if (p.size_preset) setSizePreset(p.size_preset)
    if (typeof p.duration === 'number') setDuration(p.duration)
    if (typeof p.keep_reference_audio === 'boolean') setKeepReferenceAudio(p.keep_reference_audio)
    if (typeof p.watermark === 'boolean') setWatermark(p.watermark)
    if (p.subtitle_style) setSubtitleStyle(p.subtitle_style)
    setPresetMsg(`已应用预设「${found.name}」`)
  }

  const handleSavePreset = async () => {
    if (savingPreset) return
    const presetName = window.prompt('请输入参数预设名称（例如：抖音竖屏唱歌模板）：')
    if (!presetName || !presetName.trim()) return
    setSavingPreset(true)
    setPresetMsg(null)
    try {
      const res = await api.createTaskPreset({
        name: presetName.trim(),
        params: {
          model: selectedMode,
          size_preset: sizePreset,
          duration,
          keep_reference_audio: keepReferenceAudio,
          watermark,
          subtitle_style: subtitleStyle,
        },
      })
      setPresets(res.items)
      setActivePresetId(res.item.id)
      setPresetMsg(`已保存预设「${res.item.name}」`)
    } catch (err) {
      alert(errorMessage(err))
    } finally {
      setSavingPreset(false)
    }
  }

  const handleDeletePreset = async () => {
    if (!activePresetId) return
    const found = presets.find((p) => p.id === activePresetId)
    if (!found || !window.confirm(`确定删除参数预设「${found.name}」吗？`)) return
    try {
      const res = await api.deleteTaskPreset(activePresetId)
      setPresets(res.items)
      setActivePresetId('')
      setPresetMsg(`已删除预设「${found.name}」`)
    } catch (err) {
      alert(errorMessage(err))
    }
  }

  const modeMeta = WORK_MODES.find((m) => m.id === selectedMode) ?? WORK_MODES[0]

  const handleSelectMode = (mode: WorkModeMeta) => {
    setSelectedMode(mode.id)
    setIterationSteps(mode.defaultSteps)
    // 切换模式时自动裁剪超出上限的参考图，并清理不兼容的参考媒体
    setImageIds((prev) => prev.slice(0, mode.maxImages))
    if (mode.mediaMode === 'none') {
      setMediaId('')
    } else if (mode.mediaMode === 'video_only') {
      const current = (assets?.items ?? []).find((a) => a.id === mediaId)
      if (current && current.kind !== 'video') {
        setMediaId('')
      }
    }
  }

  // 参考媒体：按当前模式过滤音频/视频
  const allMediaAssets = (assets?.items ?? []).filter(
    (asset) => asset.kind === 'audio' || asset.kind === 'video',
  )
  const allowedMediaAssets =
    modeMeta.mediaMode === 'video_only'
      ? allMediaAssets.filter((asset) => asset.kind === 'video')
      : allMediaAssets
  const selectedMedia = allowedMediaAssets.find((asset) => asset.id === mediaId) ?? null
  const referenceAudioId = selectedMedia?.kind === 'audio' ? selectedMedia.id : null
  const referenceVideoIds = selectedMedia?.kind === 'video' ? [selectedMedia.id] : []

  const isRef2va = selectedMode.startsWith('ref2va')
  const hasRefAudio = isRef2va && selectedMedia?.kind === 'audio'
  const audioDurationSeconds =
    hasRefAudio && selectedMedia?.media_info?.duration_ms != null
      ? Math.max(4, Math.min(600, Math.round(selectedMedia.media_info.duration_ms / 1000)))
      : null
  const durationLocked = hasRefAudio && keepReferenceAudio
  const effectiveDuration =
    durationLocked && audioDurationSeconds != null ? audioDurationSeconds : duration

  const resolvedDuration = modeMeta.showDuration ? effectiveDuration : 6
  const pipelinePreview =
    resolvedDuration <= 25
      ? {
          name: '短视频直出',
          detail: '≤ 25s，不拆分镜头：视频生成 → 字幕生成 → 发布',
        }
      : referenceAudioId
        ? {
            name: '音频驱动长视频',
            detail: '> 25s 且有参考音频：音频分析 → 分镜拆解 → 逐镜头生成 → 视频合成 → 字幕 → 发布',
          }
        : {
            name: '目标驱动长视频',
            detail: '> 25s 且无参考音频：按创作目标分镜 → 逐镜头生成 → 视频合成 → 字幕 → 发布',
          }

  const characterImages = (characters ?? []).flatMap((character) =>
    character.images.map((image) => ({ character, image })),
  )
  const selectedImages = characterImages.filter(({ image }) => imageIds.includes(image.id))

  const handleGeneratePrompt = async () => {
    if (!brief.trim() || generatingPrompt) return
    setGeneratingPrompt(true)
    try {
      const result = await api.generateTaskPrompt({
        brief: brief.trim(),
        model: selectedMode,
        reference_image_ids: imageIds,
        reference_audio_asset_id: referenceAudioId,
        reference_video_asset_ids: referenceVideoIds,
      })
      setPrompt(result.prompt)
    } catch (generateError) {
      alert(errorMessage(generateError))
    } finally {
      setGeneratingPrompt(false)
    }
  }

  const missingRequiredImage = Boolean(modeMeta.imageRequired && imageIds.length === 0)
  const missingRequiredMedia = Boolean(modeMeta.mediaRequired && !selectedMedia)
  const canSubmit =
    !createTask.isPending &&
    Boolean(name.trim()) &&
    Boolean(brief.trim()) &&
    !missingRequiredImage &&
    !missingRequiredMedia

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault()
    if (!canSubmit) return
    const matchedSize = ALL_SIZE_PRESETS.find((item) => item.value === sizePreset) ?? ALL_SIZE_PRESETS[3]
    createTask.mutate(
      {
        name: name.trim(),
        brief: brief.trim(),
        prompt: prompt.trim(),
        reference_image_ids: imageIds,
        reference_audio_asset_id: referenceAudioId,
        reference_video_asset_ids: referenceVideoIds,
        model: selectedMode,
        resolution: matchedSize.value,
        aspect_ratio: matchedSize.aspectRatio,
        duration_seconds: modeMeta.showDuration ? effectiveDuration : 6,
        iteration_steps: iterationSteps,
        watermark: modeMeta.showWatermark ? watermark : false,
        subtitle_style: subtitleStyle,
      },
      {
        onSuccess: (task) => navigate(`/tasks/${task.id}`),
      },
    )
  }

  if (projectError) {
    return <p className="text-sm text-red-600">{errorMessage(projectError)}</p>
  }

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center gap-2 text-sm text-muted-foreground">
        <Link to="/" className="hover:text-indigo-600 hover:underline">项目</Link>
        <span>/</span>
        {projectId && (
          <Link
            to={`/projects/${projectId}`}
            className="hover:text-indigo-600 hover:underline"
          >
            {project?.name ?? '…'}
          </Link>
        )}
        <span>/</span>
        <span className="font-medium text-foreground">新建任务</span>
      </div>

      <PageHeader
        title="新建视频制作任务"
        description="创建任务并持久化保存到任务队列，后续由调度器按所选工作模式自动执行。"
      />

      <Card className="max-w-3xl">
        <CardContent className="pt-6">
          <form onSubmit={handleSubmit} className="flex flex-col gap-5">
            {/* 参数预设栏 */}
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border bg-muted/20 px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-2">
                <BookmarkIcon className="size-4 text-muted-foreground" />
                <span className="text-xs font-medium text-foreground">参数预设</span>
                <Select value={activePresetId} onValueChange={applyPreset}>
                  <SelectTrigger className="h-8 w-52 text-xs">
                    <SelectValue placeholder={presets.length ? '选择预设一键应用…' : '暂无已保存预设'} />
                  </SelectTrigger>
                  <SelectContent>
                    {presets.map((item) => (
                      <SelectItem key={item.id} value={item.id}>
                        {item.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                {activePresetId && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-8 px-2 text-muted-foreground hover:text-destructive"
                    onClick={() => void handleDeletePreset()}
                    title="删除当前选中的预设"
                  >
                    <Trash2Icon className="size-3.5" />
                  </Button>
                )}
              </div>
              <div className="flex items-center gap-2">
                {presetMsg && <span className="text-xs text-emerald-600">{presetMsg}</span>}
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="h-8 text-xs"
                  disabled={savingPreset}
                  onClick={() => void handleSavePreset()}
                >
                  <SaveIcon className="size-3.5" />
                  {savingPreset ? '保存中…' : '保存当前参数'}
                </Button>
              </div>
            </div>

            {/* 第一行：任务名称 */}
            <div className="flex flex-col gap-1.5">
              <Label htmlFor="task-name">任务名称 *</Label>
              <Input
                id="task-name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="例如：夏日单曲 MV"
                autoFocus
              />
            </div>

            {/* 第二行：工作模式 */}
            <div className="flex flex-col gap-2">
              <Label>工作模式</Label>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
                {WORK_MODES.map((item) => {
                  const isSelected = selectedMode === item.id
                  return (
                    <button
                      key={item.id}
                      type="button"
                      onClick={() => handleSelectMode(item)}
                      className={cn(
                        'flex flex-col rounded-lg border px-3 py-2.5 text-left transition-colors',
                        isSelected
                          ? 'border-primary bg-primary/5 text-foreground'
                          : 'border-border hover:border-slate-300 hover:bg-muted/40',
                      )}
                    >
                      <span className="text-sm font-medium">{item.label}</span>
                      <span className="mt-0.5 truncate text-[11px] text-muted-foreground">
                        {item.subtitle}
                      </span>
                    </button>
                  )
                })}
              </div>
            </div>

            {/* 第三行：画面尺寸 + 时长 */}
            <div className={cn('grid gap-4', modeMeta.showDuration ? 'md:grid-cols-2' : 'max-w-sm')}>
              <div className="flex flex-col gap-1.5">
                <Label>画面尺寸</Label>
                <Select value={sizePreset} onValueChange={setSizePreset}>
                  <SelectTrigger><SelectValue /></SelectTrigger>
                  <SelectContent className="max-h-80">
                    {SIZE_PRESET_GROUPS.map((group) => (
                      <SelectGroup key={group.groupLabel}>
                        <SelectLabel className="font-semibold text-foreground">
                          {group.groupLabel}
                        </SelectLabel>
                        {group.items.map((item) => (
                          <SelectItem key={item.value} value={item.value}>
                            {item.label}
                          </SelectItem>
                        ))}
                      </SelectGroup>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {modeMeta.showDuration && (
                <div className="flex flex-col gap-1.5">
                  <Label>时长（秒）</Label>
                  <Input
                    type="number"
                    min={4}
                    max={600}
                    value={effectiveDuration}
                    disabled={durationLocked}
                    onChange={(event) => setDuration(Number(event.target.value))}
                  />
                  {durationLocked && (
                    <p className="text-xs text-muted-foreground">
                      已与参考音频时长同步
                      {selectedMedia?.media_info?.duration_ms != null
                        ? `（${formatDuration(selectedMedia.media_info.duration_ms)}）`
                        : ''}
                    </p>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/30 px-3 py-2 text-xs">
              <Badge variant="secondary">{pipelinePreview.name}</Badge>
              <span className="text-muted-foreground">{pipelinePreview.detail}</span>
            </div>

              {/* 参考媒体（Ref2VA 支持音视频，Viggle 仅支持源视频，FL2VA 隐藏） */}
              {modeMeta.mediaMode !== 'none' && (
                <div className="flex flex-col gap-2">
                  <Label>{modeMeta.mediaLabel}</Label>
                  {selectedMedia ? (
                    <div className="flex flex-col gap-4 rounded-xl border bg-muted/20 p-3 sm:flex-row sm:items-center">
                      {selectedMedia.kind === 'video' ? (
                        <div className="size-32 shrink-0 overflow-hidden rounded-lg bg-black">
                          <video
                            key={selectedMedia.id}
                            src={api.assetContentUrl(selectedMedia.id)}
                            controls
                            preload="metadata"
                            className="h-full w-full object-cover [&:fullscreen]:object-contain [&:-webkit-full-screen]:object-contain"
                          />
                        </div>
                      ) : (
                        <div className="flex size-32 shrink-0 items-center justify-center rounded-lg border bg-primary/5 text-primary">
                          <MusicIcon className="size-10" />
                        </div>
                      )}
                      <div className="flex min-w-0 flex-1 flex-col gap-2">
                        <div
                          className="truncate text-sm font-medium text-foreground"
                          title={selectedMedia.original_name}
                        >
                          {selectedMedia.original_name}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          时长：
                          {selectedMedia.media_info?.duration_ms != null
                            ? formatDuration(selectedMedia.media_info.duration_ms)
                            : '未知'}
                        </div>
                        {selectedMedia.kind === 'audio' && (
                          <audio
                            key={selectedMedia.id}
                            src={api.assetContentUrl(selectedMedia.id)}
                            controls
                            preload="metadata"
                            className="h-8 w-full max-w-xs"
                          />
                        )}
                        <div className="mt-1 flex items-center gap-2">
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            onClick={() => setMediaPickerOpen(true)}
                          >
                            重新选择
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            className="text-muted-foreground hover:text-destructive"
                            onClick={() => setMediaId('')}
                          >
                            移除
                          </Button>
                        </div>
                      </div>
                    </div>
                  ) : (
                    <button
                      type="button"
                      onClick={() => setMediaPickerOpen(true)}
                      className="group flex flex-col items-center justify-center gap-2.5 rounded-xl border border-dashed border-slate-300 bg-muted/20 px-4 py-6 text-center transition-colors hover:border-primary hover:bg-primary/5"
                    >
                      <span className="flex size-11 items-center justify-center rounded-xl border border-slate-300 bg-background text-primary shadow-xs transition-colors group-hover:border-primary">
                        <PlusIcon className="size-5" />
                      </span>
                      <span className="text-sm font-medium text-foreground">
                        {modeMeta.mediaMode === 'video_only'
                          ? '点击选择源视频'
                          : '点击选择参考音频 / 视频'}
                      </span>
                      <span className="text-xs text-muted-foreground">{modeMeta.mediaHint}</span>
                    </button>
                  )}
                </div>
              )}

              {/* 参考图（按当前模式动态限制数量与标签） */}
              <div className="flex flex-col gap-2">
                <Label>{modeMeta.imageLabel}</Label>
                {characterImages.length === 0 ? (
                  <p className="text-xs text-muted-foreground">
                    还没有角色参考图，可先到「图片素材」上传或生成。
                  </p>
                ) : (
                  <>
                    <div className="flex flex-wrap items-center gap-3">
                      {Array.from({ length: modeMeta.maxImages }, (_, index) => {
                        const entry = selectedImages[index]
                        const isFl2va = selectedMode.startsWith('fl2va')
                        const slotLabel = isFl2va
                          ? index === 0
                            ? '首帧'
                            : '尾帧'
                          : selectedMode === 'viggle_swap'
                            ? '人物'
                            : undefined
                        return (
                          <Fragment key={entry ? entry.image.id : `slot-${index}`}>
                            {!entry ? (
                              <button
                                type="button"
                                aria-label="添加参考图"
                                onClick={() => setPickerOpen(true)}
                                className="group flex size-32 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-slate-300 bg-muted/20 text-slate-400 transition-colors hover:border-primary hover:bg-primary/5 hover:text-primary"
                              >
                                <PlusIcon className="size-6" />
                                <span className="text-xs">{slotLabel ?? '选择图片'}</span>
                              </button>
                            ) : (
                              <div className="relative size-32">
                                <img
                                  src={api.assetContentUrl(entry.image.asset_id)}
                                  alt={entry.character.name}
                                  title="点击放大查看"
                                  onClick={() =>
                                    setPreviewImage({
                                      src: api.assetContentUrl(entry.image.asset_id),
                                      alt: entry.character.name,
                                    })
                                  }
                                  className="size-32 cursor-zoom-in rounded-lg border object-cover"
                                />
                                {slotLabel && (
                                  <span className="absolute bottom-1.5 left-1.5 rounded bg-black/65 px-1.5 py-0.5 text-[11px] text-white">
                                    {slotLabel}
                                  </span>
                                )}
                                <button
                                  type="button"
                                  aria-label="移除参考图"
                                  onClick={() =>
                                    setImageIds((prev) =>
                                      prev.filter((id) => id !== entry.image.id),
                                    )
                                  }
                                  className="absolute -right-1.5 -top-1.5 flex size-5 items-center justify-center rounded-full bg-slate-700 text-white hover:bg-slate-900"
                                >
                                  <XIcon className="size-3" />
                                </button>
                              </div>
                            )}
                            {isFl2va && index === 0 && (
                              <ArrowRightIcon className="size-5 shrink-0 text-muted-foreground" />
                            )}
                          </Fragment>
                        )
                      })}
                    </div>
                    <p className="text-xs text-muted-foreground">
                      已选 {imageIds.length}/{modeMeta.maxImages}。{modeMeta.imageHint}
                    </p>
                  </>
                )}
              </div>

              {isRef2va && (
                <div className="flex flex-col gap-1">
                  <label
                    className={cn(
                      'flex items-center gap-2 text-sm',
                      hasRefAudio ? 'cursor-pointer text-slate-600' : 'cursor-not-allowed text-slate-400',
                    )}
                  >
                    <Switch
                      checked={keepReferenceAudio}
                      disabled={!hasRefAudio}
                      onCheckedChange={setKeepReferenceAudio}
                    />
                    沿用参考音频
                  </label>
                  <p className="text-xs text-muted-foreground">
                    {hasRefAudio
                      ? keepReferenceAudio
                        ? '生成的视频将沿用参考音频，且时长自动与参考音频一致。'
                        : '仅参考音频特征，可手动指定生成视频时长。'
                      : '选择参考音频后可开启，开启后视频时长将自动锁定为参考音频时长。'}
                  </p>
                </div>
              )}

              {modeMeta.showWatermark && (
                <label className="flex cursor-pointer items-center gap-2 text-sm text-slate-600">
                  <Switch checked={watermark} onCheckedChange={setWatermark} />
                  添加水印
                </label>
              )}

              {/* 自动字幕配置与 16:9 / 9:16 实时预览 */}
              <div className="flex flex-col gap-4 rounded-xl border bg-muted/15 p-4">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <Label className="text-sm font-semibold">自动字幕</Label>
                    <p className="text-xs text-muted-foreground">
                      {subtitleStyle.enabled
                        ? '开启后将按下方样式自动烧录字幕，修改参数实时刷新预览。'
                        : '已关闭自动字幕，生成视频时不会烧录字幕。'}
                    </p>
                  </div>
                  <Switch
                    checked={subtitleStyle.enabled}
                    onCheckedChange={(checked) =>
                      setSubtitleStyle((prev) => ({ ...prev, enabled: checked }))
                    }
                  />
                </div>

                <div
                  className={cn(
                    'flex flex-col gap-4 transition-opacity',
                    !subtitleStyle.enabled && 'pointer-events-none opacity-45',
                  )}
                >
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="flex flex-col gap-1.5">
                      <Label className="text-xs">字体</Label>
                      <Select
                        value={subtitleStyle.font_name || 'default'}
                        disabled={!subtitleStyle.enabled}
                        onValueChange={(val) =>
                          setSubtitleStyle((prev) => ({
                            ...prev,
                            font_name: val === 'default' ? '' : val,
                          }))
                        }
                      >
                        <SelectTrigger className="h-8 text-xs">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {SUBTITLE_FONTS.map((f) => (
                            <SelectItem key={f.value} value={f.value}>
                              {f.label}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <div className="flex items-center justify-between text-xs">
                        <Label className="text-xs">字号</Label>
                        <span className="font-mono text-muted-foreground">
                          {subtitleStyle.font_size}px
                        </span>
                      </div>
                      <input
                        type="range"
                        min={12}
                        max={48}
                        value={subtitleStyle.font_size}
                        disabled={!subtitleStyle.enabled}
                        onChange={(e) =>
                          setSubtitleStyle((prev) => ({
                            ...prev,
                            font_size: Number(e.target.value),
                          }))
                        }
                        className="h-8 w-full accent-primary"
                      />
                    </div>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="flex flex-col gap-1.5">
                      <Label className="text-xs">文字颜色</Label>
                      <div className="flex flex-wrap items-center gap-2">
                        <input
                          type="color"
                          value={subtitleStyle.primary_color}
                          disabled={!subtitleStyle.enabled}
                          onChange={(e) =>
                            setSubtitleStyle((prev) => ({
                              ...prev,
                              primary_color: e.target.value.toUpperCase(),
                            }))
                          }
                          className="h-7 w-9 cursor-pointer rounded border bg-background p-0.5"
                        />
                        {TEXT_COLOR_PRESETS.map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            disabled={!subtitleStyle.enabled}
                            onClick={() =>
                              setSubtitleStyle((prev) => ({ ...prev, primary_color: hex }))
                            }
                            title={hex}
                            className={cn(
                              'size-6 rounded-full border shadow-xs transition-transform hover:scale-110',
                              subtitleStyle.primary_color.toUpperCase() === hex
                                ? 'ring-2 ring-primary ring-offset-1'
                                : 'border-slate-300',
                            )}
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                      </div>
                    </div>

                    <div className="flex flex-col gap-1.5">
                      <div className="flex items-center justify-between">
                        <Label className="text-xs">描边颜色</Label>
                        <label className="flex cursor-pointer items-center gap-1.5 text-xs text-muted-foreground">
                          <Switch
                            checked={!subtitleStyle.outline_enabled}
                            disabled={!subtitleStyle.enabled}
                            onCheckedChange={(noOutline) =>
                              setSubtitleStyle((prev) => ({
                                ...prev,
                                outline_enabled: !noOutline,
                              }))
                            }
                          />
                          无描边
                        </label>
                      </div>
                      <div
                        className={cn(
                          'flex flex-wrap items-center gap-2',
                          !subtitleStyle.outline_enabled && 'pointer-events-none opacity-40',
                        )}
                      >
                        <input
                          type="color"
                          value={subtitleStyle.outline_color}
                          disabled={!subtitleStyle.enabled || !subtitleStyle.outline_enabled}
                          onChange={(e) =>
                            setSubtitleStyle((prev) => ({
                              ...prev,
                              outline_color: e.target.value.toUpperCase(),
                            }))
                          }
                          className="h-7 w-9 cursor-pointer rounded border bg-background p-0.5"
                        />
                        {OUTLINE_COLOR_PRESETS.map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            disabled={!subtitleStyle.enabled || !subtitleStyle.outline_enabled}
                            onClick={() =>
                              setSubtitleStyle((prev) => ({ ...prev, outline_color: hex }))
                            }
                            title={hex}
                            className={cn(
                              'size-6 rounded-full border shadow-xs transition-transform hover:scale-110',
                              subtitleStyle.outline_color.toUpperCase() === hex
                                ? 'ring-2 ring-primary ring-offset-1'
                                : 'border-slate-300',
                            )}
                            style={{ backgroundColor: hex }}
                          />
                        ))}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-6">
                    <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                      <Switch
                        checked={subtitleStyle.bold}
                        disabled={!subtitleStyle.enabled}
                        onCheckedChange={(bold) =>
                          setSubtitleStyle((prev) => ({ ...prev, bold }))
                        }
                      />
                      粗体
                    </label>
                    <label className="flex cursor-pointer items-center gap-2 text-xs text-slate-600">
                      <Switch
                        checked={subtitleStyle.italic}
                        disabled={!subtitleStyle.enabled}
                        onCheckedChange={(italic) =>
                          setSubtitleStyle((prev) => ({ ...prev, italic }))
                        }
                      />
                      斜体
                    </label>
                  </div>

                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="flex flex-col gap-1">
                      <div className="flex items-center justify-between text-xs">
                        <Label className="text-xs">左右位置</Label>
                        <span className="font-mono text-muted-foreground">
                          {subtitleStyle.pos_x}%
                        </span>
                      </div>
                      <input
                        type="range"
                        min={10}
                        max={90}
                        value={subtitleStyle.pos_x}
                        disabled={!subtitleStyle.enabled}
                        onChange={(e) =>
                          setSubtitleStyle((prev) => ({
                            ...prev,
                            pos_x: Number(e.target.value),
                          }))
                        }
                        className="w-full accent-primary"
                      />
                    </div>
                    <div className="flex flex-col gap-1">
                      <div className="flex items-center justify-between text-xs">
                        <Label className="text-xs">上下位置</Label>
                        <span className="font-mono text-muted-foreground">
                          {subtitleStyle.pos_y}%
                        </span>
                      </div>
                      <input
                        type="range"
                        min={10}
                        max={94}
                        value={subtitleStyle.pos_y}
                        disabled={!subtitleStyle.enabled}
                        onChange={(e) =>
                          setSubtitleStyle((prev) => ({
                            ...prev,
                            pos_y: Number(e.target.value),
                          }))
                        }
                        className="w-full accent-primary"
                      />
                    </div>
                  </div>

                  {/* 16:9 与 9:16 双画幅实时预览 */}
                  {(() => {
                    const fontCss =
                      SUBTITLE_FONTS.find((f) => f.value === (subtitleStyle.font_name || 'default'))
                        ?.css ?? 'sans-serif'
                    const strokeShadow = subtitleStyle.outline_enabled
                      ? `1px 1px 0 ${subtitleStyle.outline_color}, -1px -1px 0 ${subtitleStyle.outline_color}, 1px -1px 0 ${subtitleStyle.outline_color}, -1px 1px 0 ${subtitleStyle.outline_color}, 0 2px 4px rgba(0,0,0,0.45)`
                      : 'none'
                    const previewTextStyle = (scale: number): React.CSSProperties => ({
                      left: `${subtitleStyle.pos_x}%`,
                      top: `${subtitleStyle.pos_y}%`,
                      transform: 'translate(-50%, -50%)',
                      fontFamily: fontCss,
                      fontSize: `${Math.max(10, Math.round(subtitleStyle.font_size * scale))}px`,
                      color: subtitleStyle.primary_color,
                      fontWeight: subtitleStyle.bold ? 700 : 400,
                      fontStyle: subtitleStyle.italic ? 'italic' : 'normal',
                      textShadow: strokeShadow,
                    })
                    return (
                      <div className="flex flex-wrap items-end gap-4 pt-1">
                        <div className="flex flex-col gap-1">
                          <span className="text-[11px] text-muted-foreground">16:9 横屏预览</span>
                          <div className="relative h-36 w-64 overflow-hidden rounded-lg border bg-gradient-to-br from-slate-800 via-slate-700 to-indigo-900">
                            <span
                              className="pointer-events-none absolute max-w-[90%] whitespace-nowrap text-center leading-tight"
                              style={previewTextStyle(0.68)}
                            >
                              {DEMO_SUBTITLE_TEXT}
                            </span>
                          </div>
                        </div>
                        <div className="flex flex-col gap-1">
                          <span className="text-[11px] text-muted-foreground">9:16 竖屏预览</span>
                          <div className="relative h-48 w-27 overflow-hidden rounded-lg border bg-gradient-to-br from-slate-800 via-slate-700 to-indigo-900">
                            <span
                              className="pointer-events-none absolute max-w-[92%] text-center leading-tight"
                              style={previewTextStyle(0.55)}
                            >
                              {DEMO_SUBTITLE_TEXT}
                            </span>
                          </div>
                        </div>
                      </div>
                    )
                  })()}
                </div>
              </div>

              <div className="flex flex-col gap-1.5">
                <Label htmlFor="task-brief">创作要求 *</Label>
                <Textarea
                  id="task-brief"
                  value={brief}
                  onChange={(event) => setBrief(event.target.value)}
                  placeholder={modeMeta.briefPlaceholder}
                  className="min-h-20"
                />
                <p className="text-xs text-muted-foreground">
                  提示词留空时，视频模型将直接使用创作要求作为最终提示词。
                </p>
              </div>

              <div className="flex flex-col gap-1.5">
                <div className="flex items-center justify-between gap-2">
                  <Label htmlFor="task-prompt">提示词（选填）</Label>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    disabled={!brief.trim() || generatingPrompt}
                    onClick={handleGeneratePrompt}
                  >
                    <SparklesIcon />
                    {generatingPrompt ? '生成中…' : 'AI 生成'}
                  </Button>
                </div>
                <Textarea
                  id="task-prompt"
                  value={prompt}
                  onChange={(event) => setPrompt(event.target.value)}
                  placeholder="可手动填写，也可基于创作要求、所选模式与参考素材自动生成"
                  className="min-h-20"
                />
              </div>

              {createTask.isError && (
                <p className="text-sm text-red-600">{errorMessage(createTask.error)}</p>
              )}
              <div className="flex items-center gap-2">
                <Button
                  type="button"
                  variant="ghost"
                  onClick={() => navigate(projectId ? `/projects/${projectId}` : '/')}
                >
                  取消
                </Button>
                <Button type="submit" disabled={!canSubmit}>
                  {createTask.isPending ? '创建中…' : '创建任务'}
                </Button>
                {missingRequiredMedia && (
                  <span className="text-xs text-amber-600">请先选择源视频</span>
                )}
                {!missingRequiredMedia && missingRequiredImage && (
                  <span className="text-xs text-amber-600">请先选择目标人物参考图</span>
                )}
              </div>
            </form>
          </CardContent>
        </Card>

      <ReferenceImagePickerDialog
        open={pickerOpen}
        onOpenChange={setPickerOpen}
        characters={characters ?? []}
        selected={imageIds}
        maxImages={modeMeta.maxImages}
        onConfirm={(ids) => {
          setImageIds(ids.slice(0, modeMeta.maxImages))
          setPickerOpen(false)
        }}
      />
      <ReferenceMediaPickerDialog
        open={mediaPickerOpen}
        onOpenChange={setMediaPickerOpen}
        assets={allowedMediaAssets}
        selected={mediaId || null}
        onConfirm={(id) => {
          setMediaId(id ?? '')
          setMediaPickerOpen(false)
        }}
      />
      <Dialog open={previewImage !== null} onOpenChange={(open) => !open && setPreviewImage(null)}>
        <DialogContent className="max-w-3xl p-3">
          <DialogHeader>
            <DialogTitle>{previewImage?.alt ?? '图片预览'}</DialogTitle>
          </DialogHeader>
          {previewImage && (
            <div className="flex max-h-[75vh] items-center justify-center overflow-hidden rounded-lg bg-black/5">
              <img
                src={previewImage.src}
                alt={previewImage.alt}
                className="max-h-[75vh] w-auto object-contain"
              />
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  )
}

/**
 * 参考图选择弹窗：按图片素材层级钻取多选（角色 → 分组 → 图片）。
 * 弹窗内为草稿状态，点击「确认」后才写回表单。
 */
function ReferenceImagePickerDialog({
  open,
  onOpenChange,
  characters,
  selected,
  maxImages = MAX_REFERENCE_IMAGES,
  onConfirm,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  characters: Character[]
  selected: string[]
  maxImages?: number
  onConfirm: (imageIds: string[]) => void
}) {
  const [draftImageIds, setDraftImageIds] = useState<string[]>(selected)
  const [characterId, setCharacterId] = useState<string | null>(null)
  // null = 显示分组列表；'ungrouped' 或分组 id = 显示该分组图片
  const [groupId, setGroupId] = useState<string | null>(null)
  const [wasOpen, setWasOpen] = useState(open)

  // 打开弹窗时同步当前已选，并回到角色层（render 阶段重置，避免 effect）
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) {
      setDraftImageIds(selected)
      setCharacterId(null)
      setGroupId(null)
    }
  }

  const candidates = characters.filter((character) => character.images.length > 0)
  const selChar = candidates.find((character) => character.id === characterId) ?? null

  // 分组入口（含未分组），与图片素材页一致：未分组固定首位
  const groupEntries: { key: string; name: string; images: CharacterImage[] }[] = []
  if (selChar) {
    const ungrouped = selChar.images.filter((image) => !image.group_id)
    if (ungrouped.length) groupEntries.push({ key: 'ungrouped', name: '未分组', images: ungrouped })
    for (const group of selChar.groups) {
      const images = selChar.images.filter((image) => image.group_id === group.id)
      if (images.length) groupEntries.push({ key: group.id, name: group.name, images })
    }
  }

  const pickCharacter = (character: Character) => {
    setCharacterId(character.id)
    // 角色没有分组时直接进入图片层
    setGroupId(character.groups.length === 0 ? 'ungrouped' : null)
  }

  const toggle = (id: string) =>
    setDraftImageIds((prev) => toggleId(prev, id, maxImages))

  const currentImages = selChar && groupId
    ? selChar.images.filter((image) =>
        groupId === 'ungrouped' ? !image.group_id : image.group_id === groupId,
      )
    : []

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>选择参考图</DialogTitle>
          <DialogDescription>
            按角色 → 分组 → 图片层级钻取多选，最多 {MAX_REFERENCE_IMAGES} 张，确认后生效。已选{' '}
            {draftImageIds.length}/{MAX_REFERENCE_IMAGES}
          </DialogDescription>
        </DialogHeader>

        <div className="flex flex-col gap-2">
          <div className="flex items-center gap-1 text-xs">
            <button
              type="button"
              onClick={() => {
                setCharacterId(null)
                setGroupId(null)
              }}
              className={cn(
                'transition-colors',
                selChar ? 'text-indigo-600 hover:underline' : 'font-medium text-foreground',
              )}
            >
              全部角色
            </button>
            {selChar && (
              <>
                <span className="text-slate-300">/</span>
                <button
                  type="button"
                  onClick={() => setGroupId(null)}
                  className={cn(
                    'transition-colors',
                    groupId ? 'text-indigo-600 hover:underline' : 'font-medium text-foreground',
                  )}
                >
                  {selChar.name}
                </button>
              </>
            )}
            {selChar && groupId && (
              <>
                <span className="text-slate-300">/</span>
                <span className="font-medium text-foreground">
                  {groupEntries.find((entry) => entry.key === groupId)?.name ?? '未分组'}
                </span>
              </>
            )}
          </div>

          <div className="max-h-[50vh] overflow-y-auto">
            {!selChar && (
              <div className="grid grid-cols-2 gap-2">
                {candidates.map((character) => (
                  <PickTile
                    key={character.id}
                    name={character.name}
                    count={character.images.length}
                    thumb={character.images.find((img) => img.is_primary) ?? character.images[0]}
                    archived={character.status === 'archived'}
                    onClick={() => pickCharacter(character)}
                  />
                ))}
              </div>
            )}

            {selChar && !groupId && (
              <div className="grid grid-cols-2 gap-2">
                {groupEntries.map((entry) => (
                  <PickTile
                    key={entry.key}
                    name={entry.name}
                    count={entry.images.length}
                    thumb={entry.images[0]}
                    onClick={() => setGroupId(entry.key)}
                  />
                ))}
              </div>
            )}

            {selChar && groupId && (
              <div className="grid grid-cols-4 gap-2">
                {currentImages.map((image) => (
                  <button
                    key={image.id}
                    type="button"
                    title={image.is_primary ? '主图' : undefined}
                    onClick={() => toggle(image.id)}
                    className={cn(
                      'relative aspect-square overflow-hidden rounded-md border-2 transition-colors',
                      draftImageIds.includes(image.id)
                        ? 'border-primary'
                        : 'border-transparent hover:border-slate-300',
                    )}
                  >
                    <img
                      src={api.assetContentUrl(image.asset_id)}
                      alt={selChar.name}
                      loading="lazy"
                      className="h-full w-full object-cover"
                    />
                    {draftImageIds.includes(image.id) && (
                      <CheckIcon className="absolute right-1 top-1 size-4 rounded-full bg-primary p-0.5 text-primary-foreground" />
                    )}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button onClick={() => onConfirm(draftImageIds)}>
            确认{draftImageIds.length > 0 ? `（${draftImageIds.length} 张）` : ''}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/**
 * 参考媒体选择弹窗：从媒体库音频/视频中单选一个，确认后写回表单。
 */
function ReferenceMediaPickerDialog({
  open,
  onOpenChange,
  assets,
  selected,
  onConfirm,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  assets: Asset[]
  selected: string | null
  onConfirm: (assetId: string | null) => void
}) {
  const [draftMediaId, setDraftMediaId] = useState<string | null>(selected)
  const [wasOpen, setWasOpen] = useState(open)

  // 打开弹窗时同步当前已选（render 阶段重置，避免 effect）
  if (open !== wasOpen) {
    setWasOpen(open)
    if (open) setDraftMediaId(selected)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>选择参考媒体</DialogTitle>
          <DialogDescription>
            从媒体库中选择一段音频或视频作为参考，只能单选一个。
          </DialogDescription>
        </DialogHeader>
        {assets.length === 0 ? (
          <p className="rounded-lg border border-dashed px-3 py-4 text-center text-xs text-muted-foreground">
            媒体库暂无音频或视频素材，请先到「媒体库」上传后再选择。
          </p>
        ) : (
          <ul className="max-h-[50vh] space-y-1 overflow-y-auto">
            {assets.map((asset) => (
              <li key={asset.id}>
                <button
                  type="button"
                  onClick={() =>
                    setDraftMediaId((prev) => (prev === asset.id ? null : asset.id))
                  }
                  className={cn(
                    'flex w-full items-center gap-2 rounded-lg border px-2.5 py-1.5 text-left text-sm transition-colors',
                    draftMediaId === asset.id
                      ? 'border-primary bg-indigo-50'
                      : 'hover:bg-slate-50',
                  )}
                >
                  <span
                    className={cn(
                      'flex size-4 shrink-0 items-center justify-center rounded-full border',
                      draftMediaId === asset.id ? 'border-primary' : 'border-slate-300',
                    )}
                  >
                    {draftMediaId === asset.id && (
                      <span className="size-2 rounded-full bg-primary" />
                    )}
                  </span>
                  <Badge variant="secondary">
                    {asset.kind === 'audio' ? '音频' : '视频'}
                  </Badge>
                  <span className="min-w-0 flex-1 truncate">{asset.original_name}</span>
                  {asset.media_info?.duration_ms != null && (
                    <span className="shrink-0 text-xs text-muted-foreground">
                      {formatDuration(asset.media_info.duration_ms)}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            取消
          </Button>
          <Button onClick={() => onConfirm(draftMediaId)}>
            确认{draftMediaId ? '（1 个）' : ''}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/** 角色/分组层级磁贴：缩略图 + 名称 + 数量 */
function PickTile({
  name,
  count,
  thumb,
  archived,
  onClick,
}: {
  name: string
  count: number
  thumb: CharacterImage | undefined
  archived?: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex items-center gap-2.5 rounded-lg border p-2 text-left transition-colors hover:border-primary"
    >
      {thumb ? (
        <img
          src={api.assetContentUrl(thumb.asset_id)}
          alt={name}
          className="size-12 shrink-0 rounded-md object-cover"
        />
      ) : (
        <div className="flex size-12 shrink-0 items-center justify-center rounded-md bg-slate-100 text-slate-300">
          <ImageIcon className="size-5" />
        </div>
      )}
      <span className="min-w-0">
        <span className="flex items-center gap-1.5 truncate text-sm font-medium">
          {name}
          {archived && <Badge variant="secondary">已归档</Badge>}
        </span>
        <span className="text-xs text-muted-foreground">{count} 张</span>
      </span>
    </button>
  )
}