import { useState } from 'react';
import type { Open } from './types';

const MAX_TABS = 6;

/** 오른쪽에 열어 둔 자료 탭(최대 6개): 같은 자료를 다시 열면 그 탭으로 간다. */
export function useOpenTabs() {
  const [tabs, setTabs] = useState<Open[]>([]);
  const [active, setActive] = useState<string | null>(null);
  function open(o: Omit<Open, 'key'>) {
    const key = `${o.kind}:${o.id}`;
    setTabs((cur) => {
      const has = cur.find((t) => t.key === key);
      if (has) return cur.map((t) => (t.key === key ? { ...t, focus: o.focus } : t));
      const next = [...cur, { ...o, key }];
      return next.length > MAX_TABS ? next.slice(next.length - MAX_TABS) : next;
    });
    setActive(key);
  }
  function close(key: string) {
    setTabs((cur) => {
      const i = cur.findIndex((t) => t.key === key);
      const next = cur.filter((t) => t.key !== key);
      if (active === key) setActive(next[Math.max(0, i - 1)]?.key ?? null);
      return next;
    });
  }
  return { tabs, active, setActive, open, close, cur: tabs.find((t) => t.key === active) ?? null };
}
