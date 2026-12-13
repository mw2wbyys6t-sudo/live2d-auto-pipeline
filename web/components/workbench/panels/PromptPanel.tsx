import { useEffect, useState } from 'react';
import Link from 'next/link';
import { AlertTriangle, Info, Link2, Link2Off, Loader2, RefreshCw, Wand2, XCircle } from 'lucide-react';
import { useWorkbench } from '../../../lib/workbench-context';
import { apiClient, type ProviderStatusItem } from '../../../lib/api-client';
import { CANVAS_PRESETS, PROMPT_ENGINES } from '../../../lib/catalog';
import PromptSetup from './PromptSetup';

const LANG_LABEL: Record<string, string> = {
  zh: '中文',
  en: '英文',
  ja: '日文',
  mixed: '中英混合',
  unknown: '未知',
};

/**
 * 生成面板（草稿 s03 右栏「生成」）。showSetup=false 时省略提示词/负向输入区
 * （该部分已由左 dock「角色设定」以 PromptSetup 复用呈现）。
 */
export default function PromptPanel({ showSetup = true }: { showSetup?: boolean }) {
  const {
    prompt,
    canvasPreset,
    setCanvasPreset,
    candidates,
    setCandidates,
    pollinationsSeed,
    setPollinationsSeed,
    consistency,
    setConsistency,
    characterId,
    setCharacterId,
    engine,
    setEngine,
    imageModel,
    setImageModel,
    lora,
    setLora,
    characters,
    current,
    generation,
    generate,
    retryGenerate,
    cancelGenerate,
    setStage,
  } = useWorkbench();

  const sentDiffers = !!current?.promptSent && current.promptSent !== prompt.trim();

  // 引擎列表来自后端真实注册表：带「可用 / 缺 Key / 离线」状态。
  // 查询失败时退回 catalog 的静态表，至少不挡住生成。
  const [providerDetail, setProviderDetail] = useState<ProviderStatusItem[] | null>(null);
  useEffect(() => {
    let alive = true;
    void apiClient
      .listProviders()
      .then((res) => {
        if (alive && res.detail?.length) setProviderDetail(res.detail);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  const engineOptions = providerDetail
    ? [
        { id: 'auto', label: '自动选择（按优先级）' },
        ...providerDetail
          .filter((p) => p.name !== 'local_placeholder')
          .map((p) => {
            const status = p.available ? '可用' : p.requires_key ? '缺 Key' : p.local ? '离线' : '不可用';
            return { id: p.name, label: `${p.display_name || p.name} · ${status}` };
          }),
      ]
    : PROMPT_ENGINES;

  const isLocalEngine = engine === 'comfyui' || engine === 'sd_webui';
  const isPollinations = engine === 'pollinations';

  return (
    <div className="space-y-5">
      {showSetup && <PromptSetup />}

      <section>
        <div className="section-label mb-1.5">画幅</div>
        <div className="grid grid-cols-2 gap-1 rounded-xl border border-black/[0.07] bg-ink-950/50 p-1">
          {CANVAS_PRESETS.map((preset) => (
            <button
              key={preset.id}
              onClick={() => setCanvasPreset(preset.id)}
              className={`rounded-lg py-1.5 text-[11px] transition-colors ${
                canvasPreset === preset.id
                  ? 'bg-sakura-500/15 text-sakura-600 ring-1 ring-inset ring-sakura-500/30'
                  : 'text-haze-400 hover:bg-black/[0.04] hover:text-haze-200'
              }`}
            >
              {preset.label}
            </button>
          ))}
        </div>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <div>
            <label htmlFor="candidates" className="mb-1 block text-[10px] text-haze-500">
              候选数 <span className="text-haze-600">（1 = 关闭择优）</span>
            </label>
            <input
              id="candidates"
              type="number"
              min={1}
              max={4}
              className="field"
              value={candidates}
              onChange={(e) => setCandidates(Math.min(4, Math.max(1, Number(e.target.value) || 1)))}
            />
          </div>
          <div>
            <label htmlFor="seed" className="mb-1 block text-[10px] text-haze-500">
              种子 <span className="text-haze-600">（0 = 随机）</span>
            </label>
            <input
              id="seed"
              type="number"
              min={0}
              className="field"
              value={pollinationsSeed}
              onChange={(e) => setPollinationsSeed(Math.max(0, Number(e.target.value) || 0))}
            />
          </div>
        </div>
      </section>

      <section>
        <div className="section-label mb-1.5">生图引擎</div>
        <select value={engine} onChange={(e) => setEngine(e.target.value)} className="field">
          {engineOptions.map((option) => (
            <option key={option.id} value={option.id}>
              {option.label}
            </option>
          ))}
        </select>

        {(isLocalEngine || isPollinations) && (
          <div className="mt-2 space-y-2">
            <div>
              <label htmlFor="engine-model" className="mb-1 block text-[10px] text-haze-500">
                {isPollinations ? 'Pollinations 模型' : '底模文件名'}
                <span className="text-haze-600">
                  {isPollinations ? '（flux / turbo / kontext）' : '（留空 = 用引擎当前默认模型）'}
                </span>
              </label>
              <input
                id="engine-model"
                value={imageModel}
                onChange={(e) => setImageModel(e.target.value)}
                placeholder={isPollinations ? 'flux' : '例如 illustriousXL_v01.safetensors'}
                className="field"
              />
            </div>
            {isLocalEngine && (
              <div>
                <label htmlFor="engine-lora" className="mb-1 block text-[10px] text-haze-500">
                  LoRA 文件名 <span className="text-haze-600">（角色一致性，留空 = 不注入）</span>
                </label>
                <input
                  id="engine-lora"
                  value={lora}
                  onChange={(e) => setLora(e.target.value)}
                  placeholder="例如 char_style_v1.safetensors"
                  className="field"
                />
              </div>
            )}
            <p className="text-[10px] leading-relaxed text-haze-600">
              {isPollinations
                ? '免密通道按 IP 限流，遇到 402 请到设置页配置 Seedream / SenseNova / OpenAI 兼容端点。'
                : '底模放 models/checkpoints，LoRA 放 models/loras。6GB 显存建议先用 SD1.5 二次元底模调提示词，定稿再换 SDXL（启动 ComfyUI 时加 --lowvram）。'}
            </p>
          </div>
        )}

        {engine !== 'auto' && !isLocalEngine && !isPollinations && (
          <p className="mt-2 text-[10px] leading-relaxed text-haze-600">
            云端引擎的 Key、Base URL 与模型在
            <Link href="/settings" className="mx-0.5 underline">
              设置
            </Link>
            页配置；未配置时生成会回退本地占位图。
          </p>
        )}
      </section>

      <section>
        <button
          onClick={() => setConsistency(!consistency)}
          className={`flex w-full items-center justify-between rounded-xl border p-2.5 transition-colors ${
            consistency
              ? 'border-iris-500/40 bg-iris-500/[0.08]'
              : 'border-black/[0.07] bg-ink-950/40 hover:border-black/[0.14]'
          }`}
        >
          <span className="flex items-center gap-2 text-xs text-haze-200">
            {consistency ? (
              <Link2 className="h-4 w-4 text-iris-600" />
            ) : (
              <Link2Off className="h-4 w-4 text-haze-500" />
            )}
            角色一致性
          </span>
          <span
            className={`relative h-5 w-9 rounded-full transition-colors ${
              consistency ? 'bg-iris-500' : 'bg-black/15'
            }`}
          >
            <span
              className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-all ${
                consistency ? 'left-[18px]' : 'left-0.5'
              }`}
            />
          </span>
        </button>
        {consistency && (
          <select
            value={characterId}
            onChange={(e) => setCharacterId(e.target.value)}
            className="field mt-2"
          >
            <option value="">— 选择角色（可选）—</option>
            {characters.map((character) => (
              <option key={character.id} value={character.id}>
                {character.name}
              </option>
            ))}
          </select>
        )}
      </section>

      {sentDiffers && (
        <section className="card space-y-1 p-2.5">
          <div className="flex items-center gap-1.5 text-[11px] text-haze-400">
            <Info className="h-3.5 w-3.5" />
            上次实际发送
            <span className="rounded bg-black/[0.05] px-1 text-[10px] text-haze-300">
              {LANG_LABEL[current?.promptLang || 'unknown'] || current?.promptLang}
            </span>
          </div>
          <p className="break-words text-[11px] leading-relaxed text-haze-500">{current?.promptSent}</p>
          {current?.promptMismatch && (
            <p className="flex items-start gap-1 text-[11px] text-amber-700/90">
              <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              上游生成服务对中文支持有限；原文不会被改写，但效果可能不稳。可改用英文关键词，或换用中文原生的生成模型。
            </p>
          )}
        </section>
      )}

      <section className="space-y-2">
        {generation.error && (
          <div className="space-y-2 rounded-xl border border-rose-400/30 bg-rose-500/10 px-2.5 py-2 text-[11px] text-rose-600">
            <p className="flex items-start gap-1.5">
              <XCircle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
              <span>{generation.error}</span>
            </p>
            {generation.interrupted && (
              <p className="leading-relaxed text-rose-600/90">
                请先在左侧作品列表确认是否已有产物；重新生成会创建新任务，不会覆盖旧任务 ID。
              </p>
            )}
            {generation.retryableRequest && (
              <button
                onClick={() => void retryGenerate()}
                className="btn-soft w-full py-1.5 text-[11px]"
              >
                <RefreshCw className="h-3.5 w-3.5" /> 按原参数重新生成
              </button>
            )}
          </div>
        )}
        {generation.message && !generation.error && (
          <p className="text-[11px] leading-relaxed text-haze-500">{generation.message}</p>
        )}
        {!generation.running && generation.waitingStopped && generation.retryableRequest && (
          <button onClick={() => void retryGenerate()} className="btn-ghost w-full py-2 text-xs">
            <RefreshCw className="h-3.5 w-3.5" /> 重新生成（新任务 ID）
          </button>
        )}
        {generation.running ? (
          <button onClick={cancelGenerate} className="btn-danger w-full py-2.5 text-sm">
            <Loader2 className="h-4 w-4 animate-spin" /> 停止等待（后端可能继续）
          </button>
        ) : (
          <button onClick={() => void generate()} disabled={!prompt.trim()} className="btn-primary w-full py-2.5 text-sm">
            <Wand2 className="h-4 w-4" /> 开始生成
          </button>
        )}
        {current?.layersDir && (
          <button onClick={() => setStage('layers')} className="btn-ghost w-full py-2">
            查看图层
          </button>
        )}
      </section>
    </div>
  );
}
