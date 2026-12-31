# Can people find your PDFs?

The Government of India publishes a yearly plan for using Hindi in its official work. The 2026-27 plan has 58 pages. Search it for the word हिंदी ("Hindi"), which is printed on the cover, and you get **0 results**.

The page looks right, but the file underneath holds the wrong letters. Search uses those letters. So do copy and paste, and screen readers.

This tool finds files like that. It reads words from the picture of each page, then searches the file for them. For every file that fails, it shows one word you can see and search can't find.

- **Try it:** https://anishmanchanda.github.io/can-people-find-your-pdfs/ (runs in your browser, and your files stay on your computer)
- **Video (2 minutes):** https://youtu.be/RpI61P9_5HI
- **One-page business brief:** https://anishmanchanda.github.io/can-people-find-your-pdfs/business-brief.pdf

## Try it in 60 seconds

1. Open the link and press **Try real government files**. The first time, it loads the reading software and Hindi data.
2. Watch five public files get checked. Four fail.
3. Pick one, press **Copy the word**, then **Open the PDF**. Search for the word yourself.
4. Now drop in PDFs of your own.
5. Press **Download the list (CSV)** to send it to whoever can fix them.

## What we found

We checked 85 public Hindi PDFs from ten government sites. **In 82 of them, search misses words you can plainly see.** The rules for choosing files ([SAMPLE.md](evidence/SAMPLE.md)) and the pass marks ([MARKS.md](evidence/MARKS.md)) were written before any file was downloaded.

- One example word from each of the 82 files was compared with its page. All 82 were printed there.
- Three PDF readers then searched for those words: the ones inside Chrome and Apple's Preview, and Poppler. Each found 0 of 82. The list is in [proofs.csv](evidence/proofs.csv).
- A web search chose these files, from ten sites. They don't stand for every government PDF.
- We couldn't test how often the tool misses a bad file. That needed 20 good files, and we found 3.

The test used the Python version. Totals are in [RESULTS.md](evidence/RESULTS.md), and each file's result is in [results.json](evidence/results.json).

| Fault | Files | What such a file stores |
|---|---|---|
| Wrong letters | 34 | Hindi letters, but the wrong ones |
| Old font | 18 | `lwpuk` where the page shows सूचना ("information") |
| A scanner read Hindi as English | 17 | nonsense such as `ftarq qron` |
| Only a picture | 12 | nothing for the Hindi you see |
| Not sorted | 1 | |

The program sorts the faults, and it can be wrong when a file has two of them.

## Repair

The Python version can also repair a file on your own computer. It keeps the page as it is and corrects the text underneath.

| Test | Result |
|---|---|
| The 58-page plan above, searched for हिंदी | 0 results before, 163 after, in all three readers |
| 70 words chosen by looking at the page, in seven files | search found 4 before, 66 after |
| 100 random corrections in three new files | 99 right |
| All clearly read words in those ten files | search found 619 of 1,667 before, 1,619 after |
| Pixels changed on any page | 0 |

The last word count uses the same reading software as the repair, so the rows above it are the better evidence. The first version of this repair failed its test (18 of 60 words), and that is in [MARKS.md](evidence/MARKS.md) too.

A repaired copy loses its digital signature. It isn't the official document. Check names and numbers before you rely on them, and keep the original.

## How it decides

- It reads up to three pages: first, middle and last.
- It reads each page twice, at two sizes. A word counts only if both readings agree and the reader is at least 90% sure.
- A word is "missing" only if two PDF readers both fail to find it.
- Under 50% of words found is "broken". Under 90% is "partly broken".

## How it differs from other tools

IndicPDF has a free analyser that looks for old fonts and missing text. We gave it nine failing files, picked by hand. It called all nine "Unicode, text layer present" ([RIVAL.md](evidence/RIVAL.md)). A tool on Apify, Pradio's PDF Text Extractor, also compares pages with their text. Its page doesn't mention Hindi or repair. We found no other tool that shows you the exact Hindi word that search misses.

## Run it

You need Python 3.11 or newer, Tesseract with Hindi, and Poppler.

- Mac: `brew install tesseract tesseract-lang poppler`
- Ubuntu or Debian: `sudo apt install tesseract-ocr tesseract-ocr-hin poppler-utils`

```bash
sh run.sh
.venv/bin/python -m zero_results check folder/ --csv list.csv
.venv/bin/python -m zero_results repair file.pdf
```

`sh test.sh` runs the tests. The browser version is in `docs/` and needs no server.

## What was made before this event

The repair for old fonts was built on 30 and 31 December 2026 and entered in HackMAS 2026 as Zero Results. Its papers are in [hackmas/](hackmas/). Everything else was made for VentureForge on 31 December 2026 or later: the checker, the browser version, the sorting of faults, the test on 85 files, the repairs for wrong letters and scans, and the business brief.

## AI use

Claude (Anthropic) planned the project, ran the tests, compared the words with the page pictures and wrote the text. Codex (OpenAI) wrote most of the code. So "by eye" in our records means read by an AI from the page picture, not by a Hindi speaker. Anish Manchanda entered the project and is responsible for it. The voice in the video is synthetic (Kokoro). The tool itself calls no AI service: it uses Tesseract, a free text reader that runs on your computer.

Nobody outside the project has used it yet.

## Licences

The code is under the licence in [LICENSE](LICENSE). It uses Tesseract and tesseract.js (Apache 2.0), pdf.js (Apache 2.0), PDFium and pypdfium2, pikepdf (MPL 2.0), fontTools (MIT), NumPy, Pillow, FastAPI (MIT) and Poppler. The sample PDFs are public documents, and each links to its source.
