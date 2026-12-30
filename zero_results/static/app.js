'use strict';

const byId = id => document.getElementById(id);
const sides = ['original', 'repaired'];
let job;
let lines = [];
let version = 0;
let pageVersion = 0;
let searchVersion = 0;
let searchTimer;
let activeSearch;
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));

async function api(url, options) {
  const response = await fetch(url, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || 'The request could not be completed.');
  return data;
}

const root = () => '/api/jobs/' + job;
const pageUrl = () => root() + '/pages/' + byId('page').value;

function showStatus(message, working = false) {
  byId('status').textContent = message;
  byId('progress').hidden = !working;
}

async function track(current) {
  while (version === current) {
    const status = await api(root());
    if (version !== current) return;
    showStatus(status.message, status.state === 'working');
    if (status.state === 'working') {
      await wait(500);
      continue;
    }
    byId('force').hidden = status.state !== 'signed';
    if (status.state === 'ready') await present(status);
    return;
  }
}

async function begin(file) {
  const current = ++version;
  ++pageVersion;
  ++searchVersion;
  activeSearch?.abort();
  byId('results').hidden = true;
  byId('force').hidden = true;
  byId('query').value = '';
  showStatus(file ? 'Uploading PDF…' : 'Opening the sample…', true);
  try {
    let content = file;
    if (!content) {
      const response = await fetch('/static/sample.pdf');
      if (!response.ok) throw new Error('The sample is unavailable.');
      content = await response.blob();
    }
    const result = await api('/api/upload', {
      method: 'POST',
      headers: {'Content-Type': 'application/pdf'},
      body: content,
    });
    if (version !== current) return;
    job = result.id;
    await track(current);
  } catch (error) {
    if (version === current) showStatus(error.message);
  }
}

async function present(status) {
  const chooser = byId('page');
  chooser.replaceChildren(...Array.from({length: status.pages}, (_, i) => new Option(i + 1, i + 1)));
  byId('page-control').hidden = status.pages === 1;
  byId('compared').textContent = status.pages;
  byId('pixels').textContent = status.pixels;
  byId('download-pdf').href = root() + '/download/pdf';
  byId('download-report').href = root() + '/download/report';
  const reviewPages = byId('review-pages');
  reviewPages.replaceChildren();
  for (const [page, count] of Object.entries(status.review_pages)) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = 'Page ' + page + ' · ' + count;
    button.setAttribute('aria-label', 'Review ' + count + (count === 1 ? ' word on page ' : ' words on page ') + page);
    button.dataset.page = page;
    button.addEventListener('click', () => {
      chooser.value = page;
      loadPage();
    });
    reviewPages.append(button);
  }
  byId('why').hidden = true;
  byId('results').hidden = false;
  byId('query').focus();
  await loadPage();
}

function place(element, box) {
  const [left, top, right, bottom] = box;
  element.style.left = left * 100 + '%';
  element.style.top = top * 100 + '%';
  element.style.width = (right - left) * 100 + '%';
  element.style.height = (bottom - top) * 100 + '%';
}

function chooseLine(index) {
  byId('line').value = index;
  for (const side of sides) {
    byId('copy-' + side).textContent = lines[index]?.[side] || '—';
    for (const [i, button] of Array.from(byId(side + '-lines').children).entries()) {
      button.setAttribute('aria-pressed', String(i === index));
    }
  }
}

function crop(image, box) {
  const canvas = document.createElement('canvas');
  canvas.className = 'crop';
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', 'Word as printed on the page');
  const draw = () => {
    const left = Math.max(0, box[0] * image.naturalWidth - 3);
    const top = Math.max(0, box[1] * image.naturalHeight - 3);
    const width = Math.min(image.naturalWidth - left, (box[2] - box[0]) * image.naturalWidth + 6);
    const height = Math.min(image.naturalHeight - top, (box[3] - box[1]) * image.naturalHeight + 6);
    if (width <= 0 || height <= 0) return;
    canvas.width = Math.ceil(width);
    canvas.height = Math.ceil(height);
    canvas.getContext('2d').drawImage(image, left, top, width, height, 0, 0, width, height);
  };
  if (image.complete && image.naturalWidth) draw();
  else image.addEventListener('load', draw, {once: true});
  return canvas;
}

function showReview(entries) {
  const review = byId('review');
  review.replaceChildren();
  if (!entries.length) {
    review.textContent = 'None';
    return;
  }
  const list = document.createElement('ul');
  list.className = 'review-list';
  for (const entry of entries) {
    const row = document.createElement('li');
    const description = document.createElement('div');
    const label = document.createElement('strong');
    label.textContent = entry.doubtful ? 'Check this word' : 'Left as it was';
    const reading = document.createElement('span');
    if (entry.doubtful) {
      reading.lang = 'hi';
      reading.textContent = entry.reading;
    } else {
      reading.textContent = entry.stored;
    }
    if (entry.reason) description.title = entry.reason;
    description.append(label, document.createElement('br'), reading);
    row.append(crop(byId('original-image'), entry.box), description);
    list.append(row);
  }
  review.append(list);
}

async function loadPage() {
  const current = ++pageVersion;
  ++searchVersion;
  activeSearch?.abort();
  setDifference(false);
  byId('suggestions').replaceChildren();
  byId('review').textContent = 'Loading…';
  for (const button of byId('review-pages').children) {
    button.setAttribute('aria-pressed', String(button.dataset.page === byId('page').value));
  }
  byId('line').replaceChildren();
  byId('line').disabled = true;
  lines = [];
  for (const side of sides) {
    byId(side + '-lines').replaceChildren();
    byId(side + '-boxes').replaceChildren();
    byId(side + '-count').textContent = 'Enter a word';
    byId('copy-' + side).textContent = '—';
    byId(side + '-image').src = pageUrl() + '/image/' + side;
  }
  try {
    const data = await api(pageUrl());
    if (current !== pageVersion) return;
    lines = data.lines;
    for (const [i, line] of lines.entries()) {
      byId('line').add(new Option('Line ' + (i + 1), i));
      for (const side of sides) {
        const button = document.createElement('button');
        button.type = 'button';
        button.className = 'line-target';
        button.setAttribute('aria-label', 'Choose line ' + (i + 1));
        // The line menu provides keyboard access without dozens of extra tab stops.
        button.tabIndex = -1;
        button.addEventListener('click', () => chooseLine(i));
        place(button, line.box);
        byId(side + '-lines').append(button);
      }
    }
    byId('line').disabled = !lines.length;
    if (lines.length) chooseLine(Math.max(0, lines.findIndex(line => /[\u0900-\u097f]/.test(line.repaired))));
    for (const word of data.suggestions) {
      const button = document.createElement('button');
      button.type = 'button';
      button.lang = 'hi';
      button.textContent = word;
      button.addEventListener('click', () => {
        byId('query').value = word;
        search();
      });
      byId('suggestions').append(button);
    }
    showReview(data.review);
    await search();
  } catch (error) {
    if (current === pageVersion) showStatus(error.message);
  }
}

async function search() {
  const current = ++searchVersion;
  activeSearch?.abort();
  const query = byId('query').value.trim();
  for (const side of sides) {
    byId(side + '-boxes').replaceChildren();
    byId(side + '-count').textContent = query ? 'Searching…' : 'Enter a word';
  }
  if (!query || byId('results').hidden) return;
  activeSearch = new AbortController();
  try {
    const result = await api(pageUrl() + '/search?q=' + encodeURIComponent(query), {signal: activeSearch.signal});
    if (current !== searchVersion) return;
    for (const side of sides) {
      const {count, boxes} = result[side];
      const number = document.createElement('strong');
      number.textContent = count;
      number.classList.toggle('zero', count === 0);
      byId(side + '-count').replaceChildren(number, count === 1 ? 'match on this page' : 'matches on this page');
      for (const box of boxes) {
        const hit = document.createElement('span');
        hit.className = 'hit';
        place(hit, box);
        byId(side + '-boxes').append(hit);
      }
    }
  } catch (error) {
    if (current === searchVersion && error.name !== 'AbortError') showStatus(error.message);
  }
}

function setDifference(visible) {
  const image = byId('difference-image');
  const button = byId('difference');
  if (visible) image.src = pageUrl() + '/image/difference';
  image.hidden = !visible;
  button.setAttribute('aria-expanded', String(visible));
  button.textContent = (visible ? 'Hide' : 'Show') + ' difference picture';
}

byId('browse').onclick = () => byId('file').click();
byId('file').onchange = event => {
  if (event.target.files.length) begin(event.target.files[0]);
  event.target.value = '';
};
byId('sample').onclick = () => begin();
api('/api/sample').then(sample => {
  byId('sample').disabled = !sample.available;
  byId('limits').textContent = 'Up to 40 MB and ' + sample.max_pages + ' pages. ' + (sample.hosted
    ? 'This is a public demo: don’t upload private files. Uploads are deleted after 15 minutes.'
    : 'Your file stays on this computer.');
  byId('sample-note').hidden = sample.available;
}).catch(() => { byId('sample-note').hidden = false; });

const drop = byId('drop');
drop.ondragover = event => {
  event.preventDefault();
  drop.classList.add('dragging');
};
drop.ondragleave = () => drop.classList.remove('dragging');
drop.ondrop = event => {
  event.preventDefault();
  drop.classList.remove('dragging');
  if (event.dataTransfer.files.length) begin(event.dataTransfer.files[0]);
};
byId('force').onclick = async () => {
  const current = version;
  byId('force').hidden = true;
  showStatus('Starting repair…', true);
  try {
    await api(root() + '/force', {method: 'POST'});
    if (current === version) await track(current);
  } catch (error) {
    if (current === version) showStatus(error.message);
  }
};
byId('page').onchange = loadPage;
byId('line').onchange = event => chooseLine(Number(event.target.value));
byId('difference').onclick = () => setDifference(byId('difference-image').hidden);
byId('query').oninput = event => {
  ++searchVersion;
  clearTimeout(searchTimer);
  if (!event.isComposing) searchTimer = setTimeout(search, 180);
};
byId('query').oncompositionend = () => {
  clearTimeout(searchTimer);
  search();
};
