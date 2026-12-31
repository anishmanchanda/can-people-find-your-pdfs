function csvCell(value) {
  let cell = String(value ?? '');
  if (/^[=+\-@]/.test(cell)) cell = "'" + cell;
  return '"' + cell.replaceAll('"', '""') + '"';
}

export function csvReport(files) {
  const data = [['name', 'verdict', 'words read', 'words found', 'example word', 'page', 'kind']];
  for (const file of files) {
    data.push([file.name, file.verdict, file.words, file.found, file.proof?.word, file.proof?.page, file.kind]);
  }
  return '\uFEFF' + data.map(row => row.map(csvCell).join(',')).join('\r\n') + '\r\n';
}

export function kindSummary(files) {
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

