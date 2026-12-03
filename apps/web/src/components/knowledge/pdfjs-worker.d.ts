// pdf.js 작업자 모듈(같은 화면에서 돌리기 위해 직접 불러옴, PdfView.tsx)
declare module 'pdfjs-dist/build/pdf.worker.min.mjs' {
  export const WorkerMessageHandler: unknown;
}
