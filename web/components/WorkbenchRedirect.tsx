import { useEffect } from 'react';
import { useRouter } from 'next/router';
import { Loader2 } from 'lucide-react';
import type { StageId } from '../lib/workbench';

/** 旧的多页入口统一并入单页工作台：带着阶段参数跳转，状态不会丢。 */
export default function WorkbenchRedirect({ stage }: { stage: StageId }) {
  const router = useRouter();

  useEffect(() => {
    if (!router.isReady) return;
    const mode = stage === 'generate' ? 'creation' : stage === 'layers' ? 'layers' : 'modeling';
    void router.replace({
      pathname: '/studio',
      query: { ...router.query, ...(stage === 'export' ? { stage } : { mode: router.query.mode || mode }) },
    });
  }, [router, stage]);

  return (
    <div className="flex h-screen items-center justify-center text-xs text-haze-500">
      <Loader2 className="mr-2 h-4 w-4 animate-spin text-sakura-600" /> 正在进入工作台…
    </div>
  );
}
