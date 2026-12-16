import { NavLink, Outlet } from 'react-router-dom'
import {
  ClapperboardIcon,
  FilmIcon,
  FolderKanbanIcon,
  ListChecksIcon,
  SettingsIcon,
  UsersRoundIcon,
} from 'lucide-react'

import { useHealth } from '@/api/hooks'
import { cn } from '@/lib/utils'

const NAV_SECTIONS = [
  {
    label: '工作区',
    items: [
      { to: '/', label: '项目', icon: FolderKanbanIcon, end: true },
      { to: '/characters', label: '角色资产', icon: UsersRoundIcon },
      { to: '/assets', label: '媒体素材', icon: FilmIcon },
    ],
  },
  {
    label: '系统',
    items: [
      { to: '/jobs', label: '任务中心', icon: ListChecksIcon },
      { to: '/settings', label: '设置', icon: SettingsIcon },
    ],
  },
]

function navItemClass({ isActive }: { isActive: boolean }) {
  return cn(
    'flex items-center gap-3 rounded-lg px-3.5 py-2.5 text-[15px] font-medium transition-colors',
    isActive
      ? 'bg-indigo-50 text-indigo-700'
      : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900',
  )
}

function NavIcon({ icon: Icon, isActive }: { icon: typeof FolderKanbanIcon; isActive: boolean }) {
  return <Icon className={cn('size-[18px] shrink-0', isActive ? 'text-indigo-600' : 'text-slate-400')} />
}

function HealthIndicator() {
  const { data: health } = useHealth()
  const ok = health?.status === 'ok'
  return (
    <div className="flex items-center gap-2 rounded-lg bg-slate-50 px-3 py-2.5 text-xs text-slate-500">
      <span
        className={cn(
          'size-2 shrink-0 rounded-full',
          health ? (ok ? 'bg-emerald-500' : 'bg-red-500') : 'animate-pulse bg-slate-300',
        )}
      />
      <span className="truncate">
        {health ? (ok ? '服务正常' : '服务异常') : '连接中…'}
      </span>
      {health && <span className="ml-auto shrink-0 text-slate-400">v{health.version}</span>}
    </div>
  )
}

function Logo() {
  return (
    <div className="flex items-center gap-2.5">
      <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500 to-violet-600 text-white shadow-sm">
        <ClapperboardIcon className="size-5" />
      </span>
      <span className="min-w-0">
        <span className="block truncate text-[15px] font-bold leading-tight">H3 Maker</span>
        <span className="block truncate text-[11px] text-slate-400">AI 视频创作工坊</span>
      </span>
    </div>
  )
}

export function AppLayout() {
  return (
    <div className="flex min-h-screen bg-background">
      {/* 桌面端：左侧固定导航 */}
      <aside className="sticky top-0 hidden h-screen w-56 shrink-0 flex-col gap-6 border-r bg-white px-4 py-5 md:flex lg:w-64 xl:w-64">
        <Logo />
        <nav className="flex flex-1 flex-col gap-5">
          {NAV_SECTIONS.map((section) => (
            <div key={section.label}>
              <p className="mb-1.5 px-3.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                {section.label}
              </p>
              <div className="flex flex-col gap-0.5">
                {section.items.map((item) => (
                  <NavLink key={item.to} to={item.to} end={item.end} className={navItemClass}>
                    {({ isActive }) => (
                      <>
                        <NavIcon icon={item.icon} isActive={isActive} />
                        {item.label}
                      </>
                    )}
                  </NavLink>
                ))}
              </div>
            </div>
          ))}
        </nav>
        <HealthIndicator />
      </aside>

      {/* 移动端：顶部导航 */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-40 border-b bg-white/90 backdrop-blur md:hidden">
          <div className="flex items-center gap-3 px-4 py-3">
            <Logo />
          </div>
          <nav className="flex gap-1 overflow-x-auto px-3 pb-2">
            {NAV_SECTIONS.flatMap((section) => section.items).map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    'flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-sm font-medium',
                    isActive ? 'bg-indigo-600 text-white' : 'text-slate-600 hover:bg-slate-100',
                  )
                }
              >
                <item.icon className="size-4" />
                {item.label}
              </NavLink>
            ))}
          </nav>
        </header>

        {/* 右侧内容：全宽自适应 */}
        <main className="min-w-0 flex-1 px-4 py-6 sm:px-6 md:px-8 lg:px-10 lg:py-8">
          <Outlet />
        </main>
      </div>
    </div>
  )
}