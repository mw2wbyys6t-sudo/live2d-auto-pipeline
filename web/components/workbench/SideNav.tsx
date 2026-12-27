import Link from 'next/link';
import { FolderOpen, LayoutDashboard, ListChecks, Mic, Monitor, Package, Palette, Settings } from 'lucide-react';

const NAV_ITEMS = [
  { href: '/', label: '首页', icon: LayoutDashboard },
  { href: '/characters', label: '我的项目', icon: FolderOpen },
  { href: '/studio', label: '工作区', icon: Palette },
  { href: '/pet', label: '桌宠', icon: Monitor },
  { href: '/voice', label: '语音', icon: Mic },
  { href: '/resources', label: '资源中心', icon: Package },
  { href: '/tasks', label: '任务中心', icon: ListChecks },
  { href: '/production', label: '批量生产', icon: Package },
];

/**
 * 左侧导航（草稿 s03–s07 第 1 列）：门户内真实存在的 8 个页面，
 * 路由沿用 Workbench 旧版全局导航行，高亮当前「工作区」。
 */
export default function SideNav({ className = '', compact = false }: { className?: string; compact?: boolean }) {
  return (
    <nav
      aria-label="全局导航" data-studio-nav=""
      className={`${compact ? '' : 'hidden lg:flex '}flex-col overflow-y-auto border-r border-black/[0.08] bg-ink-900/60 py-2 text-xs ${className}`}
    >
      <div className="flex min-h-0 flex-1 flex-col gap-0.5 px-1.5">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = item.href === '/studio';
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? 'page' : undefined}
              className={`flex shrink-0 items-center gap-2 rounded-lg px-2.5 py-1.5 transition-colors ${
                active ? 'bg-mint-500/10 font-medium text-mint-600' : 'text-haze-500 hover:bg-black/[0.04] hover:text-haze-200'
              }`}
            >
              <Icon className="h-3.5 w-3.5 shrink-0" />
              {item.label}
            </Link>
          );
        })}
      </div>
      <div className="mt-1 border-t border-black/[0.07] px-1.5 pt-1.5">
        <Link href="/settings" className="flex items-center gap-2 rounded-lg px-2.5 py-1.5 text-haze-500 transition-colors hover:bg-black/[0.04] hover:text-haze-200">
          <Settings className="h-3.5 w-3.5 shrink-0" />
          设置
        </Link>
      </div>
    </nav>
  );
}
