// Stream the actual language download byte counts back to the page. Tesseract
// uses IndexedDB for its language cache and calls fetch only on a cache miss.
const channel = new BroadcastChannel(new URL(location.href).searchParams.get('progress'));
channel.onmessage = event => {
  if (event.data === 'stop') {
    channel.postMessage({stopped: true});
    self.close();
  }
};

const originalFetch = self.fetch.bind(self);
self.fetch = async (url, options) => {
  const target = new URL(url, location.href);
  if (target.origin !== location.origin) throw new Error('The reader only loads local files.');
  const name = target.pathname.split('/').pop();
  const isLanguage = /^(hin|eng)\.traineddata\.gz$/.test(name);
  if (isLanguage) channel.postMessage({name, loaded: 0});
  const response = await originalFetch(url, options);
  if (!isLanguage || !response.ok || !response.body) return response;
  let loaded = 0;
  const stream = response.body.pipeThrough(new TransformStream({
    transform(chunk, controller) {
      loaded += chunk.byteLength;
      channel.postMessage({name, loaded});
      controller.enqueue(chunk);
    },
  }));
  return new Response(stream, {headers: response.headers});
};
importScripts('./vendor/tesseract/worker.min.js');

channel.postMessage({ready: true});
