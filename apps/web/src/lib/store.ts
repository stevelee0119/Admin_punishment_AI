import { create } from 'zustand';

// 순수 UI 상태만 둔다. 사건 데이터는 서버 상태(TanStack Query)이며 여기에 복사하지 않는다(PRD §3.3).
type UiState = {
  lastCaseId: string | null;
  drawerOpen: boolean;
  paletteOpen: boolean;
  sidebarCollapsed: boolean;
  setLastCase: (id: string | null) => void;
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
  drawerOpen: false,
  paletteOpen: false,
  sidebarCollapsed: readCollapsed(),
  setLastCase: (id) => set({ lastCaseId: id }),
  setDrawer: (open) => set({ drawerOpen: open }),
  setPalette: (open) => set({ paletteOpen: open }),
  setSidebar: (collapsed) => {
    try { window.localStorage.setItem('da.sidebar', collapsed ? 'collapsed' : 'open'); } catch { /* 저장 못 해도 화면은 동작 */ }
    set({ sidebarCollapsed: collapsed });
  },
}));
