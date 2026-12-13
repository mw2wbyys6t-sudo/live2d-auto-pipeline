import { KeyboardEvent } from 'react';
import { useWorkbench } from '../../../lib/workbench-context';
import { codePointLength, isGenerateShortcut, sliceCodePoints } from '../../../lib/ime';
import { PROMPT_TAG_GROUPS as TAG_GROUPS, PROMPT_TEMPLATES as TEMPLATES } from '../../../lib/catalog';

const MAX_PROMPT = 2000;

/**
 * 角色设定区（草稿 s03 左栏「角色设定」）：提示词、标签、模板与负向提示。
 * 从 PromptPanel 抽出，供工作台左 dock 复用；PromptPanel 默认仍内嵌本组件。
 */
export default function PromptSetup() {
  const {
    prompt,
    setPrompt,
    negativePrompt,
    setNegativePrompt,
    appendPromptTag,
    characterId,
    generate,
    generation,
  } = useWorkbench();

  const length = codePointLength(prompt);

  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (!isGenerateShortcut(e)) return;
    e.preventDefault();
    if (!generation.running && prompt.trim()) void generate();
  };

  return (
    <>
      <section>
        <div className="mb-1.5 flex items-center justify-between">
          <label htmlFor="prompt-input" className="section-label">
            提示词 <span className="text-haze-600">（中文直接写）</span>
          </label>
          <span
            className={`text-[10px] tabular-nums ${
              length > MAX_PROMPT * 0.9 ? 'text-amber-600' : 'text-haze-600'
            }`}
          >
            {length}/{MAX_PROMPT}
          </span>
        </div>
        <textarea
          id="prompt-input"
          value={prompt}
          onChange={(e) => setPrompt(sliceCodePoints(e.target.value, MAX_PROMPT))}
          onKeyDown={onKeyDown}
          rows={6}
          placeholder="例如：一位粉色双马尾少女，蓝色眼睛，身穿水手服，日系动漫风格，柔和光影，半身像，高清细节"
          className="field resize-none text-sm leading-relaxed"
        />
        <p className="mt-1 text-[10px] text-haze-600">
          Ctrl/⌘ + Enter 开始生成 · 输入法组词时的回车不会误触{characterId ? ' · 已关联角色，将沿用其设定' : ''}
        </p>

        <div className="mt-3 space-y-2">
          {TAG_GROUPS.map((group) => (
            <div key={group.group} className="flex items-start gap-2">
              <span className="w-8 shrink-0 pt-0.5 text-[10px] text-haze-600">{group.group}</span>
              <div className="flex flex-wrap gap-1">
                {group.tags.map((tag) => (
                  <button key={tag} onClick={() => appendPromptTag(tag)} className="chip px-2 py-0.5 text-[11px]">
                    {tag}
                  </button>
                ))}
              </div>
            </div>
          ))}
        </div>

        <div className="mt-3 flex items-start gap-2">
          <span className="shrink-0 pt-1 text-[10px] text-haze-600">模板</span>
          <div className="flex flex-wrap gap-1">
            {TEMPLATES.map((template) => (
              <button
                key={template.name}
                onClick={() => setPrompt(template.prompt)}
                title={`用模板替换当前提示词：${template.prompt}`}
                className="chip border-iris-500/25 bg-iris-500/[0.06] px-2 py-1 text-[11px] text-iris-600 hover:border-iris-500/45 hover:text-iris-200"
              >
                {template.name}
              </button>
            ))}
          </div>
        </div>
      </section>

      <section>
        <label htmlFor="negative-prompt" className="section-label mb-1.5 block">
          负向提示词
        </label>
        <textarea
          id="negative-prompt"
          value={negativePrompt}
          onChange={(e) => setNegativePrompt(e.target.value)}
          rows={2}
          placeholder="低清晰度，错误的人体结构，多余手指，模糊…"
          className="field resize-none leading-relaxed"
        />
      </section>
    </>
  );
}
