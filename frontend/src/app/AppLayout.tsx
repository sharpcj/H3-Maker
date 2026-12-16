import { NavLink, Outlet } from 'react-router-dom'
import { useHealth } from '@/api/hooks'

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded-md px-3 py-1.5 text-sm font-medium transition-colors ${
    isActive ? 'bg-blue-600 text-white' : 'text-slate-600 hover:bg-slate-200'
  }`

export function AppLayout() {
  const { data: health } = useHealth()

  return (
    <div className="min-h-screen">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-5xl items-center gap-6 px-4 py-3">
          <span className="text-base font-bold text-slate-900">H3 Maker</span>
          <nav className="flex gap-1">
            <NavLink to="/" end className={navLinkClass}>
              项目
            </NavLink>
            <NavLink to="/characters" className={navLinkClass}>
              角色资产
            </NavLink>
            <NavLink to="/assets" className={navLinkClass}>
              媒体素材
            </NavLink>
            <NavLink to="/jobs" className={navLinkClass}>
              任务中心
            </NavLink>
            <NavLink to="/settings" className={navLinkClass}>
              设置
            </NavLink>
          </nav>
          <span className="ml-auto text-xs text-slate-400">
            {health
              ? `v${health.version} · ${health.status === 'ok' ? '服务正常' : '服务异常'}`
              : '连接中…'}
          </span>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
