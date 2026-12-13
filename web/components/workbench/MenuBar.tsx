import { useState } from 'react';
import Link from 'next/link';
import { useWorkbench } from '../../lib/workbench-context';
import { APP_NAME, APP_VERSION } from '../../lib/brand';
import { WORKSPACE_MODES, type WorkspaceMode } from './StageBar';

export type ViewMode = 'pro' | 'ai';

interface MenuDef {
  label: string;
  items: { label: string; onClick?: () => void; href?: string; disabled?: boolean; title?: string }[];
}

interface MenuBarProps {
  viewMode: ViewMode;
  onViewModeChange: (next: ViewMode) => void;
  onOpenExport: () => void;
  onOpenRail: () => void;
  onSwitchMode: (mode: WorkspaceMode) => void;
}

/**
 * 菜单栏（草稿 s03–s07 第 1 行 30px）：品牌 + 文件/编辑/视图/图层/建模/动画/调试/帮助。
 * 只列真实存在的动作；未实现项置灰并写明原因，不虚构功能。
 */
export default function MenuBar({ viewMode, onViewModeChange, onOpenExport, onOpenRail, onSwitchMode }: MenuBarProps) {
  const { startNew } = useWorkbench();
  const [open, setOpen] = useState<string | null>(null);

  const modeItems = WORKSPACE_MODES.map((item) => ({
    label: `切换到「${item.label}」`,
    onClick: () => onSwitchMode(item.id),
  }));

  const menus: MenuDef[] = [
    {
      label: '文件',
      items: [
        { label: '新建作品', onClick: () => startNew() },
        { label: '打开作品库', onClick: onOpenRail },
        { label: '打开导出对话框…', onClick: onOpenExport },
      ],
    },
    {
      label: '编辑',
      items: [
        { label: '撤销', disabled: true, title: '未实现：画布操作历史未接入' },
        { label: '重做', disabled: true, title: '未实现：画布操作历史未接入' },
      ],
    },
    {
      label: '视图',
      items: [
        ...modeItems,
        { label: '专业模式', onClick: () => onViewModeChange('pro') },
        { label: 'AI 引导模式', onClick: () => onViewModeChange('ai') },
      ],
    },
    {
      label: '图层',
      items: [
        { label: '重新分层（去右 dock 执行）', onClick: () => onSwitchMode('layers'), title: '切换到图层模式，自动分层在右侧「自动分层」分组里运行' },
      ],
    },
    { label: '建模', items: [{ label: '自动绑定（打开导出构建）', onClick: () => { onSwitchMode('modeling'); onOpenExport(); } }] },
    { label: '动画', items: modeItems.slice(3) },
    { label: '调试', items: modeItems.slice(4) },
    {
      label: '帮助',
      items: [
        { label: '环境自检', href: '/health' },
        { label: '返回门户首页', href: '/' },
        { label: '设置（引擎 / Key）', href: '/settings' },
      ],
    },
  ];

  const runItem = (item: MenuDef['items'][number]) => {
    if (item.disabled || item.href) return;
    item.onClick?.();
    setOpen(null);
  };

  return (
    <header
      onMouseLeave={() => setOpen(null)}
      className="col-span-full z-30 flex h-full items-center gap-0.5 overflow-x-auto border-b border-black/[0.08] bg-ink-900/85 px-2 text-xs text-haze-400 backdrop-blur"
    >
      <Link href="/" className="mr-1 flex shrink-0 items-center gap-1.5 text-haze-200" title="返回启动页">
        <img src="/app-icon.png" alt="" width={16} height={16} className="h-4 w-4 rounded-[4px] bg-white object-contain p-px ring-1 ring-black/10" />
        <span className="whitespace-nowrap text-[11px] font-semibold tracking-wide">{APP_NAME}</span>
      </Link>
      {menus.map((menu) => (
        <div key={menu.label} className="relative shrink-0" onMouseEnter={() => setOpen(menu.label)} onMouseLeave={() => setOpen(null)}>
          <button
            onClick={() => setOpen(open === menu.label ? null : menu.label)}
            aria-haspopup="menu"
            aria-expanded={open === menu.label}
            className={`rounded-md px-2 py-1 transition-colors ${open === menu.label ? 'bg-black/[0.06] text-haze-100' : 'hover:bg-black/[0.04] hover:text-haze-200'}`}
          >
            {menu.label}
          </button>
          {open === menu.label && (
            <div role="menu" className="absolute left-0 top-full z-40 min-w-[190px] rounded-xl border border-black/10 bg-ink-900/95 p-1 shadow-2xl shadow-black/25 backdrop-blur">
              {menu.items.map((item) =>
                item.href ? (
                  <Link key={item.label} href={item.href} role="menuitem" onClick={() => setOpen(null)} className="block rounded-lg px-2.5 py-1.5 text-[11px] text-haze-300 hover:bg-black/[0.05] hover:text-haze-100">
                    {item.label}
                  </Link>
                ) : (
                  <button
                    key={item.label}
                    role="menuitem"
                    onClick={() => runItem(item)}
                    disabled={item.disabled}
                    title={item.title || (item.disabled ? '未实现：该功能尚未接入' : undefined)}
                    className="block w-full rounded-lg px-2.5 py-1.5 text-left text-[11px] text-haze-300 transition-colors hover:bg-black/[0.05] hover:text-haze-100 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    {item.label}
                  </button>
                ),
              )}
            </div>
          )}
        </div>
      ))}
      <span className="flex-1" />
      <Link href="/tasks" className="chip shrink-0 px-2 py-0.5 text-[10px]" title="查看后台任务（草稿的「任务 N」计数无真实数据源，此处链到任务中心）">
        任务中心
      </Link>
      <div className="ml-1 flex shrink-0 overflow-hidden rounded-lg border border-black/10 text-[10px]">
        <button
          onClick={() => onViewModeChange('pro')}
          className={`px-2 py-0.5 ${viewMode === 'pro' ? 'bg-mint-500/15 text-mint-600' : 'text-haze-500 hover:text-haze-200'}`}
          aria-pressed={viewMode === 'pro'}
        >
          专业
        </button>
        <button
          onClick={() => onViewModeChange('ai')}
          className={`border-l border-black/10 px-2 py-0.5 ${viewMode === 'ai' ? 'bg-iris-500/15 text-iris-600' : 'text-haze-500 hover:text-haze-200'}`}
          aria-pressed={viewMode === 'ai'}
        >
          AI 引导
        </button>
      </div>
      <span className="ml-1.5 hidden shrink-0 tabular-nums text-[10px] text-haze-600 sm:inline">v{APP_VERSION}</span>
    </header>
  );
}
