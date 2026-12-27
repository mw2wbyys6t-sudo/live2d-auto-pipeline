import Link from 'next/link';
import { useRouter } from 'next/router';
import { APP_NAME, APP_VERSION } from '../lib/brand';
import { Boxes, FolderOpen, Home, LayoutDashboard, ListTodo, Mic, PawPrint, Settings } from 'lucide-react';

interface NavItem {
  href: string;
  label: string;
  icon: typeof LayoutDashboard;
  match?: (pathname: string) => boolean;
}

const NAV_ITEMS: NavItem[] = [
  { href: '/', label: '首页', icon: Home },
  { href: '/characters', label: '我的项目', icon: FolderOpen, match: (p) => p === '/characters' || p.startsWith('/characters/') },
  { href: '/studio', label: '工作区', icon: LayoutDashboard, match: (p) => ['/studio', '/generate', '/layers', '/live2d', '/preview', '/export'].includes(p) },
  { href: '/pet', label: '桌宠', icon: PawPrint },
  { href: '/voice', label: '语音', icon: Mic },
  { href: '/resources', label: '资源中心', icon: Boxes, match: (p) => p === '/resources' || p === '/models' },
  { href: '/tasks', label: '任务中心', icon: ListTodo },
  { href: '/production', label: '批量生产', icon: Boxes },
  { href: '/settings', label: '设置', icon: Settings, match: (p) => p === '/settings' || p === '/health' },
];

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export default function Sidebar({ open, onClose }: SidebarProps) {
  const router = useRouter();

  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-[#241634]/25 backdrop-blur-sm lg:hidden"
          onClick={onClose}
          aria-hidden="true"
        />
      )}
      <aside
        className={`fixed left-0 top-0 z-40 h-full w-64 transform border-r border-black/[0.07] bg-ink-850/95 transition-transform duration-300 lg:static lg:z-auto lg:translate-x-0 ${
          open ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        <div className="flex h-full flex-col">
          <div className="border-b border-black/[0.07] p-5">
            <Link href="/" className="group flex items-center gap-3">
              {/* 与工作台顶栏同一枚应用图标，避免两套视觉符号 */}
              <img
                src="/app-icon.png"
                alt={`${APP_NAME} 图标`}
                width={40}
                height={40}
                className="h-10 w-10 shrink-0 rounded-[11px] bg-white object-contain p-[2px] ring-1 ring-black/10 shadow-md shadow-black/10 transition-transform group-hover:scale-105"
              />
              <div>
                <h1 className="text-sm font-semibold leading-tight tracking-wide text-haze-100">{APP_NAME}</h1>
                <p className="text-[10px] tracking-wider text-haze-500">中文角色工作台</p>
              </div>
            </Link>
          </div>

          <nav aria-label="全局导航" className="flex-1 space-y-1 overflow-y-auto p-3">
            {NAV_ITEMS.map((item) => {
              const active = item.match ? item.match(router.pathname) : router.pathname === item.href;
              const Icon = item.icon;
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? 'page' : undefined}
                  onClick={onClose}
                  className={`flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-colors ${
                    active
                      ? 'ring-gradient bg-sakura-500/[0.08] text-sakura-600'
                      : 'text-haze-400 hover:bg-black/[0.04] hover:text-haze-100'
                  }`}
                >
                  <Icon className={`h-4 w-4 ${active ? 'text-sakura-600' : 'text-haze-500'}`} />
                  <span>{item.label}</span>
                  {active && (
                    <span className="ml-auto h-1.5 w-1.5 rounded-full bg-gradient-to-br from-sakura-400 to-iris-500" />
                  )}
                </Link>
              );
            })}
          </nav>

          <div className="border-t border-black/[0.07] p-4">
            <p className="text-center text-[10px] text-haze-600">v{APP_VERSION} · Made with ♥</p>
          </div>
        </div>
      </aside>
    </>
  );
}
