if (location.protocol !== 'file:') {
  const startup = document.getElementById('startup');
  startup.textContent = 'Loading the checker…';
  const script = document.createElement('script');
  script.type = 'module';
  script.src = './check.mjs';
  script.onerror = () => { startup.textContent = 'The checker could not start. Try opening it in a recent browser.'; };
  const ocr = document.createElement('script');
  ocr.src = './vendor/tesseract/tesseract.min.js';
  ocr.onload = () => document.head.append(script);
  ocr.onerror = script.onerror;
  document.head.append(ocr);
}
