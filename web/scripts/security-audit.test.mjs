import assert from 'node:assert/strict';
import test from 'node:test';
import { assessAuditReport } from './security-audit-report.mjs';

test('fails closed when npm audit returns an error object without vulnerability metadata', () => {
  const result = assessAuditReport({
    error: { code: 'E503' },
    metadata: { vulnerabilities: { info: 0, low: 0, moderate: 0, high: 0, critical: 0 } },
  });

  assert.equal(result.ok, false);
  assert.match(result.error, /无法确认生产依赖状态/);
});

test('fails closed when npm audit omits vulnerability severity counts', () => {
  const result = assessAuditReport({ vulnerabilities: {} });

  assert.equal(result.ok, false);
  assert.match(result.error, /无法确认生产依赖状态/);
});

test('accepts a valid audit report with zero vulnerabilities', () => {
  const result = assessAuditReport({
    metadata: { vulnerabilities: { info: 0, low: 0, moderate: 0, high: 0, critical: 0 } },
    vulnerabilities: {},
  });

  assert.equal(result.ok, true);
  assert.equal(result.highOrCritical, 0);
});

test('rejects an audit report with high or critical vulnerabilities', () => {
  const result = assessAuditReport({
    metadata: { vulnerabilities: { info: 0, low: 0, moderate: 0, high: 1, critical: 0 } },
    vulnerabilities: { example: {} },
  });

  assert.equal(result.ok, false);
  assert.equal(result.highOrCritical, 1);
});
