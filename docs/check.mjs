import { checkPdf, createQueue } from './checker.mjs';
import { isBroken, ordered } from './rules.mjs';
import { csvReport, kindSummary } from './report.mjs';

const byId = id => document.getElementById(id);
const entries = [];
const drop = byId('drop');
const results = byId('results');
const notice = byId('notice');
const prep = byId('preparation');
const queue = createQueue(message => {
  if (prep.textContent !== message) prep.textContent = message;
});
const judged = () => ordered(entries).filter(file => file.verdict);
let ignored = 0;
let loadingSamples;

function add(parent, tag, content, className) {
  const node = document.createElement(tag);
  if (content) node.textContent = content;
  if (className) node.className = className;
  parent.append(node);
  return node;
}

function updateSummary() {
  const done = judged();
  const lowHindi = done.filter(file => file.verdict === 'too little Hindi read').length;
  const eligible = done.length - lowHindi;
  const broken = done.filter(isBroken).length;
  const waiting = entries.filter(file => ['queued', 'working'].includes(file.state)).length;
  const errors = entries.filter(file => file.state === 'error').length;
  const parts = [];
  if (eligible) parts.push(`${broken} of ${eligible} ${eligible === 1 ? 'file' : 'files'} can't be searched properly.`);
  if (lowHindi) parts.push(`${lowHindi} with not enough Hindi to judge.`);
  if (waiting) parts.push(`${waiting} still to check.`);
  if (errors) parts.push(`${errors} could not be checked.`);
  byId('summary').textContent = parts.join(' ');
  const breakdown = byId('kind-summary');
  breakdown.textContent = kindSummary(done);
  breakdown.hidden = !breakdown.textContent;
  byId('report').hidden = entries.length === 0;
  byId('csv').disabled = done.length === 0;
  const stop = byId('stop');
  stop.hidden = !(waiting || loadingSamples || entries.some(file => file.comparing));
  if (stop.hidden && document.activeElement === stop) byId('choose-files').focus();
}

const kindMessages = {
  scan: 'This is a picture of text, with nothing to search.',
  'scan read as English': 'A scanner read this Hindi as English and stored nonsense.',
  'old font': 'Typed in an old font that stores English letters.',
  'picture of Hindi': 'The Hindi on this page is a picture.',
  'wrong letters': 'The file stores the wrong letters.',
};

function render(file) {
  const row = file.row;
  const focused = row.contains(document.activeElement);
  row.replaceChildren();
  if (file.verdict === 'fine') {
    add(row, 'span', `${file.name}: search finds ${file.found} of ${file.words} words`);
  } else {
    add(row, 'h2', file.name);
    if (kindMessages[file.kind]) add(row, 'p', kindMessages[file.kind]);
    if (file.verdict === 'too little Hindi read' && !file.kind) add(row, 'p', 'Not enough Hindi to judge.');
  }
  if (isBroken(file)) {
    if (file.proof) showProof(row, file);
    const repair = add(row, 'p', '', 'repair-link');
    add(repair, 'a', 'To repair it, run the free tool on your own computer').href = './repair.html';
  }
  if (file.sample) {
    const links = add(row, 'div', '', 'actions');
    add(links, 'a', 'Open the PDF').href = './samples/' + encodeURIComponent(file.sample.file);
    add(links, 'a', 'Source').href = file.sample.source;
  }
  if (file.repairedUrl) showComparison(row, file);
  if (file.state !== 'ready') add(row, 'p', file.message).setAttribute('role', 'status');
  const sorted = ordered(entries);
  const next = sorted[sorted.indexOf(file) + 1]?.row ?? null;
  if (row.nextElementSibling !== next) results.insertBefore(row, next);
  if (focused) row.focus();
  updateSummary();
}

function showProof(row, file) {
  const proof = add(row, 'div', '', 'proof');
  if (file.excerptUrl) {
    const image = add(proof, 'img');
    image.src = file.excerptUrl;
    image.alt = 'Page excerpt with the example word outlined';
  }
  const caption = add(proof, 'div');
  const prompt = add(caption, 'span', 'Search this file for ');
  const word = add(prompt, 'bdi', file.proof.word);
  word.lang = 'hi';
  const meaning = file.sample?.meaning?.[file.proof.word];
  if (meaning) add(prompt, 'span', ` (“${meaning}”)`);
  add(caption, 'strong', '0 results').className = 'none';
  add(caption, 'span', `On page ${file.proof.page}`);
  add(row, 'p', `Search finds ${file.found} of the ${file.words} words we read`);
  const copy = add(add(row, 'div', '', 'actions'), 'button', 'Copy word');
  copy.onclick = async () => {
    try {
      await navigator.clipboard.writeText(file.proof.word);
      notice.textContent = 'Word copied.';
    } catch {
      const range = document.createRange();
      range.selectNodeContents(word);
      const selection = window.getSelection();
      selection.removeAllRanges();
      selection.addRange(range);
      notice.textContent = 'Word selected. Use your copy shortcut.';
    }
  };
}

function showComparison(row, file) {
  const actions = add(row, 'div', '', 'actions');
  add(actions, 'a', 'Open the repaired copy').href = file.repairedUrl;
  const check = add(actions, 'button', 'Check the repaired copy');
  check.disabled = Boolean(file.comparing);
  check.onclick = async () => {
    file.comparing = true;
    file.compareMessage = 'Waiting to check…';
    render(file);
    try {
      file.after = await queue.submit(async (getWorker, signal) => {
        const pdf = await sampleFile(file.repairedUrl, file.sample.file, signal);
        return checkPdf(pdf, getWorker, signal, message => {
          file.compareMessage = message;
          render(file);
        }, false);
      });
      file.compareMessage = '';
    } catch (error) {
      file.compareMessage = error.name === 'AbortError' ? 'Stopped.' : error.message;
    } finally {
      file.comparing = false;
      render(file);
    }
  };
  if (file.compareMessage) add(row, 'p', file.compareMessage).setAttribute('role', 'status');
  if (file.after) {
    const comparison = add(row, 'div', '', 'comparison');
    for (const [label, result] of [['Before', file], ['After', file.after]]) {
      const panel = add(comparison, 'section');
      add(panel, 'h3', label);
      add(panel, 'p', `Search finds ${result.found} of ${result.words} words`);
      add(panel, 'p', result.verdict);
    }
  }
}

async function sampleFile(url, name, signal) {
  const response = await fetch(url, {signal});
  if (!response.ok) throw new Error('Could not load this sample PDF.');
  return new File([await response.blob()], name, {type: 'application/pdf'});
}

function enqueue(name, pdf, sample) {
  let file = sample && entries.find(entry => entry.sample?.file === sample.file);
  if (file && !['stopped', 'error'].includes(file.state)) return;
  if (!file) {
    const row = add(results, 'li', '', 'row');
    row.tabIndex = -1;
    file = {name, row, sample};
    entries.push(file);
  }
  Object.assign(file, {state: 'queued', message: 'Waiting to check…'});
  render(file);
  void queue.submit(async (getWorker, signal) => {
    const update = message => {
      Object.assign(file, {state: 'working', message});
      render(file);
    };
    update('Opening PDF…');
    const filename = sample && encodeURIComponent(sample.file);
    const input = pdf ?? await sampleFile('./samples/' + filename, sample.file, signal);
    const result = await checkPdf(input, getWorker, signal, update, true);
    signal.throwIfAborted();
    if (result.excerpt) {
      file.excerptUrl = URL.createObjectURL(result.excerpt);
      delete result.excerpt;
    }
    Object.assign(file, result, {state: 'ready'});
    render(file);
    if (sample) {
      const url = './samples/repaired/' + filename;
      const response = await fetch(url, {method: 'HEAD', signal}).catch(() => null);
      if (response?.ok && !response.headers.get('Content-Type')?.includes('text/html')) {
        file.repairedUrl = url;
        render(file);
      }
    }
  }).catch(error => {
    Object.assign(file, error.name === 'AbortError' ? {state: 'stopped', message: 'Stopped.'} :
      {state: 'error', message: error.message || 'Could not check this file.'});
    render(file);
  });
}

function choose(files) {
  for (const pdf of files) {
    if (/\.pdf$/i.test(pdf.name) || pdf.type === 'application/pdf') enqueue(pdf.name, pdf);
    else ignored += 1;
  }
  if (ignored) notice.textContent = `${ignored} non-PDF ${ignored === 1 ? 'file' : 'files'} ignored.`;
}

for (const kind of ['files', 'folder']) {
  const input = byId(kind);
  byId('choose-' + kind).onclick = () => input.click();
  input.onchange = () => {
    choose(input.files);
    input.value = '';
  };
}
window.addEventListener('dragover', event => event.preventDefault());
window.addEventListener('drop', event => event.preventDefault());
drop.ondragover = event => {
  event.preventDefault();
  drop.classList.add('dragging');
};
drop.ondragleave = event => {
  if (!drop.contains(event.relatedTarget)) drop.classList.remove('dragging');
};
async function droppedFiles(entry) {
  if (entry.isFile) return [await new Promise((resolve, reject) => entry.file(resolve, reject))];
  if (!entry.isDirectory) return [];
  const reader = entry.createReader();
  const files = [];
  for (;;) {
    const batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject));
    if (!batch.length) return files;
    for (const child of batch) {
      for (const file of await droppedFiles(child)) files.push(file);
    }
  }
}

drop.ondrop = async event => {
  event.preventDefault();
  drop.classList.remove('dragging');
  const transfer = event.dataTransfer;
  const items = [...transfer.items].filter(item => item.kind === 'file');
  const roots = items.map(item => item.webkitGetAsEntry?.());
  if (!roots.length || roots.some(entry => !entry)) {
    choose(transfer.files);
    return;
  }
  try {
    choose((await Promise.all(roots.map(droppedFiles))).flat());
  } catch {
    notice.textContent = 'Some dropped files could not be read. Choose the files or folder to try again.';
  }
};

byId('samples').onclick = async () => {
  const button = byId('samples');
  if (loadingSamples) return;
  if (notice.textContent === 'Stopped.') notice.textContent = '';
  button.setAttribute('aria-disabled', 'true');
  loadingSamples = new AbortController();
  updateSummary();
  try {
    const response = await fetch('./samples/samples.json', {signal: loadingSamples.signal});
    if (!response.ok) throw new Error('Could not load the sample list.');
    const samples = await response.json();
    if (!samples.length) notice.textContent = 'There are no sample files available.';
    for (const sample of samples) enqueue(sample.title, null, sample);
  } catch (error) {
    notice.textContent = error.name === 'AbortError' ? 'Stopped.' : error.message;
  } finally {
    loadingSamples = null;
    button.removeAttribute('aria-disabled');
    updateSummary();
  }
};

byId('copy-example').onclick = async () => {
  const word = byId('example-word');
  try {
    await navigator.clipboard.writeText(word.value);
    byId('copy-example').textContent = 'Copied';
  } catch {
    word.focus();
    word.select();
  }
};

byId('stop').onclick = () => {
  loadingSamples?.abort();
  queue.stop();
  notice.textContent = 'Stopped.';
};
byId('print').onclick = () => window.print();
byId('csv').onclick = () => {
  const url = URL.createObjectURL(new Blob([csvReport(judged())], {type: 'text/csv;charset=utf-8'}));
  const link = document.createElement('a');
  link.href = url;
  link.download = 'pdf-search-check.csv';
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
};

// Use the same queue and checker for the comparison harness and the page.
window.checkerApi = {
  checkFile: file => queue.submit(async (getWorker, signal) => {
    const result = await checkPdf(file, getWorker, signal, () => {}, true);
    delete result.excerpt;
    return result;
  }),
};
byId('startup').hidden = true;
drop.hidden = byId('tools').hidden = false;
