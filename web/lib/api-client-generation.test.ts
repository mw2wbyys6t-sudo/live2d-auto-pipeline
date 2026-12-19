import assert from 'node:assert/strict';
import test from 'node:test';
import type { GenerationTaskRecord } from '../types';
import {
  APIClient,
  GENERATION_STREAM_TIMEOUT_MS,
  progressMessageToStep,
} from './api-client';
import { pollGenerationTaskRecovery } from './generation-task-recovery';

function jsonResponse(body: unknown, init: { status?: number; headers?: Record<string, string> } = {}) {
  const status = init.status ?? 200;
  const headers = new Headers({ 'content-type': 'application/json', ...(init.headers || {}) });
  return new Response(JSON.stringify(body), { status, headers });
}

function taskRecord(status: GenerationTaskRecord['status']): GenerationTaskRecord {
  return {
    id: 'task_1',
    status,
    stage: status,
    progress: 100,
    message: status,
    error_safe: status === 'failed' ? '安全失败' : '',
    created_at: '2026-12-05T00:00:00Z',
    updated_at: '2026-12-05T00:00:01Z',
    request: { prompt: '原请求' },
    result: status === 'succeeded' ? { image_path: '/output/characters/a.png' } : null,
  };
}

test('getGenerationTask requests task endpoint and unwraps {success,data}', async () => {
  const originalFetch = globalThis.fetch;
  const calls: Array<{ url: string; init?: RequestInit }> = [];
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(input), init });
    return jsonResponse({ success: true, data: taskRecord('running') });
  }) as typeof fetch;
  try {
    const client = new APIClient({ baseURL: '' });
    const task = await client.getGenerationTask('task_1');
    assert.equal(task.status, 'running');
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, '/api/generate/tasks/task_1');
    assert.equal(calls[0].init?.method, undefined);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('real API recovery polls GET and never POSTs a generation request', async () => {
  const originalFetch = globalThis.fetch;
  const methods: Array<{ url: string; method: string }> = [];
  let reads = 0;
  globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = init?.method || 'GET';
    methods.push({ url, method });
    reads += 1;
    return jsonResponse({
      success: true,
      data: reads === 1 ? taskRecord('running') : taskRecord('succeeded'),
    });
  }) as typeof fetch;
  try {
    const client = new APIClient({ baseURL: '' });
    const outcome = await pollGenerationTaskRecovery({
      taskId: 'task_1',
      getTask: (id) => client.getGenerationTask(id),
      pollIntervalMs: 1,
    });
    assert.equal(outcome.kind, 'succeeded');
    assert.deepEqual(methods, [
      { url: '/api/generate/tasks/task_1', method: 'GET' },
      { url: '/api/generate/tasks/task_1', method: 'GET' },
    ]);
    assert.equal(methods.some((call) => call.method === 'POST'), false);
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test('mapGenerationTaskResult maps recovered snake_case result without steps', () => {
  const client = new APIClient();
  const result = client.mapGenerationTaskResult(taskRecord('succeeded'));
  assert.equal(result.imagePath, '/output/characters/a.png');
  assert.equal(result.imageUrl, '/output/characters/a.png');
  assert.deepEqual(result.segmentedLayers, []);
});

test('generateStream sends pre-generated task ID and 31-minute timeout constant', async () => {
  const originalFetch = globalThis.fetch;
  const originalWebSocket = globalThis.WebSocket;
  const bodies: Array<Record<string, unknown>> = [];
  globalThis.WebSocket = class {
    onmessage: ((event: { data: string }) => void) | null = null;
    onerror: (() => void) | null = null;
    close(): void {}
    constructor(_url: string) {}
  } as unknown as typeof WebSocket;
  globalThis.fetch = (async (_input: RequestInfo | URL, init?: RequestInit) => {
    bodies.push(JSON.parse(String(init?.body)) as Record<string, unknown>);
    return jsonResponse({ success: true, data: { image_path: '/output/a.png' } });
  }) as typeof fetch;
  try {
    const client = new APIClient({ baseURL: '' });
    await client.generateStream(
      { prompt: 'x', taskId: 'client_task_1', width: 1024, height: 1536, characterConsistency: true },
      () => undefined,
    );
    assert.equal(bodies[0].client_task_id, 'client_task_1');
    assert.equal(GENERATION_STREAM_TIMEOUT_MS, 31 * 60_000);
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.WebSocket = originalWebSocket;
  }
});

test('generateStream emits only WS progress frames matching current task', async () => {
  const originalFetch = globalThis.fetch;
  const originalWebSocket = globalThis.WebSocket;
  let socket: { onmessage: ((event: { data: string }) => void) | null } | null = null;

  class FakeWebSocket {
    onmessage: ((event: { data: string }) => void) | null = null;
    onerror: (() => void) | null = null;
    constructor(_url: string) {
      socket = this;
    }
    close(): void {}
  }

  globalThis.WebSocket = FakeWebSocket as unknown as typeof WebSocket;
  let resolveFetch: ((response: Response) => void) | undefined;
  globalThis.fetch = (() =>
    new Promise<Response>((resolve) => {
      resolveFetch = resolve;
    })) as typeof fetch;

  try {
    const client = new APIClient({ baseURL: '' });
    const progress: Array<{ id: string; message?: string; progress: number }> = [];
    const pending = client.generateStream(
      { prompt: 'x', taskId: 'current_task', width: 1024, height: 1024, characterConsistency: false },
      (step) => progress.push(step),
    );

    assert.ok(socket);
    const emit = (frame: unknown) => socket?.onmessage?.({ data: JSON.stringify(frame) });
    emit({ type: 'progress', task_id: 'other_task', stage: 'generating', progress: 10, message: 'other' });
    emit({ type: 'progress', stage: 'generating', progress: 20, message: 'missing id' });
    emit({ type: 'tracking', task_id: 'current_task', progress: 30 });
    emit({ type: 'progress', task_id: 'current_task', stage: 'generating', progress: 40, message: 'mine' });
    assert.equal(progress.length, 1);
    assert.equal(progress[0].message, 'mine');
    assert.equal(progress[0].progress, 40);
    assert.equal(progress[0].id, 'generating');

    resolveFetch?.(jsonResponse({ success: true, data: { image_path: '/output/a.png' } }));
    await pending;
  } finally {
    globalThis.fetch = originalFetch;
    globalThis.WebSocket = originalWebSocket;
  }
});

test('progress mapping keeps unknown stages on generating', () => {
  const step = progressMessageToStep('unexpected_stage', 12, 'working');
  assert.equal(step.id, 'generating');
  assert.equal(step.progress, 12);
  assert.equal(step.message, 'working');
});

test('latest generation 404 is an empty workbench state, other errors still surface', async () => {
  const originalFetch = globalThis.fetch;
  let status = 404;
  globalThis.fetch = (async () =>
    jsonResponse({ success: false, error: '尚未有任何生成记录' }, { status })) as typeof fetch;
  try {
    const client = new APIClient({ baseURL: '' });
    assert.equal(await client.getLatestGeneration({ throwOnError: true }), null);
    status = 500;
    await assert.rejects(() => client.getLatestGeneration({ throwOnError: true }), /尚未有任何生成记录/);
  } finally {
    globalThis.fetch = originalFetch;
  }
});
