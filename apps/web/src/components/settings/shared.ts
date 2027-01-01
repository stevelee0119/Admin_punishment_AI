import { useRef } from 'react';
import { useMutation } from '@tanstack/react-query';
import { invoke, newKey } from '../../lib/api';

/** 데스크톱 앱이면 OS 파일 선택 창을 연다(main이 고른 파일에만 권한을 준다). 개발용 웹 화면은 데이터 폴더의 파일 이름을 적는다. */
export const IS_DESKTOP = typeof window !== 'undefined' && !!(window as any).da;

/** 한 번 누른 요청이 두 번 처리되지 않게 하는 변경 요청. */
export function useIdem<T>(op: string) {
  const key = useRef(newKey());
  return useMutation({
    mutationFn: async (req: { params?: any; body: any }) => (await invoke<T>(op, { ...req, idempotencyKey: key.current })).data,
    onSuccess: () => { key.current = newKey(); },
  });
}
