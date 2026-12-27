import { useQuery } from '@tanstack/react-query';
import { invoke } from './api';

// 잠금 상태와 AI 연결 상태(auth.status)
export type AuthStatus = {
  setup_done: boolean;
  unlocked: boolean;
  profile: string;
  auto_lock_minutes: number;
  recovery_method?: 'questions' | 'recovery_key' | 'none';
  ai: { available: boolean; kind: string; build_id: string; reason: string | null };
};

export function useAuthStatus() {
  return useQuery({ queryKey: ['auth'], queryFn: async () => (await invoke<AuthStatus>('auth.status')).data, staleTime: 0 });
}
