import type { NextPage } from 'next';
import Link from 'next/link';
import { ArrowRight, CheckCircle2, FileBox, Layers, PencilRuler, Sparkles } from 'lucide-react';
import { APP_NAME } from '../lib/brand';

const WORKFLOW = [
  ['立绘', '角色创作'],
  ['图层', '自动分层与手工拆分'],
  ['建模', '自动绑定与网格调整'],
  ['动画', '参数与关键帧'],
  ['调试', '逐项检查模型'],
  ['导出', 'Live2D 模型包'],
];

const CAPABILITIES = [
  { name: '立绘生成', grade: 'B', status: '已有实现，完整链路待验证' },
  { name: '自研统一分层模型', grade: 'C', status: '已有接入方式，清单与权重待确认' },
  { name: 'PSD 图层导出', grade: 'A', status: '当前样例程序回读已验证，宿主待测' },
  { name: '自动绑定', grade: 'C', status: '已有实现，质量仍需手工精修' },
  { name: 'Live2D 建模与导出', grade: 'B', status: '已有实现，完整交付待验证' },
  { name: '导入 VTube Studio', grade: 'B', status: '历史加载记录，当前包待重新验证' },
  { name: '手工编辑与调试', grade: 'C', status: '部分实现，完整编辑流程开发中' },
  { name: '桌面桌宠', grade: 'D', status: '规划重做，尚未完成' },
];

const HomePage: NextPage = () => (
  <div className="mx-auto max-w-7xl space-y-6 animate-fade-in">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div>
        <p className="text-xs font-medium tracking-wider text-sakura-600">{APP_NAME}</p>
        <h1 className="mt-1 text-2xl font-semibold text-haze-100">从一张立绘，到可交付的 Live2D 角色</h1>
      </div>
      <span className="rounded-full border border-iris-500/20 bg-iris-500/5 px-3 py-1 text-xs font-medium text-iris-600">版本开发中</span>
    </div>

    <div className="grid items-start gap-5 xl:grid-cols-5">
      <div className="space-y-5 xl:col-span-3">
        <section aria-labelledby="about-title" className="rounded-2xl border border-black/[0.07] bg-white/85 p-5 sm:p-6">
          <h2 id="about-title" className="text-base font-semibold text-haze-100">这是什么</h2>
          <p className="mt-3 text-sm leading-7 text-haze-300">
            {APP_NAME} 是一款开发中的专业 Live2D 角色制作软件。从一张立绘开始，在同一个工作区里完成图层拆分、Live2D 建模、动画和调试，最终导出可供其他软件使用的 Live2D 模型包。
          </p>
          <p className="mt-3 text-sm leading-7 text-haze-400">
            制作流程围绕 AI 自动处理与手工编辑协作展开。自动分层接入自研统一分层模型，自动绑定用于搭建模型。你也可以接手修图、拆分与合并图层、调整网格和关键帧。完整手工编辑流程与修改保护仍在建设中，具体可用范围见右侧状态。
          </p>
          <div className="mt-5 flex flex-wrap gap-3">
            <Link href="/studio" className="inline-flex items-center gap-2 rounded-xl bg-gradient-to-r from-sakura-500 to-iris-500 px-4 py-2.5 text-sm font-medium text-white transition-opacity hover:opacity-90">
              进入工作区 <ArrowRight className="h-4 w-4" aria-hidden="true" />
            </Link>
            <Link href="/characters" className="inline-flex items-center rounded-xl border border-black/10 px-4 py-2.5 text-sm font-medium text-haze-300 transition-colors hover:bg-black/[0.03]">我的项目</Link>
          </div>
        </section>

        <section aria-labelledby="workflow-title" className="rounded-2xl border border-black/[0.07] bg-white/85 p-5 sm:p-6">
          <h2 id="workflow-title" className="text-base font-semibold text-haze-100">制作流程</h2>
          <ol className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3">
            {WORKFLOW.map(([name, detail], index) => (
              <li key={name} className="rounded-xl border border-black/[0.06] bg-ink-900/60 p-3">
                <span className="text-xs font-medium text-sakura-600">{String(index + 1).padStart(2, '0')}</span>
                <h3 className="mt-2 text-sm font-semibold text-haze-100">{name}</h3>
                <p className="mt-1 text-xs leading-5 text-haze-500">{detail}</p>
              </li>
            ))}
          </ol>
          <p className="mt-4 text-xs leading-6 text-haze-500">规划中，前五步在工作区内切换，导出在对话框中完成。桌宠包和语音配置分别归入桌宠、语音页面，相关功能仍在建设中。</p>
        </section>

        <section aria-labelledby="editing-title" className="rounded-2xl border border-black/[0.07] bg-white/85 p-5 sm:p-6">
          <h2 id="editing-title" className="text-base font-semibold text-haze-100">AI 自动处理与手工编辑</h2>
          <p className="mt-2 text-xs leading-6 text-haze-500">以下展示产品制作能力与规划范围，不代表所有步骤均已完成验收。</p>
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <div className="rounded-xl border border-sakura-500/10 bg-sakura-500/[0.04] p-4">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-haze-100"><Sparkles className="h-4 w-4 text-sakura-600" aria-hidden="true" />AI 自动处理</h3>
              <ul className="mt-3 list-inside list-disc space-y-2 text-sm leading-6 text-haze-400">
                <li>生成角色立绘</li>
                <li>自研统一分层模型自动分层</li>
                <li>补全被遮挡的部分</li>
                <li>自动绑定并搭建模型</li>
              </ul>
            </div>
            <div className="rounded-xl border border-iris-500/10 bg-iris-500/[0.04] p-4">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-haze-100"><PencilRuler className="h-4 w-4 text-iris-600" aria-hidden="true" />手工编辑与调试</h3>
              <ul className="mt-3 list-inside list-disc space-y-2 text-sm leading-6 text-haze-400">
                <li>修图与局部重绘</li>
                <li>手工拆分、合并图层</li>
                <li>调整网格与变形器</li>
                <li>编辑关键帧、逐项定位问题</li>
              </ul>
            </div>
          </div>
        </section>
      </div>

      <div className="space-y-5 xl:col-span-2">
        <section aria-labelledby="export-title" className="rounded-2xl border border-black/[0.07] bg-white/85 p-5 sm:p-6">
          <h2 id="export-title" className="flex items-center gap-2 text-base font-semibold text-haze-100"><FileBox className="h-4 w-4 text-iris-600" aria-hidden="true" />可以导出什么</h2>
          <dl className="mt-4 divide-y divide-black/[0.06] text-sm">
            <div className="pb-3"><dt className="font-medium text-haze-100">Live2D 模型包</dt><dd className="mt-1 leading-6 text-haze-500">用于导入 VTube Studio 等软件，当前模型包仍需对应宿主验证。</dd></div>
            <div className="py-3"><dt className="flex items-center gap-2 font-medium text-haze-100"><Layers className="h-4 w-4" aria-hidden="true" />PSD 图层文件</dt><dd className="mt-1 leading-6 text-haze-500">用于在图像软件中继续处理，当前样例已完成程序回读。</dd></div>
            <div className="py-3"><dt className="font-medium text-haze-100">桌宠包 <span className="ml-1 text-xs font-normal text-haze-500">规划中</span></dt><dd className="mt-1 leading-6 text-haze-500">目标是在本软件的桌面窗口运行角色。</dd></div>
            <div className="pt-3"><dt className="font-medium text-haze-100">AI 陪伴角色 <span className="ml-1 text-xs font-normal text-haze-500">规划中</span></dt><dd className="mt-1 leading-6 text-haze-500">目标是在桌面上进行语音对话与互动。</dd></div>
          </dl>
        </section>

        <section aria-labelledby="status-title" className="rounded-2xl border border-black/[0.07] bg-white/85 p-5 sm:p-6">
          <h2 id="status-title" className="flex items-center gap-2 text-base font-semibold text-haze-100"><CheckCircle2 className="h-4 w-4 text-iris-600" aria-hidden="true" />当前能力与验证状态</h2>
          <ul className="mt-4 divide-y divide-black/[0.06]">
            {CAPABILITIES.map((item) => (
              <li key={item.name} className="flex items-start gap-3 py-3 first:pt-0">
                <span className={`mt-0.5 rounded-md px-2 py-0.5 text-xs font-semibold ${item.grade === 'A' ? 'bg-teal-500/10 text-teal-700' : 'bg-iris-500/[0.07] text-iris-600'}`}>{item.grade}</span>
                <div className="min-w-0"><h3 className="text-sm font-medium text-haze-100">{item.name}</h3><p className="mt-1 text-xs leading-5 text-haze-500">{item.status}</p></div>
              </li>
            ))}
          </ul>
          <p className="mt-4 border-t border-black/[0.06] pt-4 text-xs leading-6 text-haze-500">A 为对应范围已有真实验证，B 为已有实现待完整验证，C 为部分实现或有已知缺口，D 为尚未实现。状态依据现有审计记录，历史结果仅覆盖对应版本和样例，本页不代表新增验收。</p>
        </section>
      </div>
    </div>
  </div>
);

export default HomePage;
