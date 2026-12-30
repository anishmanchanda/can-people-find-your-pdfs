# Zero Results

We picked 110 Hindi words that anyone can see on the pages of 11 public PDFs typed in old fonts, then searched the files for them. Search found none.

One example: on 21 September 2022 the Delhi Gazette announced a new police station for Kartavya Path. Open that Gazette and search it for पुलिस (police). You get zero results, with the word in front of you on the page.

Many Hindi PDFs were typed in old fonts such as Kruti Dev. These fonts draw Hindi shapes over English letters, so the page shows **भारत** while the file stores `Hkkjr`. Search, copy and paste, and screen readers all get `Hkkjr`.

Zero Results repairs the text inside the PDF. The pages look exactly the same afterwards. On the first page of that Gazette, a search for पुलिस goes from 0 matches to 4.

- **Live demo:** https://zero-results.onrender.com (free hosting, so the first visit can take a minute; please don't upload private files there)
- **Video:** https://youtu.be/438A0sIGar4

## Try it in 60 seconds

1. Open https://zero-results.onrender.com. If it has been asleep, it takes up to a minute to wake.
2. Press **Try a real Gazette page**. It loads two pages of that Delhi Gazette.
3. Type `पुलिस` in the search box. Your file: 0. The repaired file: 4.
4. Change to page 2 and search `छोड़कर` ("excluding"). Your file: 0. The repaired file: 28.
5. Press **Download repaired PDF**, open it in your own PDF reader, and search there.

Or drop in an old Hindi PDF of your own. If the tool doesn't know its font, it says so.

## Who has this problem

In June 2026 Dr. Nitin Kulkarni, Director of the ICFRE Rain Forest Research Institute in Jorhat, sent staff [a circular](https://rfri.icfre.gov.in/circular-files/circular38.pdf). It says fonts such as Kruti Dev cause "readability errors" and restrict access for visually impaired people who use screen readers. All official writing there must now be in Unicode, following a rule for central government offices.

That helps new documents. The old PDFs stay broken, and new ones are still being made: one of our test files is the Gazette of India of 30 November 2026.

## Results

The pass marks were written before each test, and every result is in [MARKS.md](MARKS.md), including the one that failed. Words were read from the page pictures first. Then a separate script searched for them in the original and the repaired file.

| Test | Files | Found before | Found after | Plain OCR |
|---|---|---|---|---|
| 1, used to build the tool | 6 | 1 of 150 | 143 of 150 | 147 of 150 |
| 2, unseen files | 5 | 0 of 120 | 119 of 120 | 119 of 120 |
| 3, unseen files | 4 | 0 of 100 | **72 of 100, failed** | 99 of 100 |
| 4, unseen files from two web searches | 11 | 0 of 110 | 108 of 110 | 109 of 110 |

**Why test 3 failed.** The tool knew old fonts by name, and one file used a font called Kundli. It now looks at the words and letter shapes instead. In test 4, four files had fonts with no real name at all.

**The page doesn't change.** In test 4, no pixel differed on the 119 pages compared, in two PDF readers. Before it saves a file, the tool compares every page itself with one of those readers (PDFium, the one inside Chrome), and refuses to save if a pixel is different.

**Speed.** Test 4 was 311 pages and 82,610 words. It took 35 seconds on a MacBook Air (M2, 8 GB).

### Why not OCR?

OCR reads the page as a picture, and it is good. On the word lists it did slightly better than this tool. The difference shows on whole pages. On the 11 pages of test 4, the two agreed on 1,893 Hindi words and differed on 37 that could be lined up. Each of the 37 was judged from the picture with the two readings unlabelled:

| Right | Words |
|---|---|
| Zero Results | 22 |
| OCR | 13 |
| Both | 1 |
| Neither | 1 |

OCR is still the only choice for scans, which this tool can't repair.

## Try it

You need Python 3.11 or newer.

```sh
sh run.sh
```

Then open http://127.0.0.1:8000 and choose **Try a real Gazette page**. Your files stay on your computer.

Without the page:

```sh
.venv/bin/python -m zero_results fix old.pdf          # writes old.searchable.pdf
.venv/bin/python -m zero_results find old.pdf भारत     # counts matches
.venv/bin/python -m zero_results watch FOLDER         # repairs every new PDF in a folder
```

`sh test.sh` runs the tests.

## How it works

1. **Find the old fonts.** By name, by common words that only make sense in this typing system (`esa` is में, `gS` is है), or by the shapes of the letters.
2. **Turn the codes into Hindi.** Old fonts store marks in the order they were typed. Unicode stores them in the order they are spoken, so ि and the र् above a letter have to move.
3. **Ask the font when a code has two meanings.** A curly quote draws श् in some fonts and ष् in others. The tool compares the shapes inside the PDF.
4. **Write the text back.** The old text stops being readable by search, and the correct word goes on top as invisible text.
5. **Compare every page** before saving.

Words it isn't sure about are listed for you to check. Words it can't read keep their old text, and are listed too.

## Limits

- Only fonts that share the Kruti Dev and DevLys typing system: Kruti Dev, DevLys, Kundli and Chandini so far. Chanakya, Shree-Lipi and others use different codes and are left alone.
- Scans have no stored text to repair. Use OCR.
- If the old font isn't inside the file, the page itself shows English letters, and that doesn't change.
- Decorative headings drawn as shapes aren't text, so they can't be found.
- Repairing a digitally signed PDF breaks its signature. The tool asks first. Keep the original.
- The word lists and the comparison with OCR were judged by an AI from the page pictures. No Hindi-speaking person has checked them, and nobody outside the project has used the tool yet.

## What already exists

There are many websites that convert pasted Kruti Dev text to Unicode. There is an NVDA add-on for reading Nepali legacy fonts, a paid service that turns such PDFs into Word files, and OCRmyPDF, which adds an OCR text layer. We found no tool that gives back the same PDF with its own text corrected, but we only searched the web.

## Sources and AI use

Test files are public PDFs from government and school websites, listed in [SOURCES.md](SOURCES.md). They aren't copied here. The one sample included is pages 1 and 2 of the Delhi Gazette of 21 September 2022; Indian copyright law (Copyright Act 1957, section 52(1)(q)) allows matter published in an official Gazette to be reproduced.

AI wrote the code and this text. See [DISCLOSURES.md](DISCLOSURES.md).

MIT licence.
