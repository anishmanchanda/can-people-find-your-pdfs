'use strict';

function csvCell(value) {
  let cell = String(value ?? '');
  if (/^[=+\-@]/.test(cell)) cell = "'" + cell;
  return '"' + cell.replaceAll('"', '""') + '"';
}

function csvReport(files) {
  const data = [['name', 'verdict', 'words read', 'words found', 'example word', 'page', 'kind']];
  for (const file of files) {
    data.push([file.name, file.verdict, file.words, file.found, file.proof?.word, file.proof?.page, file.kind]);
  }
  return '\uFEFF' + data.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

function kindSummary(files) {
  const forms = {
    'wrong letters': ['stores the wrong letters', 'store the wrong letters'],
    'old font': ['uses an old font', 'use old fonts'],
    scan: ['is a scan', 'are scans'],
    'scan read as English': ['is a scan read as English', 'are scans read as English'],
    'picture of Hindi': ['has Hindi only in a picture', 'have Hindi only in pictures'],
  };
  const parts = [];
  for (const [kind, [one, many]] of Object.entries(forms)) {
    const count = files.filter(file => file.kind === kind).length;
    if (count) parts.push(`${count} ${count === 1 ? one : many}`);
  }
  return parts.length >= 2 ? parts.join(', ') + '.' : '';
}

if (typeof document !== 'undefined') init();

function init() {
  const byId = id => document.getElementById(id);
  const entries = [];
  const pending = [];
  const checking = new Set();
  const drop = byId('drop');
  const results = byId('results');
  const notice = byId('notice');
  let uploading = false;
  let ignored = 0;
  const isBroken = file => ['broken', 'partly broken', 'no text at all'].includes(file.verdict);
  const ordered = () => [...entries].sort((a, b) => (a.share ?? Infinity) - (b.share ?? Infinity));
  const judged = () => ordered().filter(file => file.verdict);
  const endpoint = file => '/api/check/' + file.id;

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
    const waiting = entries.filter(file => ['queued', 'uploading', 'working'].includes(file.state) && !file.verdict).length;
    const errors = entries.filter(file => file.state === 'error').length;
    const parts = [];
    if (eligible) {
      parts.push(`${broken} of ${eligible} ${eligible === 1 ? 'file' : 'files'} can't be searched properly.`);
    }
    if (lowHindi) parts.push(`${lowHindi} with not enough Hindi to judge.`);
    if (waiting) parts.push(`${waiting} still to check.`);
    if (errors) parts.push(`${errors} could not be checked.`);
    byId('summary').textContent = parts.join(' ');
    const breakdown = byId('kind-summary');
    breakdown.textContent = kindSummary(done);
    breakdown.hidden = !breakdown.textContent;
    byId('report').hidden = entries.length === 0;
    byId('csv').disabled = done.length === 0;
  }

  function render(file) {
    const row = file.row;
    const focused = row.contains(document.activeElement);
    row.replaceChildren();
    const kind = {
      scan: 'This is a picture of text, with nothing to search.',
      'scan read as English': 'A scanner read this Hindi as English and stored nonsense.',
      'old font': 'Typed in an old font that stores English letters.',
      'picture of Hindi': 'The Hindi on this page is a picture.',
      'wrong letters': 'The file stores the wrong letters.',
    }[file.kind];
    if (file.verdict === 'fine') {
      add(row, 'span', `${file.name}: search finds ${file.found} of ${file.words} words`);
    } else {
      add(row, 'h2', file.name);
      if (kind) add(row, 'p', kind);
      const actions = document.createElement('div');
      actions.className = 'actions';
      if (isBroken(file) && file.proof) {
        const proof = add(row, 'div', '', 'proof');
        const image = add(proof, 'img');
        image.src = endpoint(file) + '/proof';
        image.alt = 'Page excerpt with the example word outlined';
        const caption = add(proof, 'div');
        const prompt = add(caption, 'span', 'Search this file for ');
        add(prompt, 'bdi', file.proof.word).lang = 'hi';
        add(caption, 'strong', '0 results');
        add(caption, 'span', `On page ${file.proof.page}`);
        add(row, 'p', `Search finds ${file.found} of the ${file.words} words we read`);
        const copy = add(actions, 'button', 'Copy word');
        copy.onclick = async () => {
          try {
            await navigator.clipboard.writeText(file.proof.word);
            notice.textContent = 'Word copied.';
          } catch {
            const range = document.createRange();
            range.selectNodeContents(prompt.lastChild);
            const selection = window.getSelection();
            selection.removeAllRanges();
            selection.addRange(range);
            notice.textContent = 'Word selected. Use your copy shortcut.';
          }
        };
      } else if (!kind && file.verdict) {
        add(row, 'p', file.verdict === 'too little Hindi read' ? 'Not enough Hindi to judge.' : file.message);
      }
      if (file.can_repair && file.state === 'ready') {
        const repair = add(actions, 'button', 'Try to repair');
        repair.onclick = () => repairFile(file, repair);
      }
      if (file.after && !file.repair_message) {
        add(row, 'p', `Search now finds ${file.after.found} of ${file.after.words} words. The page looks exactly the same.`);
        if (file.after.mode === 'scan') {
          add(row, 'small', `${file.after.picture_words} words were read from the picture. Words we weren't sure of were left out. Check names and numbers before you rely on them.`);
        } else if (file.after.picture_words) {
          add(row, 'small', `${file.after.picture_words} words were taken from the page picture. Check names and numbers before you rely on them.`);
        }
      } else if (file.after) {
        add(row, 'p', `Search now finds ${file.after.found} of ${file.after.words} words.`);
      }
      if (file.downloadable) {
        add(actions, 'a', 'Download').href = endpoint(file) + '/download';
        if (file.after?.signed) {
          add(actions, 'small', "This file was digitally signed. The repaired copy isn't, so keep the original.");
        }
      }
      if (actions.childElementCount) row.append(actions);
      if (file.repair_message || file.state !== 'ready') {
        add(row, 'p', file.repair_message || file.message).setAttribute('role', 'status');
      }
    }
    if (file.source) add(row, 'a', 'Source', 'source').href = file.source;
    const sorted = ordered();
    const next = sorted[sorted.indexOf(file) + 1]?.row ?? null;
    if (row.nextElementSibling !== next) results.insertBefore(row, next);
    if (focused) row.focus();
    updateSummary();
  }

  async function request(url, options) {
    const response = await fetch(url, options);
    const json = response.headers.get('content-type')?.includes('application/json');
    const data = json ? await response.json() : await response.text();
    if (!response.ok) throw new Error((json ? data.detail : data) || 'The request failed.');
    return data;
  }

  async function poll(file) {
    for (;;) {
      const status = await request(endpoint(file));
      if (file.state !== status.state) {
        Object.assign(file, status);
        render(file);
      }
      if (status.state === 'ready' || status.state === 'error') return;
      await new Promise(resolve => setTimeout(resolve, 650));
    }
  }

  async function repairFile(file, button) {
    button.disabled = true;
    try {
      await request(endpoint(file) + '/repair', {method: 'POST'});
      file.state = 'queued';
      file.message = 'Waiting to repair…';
      render(file);
      await poll(file);
    } catch (error) {
      notice.textContent = error.message;
      button.disabled = false;
    }
  }

  async function upload() {
    if (uploading) return;
    uploading = true;
    while (pending.length) {
      if (checking.size >= 4) await Promise.race(checking);
      const {file, pdf, sample} = pending.shift();
      try {
        const job = sample
          ? await request(`/api/check-samples/${sample.id}`, {method: 'POST'})
          : await request('/api/check', {
            method: 'POST',
            headers: {'Content-Type': 'application/pdf', 'X-Filename': encodeURIComponent(file.name)},
            body: pdf,
          });
        file.id = job.id;
        const finished = poll(file).catch(error => {
          Object.assign(file, {state: 'error', message: error.message});
          render(file);
        }).finally(() => checking.delete(finished));
        checking.add(finished);
      } catch (error) {
        Object.assign(file, {state: 'error', message: error.message});
        render(file);
      }
    }
    uploading = false;
  }

  function enqueue(name, pdf, sample) {
    const row = add(results, 'li', '', 'row');
    row.tabIndex = -1;
    const file = {name, row, source: sample?.source, state: 'uploading', message: 'Waiting to upload…'};
    entries.push(file);
    pending.push({file, pdf, sample});
    render(file);
  }

  function choose(files) {
    for (const pdf of files) {
      if (/\.pdf$/i.test(pdf.name) || pdf.type === 'application/pdf') enqueue(pdf.name, pdf);
      else ignored += 1;
    }
    if (ignored) notice.textContent = `${ignored} non-PDF ${ignored === 1 ? 'file' : 'files'} ignored.`;
    upload();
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
    button.disabled = true;
    try {
      const samples = await request('/api/check-samples');
      if (!samples.length) notice.textContent = 'There are no sample files available.';
      for (const sample of samples) enqueue(sample.title, null, sample);
      upload();
    } catch (error) {
      notice.textContent = error.message;
    } finally {
      button.disabled = false;
    }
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
  request('/api/sample').then(info => { byId('privacy').hidden = !info.hosted; }).catch(() => {});
}
