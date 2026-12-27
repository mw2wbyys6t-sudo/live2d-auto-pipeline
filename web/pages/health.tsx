import { useEffect, useState } from 'react';
import { CheckCircle2, XCircle, Copy, RefreshCw, FolderOpen, Download, Ban } from 'lucide-react';
import { apiClient, type DiagnosticsReport, type OptionalModel, type CapabilityGroup } from '../lib/api-client';
import { APP_NAME } from '../lib/brand';

/**
 * 环境自检页（P2）：逐条绿/红展示解释器、脚本目录、产物可写、面捕三件套、
 * 回环绑定，提供诊断信息、日志目录与按需依赖安装。
 */
export default function HealthPage() {
  const [report, setReport] = useState<DiagnosticsReport | null>(null);
  const [models, setModels] = useState<OptionalModel[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState('');
  const [actionError, setActionError] = useState('');
  const [acceptedLicenses, setAcceptedLicenses] = useState<Record<string, boolean>>({});
  const [capabilities, setCapabilities] = useState<CapabilityGroup[]|null>(null);
  const [capabilityError,setCapabilityError] = useState('');
  const [installing,setInstalling] = useState('');

  // 失败必须落到界面上：此前这里没有 try/catch，Promise.all 一旦被超时/断网
  // 拒绝，setLoading(false) 永远不执行，页面就一直停在「正在检查…」——
  // 用户看不出是后端慢、代理超时还是没有后端。
  const load = async () => {
    setLoading(true);
    setLoadError('');
    // 两个请求互不依赖：一个失败不该把另一个的结果一起吞掉，更不能让
    // setLoading(false) 被跳过（那就是此前「永远正在检查…」的根因）。
    const [r, m, capabilitiesResult] = await Promise.allSettled([
      apiClient.getDiagnostics(),
      apiClient.listOptionalModels(),
      apiClient.getCapabilities(),
    ]);
    if (r.status === 'fulfilled') {
      setReport(r.value);
      if (!r.value) {
        setLoadError('后端未返回诊断结果（可能仍在启动，或探测超时）');
      }
    } else {
      setLoadError(r.reason instanceof Error ? r.reason.message : '诊断请求失败');
    }
    if (m.status === 'fulfilled') setModels(m.value);
    if (capabilitiesResult.status==='fulfilled') {setCapabilities(capabilitiesResult.value);setCapabilityError('');}
    else setCapabilityError(capabilitiesResult.reason instanceof Error?capabilitiesResult.reason.message:'可选运行时探测失败');
    setLoading(false);
  };

  // 刷新可选模型列表：后端不可达/超时时静默保留旧列表，避免在按钮流程和
  // 轮询定时器里抛出 unhandled rejection（早先 startModel/cancelModel 在
  // try/catch 之外直接 await，断网即崩溃且状态不刷新）。
  const refreshModels = async () => {
    try {
      setModels(await apiClient.listOptionalModels());
    } catch {
      /* 保持当前列表；错误由调用方或下一轮轮询反映 */
    }
  };

  // 下载中时每 2s 轮询进度；空闲/就绪不轮询。
  useEffect(() => {
    const anyDownloading = models?.some((m) => m.state === 'downloading');
    if (!anyDownloading) return;
    const id = setInterval(() => {
      void refreshModels();
    }, 2000);
    return () => clearInterval(id);
  }, [models]);

  useEffect(()=>{
    const running=capabilities?.filter(item=>item.job_status==='running')||[];
    if(!running.length)return;
    let cancelled=false;
    const timer=setTimeout(()=>{
      void Promise.all(running.map(async item=>({group:item.group,status:await apiClient.capabilityInstallStatus(item.group)})))
        .then(async states=>{
          if(cancelled)return;
          setCapabilityError('');
          if(states.some(item=>item.status?.status!=='running')){
            const result=await apiClient.getCapabilities();if(!cancelled)setCapabilities(result);
          }else setCapabilities(previous=>previous?.map(item=>({...item}))||null);
        }).catch(error=>{if(!cancelled){
          setCapabilityError(error instanceof Error?error.message:'运行时状态读取失败，将重试');
          setCapabilities(previous=>previous?.map(item=>({...item}))||null);
        }});
    },3000);
    return()=>{cancelled=true;clearTimeout(timer);};
  },[capabilities]);

  const installRuntime=async(group:string)=>{
    setInstalling(group);setCapabilityError('');
    try{
      await apiClient.installCapability(group);
      setCapabilities(previous=>previous?.map(item=>item.group===group?{...item,job_status:'running',job_error:undefined}:item)||null);
    }catch(error){setCapabilityError(error instanceof Error?error.message:'运行时安装失败');}
    finally{setInstalling('');}
  };

  useEffect(() => {
    void load();
  }, []);

  // 后端拒绝（例如降级模式不支持在线下载）时必须把原因显示出来：
  // 早先这里把异常吞掉，用户点了「下载」却毫无反应。
  const startModel = async (model: OptionalModel) => {
    setActionError('');
    try {
      await apiClient.startOptionalModel(model.name, acceptedLicenses[model.name] ? model.license : undefined);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '下载失败');
    }
    await refreshModels();
  };
  const cancelModel = async (name: string) => {
    setActionError('');
    try {
      await apiClient.cancelOptionalModel(name);
    } catch (e) {
      setActionError(e instanceof Error ? e.message : '取消失败');
    }
    await refreshModels();
  };

  const copyDiagnostics = async () => {
    if (!report) return;
    const lines = [
      `${APP_NAME} ${report.version} (${report.os})`,
      `监听: ${report.host}:${report.port}`,
      // 路径必须进剪贴板：反馈问题时最常被追问的就是"日志在哪、产物写到哪"，
      // 只带 checks 列表的话，对方仍然不知道去哪找 live2d.log。
      `日志目录: ${report.log_dir || '(未上报)'}`,
      `产物目录: ${report.output_dir || '(未上报)'}`,
      ...report.checks.map((c) =>
        `${c.ok ? '✅' : '❌'} ${c.label}${c.detail ? ` — ${c.detail}` : ''}${c.issues?.length ? ` [${c.issues.join('; ')}]` : ''}`,
      ),
    ];
    const text = lines.join('\n');
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch {
      // 非安全上下文或权限受限时回退到临时 textarea + execCommand。
      try {
        const area = document.createElement('textarea');
        area.value = text;
        area.style.position = 'fixed';
        area.style.opacity = '0';
        document.body.appendChild(area);
        area.select();
        ok = document.execCommand('copy');
        document.body.removeChild(area);
      } catch {
        ok = false;
      }
    }
    if (ok) {
      setCopied(true);
      setCopyError('');
      setTimeout(() => setCopied(false), 2000);
    } else {
      setCopied(false);
      setCopyError('无法访问剪贴板，请手动复制页面中的诊断信息。');
    }
  };

  const passed = report?.checks.filter((c) => c.ok).length ?? 0;
  const total = report?.checks.length ?? 0;

  return (
    // 页面外壳由 _app 统一提供（侧栏 + 顶栏），这里不能再套一层 Layout，
    // 否则会出现双份侧栏与双份标题。
    <div className="max-w-2xl space-y-5">
        <div className="flex items-center justify-between">
          <div>
            <h2 className="text-xl font-bold text-haze-100">运行环境检查</h2>
            <p className="mt-1 text-sm text-haze-400">
              核对本机环境，管理可选运行时与模型。每项功能还需要检查对应模型和输入素材。
            </p>
          </div>
          <button
            onClick={load}
            className="flex shrink-0 items-center gap-2 whitespace-nowrap rounded-[10px] border border-black/[0.08] bg-black/[0.03] px-3 py-2 text-sm text-haze-200 hover:bg-black/[0.05]"
          >
            <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
            刷新
          </button>
        </div>

        {report && (
          <div className="rounded-xl border p-4 flex items-center gap-3">
            {passed === total ? (
              <CheckCircle2 className="w-6 h-6 text-mint-600" />
            ) : (
              <XCircle className="w-6 h-6 text-rose-600" />
            )}
            <div>
              <p className="font-semibold">
                {passed}/{total} 项通过
              </p>
              <p className="text-xs text-haze-400">
                {passed === total
                  ? '环境就绪，可以开始生成。'
                  : '存在未通过项，请按下方提示处理后刷新。'}
              </p>
            </div>
          </div>
        )}

        <div className="space-y-2">
          {loading && <p className="text-haze-400 text-sm">正在检查…</p>}
          {!loading && loadError && (
            <div className="rounded-xl border border-rose-400/30 bg-rose-500/10 p-3 space-y-2">
              <p className="text-rose-600 text-sm">检查失败：{loadError}</p>
              <p className="text-xs text-haze-400">
                后端可能还在启动、或探测耗时较长。稍后点「刷新」重试；若持续失败，
                请确认应用已启动并查看日志目录里的 live2d.log。
              </p>
            </div>
          )}
          {report?.checks.map((c) => (
            <div
              key={c.key}
              className="flex items-start gap-3 rounded-xl border border-black/[0.07] bg-ink-800/80 p-3"
            >
              {c.ok ? (
                <CheckCircle2 className="w-5 h-5 text-mint-600 mt-0.5 shrink-0" />
              ) : (
                <XCircle className="w-5 h-5 text-rose-600 mt-0.5 shrink-0" />
              )}
              <div className="min-w-0">
                <p className="text-sm font-medium">{c.label}</p>
                {c.detail && <p className="text-xs text-haze-500 break-all mt-0.5">{c.detail}</p>}
                {c.issues?.map((iss) => (
                  <p key={iss} className="text-xs text-rose-600 mt-0.5">{iss}</p>
                ))}
              </div>
            </div>
          ))}
          {!loading && !report && (
            <p className="text-rose-600 text-sm">无法连接后端，请确认应用已启动。</p>
          )}
        </div>

        <section className="rounded-xl border border-iris-400/20 bg-ink-800/80 p-4 space-y-3" aria-label="可选运行时管理">
          <h3 className="text-sm font-medium">可选运行时</h3>
          <p className="text-xs text-haze-400">依赖安装在应用的可写目录，安装时需要联网。SD 1.5 补画还需要下方模型，默认运行时使用 CPU。</p>
          {capabilities?.map(item=><div key={item.group} className="space-y-1 rounded-lg bg-black/[0.03] p-3 text-xs">
            <div className="flex items-center justify-between gap-3">
              <span>{item.label}</span>
              {item.job_status==='running'?<span className="text-iris-300">正在安装…</span>:item.installed?<span className="text-mint-600">依赖已检测到</span>:
                <button className="btn-primary shrink-0" disabled={!!installing||capabilities.some(group=>group.job_status==='running')} onClick={()=>void installRuntime(item.group)}>{installing===item.group?'正在启动…':item.job_status==='failed'?'重试安装':'安装运行时'}</button>}
            </div>
            <p className="break-all text-[11px] text-haze-500">{Object.entries(item.modules).filter(([,ready])=>!ready).map(([name])=>name).join('、')||'所需模块可定位，实际加载结果以任务执行为准'}</p>
            {item.job_error&&<p role="alert" className="text-rose-600">{item.job_error}</p>}
            {item.job_tail&&<details><summary>安装日志</summary><pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all">{item.job_tail}</pre></details>}
          </div>)}
          {capabilityError&&<p role="alert" className="text-xs text-rose-600">{capabilityError}</p>}
        </section>

        {/* 可选重模型按需下载，断点续传并逐文件校验。 */}
        {models && models.length > 0 && (
          <div className="rounded-xl border border-black/[0.07] bg-ink-800/80 p-4 space-y-3">
            <p className="text-sm font-medium">可选增强模型（默认不下载）</p>
            {models.map((m) => (
              <div key={m.name} className="space-y-2 rounded-lg bg-black/[0.03] p-3">
                <div className="flex items-center justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{m.name}</p>
                    <p className="text-xs text-haze-500">{m.note}</p>
                    <p className="text-[11px] text-haze-600">
                      约 {m.size_hint_mb} MB · 需另装 {m.requires_pkg} · 落 %APPDATA% 缓存
                    </p>
                  </div>
                  {m.state === 'ready' ? (
                    <span className="flex items-center gap-1 text-xs text-mint-600 shrink-0">
                      <CheckCircle2 className="w-4 h-4" /> {m.verified ? '已校验' : '已就绪'}
                    </span>
                  ) : m.state === 'downloading' ? (
                    <button
                      onClick={() => cancelModel(m.name)}
                      className="flex shrink-0 items-center gap-1 rounded-[10px] border border-black/[0.08] bg-black/[0.03] px-3 py-1.5 text-xs text-haze-300 hover:bg-black/[0.05]"
                    >
                      <Ban className="w-3.5 h-3.5" /> 取消
                    </button>
                  ) : (
                    <button
                      onClick={() => startModel(m)}
                      disabled={!!m.license && !acceptedLicenses[m.name]}
                      className="flex shrink-0 items-center gap-1 rounded-[10px] border border-sakura-500/40 bg-sakura-500/15 px-3 py-1.5 text-xs text-sakura-600 hover:bg-sakura-500/25 disabled:opacity-40"
                    >
                      <Download className="w-3.5 h-3.5" /> {m.state === 'error' ? '重试' : '下载'}
                    </button>
                  )}
                </div>
                {m.license && m.state !== 'ready' && m.state !== 'downloading' && (
                  <label className="flex items-start gap-2 text-xs text-haze-400">
                    <input type="checkbox" checked={!!acceptedLicenses[m.name]}
                      onChange={(event) => setAcceptedLicenses((previous) => ({ ...previous, [m.name]: event.target.checked }))} />
                    <span>我已阅读并接受 <a className="text-iris-300 underline" href={m.license_url} target="_blank" rel="noreferrer">{m.license}</a> 的许可与使用限制。</span>
                  </label>
                )}
                {m.state === 'downloading' && (
                  <div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-black/[0.08]">
                      <div className="h-full bg-gradient-to-r from-sakura-500 to-iris-500" style={{ width: `${m.progress}%` }} />
                    </div>
                    <p className="text-[11px] text-haze-500 mt-1">
                      {m.downloaded_mb.toFixed(1)} / {m.total_mb} MB · {m.progress.toFixed(0)}%
                    </p>
                  </div>
                )}
                {m.state === 'error' && (
                  <p className="text-xs text-rose-600">{m.message}</p>
                )}
                {m.state === 'cancelled' && (
                  <p className="text-xs text-amber-700">已取消；再次下载将从断点续传。</p>
                )}
              </div>
            ))}
            {actionError && (
              <p className="text-xs text-rose-600">操作失败：{actionError}</p>
            )}
          </div>
        )}

        <div className="rounded-xl border border-black/[0.07] bg-ink-800/80 p-4 space-y-3 text-sm">
          <div className="flex items-center gap-2">
            <FolderOpen className="w-4 h-4 text-haze-400" />
            <span className="font-medium">日志目录</span>
          </div>
          <p className="text-xs text-haze-400 break-all">
            {/* 路径来自后端：写死过一次，结果在本机指向一个不存在的目录，
                用户照着提示找不到 live2d.log。 */}
            {report?.log_dir
              ? <code>{report.log_dir}</code>
              : <code>（未取到日志目录，请点「复制诊断信息」把 log_dir 一并发回）</code>}
            （出问题时把 live2d.log 与下方诊断信息一并反馈）
          </p>
          <p className="text-[11px] text-haze-500 leading-relaxed">
            未签名安装包可能触发 SmartScreen 提示。运行前请核对下载来源与发布校验值。
            WebView2 缺失时会引导安装。
          </p>
          <button
            onClick={copyDiagnostics}
            className="flex items-center gap-2 rounded-[10px] border border-black/[0.08] bg-black/[0.03] px-3 py-2 text-sm text-haze-200 hover:bg-black/[0.05]"
          >
            <Copy className="w-4 h-4" />
            {copied ? '已复制' : '复制诊断信息'}
          </button>
          {copyError && <p role="alert" className="text-xs text-rose-600">{copyError}</p>}
        </div>
    </div>
  );
}
