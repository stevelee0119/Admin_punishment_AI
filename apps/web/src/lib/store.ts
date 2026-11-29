import { create } from 'zustand';

// 순수 UI 상태만 둔다. 사건 데이터는 서버 상태(TanStack Query)이며 여기에 복사하지 않는다(PRD §3.3).
type UiState = {
  lastCaseId: string | null;
  drawerOpen: boolean;
  setLastCase: (id: string | null) => void;
  setDrawer: (open: boolean) => void;
};

export const useUi = create<UiState>((set) => ({
  lastCaseId: null,
  drawerOpen: false,
  setLastCase: (id) => set({ lastCaseId: id }),
  setDrawer: (open) => set({ drawerOpen: open }),
}));
