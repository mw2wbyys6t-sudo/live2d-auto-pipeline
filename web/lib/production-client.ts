import { apiClient } from './api-client';

export const PRODUCTION_STAGES = ['analysis', 'layers', 'rig', 'validation', 'delivery'] as const;
export const PRODUCTION_LABELS: Record<string, string> = {
  analysis: '输入检查', layers: '精细分层与补画', rig: '网格与绑定', validation: '质量检查', delivery: '交付打包',
  queued: '排队中', running: '执行中', paused: '已暂停', cancelled: '已取消', interrupted: '已中断',
  failed: '失败', budget_exceeded: '达到预算', review_required: '待验收', blocked: '存在阻塞',
};
export interface ProductionOptions {
  tier: 'fast' | 'standard' | 'professional'; priority: number; max_retries: number;
  time_budget_seconds: number; compute_rate_per_hour: number; compute_budget: number;
}
export interface ProductionArtifact { path: string; size: number; sha256: string }
export interface ProductionCheckpoint {
  stage: string; data: Record<string, unknown>; artifacts: ProductionArtifact[];
  metrics: Record<string, unknown>;
}
export interface ProductionJob {
  id: string; name: string; status: string; stage: string; progress: number; options: ProductionOptions;
  created_at: string; updated_at: string; error?: string; measured_seconds: number;
  estimated_compute_cost: number; qualified: boolean; unmeasured_attempts?: number;
  checkpoints?: Record<string, ProductionCheckpoint>;
  attempts?: Array<{ stage: string; output: string; status: string; wall_seconds: number | null; error?: string }>;
}
export interface ProductionList {
  jobs: ProductionJob[]; total: number; skipped: number; concurrency: number;
  summary: { measured_seconds: number; estimated_compute_cost: number; api_cost: number;
    unmeasured_attempts: number; qualified: number; cost_per_qualified: number | null };
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const timeout = new AbortController();
  const timer = setTimeout(() => timeout.abort(), 30000);
  const signal = init.signal ? AbortSignal.any([init.signal, timeout.signal]) : timeout.signal;
  try {
    const response = await fetch(`${apiClient.baseURL}/api/production${path}`, {
      ...init, signal, cache: 'no-store', headers: { 'Content-Type': 'application/json', ...init.headers },
    });
    const body = await response.json();
    if (!response.ok || !body.success) throw new Error(body.error || `请求失败 (${response.status})`);
    return body.data as T;
  } finally { clearTimeout(timer); }
}

export const productionClient = {
  list: (signal?: AbortSignal, offset=0) => request<ProductionList>('/jobs?limit=100&offset='+offset, { signal }),
  get: (id: string, signal?: AbortSignal) => request<ProductionJob>(`/jobs/${encodeURIComponent(id)}`, { signal }),
  create: (sources: string[], options: ProductionOptions) => request<{ jobs: ProductionJob[]; rejected: Array<{ index: number; error: string }> }>('/jobs', { method: 'POST', body: JSON.stringify({ sources, options }) }),
  control: (id: string, action: string, value = 0) => request<ProductionJob>(`/jobs/${encodeURIComponent(id)}/control`, { method: 'POST', body: JSON.stringify({ action, value }) }),
  workbench: (id:string) => request<{id:string;layers_dir:string}>(`/jobs/${encodeURIComponent(id)}/workbench`, {method:'POST'}),
  adoptLayers: (id:string,workId:string,layersDir:string) => request<ProductionJob>(`/jobs/${encodeURIComponent(id)}/adopt-layers`, {method:'POST',body:JSON.stringify({work_id:workId,layers_dir:layersDir})}),
  artifact: (id: string, path: string) => `${apiClient.baseURL}/api/production/jobs/${encodeURIComponent(id)}/artifacts/${path.split('/').map(encodeURIComponent).join('/')}`,
};
