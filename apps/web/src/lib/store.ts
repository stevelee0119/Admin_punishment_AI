import { create } from 'zustand';

// 순수 UI 상태만 둔다. 사건 데이터는 서버 상태(TanStack Query)이며 여기에 복사하지 않는다(PRD §3.3).
type UiState = {
  lastCaseId: string | null;
  /** 그 사건에서 마지막으로 본 단계(다른 메뉴에서 '현재 사건'으로 돌아올 때 이 단계로, 2026-12-12 사용자 요청) */
  lastStep: number;
  drawerOpen: boolean;
  paletteOpen: boolean;
  sidebarCollapsed: boolean;
  /** '보완하기'로 고른 칸 이름: 대화 입력창 위에 보이고 다음 말을 보내면 지운다(2026-12-15) */
  fillHint: string | null;
  setFillHint: (label: string | null) => void;
  setLastCase: (id: string | null, step?: number) => void;
  setDrawer: (open: boolean) => void;
  setPalette: (open: boolean) => void;
  setSidebar: (collapsed: boolean) => void;
};

// 사이드바 접힘은 화면 편의 설정이라 브라우저 저장소에 둔다(사건 정보 아님). 저장소를 못 쓰면 기본값.
function readCollapsed(): boolean {
  try { return window.localStorage.getItem('da.sidebar') === 'collapsed'; } catch { return false; }
}

export const useUi = create<UiState>((set) => ({
  lastCaseId: null,
  lastStep: 1,
  drawerOpen: false,
  paletteOpen: false,
  sidebarCollapsed: readCollapsed(),
  fillHint: null,
  setFillHint: (label) => set({ fillHint: label }),
  setLastCase: (id, step = 1) => set({ lastCaseId: id, lastStep: step }),
  setDrawer: (open) => set({ drawerOpen: open }),
  setPalette: (open) => set({ paletteOpen: open }),
  setSidebar: (collapsed) => {
    try { window.localStorage.setItem('da.sidebar', collapsed ? 'collapsed' : 'open'); } catch { /* 저장 못 해도 화면은 동작 */ }
    set({ sidebarCollapsed: collapsed });
  },
}));
