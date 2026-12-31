// Tesseract.js 7 declares core ^7.0.0. Select the supplied 6.1.2 builds
// explicitly because the version 7 directory loader can request relaxed SIMD.
const simd = WebAssembly.validate(new Uint8Array([
  0,97,115,109,1,0,0,0,1,5,1,96,0,1,123,3,2,1,0,
  10,10,1,8,0,65,0,253,15,253,98,11,
]));
const modelSizes = {'hin.traineddata.gz': 11315595, 'eng.traineddata.gz': 1977247};

export async function startOcr(signal, progress) {
  signal.throwIfAborted();
  const id = 'pdf-checker-' + crypto.randomUUID();
  const channel = new BroadcastChannel(id);
  const downloads = new Map();
  let rejectStartup;
  let startingReader = false;
  const failure = new Promise((_, reject) => { rejectStartup = reject; });
  const stop = () => channel.postMessage('stop');
  signal.addEventListener('abort', stop, {once: true});
  channel.onmessage = ({data: {ready, stopped, name, loaded}}) => {
    if (stopped) rejectStartup(signal.reason);
    if (signal.aborted) {
      if (ready) stop();
      return;
    }
    if (!name || startingReader) return;
    downloads.set(name, loaded);
    const total = [...downloads.keys()].reduce((sum, key) => sum + modelSizes[key], 0);
    const received = [...downloads.values()].reduce((sum, bytes) => sum + bytes, 0);
    progress(`Getting ready: ${(received / 1e6).toFixed(1)} of ${(total / 1e6).toFixed(1)} MB`);
  };

  const startup = Tesseract.createWorker('hin+eng', 1, {
    workerPath: './ocr-worker.js?progress=' + encodeURIComponent(id),
    workerBlobURL: false,
    corePath: './vendor/core/tesseract-core-' + (simd ? 'simd-' : '') + 'lstm.wasm.js',
    langPath: new URL('./vendor/lang', import.meta.url).href,
    cachePath: new URL('./vendor/lang', import.meta.url).href,
    cacheMethod: 'write',
    errorHandler: error => rejectStartup(new Error(String(error))),
    logger: ({status}) => {
      if (!signal.aborted && status === 'initializing api') {
        startingReader = true;
        progress('Getting ready: starting the reader…');
      }
    },
  });
  let worker;
  try {
    worker = await Promise.race([startup, failure]);
    signal.throwIfAborted();
    await Promise.race([worker.setParameters({tessedit_pageseg_mode: '3'}), failure]);
    return worker;
  } catch (error) {
    channel.postMessage('stop');
    await worker?.terminate();
    throw error;
  } finally {
    signal.removeEventListener('abort', stop);
    channel.close();
    progress('');
  }
}
