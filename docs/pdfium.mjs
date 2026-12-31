import { init } from './vendor/pdfium/index.browser.js';

let modulePromise;

async function initialize() {
  const response = await fetch(new URL('./vendor/pdfium/pdfium.wasm', import.meta.url));
  if (!response.ok) throw new Error('Could not load the second PDF reader.');
  const api = await init({wasmBinary: await response.arrayBuffer()});
  api.PDFiumExt_Init();
  return api;
}

export async function openPdfium(data) {
  const api = await (modulePromise ??= initialize().catch(error => {
    modulePromise = null;
    throw error;
  }));
  const heap = api.pdfium;
  const {malloc, free} = heap.wasmExports;
  const bytes = malloc(data.byteLength);
  if (!bytes) throw new Error('This PDF is too large for the second PDF reader.');
  heap.HEAPU8.set(new Uint8Array(data), bytes);
  const doc = api.FPDF_LoadMemDocument64(bytes, data.byteLength, '');
  if (!doc) {
    free(bytes);
    throw new Error('The second PDF reader could not open this file.');
  }
  return {
    text(number) {
      const page = api.FPDF_LoadPage(doc, number - 1);
      if (!page) throw new Error('The second PDF reader could not open this page.');
      const bounds = malloc(16);
      const textPage = api.FPDFText_LoadPage(page);
      let buffer = 0;
      try {
        if (!bounds || !textPage || !api.FPDF_GetPageBoundingBox(page, bounds)) {
          throw new Error('The second PDF reader could not read this page.');
        }
        const [left, top, right, bottom] = heap.HEAPF32.subarray(bounds / 4, bounds / 4 + 4);
        const length = api.FPDFText_GetBoundedText(textPage, left, top, right, bottom, 0, 0);
        if (!length) return '';
        buffer = malloc((length + 1) * 2);
        if (!buffer) throw new Error('The second PDF reader ran out of memory.');
        const read = api.FPDFText_GetBoundedText(textPage, left, top, right, bottom, buffer, length + 1);
        return new TextDecoder('utf-16le', {ignoreBOM: true})
          .decode(heap.HEAPU8.subarray(buffer, buffer + read * 2)).replace(/\0$/, '');
      } finally {
        free(buffer);
        free(bounds);
        if (textPage) api.FPDFText_ClosePage(textPage);
        api.FPDF_ClosePage(page);
      }
    },
    close() {
      api.FPDF_CloseDocument(doc);
      free(bytes);
    },
  };
}
