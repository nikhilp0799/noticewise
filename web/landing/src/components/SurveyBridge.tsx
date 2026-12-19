"use client";

import { createContext, useCallback, useContext, useMemo, useRef, type ReactNode } from "react";

import type { DocumentValue } from "@/content/questions";
import type { Palette } from "@/theme/palettes";

type Handler = (doc: DocumentValue) => void;
type Bridge = {
  palette: Palette;
  /** Called by the hero poll. */
  pick: Handler;
  /** The survey registers what a pick does; returns the unregister function. */
  onPick: (handler: Handler) => () => void;
};

const BridgeContext = createContext<Bridge | null>(null);

/** Connects the hero poll to the survey, and tells both which palette is shown. */
export function SurveyBridge({ palette, children }: { palette: Palette; children: ReactNode }) {
  const handler = useRef<Handler | null>(null);
  const pick = useCallback((doc: DocumentValue) => handler.current?.(doc), []);
  const onPick = useCallback((h: Handler) => {
    handler.current = h;
    return () => {
      if (handler.current === h) handler.current = null;
    };
  }, []);
  const value = useMemo(() => ({ palette, pick, onPick }), [palette, pick, onPick]);
  return <BridgeContext.Provider value={value}>{children}</BridgeContext.Provider>;
}

export function useBridge(): Bridge {
  const bridge = useContext(BridgeContext);
  if (!bridge) throw new Error("useBridge must be used inside <SurveyBridge>");
  return bridge;
}
