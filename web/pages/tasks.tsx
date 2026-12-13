import { useEffect, useState } from 'react';
import Link from 'next/link';
import { apiClient } from '../lib/api-client';
import { readActiveGeneration } from '../lib/generation-task-recovery';
import type { GenerationTaskRecord } from '../types';

const STATUS_LABELS: Record<string, string> = {
  queued: '排队中', running: '执行中', succeeded: '后端报告成功', failed: '失败', interrupted: '已中断',
};

export default function TasksPage() {
  const [taskId, setTaskId] = useState('');
  const [task, setTask] = useState<GenerationTaskRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [queriedAt, setQueriedAt] = useState('');

  useEffect(() => {
    const active = readActiveGeneration();
    if (active) setTaskId(active.taskId);
  }, []);

  const [recent, setRecent] = useState<GenerationTaskRecord[]>([]);
  const [notice, setNotice] = useState('正在读取任务…');
  useEffect(() => {
    const controller = new AbortController();
    async function refresh() {
      try {
        const response = await fetch(`${apiClient.baseURL}/api/generate/tasks`, { signal: controller.signal, cache: 'no-store' });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const { data } = await response.json();
        if (!Array.isArray(data?.tasks)) throw new Error('任务数据格式异常');
        setRecent(data.tasks);
        setNotice(`最近 ${data.tasks.length} 条生成任务，每 10 秒刷新${data.skipped ? `，跳过 ${data.skipped} 条损坏记录` : ''}`);
      } catch (e) {
        if (!controller.signal.aborted) setNotice(`列表刷新失败，已显示的数据可能过期。${String(e)}`);
      }
    }
    void refresh();
    const timer = setInterval(refresh, 10000);
    return () => { controller.abort(); clearInterval(timer); };
  }, []);

  const query = async (id = taskId.trim()) => {
    setTaskId(id);
    if (!id) return;
    setBusy(true);
    setTask(null);
    setError('');
    setQueriedAt('');
    try {
      setTask(await apiClient.getGenerationTask(id));
      setQueriedAt(new Date().toLocaleString('zh-CN'));
    } catch (e) {
      setError(e instanceof Error ? e.message : '任务查询失败');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6">
      <header><h1 className="text-2xl font-semibold text-haze-100">任务中心</h1><p className="mt-2 text-sm text-haze-500">{notice}</p></header>
      <section className="panel max-h-64 overflow-auto" aria-label="最近生成任务">
        {recent.map(item => <button key={item.id} disabled={busy} className="flex w-full items-center justify-between gap-3 px-4 py-2 text-sm hover:bg-black/5" onClick={() => void query(item.id)}>
          <span className="truncate">{item.id}</span><span>{STATUS_LABELS[item.status] || item.status} {item.progress}%</span>
        </button>)}
      </section>
      <form className="panel space-y-4 p-5" onSubmit={(event) => { event.preventDefault(); void query(); }}>
        <label htmlFor="generation-task-id" className="block text-sm text-haze-300">生成任务 ID</label>
        <input id="generation-task-id" className="field w-full" value={taskId} maxLength={80} pattern="[A-Za-z0-9_-]{1,80}" onChange={(event) => { setTaskId(event.target.value); setTask(null); setError(''); setQueriedAt(''); }} placeholder="粘贴 task_id" disabled={busy} required />
        <p className="text-xs text-haze-500">当前浏览器会话若保存了活动生成任务，会自动填入其 ID。查询不会启动、重试或取消任务，长任务可再次点击更新快照。</p>
        <button className="btn-primary" disabled={busy || !taskId.trim()} type="submit">{busy ? '查询中…' : '查询任务'}</button>
      </form>
      {error && <p role="alert" className="text-sm text-rose-600">{error}</p>}
      {task && <section className="panel space-y-4 p-5" aria-live="polite">
        <h2 className="break-all font-medium text-haze-200">{task.id}</h2>
        <dl className="grid gap-3 text-sm text-haze-400 sm:grid-cols-2">
          <div><dt>状态</dt><dd>{STATUS_LABELS[task.status] || task.status}</dd></div>
          <div><dt>阶段</dt><dd>{task.stage || '后端未返回'}</dd></div>
          <div><dt>后端进度</dt><dd>{Number.isFinite(task.progress) ? `${task.progress}%` : '后端未返回有效进度'}</dd></div>
          <div><dt>查询时间</dt><dd>{queriedAt}</dd></div>
          <div><dt>创建时间</dt><dd>{task.created_at || '后端未返回'}</dd></div>
          <div><dt>更新时间</dt><dd>{task.updated_at || '后端未返回'}</dd></div>
        </dl>
        {task.message && <p className="whitespace-pre-wrap break-words text-sm text-haze-300">{task.message}</p>}
        {task.error_safe && <p role="alert" className="whitespace-pre-wrap break-words text-sm text-rose-600">{task.error_safe}</p>}
        {task.result && <details className="text-sm text-haze-400"><summary className="cursor-pointer">查看后端结果字段</summary><pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-black/[0.03] p-3 text-xs">{JSON.stringify(task.result, null, 2)}</pre></details>}
        <p className="text-xs text-haze-500">此处仅呈现后端快照。成功状态不自动代表模型已完成宿主验收，降级与部分结果请查看结果字段和工作台。</p>
      </section>}
      <nav className="flex flex-wrap gap-3"><Link href="/studio" className="btn-ghost">进入生成工作台</Link><Link href="/resources" className="btn-ghost">查看真实产物</Link></nav>
    </div>
  );
}
