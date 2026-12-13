import { useEffect, useState } from 'react';
import Link from 'next/link';
import { apiClient, type ExportedModelInfo, type GenerationRecord } from '../lib/api-client';
import type { Character } from '../types';

export default function ResourcesPage() {
  const [allWorks, setWorks] = useState<GenerationRecord[]>([]);
  const [allModels, setModels] = useState<ExportedModelInfo[]>([]);
  const [allCharacters, setCharacters] = useState<Character[]>([]);
  const [query, setQuery] = useState('');
  const match = (...fields: unknown[]) => fields.join(' ').toLowerCase().includes(query.trim().toLowerCase());
  const works = allWorks.filter(w => match(w.name, w.character_id, w.id));
  const models = allModels.filter(m => match(m.name, m.output_dir));
  const characters = allCharacters.filter(c => match(c.name, c.description, c.id));
  const [errors, setErrors] = useState<string[]>([]);
  const [busy, setBusy] = useState(true);

  const load = async () => {
    setBusy(true);
    setErrors([]);
    setWorks([]);
    setModels([]);
    setCharacters([]);
    const results = await Promise.allSettled([
      apiClient.listGenerations(200, { throwOnError: true }),
      // listExportedModels 会把请求失败转为空列表，此处保留同一真实接口的错误。
      (async (): Promise<ExportedModelInfo[]> => {
        const response = await fetch(`${apiClient.baseURL}/api/generations/models`, { signal: AbortSignal.timeout(15000) });
        if (!response.ok) throw new Error(`模型列表请求失败（HTTP ${response.status}）`);
        const body = await response.json();
        if (body.success === false || body.error) throw new Error(body.error || body.message || '模型列表读取失败');
        const data = body.data ?? body;
        if (!Array.isArray(data.models)) throw new Error('模型列表响应格式无效');
        return data.models;
      })(),
      apiClient.getCharacters(15000),
    ]);
    if (results[0].status === 'fulfilled') setWorks(results[0].value);
    if (results[1].status === 'fulfilled') setModels(results[1].value);
    if (results[2].status === 'fulfilled') setCharacters(results[2].value);
    const labels = ['作品', '模型', '角色'];
    setErrors(results.flatMap((result, index) => result.status === 'rejected' ? [`${labels[index]}加载失败，${result.reason instanceof Error ? result.reason.message : '未知错误'}`] : []));
    setBusy(false);
  };

  useEffect(() => { void load(); }, []);

  return (
    <div className="mx-auto max-w-6xl space-y-6 p-6">
      <header className="flex flex-wrap items-start justify-between gap-3"><div><h1 className="text-2xl font-semibold text-haze-100">资源中心</h1><p className="mt-2 text-sm text-haze-500">从后端查询最近 200 个作品、已导出模型与角色。数量仅表示记录存在，产物可用性需在对应页面确认。</p></div><button className="btn-ghost" disabled={busy} onClick={() => void load()}>{busy ? '读取中…' : '刷新资源'}</button></header>
      <input className="field w-full" type="search" value={query} aria-label="搜索资源" placeholder="搜索角色、作品名、ID 或模型目录" onChange={e => setQuery(e.target.value)} />
      {errors.length > 0 && <div role="alert" className="space-y-1 text-sm text-rose-600">{errors.map((error) => <p key={error}>{error}</p>)}</div>}
      <section className="panel space-y-4 p-5"><h2 className="font-medium text-haze-200">作品 · {works.length}</h2>
        {!busy && works.length === 0 && <p className="text-sm text-haze-500">{query.trim() ? '无匹配结果' : errors.some((error) => error.startsWith('作品')) ? '列表不可用，请重试。' : '还没有作品。可进入工作台生成或导入图片。'}</p>}
        <ul className="space-y-3">{works.map((work, index) => <li key={work.id || `${work.image_path}-${index}`} className="flex flex-wrap items-center justify-between gap-3 border-b border-black/[0.06] pb-3"><div className="min-w-0"><p className="text-sm text-haze-200">{work.name || work.character_id || '未命名作品'}</p><p className="break-all text-xs text-haze-500">{work.created_at || '未返回创建时间'}{work.incomplete ? ' · 后续阶段未完整完成' : ''}{work.fallback ? ' · 降级产物' : ''}</p></div><Link className="btn-ghost" href={work.id ? `/studio?work=${encodeURIComponent(work.id)}` : '/models'}>{work.id ? '打开作品' : '在模型库查看'}</Link></li>)}</ul>
        <Link className="btn-ghost inline-flex" href="/studio">进入工作台</Link>
      </section>
      <section className="panel space-y-4 p-5"><h2 className="font-medium text-haze-200">已导出模型 · {models.length}</h2>
        {!busy && models.length === 0 && <p className="text-sm text-haze-500">{query.trim() ? '无匹配结果' : errors.some((error) => error.startsWith('模型')) ? '列表不可用，请重试。' : '没有已导出的模型记录。'}</p>}
        <ul className="space-y-3">{models.map((model) => {
          const matchingWorks = allWorks.filter((work) => work.id && (
            (model.model3_json && work.model3_json === model.model3_json) ||
            (model.model3_url && work.model3_url === model.model3_url) ||
            work.models?.some((entry) => (
              (model.model3_json && entry.model3_json === model.model3_json) ||
              (model.model3_url && entry.model3_url === model.model3_url)
            ))
          ));
          const workId = matchingWorks.length === 1 ? matchingWorks[0].id : undefined;
          return (
            <li key={model.model3_json} className="space-y-2 border-b border-black/[0.06] pb-3">
              <p className="text-sm text-haze-200">{model.name || '未命名模型'}</p>
              <p className="break-all text-xs text-haze-500">模型目录 {model.output_dir || '后端未返回'}</p>
              <div className="flex flex-wrap gap-3">
                {model.model3_url && <a className="btn-ghost" href={model.model3_url} target="_blank" rel="noreferrer">查看模型 JSON</a>}
                {workId && <Link className="btn-ghost" href={`/studio?work=${encodeURIComponent(workId)}&mode=modeling`}>进入作品模型工作区</Link>}
              </div>
              {!workId && <p className="text-xs text-haze-500">无法确定对应作品，请在工作区选择作品与模型后预览。{!model.model3_url && '后端未返回可查看的模型 JSON 链接。'}</p>}
            </li>
          );
        })}</ul>
      </section>
      <section className="panel space-y-4 p-5"><h2 className="font-medium text-haze-200">角色 · {characters.length}</h2>
        {!busy && characters.length === 0 && <p className="text-sm text-haze-500">{query.trim() ? '无匹配结果' : errors.some((error) => error.startsWith('角色')) ? '列表不可用，请重试。' : '还没有角色，可进入项目页创建。'}</p>}
        <ul className="space-y-3">{characters.map((character) => <li key={character.id} className="flex flex-wrap items-center justify-between gap-3 border-b border-black/[0.06] pb-3"><div><p className="text-sm text-haze-200">{character.name || '未命名角色'}</p><p className="text-xs text-haze-500">{character.description}</p></div><Link className="btn-ghost" href={`/characters/${encodeURIComponent(character.id)}`}>查看角色</Link></li>)}</ul>
        <Link className="btn-ghost inline-flex" href="/characters">管理项目与角色</Link>
      </section>
    </div>
  );
}
