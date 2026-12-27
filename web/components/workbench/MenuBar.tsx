import { useState } from 'react';
import Link from 'next/link';
import { useWorkbench } from '../../lib/workbench-context';
import { APP_NAME, APP_VERSION } from '../../lib/brand';
import { WORKSPACE_MODES, type WorkspaceMode } from './StageBar';

export type ViewMode = 'pro' | 'ai';

interface MenuItem {
  label: string;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  title?: string;
  shortcut?: string;
}

interface MenuDef {
  label: string;
  items: MenuItem[];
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
 * 每一项都必须能真正执行：撤销/重做走图层编辑历史，保存走 /api/layers 落盘，
 * 帮助进 /help 帮助中心。确实不可用的项才置灰，并在 title 里写明原因。
 */
export default function MenuBar({ viewMode, onViewModeChange, onOpenExport, onOpenRail, onSwitchMode }: MenuBarProps) {
  const { startNew, undo, redo, canUndo, canRedo, saveLayers, layers, layersLoading, layerSaveState, selectedLayerId, moveLayer, current } =
    useWorkbench();
  const [open, setOpen] = useState<string | null>(null);

  const modeItems = WORKSPACE_MODES.map((item) => ({
    label: `切换到「${item.label}」`,
    onClick: () => onSwitchMode(item.id),
    title: item.hint,
  }));

  const selectedIndex = layers.findIndex((layer) => layer.id === selectedLayerId);
  // 图层列表按「顶层在上」展示，数组本身是自底向上，因此上移对应数组索引 +1。
  const canMoveUp = selectedIndex >= 0 && selectedIndex < layers.length - 1;
  const canMoveDown = selectedIndex > 0;
  const moveSelected = (delta: 1 | -1) => {
    if (selectedIndex < 0) return;
    const target = layers[selectedIndex + delta];
    if (target) moveLayer(layers[selectedIndex].id, target.id);
  };

  const saveDisabled = !current?.layersDir || layersLoading || layerSaveState.busy;

  const menus: MenuDef[] = [
    {
      label: '文件',
      items: [
        { label: '新建作品', onClick: () => startNew() },
        { label: '打开作品库', onClick: onOpenRail },
        { label: '打开角色库', href: '/characters' },
        { label: '打开资源中心', href: '/resources' },
        { label: '打开任务中心', href: '/tasks' },
        { label: '打开批量生产工作台', href: '/production' },
        { label: '打开导出对话框…', onClick: onOpenExport },
      ],
    },
    {
      label: '编辑',
      items: [
        {
          label: '撤销图层改动',
          onClick: undo,
          disabled: !canUndo,
          shortcut: 'Ctrl+Z',
          title: canUndo ? '撤销上一步图层顺序、显隐或透明度改动' : '没有可撤销的图层改动',
        },
        {
          label: '重做图层改动',
          onClick: redo,
          disabled: !canRedo,
          shortcut: 'Ctrl+Shift+Z',
          title: canRedo ? '重做被撤销的图层改动' : '没有可重做的图层改动',
        },
        {
          label: '保存图层顺序与显隐',
          onClick: () => void saveLayers(),
          disabled: saveDisabled,
          shortcut: 'Ctrl+S',
          title: saveDisabled
            ? layersLoading
              ? '图层仍在读取中'
              : '当前作品没有分层目录，或正在保存'
            : '把顺序、显隐与透明度写入分层目录的 sidecar 文件',
        },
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
        { label: '切换到图层工作区', onClick: () => onSwitchMode('layers'), title: '查看分层结果并做顺序、显隐调整' },
        {
          label: '上移选中图层',
          onClick: () => moveSelected(1),
          disabled: !canMoveUp,
          title: selectedIndex < 0 ? '先在图层列表里选中一个图层' : '把选中图层向顶层移动一层',
        },
        {
          label: '下移选中图层',
          onClick: () => moveSelected(-1),
          disabled: !canMoveDown,
          title: selectedIndex < 0 ? '先在图层列表里选中一个图层' : '把选中图层向底层移动一层',
        },
        {
          label: '保存图层改动',
          onClick: () => void saveLayers(),
          disabled: saveDisabled,
          shortcut: 'Ctrl+S',
          title: saveDisabled ? '当前没有可保存的分层目录' : '写入分层 sidecar',
        },
      ],
    },
    {
      label: '建模',
      items: [
        { label: '打开建模工作区', onClick: () => onSwitchMode('modeling'), title: '自动绑定管线与模型预览入口' },
        { label: '构建并导出模型…', onClick: onOpenExport, title: '打开导出对话框，构建 Live2D 包或 PSD' },
        { label: '打开 Live2D 预览', href: '/live2d', title: '在独立预览页加载已导出的模型' },
      ],
    },
    {
      label: '动画',
      items: [
        { label: '打开动画工作区', onClick: () => onSwitchMode('animation'), title: '模式内提供动作与表情播放' },
        { label: '打开 Live2D 预览', href: '/live2d', title: '在独立预览页播放已导出的动作' },
      ],
    },
    {
      label: '调试',
      items: [
        { label: '打开调试工作区', onClick: () => onSwitchMode('debug'), title: '参数驱动与运行时信息' },
        { label: '环境自检', href: '/health', title: '检查解释器、目录、写入权限与组件可用性' },
        { label: '打开帮助中心 · 故障排查', href: '/help#troubleshooting', title: '按现象查原因与处理方式' },
      ],
    },
    {
      label: '帮助',
      items: [
        { label: '帮助中心', href: '/help', shortcut: 'F1' },
        { label: '快捷键一览', href: '/help#shortcuts' },
        { label: '邮件反馈…', href: '/help#feedback' },
        { label: '环境自检', href: '/health' },
        { label: '设置（引擎 / Key）', href: '/settings' },
        { label: '关于与版本', href: '/help#about' },
        { label: '返回门户首页', href: '/' },
      ],
    },
  ];

  const runItem = (item: MenuItem) => {
    if (item.disabled || item.href) return;
    item.onClick?.();
    setOpen(null);
  };

  return (
    <header
      onMouseLeave={() => setOpen(null)}
      className="col-span-full z-30 flex h-full items-center gap-0.5 overflow-visible border-b border-black/[0.08] bg-ink-900/85 px-2 text-xs text-haze-400 backdrop-blur"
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
            <div role="menu" className="absolute left-0 top-full z-40 min-w-[210px] rounded-xl border border-black/10 bg-white p-1 shadow-2xl shadow-black/20">
              {menu.items.map((item) =>
                item.href ? (
                  <Link key={item.label} href={item.href} role="menuitem" onClick={() => setOpen(null)} className="flex items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-[11px] text-haze-300 hover:bg-black/[0.05] hover:text-haze-100">
                    <span>{item.label}</span>
                    {item.shortcut && <kbd className="shrink-0 rounded border border-black/10 px-1 text-[9px] text-haze-500">{item.shortcut}</kbd>}
                  </Link>
                ) : (
                  <button
                    key={item.label}
                    role="menuitem"
                    onClick={() => runItem(item)}
                    disabled={item.disabled}
                    title={item.title || (item.disabled ? '当前不可用' : undefined)}
                    className="flex w-full items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-left text-[11px] text-haze-300 transition-colors hover:bg-black/[0.05] hover:text-haze-100 disabled:cursor-not-allowed disabled:opacity-40"
                  >
                    <span>{item.label}</span>
                    {item.shortcut && <kbd className="shrink-0 rounded border border-black/10 px-1 text-[9px] text-haze-500">{item.shortcut}</kbd>}
                  </button>
                ),
              )}
            </div>
          )}
        </div>
      ))}
      <span className="flex-1" />
      <Link href="/tasks" className="chip shrink-0 px-2 py-0.5 text-[10px]" title="查看后台任务">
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
