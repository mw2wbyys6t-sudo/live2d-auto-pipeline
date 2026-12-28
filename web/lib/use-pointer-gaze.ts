import { useEffect, type PointerEvent, type RefObject } from 'react';

interface GazePlayer {
  setGazePoint(x: number, y: number): void;
  clearGazeTarget(): void;
}

export function usePointerGaze(player: RefObject<GazePlayer | null>) {
  useEffect(() => {
    const clear = () => player.current?.clearGazeTarget();
    window.addEventListener('blur', clear);
    return () => window.removeEventListener('blur', clear);
  }, [player]);

  return pointerGazeHandlers(player);
}

type PointerInput = Pick<PointerEvent, 'clientX' | 'clientY' | 'pointerType' | 'isPrimary'>;

export function pointerGazeHandlers(player: RefObject<GazePlayer | null>) {
  const end = (event: PointerInput) => {
    if (event.isPrimary) player.current?.clearGazeTarget();
  };
  return {
    onPointerMove(event: PointerInput) {
      if (event.isPrimary) player.current?.setGazePoint(event.clientX, event.clientY);
    },
    onPointerLeave: end,
    onPointerCancel: end,
    onPointerUp(event: PointerInput) {
      if (event.pointerType === 'touch') end(event);
    },
  };
}
