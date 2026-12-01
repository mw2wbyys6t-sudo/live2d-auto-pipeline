export function assessAuditReport(report) {
  if (report?.error) {
    return { ok: false, error: 'npm audit 返回错误，无法确认生产依赖状态' };
  }

  const counts = report?.metadata?.vulnerabilities;
  if (!counts || !['info', 'low', 'moderate', 'high', 'critical'].every(
    (severity) => Number.isInteger(counts[severity]) && counts[severity] >= 0
  )) {
    return { ok: false, error: 'npm audit 报告缺少有效的漏洞严重级别统计，无法确认生产依赖状态' };
  }

  const highOrCritical = counts.high + counts.critical;
  if (highOrCritical > 0) {
    const names = Object.keys(report.vulnerabilities ?? {}).join(', ');
    return {
      ok: false,
      highOrCritical,
      error: `生产依赖存在 ${highOrCritical} 个 high/critical 漏洞：${names || '(见 npm audit)'}`,
    };
  }

  return { ok: true, highOrCritical: 0 };
}
