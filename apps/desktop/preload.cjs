// sandbox preload: invoke(operation, payload)만 노출한다(PRD §5.2). 파일 경로·토큰·세션은 노출하지 않는다.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('da', {
  invoke: (op, payload) => {
    if (typeof op !== 'string' || op.length > 64) return Promise.reject(new Error('bad op'));
    return ipcRenderer.invoke('da:invoke', op, JSON.parse(JSON.stringify(payload ?? {})));
  },
});
