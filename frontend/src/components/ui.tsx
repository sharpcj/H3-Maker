import type { ReactNode } from 'react'
import type { JobStatus } from '@/api/types'

// M0 最小 UI 组件集；shadcn/ui 在后续里程碑按技术方案引入并替换。

export function Button({
  children,
  onClick,
  disabled,
  variant = 'primary',
  type = 'button',
}: {
  children: ReactNode
  onClick?: () => void
  disabled?: boolean
  variant?: 'primary' | 'ghost' | 'danger'
  type?: 'button' | 'submit'
}) {
  const styles = {
    primary: 'bg-blue-600 text-white hover:bg-blue-700 disabled:bg-blue-300',
    ghost: 'bg-white text-slate-700 border border-slate-300 hover:bg-slate-100 disabled:opacity-50',
    danger: 'bg-red-600 text-white hover:bg-red-700 disabled:bg-red-300',
  }
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled}
      className={`rounded-md px-3 py-1.5 text-sm font-medium transition-colors disabled:cursor-not-allowed ${styles[variant]}`}
    >
      {children}
    </button>
  )
}

export function Input({
  value,
  onChange,
  placeholder,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
}) {
  return (
    <input
      value={value}
      onChange={(event) => onChange(event.target.value)}
      placeholder={placeholder}
      className="w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm outline-none focus:border-blue-500 focus:ring-2 focus:ring-blue-200"
    />
  )
}

export function Card({ children, title }: { children: ReactNode; title?: string }) {
  return (
    <section className="rounded-lg border border-slate-200 bg-white shadow-sm">
      {title && <h2 className="border-b border-slate-200 px-4 py-2.5 text-sm font-semibold">{title}</h2>}
      <div className="p-4">{children}</div>
    </section>
  )
}

const STATUS_STYLES: Record<JobStatus, { label: string; className: string }> = {
  queued: { label: '排队中', className: 'bg-slate-100 text-slate-700' },
  running: { label: '运行中', className: 'bg-blue-100 text-blue-800' },
  waiting_external: { label: '等待外部服务', className: 'bg-amber-100 text-amber-800' },
  succeeded: { label: '成功', className: 'bg-green-100 text-green-800' },
  failed: { label: '失败', className: 'bg-red-100 text-red-800' },
  cancelled: { label: '已取消', className: 'bg-slate-200 text-slate-600' },
  needs_attention: { label: '需人工核实', className: 'bg-orange-100 text-orange-800' },
}

export function StatusBadge({ status }: { status: JobStatus }) {
  const meta = STATUS_STYLES[status] ?? { label: status, className: 'bg-slate-100 text-slate-700' }
  return (
    <span className={`inline-block rounded-full px-2 py-0.5 text-xs font-medium ${meta.className}`}>
      {meta.label}
      {status === 'running' && <span className="ml-1 animate-pulse">●</span>}
    </span>
  )
}

export function EmptyState({ children }: { children: ReactNode }) {
  return <p className="py-8 text-center text-sm text-slate-400">{children}</p>
}
