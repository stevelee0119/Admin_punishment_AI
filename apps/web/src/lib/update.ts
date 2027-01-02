import { useQuery } from '@tanstack/react-query';
import { invoke } from './api';

/** 프로그램 자동 업데이트의 상태(packages/bridge/updater.mjs status). */
export type UpdateStatus = {
  enabled: boolean;
  reason: 'no_server' | 'no_key' | null;
  server: string | null;
  current: string;
  content: string | null;
  checkedAt: number | null;
  phase: 'idle' | 'downloading' | 'ready' | 'failed' | 'blocked' | 'no_space';
  target: string | null;
  notes: string[];
  percent: number | null;
  operator: boolean;
};
export type InstallResult = { started: boolean; reason?: 'backup' | 'newer' | 'gone'; why?: string };

/** 데스크톱 앱에만 있다. 개발용 웹 화면에서는 묻지 않는다. fast: 받는 정도를 자주 본다(설정 화면). */
export const useUpdateStatus = (fast = false) => useQuery({
  queryKey: ['update'], enabled: !!window.da, refetchInterval: fast ? 1000 : 60_000,
  queryFn: async () => (await invoke<UpdateStatus>('update.status')).data,
});
