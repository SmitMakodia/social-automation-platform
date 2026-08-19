"use client";

import { useEffect, useRef, useState } from "react";

const PREFIX = "sa-draft:";
const VERSION = 1;

type Envelope<T> = { version: number; savedAt: number; value: T };

export function readDraft<T>(key: string): T | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(PREFIX + key);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Envelope<T>;
    if (parsed.version !== VERSION) return null;
    return parsed.value;
  } catch {
    return null;
  }
}

export function writeDraft<T>(key: string, value: T): void {
  if (typeof window === "undefined") return;
  try {
    const envelope: Envelope<T> = { version: VERSION, savedAt: Date.now(), value };
    window.sessionStorage.setItem(PREFIX + key, JSON.stringify(envelope));
  } catch {
    return;
  }
}

export function clearDraft(key: string): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.removeItem(PREFIX + key);
  } catch {
    return;
  }
}

export function draftSavedAt(key: string): number | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(PREFIX + key);
    if (!raw) return null;
    return (JSON.parse(raw) as Envelope<unknown>).savedAt ?? null;
  } catch {
    return null;
  }
}

export function usePersistentState<T>(
  key: string,
  initial: T,
): [T, (next: T | ((current: T) => T)) => void, { restored: boolean; clear: () => void }] {
  const [value, setValue] = useState<T>(initial);
  const [restored, setRestored] = useState(false);
  const hydrated = useRef(false);

  useEffect(() => {
    const stored = readDraft<T>(key);
    if (stored !== null) {
      setValue(stored);
      setRestored(true);
    }
    hydrated.current = true;
  }, [key]);

  useEffect(() => {
    if (!hydrated.current) return;
    writeDraft(key, value);
  }, [key, value]);

  function clear() {
    clearDraft(key);
    setRestored(false);
  }

  return [value, setValue as (next: T | ((current: T) => T)) => void, { restored, clear }];
}
