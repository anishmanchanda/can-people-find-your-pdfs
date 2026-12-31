import { AnnotationMode, getDocument, GlobalWorkerOptions, OPS, Util } from './vendor/pdfjs/pdf.min.mjs';
import { agreedWords, checkResult, normalize, oldFont, pagesToRead, tsvWords } from './rules.mjs';
import { startOcr } from './ocr.mjs';

const local = path => new URL(path, import.meta.url).href;
GlobalWorkerOptions.workerSrc = local('./vendor/pdfjs/pdf.worker.min.mjs');

function imageBoxes({fnArray, argsArray}, viewport) {
  const boxes = [];
  const stack = [];
  let matrix = viewport.transform;
  const add = transform => {
    const bounds = [Infinity, Infinity, -Infinity, -Infinity];
    Util.axialAlignedBoundingBox([0, 0, 1, 1], transform, bounds);
    const [left, top, right, bottom] = bounds;
    boxes.push([Math.max(0, left), Math.max(0, top), Math.min(right, viewport.width), Math.min(bottom, viewport.height)]);
  };
  for (const [index, op] of fnArray.entries()) {
    const args = argsArray[index];
    switch (op) {
      case OPS.save:
      case OPS.beginGroup:
      case OPS.paintFormXObjectBegin:
        stack.push(matrix);
        if (op === OPS.paintFormXObjectBegin && args[0]) matrix = Util.transform(matrix, args[0]);
        break;
      case OPS.restore:
      case OPS.endGroup:
      case OPS.paintFormXObjectEnd:
        matrix = stack.pop() ?? viewport.transform;
        break;
      case OPS.transform:
        matrix = Util.transform(matrix, args);
        break;
      case OPS.paintImageXObject:
      case OPS.paintInlineImageXObject:
        add(matrix);
        break;
      case OPS.paintImageXObjectRepeat: {
        const [, xScale, yScale, positions] = args;
        for (let i = 0; i < positions.length; i += 2) {
          add(Util.transform(matrix, [xScale, 0, 0, yScale, positions[i], positions[i + 1]]));
        }
        break;
      }
      case OPS.paintInlineImageXObjectGroup:
        for (const item of args[1]) add(Util.transform(matrix, item.transform));
        break;
    }
  }
  return boxes;
}

function canvasOf(width, height) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

function png(canvas) {
  return new Promise((resolve, reject) => canvas.toBlob(blob => {
    if (blob) resolve(blob);
    else reject(new Error('Could not make a picture of this page.'));
  }));
}

async function render(page, viewport, canvas, signal, transform) {
  signal.throwIfAborted();
  const task = page.render({canvas, viewport, transform, annotationMode: AnnotationMode.DISABLE});
  const cancel = () => task.cancel();
  signal.addEventListener('abort', cancel, {once: true});
  try {
    await task.promise;
  } finally {
    signal.removeEventListener('abort', cancel);
  }
}

async function recognize(page, dpi, worker, signal) {
  const viewport = page.getViewport({scale: dpi / 72});
  const canvas = canvasOf(Math.ceil(viewport.width), Math.ceil(viewport.height));
  let gray;
  let image;
  try {
    await render(page, viewport, canvas, signal);
    gray = canvasOf(canvas.width, canvas.height);
    const context = gray.getContext('2d');
    context.filter = 'grayscale(100%)';
    context.drawImage(canvas, 0, 0);
    image = await png(gray);
  } finally {
    canvas.width = canvas.height = 0;
    if (gray) gray.width = gray.height = 0;
  }
  const {data} = await interruptible(worker.recognize(image, {}, {text: false, tsv: true}), signal);
  return tsvWords(data.tsv);
}

async function proofImage(page, proof, signal) {
  const scale = 200 / 72;
  const viewport = page.getViewport({scale});
  const [x, y, width, height] = proof.box;
  const left = Math.max(0, Math.floor((x - 48) * scale));
  const top = Math.max(0, Math.floor((y - 8) * scale));
  const right = Math.min(Math.ceil(viewport.width), Math.ceil((x + width + 48) * scale));
  const bottom = Math.min(Math.ceil(viewport.height), Math.ceil((y + height + 8) * scale));
  const canvas = canvasOf(right - left, bottom - top);
  try {
    await render(page, viewport, canvas, signal, [1, 0, 0, 1, -left, -top]);
    const context = canvas.getContext('2d');
    context.strokeStyle = '#00685c';
    context.lineWidth = 2;
    context.strokeRect(x * scale - left - 1, y * scale - top - 1, width * scale + 2, height * scale + 2);
    return await png(canvas);
  } finally {
    canvas.width = canvas.height = 0;
  }
}

async function interruptible(promise, signal) {
  let cancel;
  const stopping = new Promise((_, reject) => {
    cancel = () => reject(signal.reason);
    signal.addEventListener('abort', cancel, {once: true});
    if (signal.aborted) cancel();
  });
  try {
    return await Promise.race([promise, stopping]);
  } finally {
    signal.removeEventListener('abort', cancel);
  }
}

async function textItems(page) {
  const {items} = await page.getTextContent({disableNormalization: true});
  return items.filter(item => typeof item.str === 'string');
}

async function wholeFileProof(pdf, pdfium, pages, candidates, signal) {
  const remaining = new Map(candidates.map(candidate => [candidate, normalize(candidate.word)]));
  const removeFound = (...texts) => {
    const stored = texts.map(normalize);
    for (const [candidate, word] of remaining) {
      if (stored.some(text => text.includes(word))) remaining.delete(candidate);
    }
  };
  const sampled = new Set();
  for (const {number, text, pdfiumText} of pages) {
    sampled.add(number);
    removeFound(text, pdfiumText);
  }
  for (let number = 1; number <= pdf.numPages && remaining.size; number++) {
    if (sampled.has(number)) continue;
    signal.throwIfAborted();
    const page = await pdf.getPage(number);
    try {
      removeFound((await textItems(page)).map(item => item.str).join(' '), pdfium.text(number));
    } finally {
      page.cleanup();
    }
  }
  return remaining.keys().next().value ?? null;
}

export async function checkPdf(file, getWorker, signal, progress, includeProof) {
  const data = await file.arrayBuffer();
  signal.throwIfAborted();
  // PDF.js transfers its copy to its worker. PDFium needs the original bytes.
  const task = getDocument({
    data: data.slice(0), cMapUrl: local('./vendor/pdfjs/cmaps/'), cMapPacked: true,
    standardFontDataUrl: local('./vendor/pdfjs/standard_fonts/'),
    wasmUrl: local('./vendor/pdfjs/wasm/'), iccUrl: local('./vendor/pdfjs/iccs/'),
    fontExtraProperties: true, enableXfa: false,
  });
  let destroy, pdfium;
  const close = () => { destroy ??= task.destroy().catch(() => {}); };
  signal.addEventListener('abort', close, {once: true});
  try {
    const pdf = await task.promise;
    if (!pdf.numPages) throw new Error('This PDF has no pages.');
    const {openPdfium} = await import('./pdfium.mjs');
    pdfium = await openPdfium(data);
    signal.throwIfAborted();
    const worker = await getWorker();
    const pages = [];
    for (const number of pagesToRead(pdf.numPages)) {
      signal.throwIfAborted();
      progress(`Reading page ${number} of ${pdf.numPages}…`);
      const page = await pdf.getPage(number);
      try {
        const items = await textItems(page);
        const text = items.map(item => item.str).join(' ');
        const pdfiumText = pdfium.text(number);
        const viewport = page.getViewport({scale: 250 / 72});
        const boxes = imageBoxes(await page.getOperatorList({annotationMode: AnnotationMode.DISABLE}), viewport);
        const low = await recognize(page, 150, worker, signal);
        const high = await recognize(page, 250, worker, signal);
        const words = agreedWords(low, high).map(word => {
          const [x, y, width, height] = word.box;
          const cx = x + width / 2, cy = y + height / 2;
          return {...word, inPicture: boxes.some(([a, b, c, d]) => a <= cx && cx <= c && b <= cy && cy <= d)};
        });
        const fonts = new Map();
        for (const item of items) {
          if (!fonts.has(item.fontName)) fonts.set(item.fontName, []);
          fonts.get(item.fontName).push(item.str);
        }
        const legacy = [...fonts].some(([key, strings]) => oldFont(
          (page.commonObjs.has(key) && page.commonObjs.get(key)?.name) || '', strings.join(' ')));
        pages.push({number, text, pdfiumText, words, oldFont: legacy, fullImage: boxes.some(([a, b, c, d]) =>
          Math.max(0, c - a) * Math.max(0, d - b) > .5 * viewport.width * viewport.height)});
      } finally {
        page.cleanup();
      }
    }
    const candidates = [];
    const result = checkResult(file.name, pdf.numPages, pages, candidates);
    if (includeProof && candidates.length) {
      progress('Checking the example word against the whole file…');
      result.proof = await wholeFileProof(pdf, pdfium, pages, candidates, signal);
    }
    if (result.proof) {
      try {
        result.excerpt = await proofImage(await pdf.getPage(result.proof.page), result.proof, signal);
      } catch {
        signal.throwIfAborted();
        // An unavailable excerpt doesn't invalidate the search result.
      }
    }
    return result;
  } catch (error) {
    signal.throwIfAborted();
    if (error.name === 'PasswordException') throw new Error('This PDF needs a password. Upload an unlocked copy.');
    if (error.name === 'InvalidPDFException') throw new Error('This file is not a readable PDF.');
    throw error;
  } finally {
    pdfium?.close();
    signal.removeEventListener('abort', close);
    close();
    await destroy;
  }
}

export function createQueue(showPreparation) {
  const limit = matchMedia('(max-width: 600px)').matches ||
    (navigator.deviceMemory ?? Infinity) <= 4 || (navigator.hardwareConcurrency ?? Infinity) <= 2 ? 1 : 2;
  const slots = Array.from({length: limit}, () => ({}));
  const waiting = [];
  let initializing = Promise.resolve();

  async function run(slot, job) {
    const {signal} = job.controller;
    const getWorker = async () => {
      if (!slot.worker) {
        const startup = initializing.then(() => startOcr(signal, showPreparation));
        initializing = startup.catch(() => {});
        slot.worker = await startup;
      }
      return slot.worker;
    };
    try {
      job.resolve(await job.work(getWorker, signal));
    } catch (error) {
      // Recreate the worker after an OCR failure or cancellation.
      await slot.worker?.terminate();
      slot.worker = null;
      job.reject(error);
    } finally {
      slot.job = null;
      pump();
    }
  }

  function pump() {
    for (const slot of slots) {
      if (!slot.job && waiting.length) {
        slot.job = waiting.shift();
        void run(slot, slot.job);
      }
    }
  }

  return {
    submit(work) {
      return new Promise((resolve, reject) => {
        waiting.push({work, resolve, reject, controller: new AbortController()});
        pump();
      });
    },
    stop() {
      for (const job of waiting.splice(0)) {
        job.controller.abort();
        job.reject(job.controller.signal.reason);
      }
      for (const slot of slots) slot.job?.controller.abort();
    },
  };
}
