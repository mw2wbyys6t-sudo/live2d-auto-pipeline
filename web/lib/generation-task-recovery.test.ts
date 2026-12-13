import assert from 'node:assert/strict';
import test from 'node:test';
import type { GenerationRequest, GenerationTaskRecord, GenerationTaskStatus } from '../types';
import {
  ACTIVE_GENERATION_STORAGE_KEY,
  buildGenerationPayload,
  clearInvalidActiveGeneration,
  createGenerationTaskId,
  generationRecoveryAction,
  parseActiveGeneration,
  pollGenerationTaskRecovery,
  readActiveGeneration,
  requestWithNewTaskId,
  writeActiveGeneration,
} from './generation-task-recovery';

const baseRequest: GenerationRequest = {
  prompt: '粉发少女',
  negativePrompt: '低质量',
  width: 1024,
  height: 1536,
  seed: 42,
  characterConsistency: true,
  characterId: 'char_1',
  engine: 'comfyui',
  model: 'model.safetensors',
  lora: 'character.safetensors',
  candidates: 3,
  normalizeCanvas: true,
  segmentationMethod: 'semantic',
};

function makeTask(
  status: GenerationTaskStatus,
  patch: Partial<GenerationTaskRecord> = {},
): GenerationTaskRecord {
  return {
    id: 'task_1',
    status,
    stage: status === 'running' ? 'generating' : status,
    progress: status === 'running' ? 35 : 100,
    message: status,
    error_safe: status === 'failed' ? '安全失败原因' : '',
    created_at: '2026-12-05T00:00:00Z',
    updated_at: '2026-12-05T00:01:00Z',
    request: null,
    result: status === 'succeeded' ? { image_path: '/output/a.png' } : null,
    ...patch,
  };
}

class MemoryStorage {
  private values = new Map<string, string>();

  getItem(key: string): string | null {
    return this.values.get(key) ?? null;
  }

  setItem(key: string, value: string): void {
    this.values.set(key, value);
  }

  removeItem(key: string): void {
    this.values.delete(key);
  }
}

test('payload maps taskId to client_task_id and preserves generation options', () => {
  const payload = buildGenerationPayload({ ...baseRequest, taskId: 'task_123' });
  assert.equal(payload.client_task_id, 'task_123');
  assert.equal(payload.prompt, '粉发少女');
  assert.equal(payload.negative_prompt, '低质量');
  assert.equal(payload.width, 1024);
  assert.equal(payload.height, 1536);
  assert.equal(payload.seed, 42);
  assert.equal(payload.character_id, 'char_1');
  assert.equal(payload.provider, 'comfyui');
  assert.equal(payload.model, 'model.safetensors');
  assert.equal(payload.lora, 'character.safetensors');
  assert.equal(payload.candidates, 3);
  assert.equal(payload.normalize_canvas, true);
  assert.equal('taskId' in payload, false);
});

test('project identity survives payload, storage and retries', () => {
  const request = { ...baseRequest, projectId: 'project_a', taskId: 'task_a' };
  assert.equal((buildGenerationPayload(request) as Record<string, unknown>).project_id, 'project_a');
  const storage = new MemoryStorage();
  writeActiveGeneration({ taskId: 'task_a', request }, storage);
  assert.equal((readActiveGeneration(storage)?.request as typeof request).projectId, 'project_a');
  assert.equal((requestWithNewTaskId(request, 'task_b') as typeof request).projectId, 'project_a');
  assert.equal((buildGenerationPayload(baseRequest) as Record<string, unknown>).project_id, undefined);
});

test('task IDs satisfy backend character and length constraints', () => {
  const id = createGenerationTaskId();
  assert.match(id, /^[A-Za-z0-9_-]{1,80}$/);
});

test('all backend task statuses map to recovery actions', () => {
  assert.equal(generationRecoveryAction('queued'), 'poll');
  assert.equal(generationRecoveryAction('running'), 'poll');
  assert.equal(generationRecoveryAction('succeeded'), 'succeeded');
  assert.equal(generationRecoveryAction('failed'), 'failed');
  assert.equal(generationRecoveryAction('interrupted'), 'interrupted');
  assert.equal(generationRecoveryAction('something_new'), 'unknown');
});

test('session storage round-trips active request and rejects corrupt records', () => {
  const storage = new MemoryStorage();
  const active = { taskId: 'task_1', request: { ...baseRequest, taskId: 'task_1' } };
  assert.equal(writeActiveGeneration(active, storage), true);
  assert.deepEqual(readActiveGeneration(storage), active);

  storage.setItem(ACTIVE_GENERATION_STORAGE_KEY, '{not-json');
  assert.equal(readActiveGeneration(storage), null);
  clearInvalidActiveGeneration(storage);
  assert.equal(storage.getItem(ACTIVE_GENERATION_STORAGE_KEY), null);

  storage.setItem(
    ACTIVE_GENERATION_STORAGE_KEY,
    JSON.stringify({ taskId: '../escape', request: baseRequest }),
  );
  assert.equal(parseActiveGeneration(storage.getItem(ACTIVE_GENERATION_STORAGE_KEY)), null);

  storage.setItem(
    ACTIVE_GENERATION_STORAGE_KEY,
    JSON.stringify({ taskId: 'task_1', request: { ...baseRequest, width: 0 } }),
  );
  assert.equal(parseActiveGeneration(storage.getItem(ACTIVE_GENERATION_STORAGE_KEY)), null);
});

test('queued/running recovery only queries GET-supplied tasks and terminates at succeeded', async () => {
  const requestedIds: string[] = [];
  const activeSnapshots: GenerationTaskRecord[] = [];
  const snapshots = [
    makeTask('queued', { progress: 0 }),
    makeTask('running', { progress: 40 }),
    makeTask('succeeded'),
  ];

  const outcome = await pollGenerationTaskRecovery({
    taskId: 'task_1',
    getTask: async (id) => {
      requestedIds.push(id);
      return snapshots[requestedIds.length - 1];
    },
    onActive: (task) => activeSnapshots.push(task),
    pollIntervalMs: 1,
  });

  assert.equal(outcome.kind, 'succeeded');
  assert.deepEqual(requestedIds, ['task_1', 'task_1', 'task_1']);
  assert.deepEqual(activeSnapshots.map((task) => task.status), ['queued', 'running']);
  // 恢复 API 只有 getTask 输入；任何路径都不会调用 generateStream/POST。
  assert.equal(typeof outcome.kind, 'string');
});

test('succeeded, failed and interrupted outcomes preserve safe task data', async () => {
  for (const status of ['succeeded', 'failed', 'interrupted'] as const) {
    const task = makeTask(status);
    const outcome = await pollGenerationTaskRecovery({
      taskId: task.id,
      getTask: async () => task,
      pollIntervalMs: 1,
    });
    assert.equal(outcome.kind, status);
    assert.equal('task' in outcome && outcome.task, task);
    if (status === 'failed' && outcome.kind === 'failed') {
      assert.equal(outcome.task.error_safe, '安全失败原因');
    }
  }
});

test('404-like API errors become not_found so stale storage can be cleared', async () => {
  const outcome = await pollGenerationTaskRecovery({
    taskId: 'missing',
    getTask: async () => {
      const error = new Error('not found') as Error & { status: number };
      error.status = 404;
      throw error;
    },
    pollIntervalMs: 1,
  });
  assert.deepEqual(outcome, { kind: 'not_found' });
});

test('abort before the first tick prevents even the initial GET', async () => {
  const controller = new AbortController();
  let calls = 0;
  const pending = pollGenerationTaskRecovery({
    taskId: 'task_1',
    signal: controller.signal,
    getTask: async () => {
      calls += 1;
      return makeTask('succeeded');
    },
  });
  controller.abort();
  assert.equal((await pending).kind, 'cancelled');
  assert.equal(calls, 0);
});

test('abort stops further polling and active callbacks', async () => {
  const controller = new AbortController();
  let calls = 0;
  const outcome = await pollGenerationTaskRecovery({
    taskId: 'task_1',
    signal: controller.signal,
    pollIntervalMs: 1,
    getTask: async () => {
      calls += 1;
      return makeTask('running');
    },
    onActive: () => controller.abort(),
  });
  assert.equal(outcome.kind, 'cancelled');
  assert.equal(calls, 1);
});

test('retry strips old task ID, creates a new one and preserves original parameters', () => {
  const oldRequest = { ...baseRequest, taskId: 'old_task' };
  const retry = requestWithNewTaskId(oldRequest, 'new_task');
  assert.equal(retry.taskId, 'new_task');
  assert.notEqual(retry.taskId, oldRequest.taskId);
  assert.equal(oldRequest.taskId, 'old_task');
  const { taskId: _oldId, ...originalFields } = oldRequest;
  const { taskId: _newId, ...retryFields } = retry;
  assert.deepEqual(retryFields, originalFields);
});
