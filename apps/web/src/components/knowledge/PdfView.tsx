import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { invoke } from '../../lib/api';
import { ErrorBanner, Skeleton } from '../ui';

type PdfPayload = { id: string; file_name: string; sha256: string; size: number; data_base64: string };

/** pdf.js를 처음 쓸 때만 불러온다. 작업자(worker)는 별도 스레드 대신 같은 화면에서 돌린다:
 *  오프라인 설치본(app://)과 CSP(script-src 'self')에서 Worker 생성 실패 없이 같은 번들 안의 모듈만 쓴다(CDN 없음). */
let pdfjsReady: Promise<typeof import('pdfjs-dist')> | null = null;
function loadPdfjs() {
  pdfjsReady ||= (async () => {
    const g = globalThis as unknown as { pdfjsWorker?: unknown };
    if (!g.pdfjsWorker) g.pdfjsWorker = await import('pdfjs-dist/build/pdf.worker.min.mjs');
    return import('pdfjs-dist');
  })();
  return pdfjsReady;
}

function b64ToBytes(b64: string): Uint8Array {
  const bin = atob(b64);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

/** 서식·별표 PDF 원본(국가법령정보센터 공개 파일, 자료 패키지 동봉)을 쪽마다 그대로 그린다. */
export function PdfView({ formId, width }: { formId: string; width: number }) {
  const pdf = useQuery({
    queryKey: ['kn-form-pdf', formId], staleTime: Infinity,
    queryFn: async () => (await invoke<PdfPayload>('knowledge.formPdf', { params: { formId } })).data,
  });
  const box = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<{ pages: number; error?: string }>({ pages: 0 });

  useEffect(() => {
    const el = box.current;
    if (!pdf.data || !el) return undefined;
    let cancelled = false;
    let doc: { destroy: () => Promise<void> } | null = null;
    (async () => {
      try {
        const pdfjs = await loadPdfjs();
        const task = pdfjs.getDocument({ data: b64ToBytes(pdf.data.data_base64), isEvalSupported: false, disableFontFace: false, useSystemFonts: true });
        const d = await task.promise;
        doc = d;
        if (cancelled) return;
        el.replaceChildren();
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        for (let n = 1; n <= d.numPages && !cancelled; n++) {
          const page = await d.getPage(n);
          const base = page.getViewport({ scale: 1 });
          const vp = page.getViewport({ scale: (width / base.width) * ratio });
          const canvas = document.createElement('canvas');
          canvas.width = Math.floor(vp.width);
          canvas.height = Math.floor(vp.height);
          canvas.style.width = `${Math.floor(vp.width / ratio)}px`;
          canvas.style.height = `${Math.floor(vp.height / ratio)}px`;
          canvas.className = 'kn-pdf-page';
          canvas.setAttribute('role', 'img');
          canvas.setAttribute('aria-label', `${n}쪽`);
          el.appendChild(canvas);
          await page.render({ canvasContext: canvas.getContext('2d')!, viewport: vp }).promise;
        }
        if (!cancelled) setState({ pages: d.numPages });
      } catch (e) {
        if (!cancelled) setState({ pages: 0, error: e instanceof Error ? e.message : String(e) });
      }
    })();
    return () => { cancelled = true; void doc?.destroy(); };
  }, [pdf.data, width]);

  if (pdf.isLoading) return <Skeleton lines={8} />;
  if (pdf.isError) return <ErrorBanner error={pdf.error} />;
  return (
    <>
      {state.error && <div className="banner e">PDF 원본을 그리지 못했습니다. ({state.error})</div>}
      <div ref={box} className="kn-pdf" data-pages={state.pages} aria-label="PDF 원본" />
      {pdf.data && <p className="nt kn-src">원본 파일: {pdf.data.file_name} · 국가법령정보센터 공개 파일(자료 패키지 동봉, 확인값 일치)</p>}
    </>
  );
}
