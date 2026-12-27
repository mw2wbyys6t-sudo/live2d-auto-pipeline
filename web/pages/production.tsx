import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import dynamic from 'next/dynamic';
import Head from 'next/head';
import Link from 'next/link';
import { useRouter } from 'next/router';
import { ArrowLeft, Download, Layers, Loader2, Pause, Play, RefreshCw, Upload, X } from 'lucide-react';
import { apiClient } from '../lib/api-client';
import { APP_NAME } from '../lib/brand';
import { productionClient, PRODUCTION_LABELS as LABEL, PRODUCTION_STAGES, type ProductionJob, type ProductionList, type ProductionOptions } from '../lib/production-client';
import type { Live2DPlayer } from '../lib/live2d-player';

const ModelCanvas = dynamic(() => import('../components/ModelCanvas'), { ssr: false });
const DEFAULT_OPTIONS: ProductionOptions = { tier: 'standard', priority: 0, max_retries: 0, time_budget_seconds: 0, compute_rate_per_hour: 0, compute_budget: 0 };
const seconds = (value: number) => `${Math.floor(value / 60)}分 ${Math.floor(value % 60)}秒`;
const message = (error: unknown) => error instanceof Error ? error.message : String(error);

export default function ProductionPage() {
  const router=useRouter();
  const [list, setList] = useState<ProductionList | null>(null);
  const [selected, setSelected] = useState('');
  const [job, setJob] = useState<ProductionJob | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [options, setOptions] = useState<ProductionOptions>(DEFAULT_OPTIONS);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [filter, setFilter] = useState('all');
  const [offset,setOffset]=useState(0);
  const [refreshError,setRefreshError]=useState('');
  const [wireframe, setWireframe] = useState(false);
  const [previewError, setPreviewError] = useState('');
  const [fps, setFps] = useState(0);
  const canvas = useRef<Live2DPlayer|null>(null);
  const clock = useRef(0);
  const directory = useRef<HTMLInputElement>(null);
  const [revision, setRevision] = useState(0);
  const [report, setReport] = useState<Record<string, unknown> | null>(null);
  const [actionEvidence, setActionEvidence] = useState('');

  useEffect(()=>{if(typeof router.query.job==='string')setSelected(router.query.job);},[router.query.job]);

  useEffect(() => { directory.current?.setAttribute('webkitdirectory', ''); }, []);
  useEffect(() => {
    const controller = new AbortController();
    let pending = false;
    async function refresh() {
      if (pending) return;
      pending = true;
      try {
        const data = await productionClient.list(controller.signal,offset);
        if (!controller.signal.aborted) { setList(data); setRefreshError(''); }
      } catch (e) { if (!controller.signal.aborted) setRefreshError(`队列刷新失败，现有数据可能过期。${message(e)}`); }
      finally { pending = false; }
    }
    void refresh(); const timer = setInterval(refresh, 3000);
    return () => { controller.abort(); clearInterval(timer); };
  }, [revision,offset]);

  useEffect(() => {
    if (!selected) { setJob(null); return; }
    const controller = new AbortController(); let pending = false;
    setJob(null); setPreviewError('');
    async function refresh() {
      if (pending) return;
      pending = true;
      try { const data = await productionClient.get(selected, controller.signal); if (!controller.signal.aborted) setJob(data); }
      catch (e) { if (!controller.signal.aborted) setError(message(e)); }
      finally { pending = false; }
    }
    void refresh(); const timer = setInterval(refresh, 2500);
    return () => { controller.abort(); clearInterval(timer); };
  }, [selected, revision]);

  const reportPath = job?.checkpoints?.validation?.data.report;
  useEffect(() => {
    setReport(null);
    setActionEvidence('');
    if (!selected || typeof reportPath !== 'string') return;
    const controller = new AbortController();
    fetch(productionClient.artifact(selected, reportPath), { signal: controller.signal, cache: 'no-store' })
      .then(response => { if (!response.ok) throw new Error('质量报告读取失败'); return response.json(); })
      .then(data => { if (!controller.signal.aborted) setReport(data); })
      .catch(e => { if (!controller.signal.aborted) setError(message(e)); });
    return () => controller.abort();
  }, [selected, reportPath]);

  function choose(event: ChangeEvent<HTMLInputElement>) {
    const next = Array.from(event.target.files || []).filter(file => /\.(png|jpe?g|webp)$/i.test(file.name));
    setFiles(next); event.target.value = '';
    setNotice(next.length ? `已选择 ${next.length} 张图片，原文件会保留。` : '请选择 PNG、JPEG 或 WebP 图片。');
  }

  async function start() {
    if (!files.length || busy) return;
    setBusy(true); setError('');
    const paths: string[] = [], failed: string[] = [];
    try {
      // Small sequential uploads keep a large folder from saturating RAM.
      for (let i = 0; i < files.length; i++) {
        setNotice(`正在上传 ${i + 1} / ${files.length} · ${files[i].name}`);
        try { paths.push((await apiClient.uploadImage(files[i])).path); }
        catch (e) { failed.push(`${files[i].name} · ${message(e)}`); }
      }
      let accepted = 0;
      for (let i = 0; i < paths.length; i += 100) {
        const data = await productionClient.create(paths.slice(i, i + 100), options);
        accepted += data.jobs.length;
        failed.push(...data.rejected.map(item => `第 ${i + item.index + 1} 个文件 · ${item.error}`));
        if (data.jobs[0]) setSelected(data.jobs[0].id);
      }
      setNotice(`已提交 ${accepted} 个任务。${failed.length ? `${failed.length} 项未成功，请查看提示。` : ''}`);
      if (failed.length) setError(failed.join('\n'));
      if (accepted) { setFiles([]); setRevision(value => value + 1); }
    } catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }

  async function control(action: string, value = 0) {
    if (!job || busy) return;
    setBusy(true); setError('');
    try { setJob(await productionClient.control(job.id, action, value)); setRevision(n => n + 1); }
    catch (e) { setError(message(e)); }
    finally { setBusy(false); }
  }
  async function editLayers(){
    if(!job||busy)return;
    setBusy(true);setError('');
    try {
      const work=await productionClient.workbench(job.id);
      await router.push('/studio?work='+encodeURIComponent(work.id)+'&mode=layers');
    }catch(error){setError(message(error));}finally{setBusy(false);}
  }
  async function adoptLayers(){
    if(!job||busy)return;
    setBusy(true);setError('');
    try {
      const work=await productionClient.workbench(job.id);
      setJob(await productionClient.adoptLayers(job.id,work.id,work.layers_dir));
      setNotice('已保存精修快照，从图层导出开始重新绑定与检查。旧版本及原始产物保留。');
      setRevision(value=>value+1);
    }catch(error){setError(message(error));}finally{setBusy(false);}
  }

  const model = job?.checkpoints?.rig?.data.model3;
  const source = job?.checkpoints?.analysis?.data.source;
  const issues = (report?.issues || []) as Array<{ id: string; severity: string; part?: string; detail?: unknown }>;
  const checks = (report?.checks || []) as Array<{ id: string; status: string }>;
  const actions = (report?.actions || []) as Array<{ id: string; status: string; execution_status?: string; visual_status?: string; evidence?: string[]; remaining?: string[]; missing_parameters?: string[] }>;
  const selectedAction = actions.find(action => action.id === actionEvidence);
  const validationArtifacts = new Set(job?.checkpoints?.validation?.artifacts.map(artifact => artifact.path) || []);
  const evidenceLinks = (selectedAction?.evidence || []).flatMap(path => {
    if (!job || typeof reportPath !== 'string' || typeof path !== 'string' || path.startsWith('/') || path.includes('\\') || path.split('/').some(part => !part || part === '.' || part === '..')) return [];
    const artifact = reportPath.slice(0, reportPath.lastIndexOf('/') + 1) + path;
    return validationArtifacts.has(artifact) ? [{ path, url: productionClient.artifact(job.id, artifact) }] : [];
  });
  const visible = list?.jobs.filter(item => filter === 'all' || item.status === filter) || [];
  const active = job && ['queued', 'running'].includes(job.status);

  return <div className="studio-dark app-bg production-shell min-h-screen text-haze-200">
    <Head><title>{APP_NAME} · 批量生产</title></Head>
    <header className="production-header">
      <Link href="/studio" className="btn-ghost"><ArrowLeft size={14} /> 返回工作台</Link>
      <div><h1 className="text-sm font-semibold tracking-wide">批量生产工作台</h1><p className="mt-1 text-[10px] text-haze-500">本地分层 · 遮挡补画 · 自动绑定 · 产物回读</p></div>
      <div className="ml-auto flex gap-2"><span className="chip">并发 {list?.concurrency ?? 1}</span><Link href="/tasks" className="btn-ghost">图像生成任务</Link></div>
    </header>
    <div className="production-grid">
      <aside className="production-panel space-y-5 p-4" aria-label="生产配置">
        <div className="flex items-center gap-2 text-xs font-semibold"><Upload size={15} /> 输入与生产配置</div>
        <div className="grid grid-cols-2 gap-2">
          <label className={`btn-ghost cursor-pointer ${busy ? 'pointer-events-none opacity-50' : ''}`}>选择图片<input aria-label="选择批量图片" className="sr-only" type="file" multiple accept="image/png,image/jpeg,image/webp" disabled={busy} onChange={choose} /></label>
          <label className={`btn-ghost cursor-pointer ${busy ? 'pointer-events-none opacity-50' : ''}`}>选择文件夹<input ref={directory} aria-label="选择图片文件夹" className="sr-only" type="file" multiple disabled={busy} onChange={choose} /></label>
        </div>
        {!!files.length && <ul className="max-h-32 space-y-1 overflow-auto text-[10px] text-haze-400">{files.map((file, i) => <li className="truncate" key={`${file.name}-${i}`}>{file.name} · {(file.size / 1048576).toFixed(1)} MB</li>)}</ul>}
        <label className="block space-y-2 text-xs">质量等级<select className="field" value={options.tier} disabled={busy} onChange={e => setOptions({ ...options, tier: e.target.value as ProductionOptions['tier'] })}><option value="fast">快速 · 标准分层细度</option><option value="standard">标准 · 高细度分层</option><option value="professional">专业 · 高细度并严格人工验收</option></select></label>
        <p className="text-[10px] leading-5 text-haze-500">三个等级均执行 PSD、模型与文件回读。专业级仍需完成动态视觉验收，选择等级不会自动提高验收结果。</p>
        <div className="grid grid-cols-2 gap-3">
          <NumberField label="优先级" value={options.priority} min={-100} max={100} onChange={priority => setOptions({ ...options, priority })} />
          <NumberField label="自动重试次数" value={options.max_retries} min={0} max={3} onChange={max_retries => setOptions({ ...options, max_retries })} />
          <NumberField label="总时间预算 / 秒" value={options.time_budget_seconds} onChange={time_budget_seconds => setOptions({ ...options, time_budget_seconds })} />
          <NumberField label="本地计算单价 / 时" value={options.compute_rate_per_hour} step="0.01" onChange={compute_rate_per_hour => setOptions({ ...options, compute_rate_per_hour })} />
          <NumberField label="计算费用预算" value={options.compute_budget} step="0.01" onChange={compute_budget => setOptions({ ...options, compute_budget })} />
        </div>
        <p className="text-[10px] leading-5 text-haze-500">预算为 0 表示不限。费用按你填写的本地计算单价估算，当前流程不调用付费图像 API。失败与取消的阶段耗时也会计入。</p>
        <button className="btn-primary w-full" disabled={busy || !files.length} onClick={() => void start()}>{busy ? <Loader2 size={14} className="animate-spin" /> : <Play size={14} />} 提交 {files.length || ''} 个任务</button>
        {notice && <p role="status" className="text-[11px] leading-5 text-haze-400">{notice}</p>}
        <div className="production-divider" />
        <h2 className="text-xs font-semibold">累计生产统计</h2>
        <dl className="space-y-3 text-[11px]"><Metric label="任务数" value={list?.total ?? '—'} /><Metric label="实测阶段耗时" value={seconds(list?.summary.measured_seconds || 0)} /><Metric label="估算计算费用" value={(list?.summary.estimated_compute_cost || 0).toFixed(4)} /><Metric label="已验收合格" value={list?.summary.qualified ?? 0} /><Metric label="每个合格模型成本" value={list?.summary.cost_per_qualified == null ? '尚无合格样本' : list.summary.cost_per_qualified.toFixed(4)} /><Metric label="中断且未测量的尝试" value={list?.summary.unmeasured_attempts ?? 0} /></dl>
        {!!list?.skipped && <p className="text-xs text-rose-600">有 {list.skipped} 条历史记录无法读取，原文件已保留。</p>}
      </aside>

      <main className="flex min-w-0 flex-col gap-3 p-4">
        <div className="flex items-center justify-between"><h2 className="text-sm font-semibold">生产队列 <span className="ml-2 text-xs text-haze-500">{visible.length} / {list?.total ?? 0}</span></h2><select aria-label="筛选任务状态" className="field !w-auto" value={filter} onChange={e => setFilter(e.target.value)}><option value="all">全部状态</option>{['queued', 'running', 'paused', 'review_required', 'blocked', 'failed', 'interrupted', 'cancelled', 'budget_exceeded'].map(status => <option key={status} value={status}>{LABEL[status]}</option>)}</select></div>
        {error && <div role="alert" className="max-h-40 overflow-auto whitespace-pre-wrap rounded-md border border-rose-400/40 bg-rose-400/10 p-3 text-xs text-rose-600">{error}</div>}
        {refreshError&&<p role="alert" className="text-xs text-rose-300">{refreshError}</p>}
        <div className="production-queue" aria-label="生产任务列表">
          {!visible.length && <div className="flex min-h-36 flex-col items-center justify-center gap-3 text-xs text-haze-500"><Layers size={25} /><span>从左侧选择你的角色立绘，开始第一批任务。</span></div>}
          {visible.map(item => <button key={item.id} onClick={() => setSelected(item.id)} aria-pressed={selected === item.id} className="production-job">
            <span className="min-w-0 flex-1"><strong className="block truncate text-xs font-medium">{item.name}</strong><span className="mt-1 block text-[10px] text-haze-500">{LABEL[item.stage] || item.stage} · {seconds(item.measured_seconds)}</span></span>
            <span className="w-24"><span className="block text-right text-[10px]">{LABEL[item.status] || item.status}</span><span className="mt-2 block h-1 rounded bg-white/10"><span className="block h-full rounded bg-[#ad99ff]" style={{ width: `${Math.max(0, Math.min(100, item.progress))}%` }} /></span></span>
          </button>)}
        </div>
        {(list?.total||0)>100&&<nav className="flex items-center justify-between gap-2 text-xs" aria-label="生产队列分页"><button className="btn-ghost" disabled={offset===0} onClick={()=>setOffset(Math.max(0,offset-100))}>上一页</button><span>{Math.floor(offset/100)+1} / {Math.ceil((list?.total||0)/100)}</span><button className="btn-ghost" disabled={offset+100>=(list?.total||0)} onClick={()=>setOffset(offset+100)}>下一页</button></nav>}
        <section className="production-preview relative min-h-80 flex-1" aria-label="生产模型预览" onPointerMove={e => canvas.current?.setGazePoint(e.clientX, e.clientY)} onPointerLeave={() => canvas.current?.clearGazeTarget()}>
          {typeof model === 'string' && job ? <ModelCanvas key={job.id+model} onReady={player=>{canvas.current=player;}} modelUrl={productionClient.artifact(job.id, model)} wireframe={wireframe} onError={setPreviewError} onFrame={() => { if (performance.now() - clock.current > 1000) { clock.current = performance.now(); setFps(canvas.current?.fps || 0); } }} />
            : typeof source === 'string' && job ? <img src={productionClient.artifact(job.id, source)} alt="当前生产任务的原始立绘" className="h-full max-h-[50vh] w-full object-contain p-5" />
              : <p className="absolute inset-0 flex items-center justify-center p-6 text-center text-xs text-haze-500">选择任务后查看原图、分层进度与真实绑定预览。</p>}
          {typeof model === 'string' && <div className="absolute left-3 top-3 flex gap-2"><button className="btn-ghost" aria-pressed={wireframe} onClick={() => setWireframe(!wireframe)}>网格</button><button className="btn-ghost" onClick={() => canvas.current?.setInputSource('inspection-blink', { ParamEyeLOpen: 0, ParamEyeROpen: 0 }, { priority: 90, ttl: .12, fadeIn: .04, fadeOut: .16 })}>眨眼</button><button className="btn-ghost" onClick={() => canvas.current?.playMotion('idle')}>待机</button></div>}
          {previewError && <p role="alert" className="absolute bottom-3 left-3 right-3 rounded bg-black/80 p-3 text-xs text-rose-300">{previewError}</p>}
          {typeof model === 'string' && <span className="absolute bottom-3 right-3 rounded bg-black/60 px-2 py-1 text-[10px] text-white">{fps.toFixed(0)} FPS · 内置网格渲染器</span>}
        </section>
      </main>

      <aside className="production-panel overflow-auto p-4" aria-label="任务详情与质量报告">
        {!job ? <p className="text-xs text-haze-500">选择一个任务，查看阶段证据与产物。</p> : <div className="space-y-5">
          <div><h2 className="break-all text-sm font-semibold">{job.name}</h2><p className="mt-2 break-all text-[10px] text-haze-500">{job.id}</p><span className="chip mt-3">{LABEL[job.status] || job.status}</span></div>
          <div className="flex flex-wrap gap-2">
            {job.checkpoints?.layers&&<button className="btn-primary" disabled={busy} onClick={()=>void editLayers()}>编辑图层副本</button>}
            {job.checkpoints?.layers&&<button className="btn-ghost" disabled={busy||!!active} onClick={()=>void adoptLayers()}>采用工作台精修并重跑</button>}
            {active && <button className="btn-ghost" disabled={busy} onClick={() => void control('pause')}><Pause size={12} /> 暂停</button>}
            {['paused', 'interrupted', 'failed', 'cancelled', 'budget_exceeded'].includes(job.status) && <button className="btn-ghost" disabled={busy} onClick={() => void control('resume')}><Play size={12} /> 继续</button>}
            {['queued', 'running', 'paused', 'interrupted'].includes(job.status) && <button className="btn-ghost" disabled={busy} onClick={() => void control('cancel')}><X size={12} /> 取消</button>}
            <button className="btn-ghost" disabled={busy} onClick={() => void control('priority', Math.min(100, job.options.priority + 10))}>提高优先级</button>
          </div>
          {job.error && <p className="break-words text-xs text-rose-600">{job.error}</p>}
          <ol className="space-y-3 text-xs">{PRODUCTION_STAGES.map((stage, index) => <li key={stage} className="flex items-center gap-2"><span className={`flex h-5 w-5 items-center justify-center rounded border text-[10px] ${job.checkpoints?.[stage] ? 'border-mint-400/40 text-mint-300' : 'border-white/15 text-haze-500'}`}>{job.checkpoints?.[stage] ? '✓' : index + 1}</span><span className="flex-1">{LABEL[stage]}</span><button title={`保留旧文件，从${LABEL[stage]}重新生产`} className="btn-icon !p-1" disabled={busy || job.status === 'running'} onClick={() => void control('rebuild', index)}><RefreshCw size={12} /></button></li>)}</ol>
          {!!checks.length && <section className="space-y-2"><h3 className="text-xs font-semibold">产物检查</h3>{checks.map(check => <div className="flex justify-between gap-2 text-[10px]" key={check.id}><span>{check.id}</span><span className={check.status === 'passed' ? 'text-mint-300' : 'text-rose-300'}>{check.status === 'passed' ? '通过' : '未通过'}</span></div>)}</section>}
          {!!issues.length && <section className="space-y-2"><h3 className="text-xs font-semibold">需要处理的区域 · {issues.length}</h3>{issues.map((issue, index) => <details key={index} className="rounded border border-white/10 p-2 text-[10px]"><summary className="cursor-pointer">{issue.severity === 'blocker' ? '阻塞' : '复核'} · {issue.part || issue.id}</summary><pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap break-all text-haze-500">{JSON.stringify(issue.detail, null, 2)}</pre></details>)}</section>}
          {!!actions.length && <details className="text-[11px]"><summary className="cursor-pointer">动态验收动作集 · {actions.length} 项</summary><p className="my-2 leading-5 text-haze-500">连续播放会保存无声视频、参数记录和采样图。视觉质量、真实鼠标事件及桌面交互分别验收。</p><ul className="space-y-1">{actions.map(action => <li key={action.id}><button type="button" aria-pressed={actionEvidence === action.id} className={`flex w-full justify-between gap-2 rounded px-2 py-1 text-left ${actionEvidence === action.id ? 'bg-violet-500/20' : 'hover:bg-white/5'}`} onClick={() => setActionEvidence(action.id)}><span>{action.id}</span><span className="shrink-0 text-haze-500">{action.status === 'not_run' ? '待测试' : action.status === 'review_required' ? '待视觉验收' : action.status === 'failed' ? '失败' : action.status}</span></button></li>)}</ul>{selectedAction && <section aria-label="动作验证证据" className="mt-3 space-y-2 rounded border border-white/10 p-2"><h4 className="break-all font-semibold">{selectedAction.id}</h4>{selectedAction.missing_parameters?.length ? <p className="break-all text-amber-300">模型缺少参数 · {selectedAction.missing_parameters.join(', ')}</p> : null}{selectedAction.remaining?.map(item => <p className="leading-5 text-haze-400" key={item}>{item}</p>)}{evidenceLinks.map(item => /\.(?:mp4|webm)$/i.test(item.path) ? <div key={item.path}><video key={item.path} aria-label={`${selectedAction.id} 无声动作视频`} className="w-full rounded bg-black/30" src={item.url} controls muted playsInline preload="none" /><a href={item.url} download className="btn-ghost">下载无声动作视频</a></div> : /\.(?:jpg|png)$/i.test(item.path) ? <a key={item.path} href={item.url} target="_blank" rel="noopener noreferrer"><img className="w-full rounded" src={item.url} alt={`${selectedAction.id} 连续帧采样`} loading="lazy" /></a> : <a className="btn-ghost break-all" key={item.path} href={item.url} download>下载参数与逐帧检查</a>)}{!evidenceLinks.length && <p className="leading-5 text-haze-500">该项尚无可用播放证据。</p>}</section>}</details>}
          <section className="space-y-2"><h3 className="text-xs font-semibold">产物下载</h3>{Object.values(job.checkpoints || {}).flatMap(checkpoint => checkpoint.artifacts).filter(artifact => /\.(zip|psd)$|quality-report\.json$|semantic_graph\.json$/.test(artifact.path)).map(artifact => <a className="btn-ghost !flex !justify-start break-all" key={artifact.path} href={productionClient.artifact(job.id, artifact.path)} download><Download size={12} className="shrink-0" /><span className="truncate">{artifact.path.split('/').pop()}</span></a>)}<p className="text-[10px] leading-5 text-haze-500">候选包保留质量报告。Cubism Editor 与 VTube Studio 的宿主验收需要单独执行。</p></section>
          <details className="text-xs"><summary className="cursor-pointer">全部尝试与耗时</summary><ul className="mt-3 space-y-2">{job.attempts?.map((attempt, index) => <li key={index} className="text-[10px] text-haze-400">{index + 1}. {LABEL[attempt.stage]} · {attempt.status} · {attempt.wall_seconds == null ? '未测量' : seconds(attempt.wall_seconds)}{attempt.error && <p className="mt-1 break-all text-rose-300">{attempt.error}</p>}</li>)}</ul></details>
        </div>}
      </aside>
    </div>
  </div>;
}

function NumberField({ label, value, onChange, min = 0, max, step = '1' }: { label: string; value: number; onChange: (value: number) => void; min?: number; max?: number; step?: string }) {
  return <label className="block space-y-2 text-[10px] text-haze-400">{label}<input className="field" type="number" min={min} max={max} step={step} value={value} onChange={event => { const number = Number(event.target.value); if (Number.isFinite(number)) onChange(number); }} /></label>;
}
function Metric({ label, value }: { label: string; value: string | number }) { return <div className="flex justify-between gap-2"><dt className="text-haze-500">{label}</dt><dd className="text-right tabular-nums">{value}</dd></div>; }
