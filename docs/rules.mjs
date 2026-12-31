const HINDI = /^[\u0904-\u0939\u0958-\u0961][\u0900-\u0963]{2,}$/u;
const PUNCTUATION = /^[।,.;:()[\]{}'"“”‘’\-–—/|]+|[।,.;:()[\]{}'"“”‘’\-–—/|]+$/gu;

export const normalize = text => text.normalize('NFD').replace(/[\p{White_Space}\x1c-\x1f\u200b-\u200d\u00ad]/gu, '');
export const pagesToRead = count => [...new Set([1, Math.floor(count / 2) + 1, count])];
export const isBroken = file => ['broken', 'partly broken', 'no text at all'].includes(file.verdict);
export const ordered = files => [...files].sort((a, b) => (a.share ?? Infinity) - (b.share ?? Infinity));

export function tsvWords(tsv) {
  return tsv.split(/\r?\n/).flatMap(line => {
    const fields = line.split('\t');
    if (fields.length !== 12 || fields[0] !== '5') return [];
    return [{word: fields[11].replace(PUNCTUATION, ''), conf: Number(fields[10]), box: fields.slice(6, 10).map(Number)}];
  });
}

export function agreedWords(low, high) {
  const candidates = new Set(low.filter(word => word.conf >= 60).map(word => word.word));
  return high.filter(({word, conf}) => conf >= 90 && candidates.has(word) && HINDI.test(word));
}

// A small set of distinctive Kruti Dev words with known valid Hindi decodings.
const legacyWords = new Map(Object.entries({
  esa: 'में', gS: 'है', dks: 'को', vkSj: 'और', ugha: 'नहीं', 'fd;k': 'किया',
  'fy,': 'लिए', rFkk: 'तथा', '}kjk': 'द्वारा', Hkh: 'भी', ',oa': 'एवं',
  'pkfg,': 'चाहिए', djus: 'करने', gSa: 'हैं', Fkk: 'था',
}));

export function oldFont(font, text) {
  if (/krutidev|devlys/.test(font.toLowerCase().replace(/[^a-z]/g, ''))) return true;
  const words = text.split(/\s+/).map(word => word.replace(/[.।]+$/u, ''));
  const hits = words.filter(word =>
    /^(?:[अ-औ]|(?:[क-ह]्)*[क-ह][ािीुूृेैोौ]?[ंँः]?)+$/u.test(legacyWords.get(word) ?? ''));
  return new Set(hits).size >= 4 && hits.length >= .05 * words.filter(word => /[A-Za-z].*[A-Za-z]/.test(word)).length;
}

export function checkKind(pages, verdict) {
  if (verdict === 'fine') return null;
  if (pages.some(page => page.oldFont)) return 'old font';
  const storedTexts = ({text, pdfiumText = ''}) => [text, pdfiumText];
  if (pages.some(page => storedTexts(page).some(text => /[\u0900-\u097f\ua8e0-\ua8ff\u{11b00}-\u{11b5f}]/u.test(text)))) return ['broken', 'partly broken'].includes(verdict) ? 'wrong letters' : null;
  if (pages.some(page => page.fullImage && storedTexts(page).some(text =>
      (text.match(/[A-Za-z]{2,}/g)?.length ?? 0) >= 3 || (text.match(/[A-Za-z]/g)?.length ?? 0) >= 20))) {
    return 'scan read as English';
  }
  if (pages.some(page => page.fullImage)) return 'scan';
  const readings = pages.flatMap(page => page.words);
  if (readings.length && readings.every(word => word.inPicture) &&
      pages.some(page => page.words.length && storedTexts(page).some(text => /[A-Za-z]{2,}/.test(text)))) return 'picture of Hindi';
  return null;
}

export function checkResult(file, count, pages, proofWords = []) {
  const seen = new Map();
  for (const {number, text, pdfiumText = '', words} of pages) {
    const stored = [normalize(text), normalize(pdfiumText)];
    for (const {word, conf, box} of words) {
      if (!seen.has(word)) {
        const rounded = Math.floor(conf);
        const confidence = conf === rounded + .5 ? rounded + rounded % 2 : Math.round(conf);
        seen.set(word, {word, conf: confidence, page: number, box: box.map(value => Math.round(value * 72 / 25) / 10),
          found: stored.some(text => text.includes(normalize(word)))});
      }
    }
  }
  const missing = [...seen.values()].filter(word => !word.found);
  const words = seen.size;
  const found = words - missing.length;
  const share = words ? 1 - missing.length / words : null;
  const blank = pages.every(({text, pdfiumText = ''}) => [text, pdfiumText].every(value => [...value.replace(/^[\p{White_Space}\x1c-\x1f]+|[\p{White_Space}\x1c-\x1f]+$/gu, '')].length < 20));
  const verdict = words < 8 ? 'too little Hindi read' : blank ? 'no text at all' :
    share >= .9 ? 'fine' : share >= .5 ? 'partly broken' : 'broken';
  if (['broken', 'partly broken', 'no text at all'].includes(verdict)) {
    proofWords.push(...[...missing].sort((a, b) => Math.floor(b.conf / 2) - Math.floor(a.conf / 2) ||
      b.word.length - a.word.length));
  }
  return {file, pages: count, words, found, share, verdict, kind: checkKind(pages, verdict),
    proof: null, missing: missing.slice(0, 12).map(word => word.word)};
}
