import { useState } from 'react';
import Head from 'next/head';
import Link from 'next/link';
import { APP_NAME, APP_VERSION } from '../lib/brand';

interface Section {
  id: string;
  title: string;
}

const SECTIONS: Section[] = [
  { id: 'quickstart', title: '快速开始' },
  { id: 'workspaces', title: '工作区说明' },
  { id: 'shortcuts', title: '快捷键' },
  { id: 'faq', title: '常见问题' },
  { id: 'troubleshooting', title: '故障排查' },
  { id: 'feedback', title: '邮件反馈' },
  { id: 'about', title: '关于与版本' },
];

const WORKSPACES = [
  {
    name: '角色创作',
    can: '输入提示词生成立绘，或直接导入手上的图片 / PSD 作为素材。',
    limit: '未配置图像服务时，生成会明确回退为本地占位图并标注，占位图不能用于正式分层。',
  },
  {
    name: '图层',
    can: '查看自研分层结果，调整顺序、显隐与透明度，并写入分层 sidecar。',
    limit: '自研语义分层的权重与清单尚未在本机确认，精度待验证；纯色启发式只能得到粗略部件。',
  },
  {
    name: '建模',
    can: '从分层结果构建 Live2D 包，编辑绑定并预览。',
    limit: '手工绑定改动的预览版会移除 Moc，交付前必须重新编译 moc3；ZIP 校验会拒绝未重编译的预览包。',
  },
  {
    name: '动画',
    can: '在下方时间轴编辑参数关键帧，预览并随模型包导出 Studio 动作组。',
    limit: '复杂物理与表情混合仍需在 Cubism / VTube Studio 里复核。',
  },
  {
    name: '调试',
    can: '检查模型、网格、参数、动作与物理状态，并对照环境自检结果排查。',
    limit: '外部宿主（Cubism、VTube Studio）的渲染结论只能由宿主自身给出，这里不代答。',
  },
];

const SHORTCUTS = [
  { keys: 'Ctrl / Cmd + Z', action: '撤销上一步图层改动', scope: '仅图层顺序、显隐与透明度' },
  { keys: 'Ctrl / Cmd + Shift + Z', action: '重做被撤销的图层改动', scope: '仅图层编辑历史' },
  { keys: 'Ctrl / Cmd + S', action: '保存图层顺序与显隐', scope: '写入当前作品的分层 sidecar' },
  { keys: 'F1', action: '打开本帮助中心', scope: '全工作台' },
];

const FAQ = [
  {
    q: '生成出来的图带着「占位图」标记，怎么办？',
    why: '后端没拿到可用的图像服务：免费通道限流（每 IP 每 45 秒 1 张），或所配引擎不可达。占位图是本机几何图，不是 AI 作品。',
    fix: '等 45 秒后在作品上重试生成；需要稳定出图请在设置里配置 Seedream / SenseNova / OpenAI 兼容端点，或在本机启动 ComfyUI 后选用。',
  },
  {
    q: '图层列表里缩略图是空白棋盘格',
    why: '棋盘格可能表示图层透明，也可能与图片加载失败、路径失效或分层结果异常有关。仅凭缩略图空白或 PNG 文件大小无法确定原因。',
    fix: '先查看原始图层 PNG 的尺寸与透明度，再检查图片请求、路径和分层日志。确认输入或分层异常后再重试，并保留原始素材与日志以便排查。',
  },
  {
    q: '导出 Live2D 包报错或提示预览版不可交付',
    why: '手工绑定后的模型移除了 Moc，标记为仅预览；导出校验会拒绝把它当正式运行时交付。',
    fix: '重新编译 moc3 后再导出；只想看效果时用预览，不要把它分发给宿主。',
  },
  {
    q: '桌宠启动没有反应',
    why: '桌宠依赖 Tauri 桌面壳的透明置顶窗口；浏览器页面只能预览运行逻辑，无法创建系统窗口。',
    fix: '用桌面版启动桌宠；浏览器内请到桌宠页检查模型地址是否已就绪。',
  },
  {
    q: '对话回复是固定的降级文案',
    why: '未配置 LLM 时后端会走离线兜底，并在回复里明确标注降级，不会伪装成模型输出。',
    fix: '在设置里配置对话服务（Ollama / OpenAI 兼容端点）后重试。',
  },
  {
    q: '调完图层顺序，刷新页面又变回去了',
    why: '图层改动只存在于当前会话，必须显式保存才会写入分层目录。',
    fix: '按 Ctrl+S 或走菜单「编辑 → 保存图层顺序与显隐」，保存成功会在图层面板给出提示。',
  },
];

const ROUTES = [
  { href: '/studio', label: '工作台', note: '生成、分层、建模、动画、调试' },
  { href: '/health', label: '环境自检', note: '解释器、目录、写入权限、组件' },
  { href: '/settings', label: '设置', note: '引擎、密钥、对话服务' },
  { href: '/tasks', label: '任务中心', note: '后台生成任务列表' },
  { href: '/resources', label: '资源中心', note: '作品、模型、角色检索' },
  { href: '/characters', label: '角色库', note: '角色设定与参考图' },
  { href: '/live2d', label: 'Live2D 预览', note: '独立加载已导出模型' },
  { href: '/chat', label: 'AI 陪伴', note: '角色人格与对话' },
  { href: '/voice', label: '语音', note: '本地录音与朗读' },
  { href: '/pet', label: '桌宠', note: '透明窗口与互动' },
];

const FEEDBACK_EMAIL = (process.env.NEXT_PUBLIC_FEEDBACK_EMAIL || '2643023410@qq.com').trim();
const FEEDBACK_EMAIL_VALID = /^[^\s@?&#,;<>\r\n]+@[^\s@?&#,;<>\r\n]+\.[^\s@?&#,;<>\r\n]+$/.test(FEEDBACK_EMAIL);

export default function HelpPage() {
  const [feedbackBody, setFeedbackBody] = useState(
    `${APP_NAME} v${APP_VERSION} 问题反馈\n\n问题现象\n\n复现步骤\n1. \n\n预期结果\n\n实际结果\n\n运行环境（系统、桌面版或浏览器版本）\n`,
  );
  const [feedbackStatus, setFeedbackStatus] = useState('');
  const [feedbackBusy, setFeedbackBusy] = useState(false);

  const copyFeedback = async () => {
    try {
      await navigator.clipboard.writeText(feedbackBody);
      setFeedbackStatus('草稿已复制，请在邮件客户端中粘贴并核对内容。');
    } catch {
      setFeedbackStatus('无法访问剪贴板，请在下方草稿框中全选并手动复制。');
    }
  };

  const composeFeedback = async () => {
    if (!FEEDBACK_EMAIL_VALID || feedbackBusy) return;
    setFeedbackBusy(true);
    setFeedbackStatus('');
    try {
      const desktop = (window as unknown as {
        __TAURI__?: { core?: { invoke: (command: string, args: { recipient: string; body: string }) => Promise<unknown> } };
      }).__TAURI__;
      if (desktop) {
        if (!desktop.core?.invoke) throw new Error('桌面邮件桥接不可用');
        await desktop.core.invoke('compose_feedback', { recipient: FEEDBACK_EMAIL, body: feedbackBody });
      } else {
        window.location.href = `mailto:${encodeURIComponent(FEEDBACK_EMAIL)}?body=${encodeURIComponent(feedbackBody)}`;
      }
      setFeedbackStatus('已请求打开邮件客户端，尚未发送。若未打开，请复制草稿并检查默认邮件应用。');
    } catch {
      setFeedbackStatus('无法打开邮件客户端，请复制草稿并手动创建邮件。草稿仍保留在下方。');
    } finally {
      setFeedbackBusy(false);
    }
  };

  return (
    <>
      <Head>
        <title>{`${APP_NAME} · 帮助中心`}</title>
      </Head>
      <div className="min-h-screen bg-ink-950 text-haze-300">
        <header className="sticky top-0 z-20 border-b border-black/[0.08] bg-ink-900/90 backdrop-blur">
          <div className="mx-auto flex max-w-6xl items-center gap-3 px-5 py-3">
            <Link href="/" className="flex items-center gap-2 text-sm font-semibold text-haze-100">
              <img src="/app-icon.png" alt="" width={18} height={18} className="h-[18px] w-[18px] rounded-[4px] bg-white object-contain p-px ring-1 ring-black/10" />
              {APP_NAME}
            </Link>
            <span className="text-xs text-haze-500">帮助中心</span>
            <span className="flex-1" />
            <Link href="/health" className="chip px-2.5 py-1 text-[11px]">环境自检</Link>
            <Link href="/studio" className="chip px-2.5 py-1 text-[11px]">回到工作台</Link>
          </div>
        </header>

        <div className="mx-auto grid max-w-6xl gap-6 px-5 py-6 lg:grid-cols-[190px_minmax(0,1fr)]">
          <nav aria-label="帮助目录" className="hidden lg:block">
            <ul className="sticky top-20 space-y-1 text-xs">
              {SECTIONS.map((section) => (
                <li key={section.id}>
                  <a href={`#${section.id}`} className="block rounded-lg px-2.5 py-1.5 text-haze-400 hover:bg-black/[0.05] hover:text-haze-100">
                    {section.title}
                  </a>
                </li>
              ))}
            </ul>
          </nav>

          <main className="min-w-0 space-y-6">
            <section id="quickstart" className="card p-5">
              <h1 className="text-lg font-semibold text-haze-100">快速开始</h1>
              <p className="mt-1 text-xs text-haze-500">以下是从立绘到模型的主要步骤。请结合任务状态、日志与实际产物检查结果，交付前仍需宿主验收。</p>
              <ol className="mt-4 space-y-3 text-sm">
                {[
                  ['新建作品并生成', '在工作台输入提示词生成立绘，或用「导入」上传已有图片 / PSD。生成结果若为占位图会被显式标注。'],
                  ['跑分层', '切到「图层」工作区执行分层，检查缩略图与原始图层 PNG；空白层需进一步核查透明度、图片加载和分层日志。'],
                  ['调整并保存图层', '用上移/下移、显隐与透明度整理层序，按 Ctrl+S 写入分层 sidecar。'],
                  ['构建与导出', '在导出对话框构建 Live2D 包或 PSD；未重编译的预览版会被导出校验拒绝。'],
                  ['验收', '在 Live2D 预览页或桌面宿主里确认模型可加载、参数可驱动，再分发。'],
                ].map(([title, body], index) => (
                  <li key={title} className="flex gap-3">
                    <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-iris-500/15 text-[11px] font-semibold text-iris-600">{index + 1}</span>
                    <div>
                      <p className="font-medium text-haze-200">{title}</p>
                      <p className="text-xs text-haze-500">{body}</p>
                    </div>
                  </li>
                ))}
              </ol>
            </section>

            <section id="workspaces" className="card p-5">
              <h2 className="text-base font-semibold text-haze-100">工作区说明</h2>
              <p className="mt-1 text-xs text-haze-500">五个模式各自能做什么、在哪里止步，都写在这里，避免把预览当成交付。</p>
              <div className="mt-4 overflow-x-auto">
                <table className="w-full min-w-[560px] text-left text-xs">
                  <thead className="text-haze-500">
                    <tr>
                      <th className="py-2 pr-4 font-medium">模式</th>
                      <th className="py-2 pr-4 font-medium">可以做</th>
                      <th className="py-2 font-medium">边界</th>
                    </tr>
                  </thead>
                  <tbody className="align-top">
                    {WORKSPACES.map((item) => (
                      <tr key={item.name} className="border-t border-black/[0.06]">
                        <td className="py-2.5 pr-4 font-medium text-haze-200">{item.name}</td>
                        <td className="py-2.5 pr-4 text-haze-400">{item.can}</td>
                        <td className="py-2.5 text-haze-500">{item.limit}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            <section id="shortcuts" className="card p-5">
              <h2 className="text-base font-semibold text-haze-100">快捷键</h2>
              <p className="mt-1 text-xs text-haze-500">撤销/重做只覆盖图层编辑，不含像素级笔刷历史；在输入框内按 Ctrl+Z 仍是文本撤销。</p>
              <div className="mt-4 space-y-2">
                {SHORTCUTS.map((item) => (
                  <div key={item.keys} className="flex flex-wrap items-center gap-3 rounded-lg border border-black/[0.06] px-3 py-2">
                    <kbd className="rounded border border-black/10 bg-black/[0.04] px-1.5 py-0.5 font-mono text-[11px] text-haze-200">{item.keys}</kbd>
                    <span className="text-xs text-haze-300">{item.action}</span>
                    <span className="ml-auto text-[11px] text-haze-600">{item.scope}</span>
                  </div>
                ))}
              </div>
            </section>

            <section id="faq" className="card p-5">
              <h2 className="text-base font-semibold text-haze-100">常见问题</h2>
              <div className="mt-4 space-y-3">
                {FAQ.map((item) => (
                  <details key={item.q} className="rounded-lg border border-black/[0.06] px-3 py-2">
                    <summary className="cursor-pointer text-sm font-medium text-haze-200">{item.q}</summary>
                    <p className="mt-2 text-xs text-haze-500"><span className="text-haze-400">可能原因与说明：</span>{item.why}</p>
                    <p className="mt-1 text-xs text-haze-500"><span className="text-haze-400">处理：</span>{item.fix}</p>
                  </details>
                ))}
              </div>
            </section>

            <section id="troubleshooting" className="card p-5">
              <h2 className="text-base font-semibold text-haze-100">故障排查</h2>
              <p className="mt-1 text-xs text-haze-500">先看环境自检，再看具体现象。自检直接探测后端，不读缓存结论。</p>
              <ul className="mt-3 space-y-1.5 text-xs text-haze-400">
                <li>· Python 解释器可用性与版本，以及 Pillow / numpy 能否导入。</li>
                <li>· 核心脚本目录是否存在，缺失会在生成阶段直接报错。</li>
                <li>· 产物目录是否可写；不可写时导出会失败而不是假装成功。</li>
                <li>· 面捕相关模型与运行时是否齐备。</li>
                <li>· 服务回环绑定是否正常，能否被桌面壳与前端同时访问。</li>
              </ul>
              <div className="mt-4 flex flex-wrap gap-2">
                <Link href="/health" className="btn-soft px-3 py-1.5 text-xs">打开环境自检</Link>
                <Link href="/settings" className="btn-soft px-3 py-1.5 text-xs">检查引擎与密钥</Link>
              </div>
            </section>

            <section id="feedback" className="card scroll-mt-20 p-5">
              <h2 className="text-base font-semibold text-haze-100">邮件反馈</h2>
              <p className="mt-1 text-xs text-haze-500">仅在点击按钮后请求打开邮件客户端，由你检查并手动发送。不会自动发送邮件或收集日志、密钥与素材，请在发送前删除敏感信息。</p>
              <p className="mt-3 break-all text-xs text-haze-400">
                {FEEDBACK_EMAIL_VALID
                  ? `收件邮箱 ${FEEDBACK_EMAIL}`
                  : FEEDBACK_EMAIL
                    ? '反馈邮箱配置格式无效，暂时无法打开反馈邮件。仍可编辑和复制草稿。'
                    : '此构建未配置反馈邮箱，暂时无法打开反馈邮件。仍可编辑和复制草稿。'}
              </p>
              <p className="mt-1 text-xs text-haze-500">收件邮箱由构建时的 NEXT_PUBLIC_FEEDBACK_EMAIL 配置，修改后需重新构建应用。该配置会公开在前端，请勿填入密钥。</p>
              <label htmlFor="feedback-body" className="mt-4 block text-xs font-medium text-haze-200">反馈草稿</label>
              <textarea
                id="feedback-body"
                value={feedbackBody}
                onChange={(event) => setFeedbackBody(event.target.value)}
                rows={12}
                className="mt-2 w-full rounded-lg border border-black/10 bg-ink-900 p-3 text-sm text-haze-200"
              />
              <div className="mt-3 flex flex-wrap gap-2">
                <button type="button" onClick={() => void composeFeedback()} disabled={!FEEDBACK_EMAIL_VALID || feedbackBusy} className="btn-soft px-3 py-1.5 text-xs disabled:cursor-not-allowed disabled:opacity-40">
                  {feedbackBusy ? '正在请求打开…' : '打开邮件客户端'}
                </button>
                <button type="button" onClick={() => void copyFeedback()} className="btn-soft px-3 py-1.5 text-xs">复制草稿</button>
              </div>
              <p role="status" aria-live="polite" className="mt-2 text-xs text-haze-500">{feedbackStatus}</p>
            </section>

            <section id="about" className="card p-5">
              <h2 className="text-base font-semibold text-haze-100">关于与版本</h2>
              <dl className="mt-3 grid gap-2 text-xs sm:grid-cols-2">
                <div className="flex justify-between rounded-lg border border-black/[0.06] px-3 py-2"><dt className="text-haze-500">产品</dt><dd className="text-haze-200">{APP_NAME}</dd></div>
                <div className="flex justify-between rounded-lg border border-black/[0.06] px-3 py-2"><dt className="text-haze-500">版本</dt><dd className="text-haze-200">v{APP_VERSION}</dd></div>
                <div className="flex justify-between rounded-lg border border-black/[0.06] px-3 py-2"><dt className="text-haze-500">桌面服务</dt><dd className="text-haze-200">本机回环地址，端口以启动日志为准</dd></div>
                <div className="flex justify-between rounded-lg border border-black/[0.06] px-3 py-2"><dt className="text-haze-500">网页 / 开发地址</dt><dd className="text-haze-200">以当前访问地址与启动配置为准</dd></div>
              </dl>
              <h3 className="mt-5 text-sm font-medium text-haze-200">功能入口</h3>
              <ul className="mt-2 grid gap-2 text-xs sm:grid-cols-2">
                {ROUTES.map((route) => (
                  <li key={route.href}>
                    <Link href={route.href} className="flex items-baseline justify-between gap-2 rounded-lg border border-black/[0.06] px-3 py-2 hover:bg-black/[0.03]">
                      <span className="text-haze-200">{route.label}</span>
                      <span className="text-[11px] text-haze-600">{route.note}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          </main>
        </div>
      </div>
    </>
  );
}
