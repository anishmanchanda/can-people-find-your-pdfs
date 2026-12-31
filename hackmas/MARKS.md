# Pass marks, written 30 Dec 2026, 18:04 before any test

Zero Results repairs Hindi PDFs typed in old fonts, where the page shows Hindi but the file stores Latin letters.

**Files:** at least 5 real public PDFs from different sources, none made by us, all with broken text. Chosen because they are broken, before knowing how well the repair works on them. Any file that is left out later is named, with the reason.
**Words:** for each file, a fixed list of at least 20 different Hindi words read from the page picture before the repair is run. Together at least 100.

1. **Before:** at most 5% of the listed words are found by a search in the original files. Otherwise there was no problem to fix.
2. **After:** at least 90% of the listed words are found in the repaired files, by the text layer of two separate readers (Poppler and PDFium, the one inside Chrome).
3. **The page is unchanged:** no pixel differs between the original and the repaired pages, drawn at 150 dpi by the same two readers.
4. **Against plain OCR on the same pages (Tesseract, Hindi):** the result is published whichever way it goes.
5. **Found on screen:** one repaired word is found with Ctrl+F in Chrome and with the search box in Preview, checked by eye.

If mark 2 or 3 fails, the smaller version that does work is shipped and the README says so.

## The test set, fixed 30 Dec 2026, 18:06, before the repair was run on any file by us
Six files, one page each, 150 words read from the page pictures by Claude, not by a Hindi speaker:
Ajmer engineering college order, Himachal Pradesh bill 27 of 2026, Jharkhand staff commission brochure, Delhi Gazette of 21 Sep 2022, Uttar Pradesh nurse training notice, UP Rajarshi Tandon Open University prospectus.
Left out, with reasons: sparsh.mp.gov.in (its fonts aren't in the file, so the page itself shows Latin letters), a second Delhi Gazette (same publisher as one already in), the G.B. Pant institute (too little Hindi), and four not needed. The left-out files are kept for a later test on unseen files.

## First run, 30 Dec 2026, 18:15 to 18:16, judged by bench.py
- **Mark 1 met:** 1 of 150 words found before.
- **Mark 2 met:** 143 of 150 (95.3%) after, the same in Poppler and PDFium. The Delhi Gazette is digitally signed, so the tool refused it until `--force` was given; without that file it is 120 of 125.
- **Mark 3 met:** 0 pixels differ in either reader. All pages of four files, and 24 pages each of the two long ones.
- **Mark 4:** plain OCR finds 147 of 150. OCR does slightly better on this count.
- **Mark 5 missed in Preview:** it found none of the 150 words.
- Missed words: आवश्यकता, झारखण्ड, कृषि, स्थापना, विभाग (wrong letters or headings without usable codes), and सूक्त, वाक्य (decorative lettering, not text).
The tool is being changed after seeing these, so later scores on these files are not a fair test. A new test on unseen files follows.

## Second test, on unseen files, fixed 30 Dec 2026, 18:19 before the tool was run on any of them
Five new files from other offices, 24 words each, 120 in all: Advanced Weapons & Equipment India (fonts Kruti Dev 016, 041 and 043), Rajasthan IT department order (DevLys 010 and 040), Rajasthan Gazette 21 Apr 2016, Uttarakhand Public Service Commission advertisement, Hanumangarh district education office order. Words read from the page pictures by Claude. **Same marks as above, and the tool is run on them once, as it stands when the fixes are done.** Two of them are signed and are repaired with `--force`.

## Second test result, 30 Dec 2026, 18:27: one run on the unseen files, code at commit 0b04ca9
| | Before | After | Plain OCR |
|---|---|---|---|
| Poppler | 0 of 120 | **119 of 120 (99.2%)** | 119 of 120 |
| PDFium (Chrome) | 0 of 120 | **119 of 120** | |
| PDFKit (Preview) | not measured | **119 of 120** | |

Pixels that differ: 0 in both readers, on 65 of the 162 pages (all pages of three files, 24 and 23 of the long two). Marks 1 to 4 are met. Mark 5 was checked through the search engines inside Chrome and Preview, not yet by eye in the apps.
On the first six files the changed tool now finds 146 of 150 (Poppler, PDFium) and 145 (Preview). Those files were used to fix it, so that isn't a fair test.

## Third test, on four more unseen files, fixed 30 Dec 2026, 23:23 before the tool was run on any of them
After the second test, more letters were corrected, so a new set is needed. Four new files, 25 words each, 100 in all: Employees' State Insurance Corporation clerk recruitment, page 9 (font Kundli, a family not in any earlier test), Rajasthan Subordinate Computer Employee Association letter (Kruti Dev 010 and DevLys 010), UP veterinary university exam notice (Kruti Dev), Rajasthan education department posting order (DevLys 010, signed, so `--force`). Words read from the page pictures by Claude; 32 of the 100 are common words that also appear in the earlier lists.
**Same marks, one run.** In addition, every word on these four pages where the repaired text and plain OCR disagree is looked at on the page picture, and the count of who was right is published, whichever way it goes.

## Third test result, 30 Dec 2026, 23:27: one run, code at commit 72df863. **Mark 2 failed.**
| File | Before | After (Poppler and PDFium) | Plain OCR |
|---|---|---|---|
| ESIC, font Kundli | 0 of 25 | **0 of 25** | 25 |
| Rajasthan employee association | 0 of 25 | 25 of 25 | 25 |
| UP veterinary university | 0 of 25 | 22 of 25 | 24 |
| Rajasthan education order | 0 of 25 | 25 of 25 | 25 |
| **All** | **0 of 100** | **72 of 100, below the 90% mark** | **99 of 100** |

Why: the tool recognised old fonts by their names, and Kundli wasn't on its list. It left that file alone and wrongly called its text fine. Pixels that differ: 0 on the three files it repaired (17 pages).
Checked afterwards: one of the three words missed in the veterinary notice was an error in our list. The page itself prints निधारित (a spelling mistake in the notice), and we had written निर्धारित. The score is left as it was. The other two hold श् drawn by a curly quote, which the tool couldn't identify, so it left those words alone and said so.

## Fourth test, on new files, fixed 30 Dec 2026, 23:31 before the tool was run on any of them
The third test failed because old fonts were recognised by name only. The tool is being changed to recognise them by what their text and shapes look like. This set checks that on files chosen by a rule, not by hand:
- Two web searches for common old-font words; from the results, in order, the first PDF of each publisher, 16 in all. One didn't download. In two (CWC and ESIC headquarters) no page had at least 8 common old-font words. In two (Nalanda education office and UP Niyukti) the old font isn't in the file, so the page itself shows Latin letters and there is nothing to read.
- That leaves **11 files, 10 words each, 110 words**, from the first page of each with at least 8 common old-font words: Chhattisgarh Gazette of 20 Mar 2026, Department of Consumer Affairs, Contra Costa county court (California), Central Reserve Police Force magazine, CSJM University Kanpur, Gazette of India of 30 Nov 2026, Karauli college, Bihar teacher training book, BRCM school, Lalsot agriculture college, Faridabad municipal corporation. Four of them have fonts with no real name ("CIDFont+F1").
**Same marks, one run.** The word-by-word comparison with plain OCR announced for the third test is done on this set.

## Fourth test result, 30 Dec 2026, 23:38: one run, code at commit 0415360. All marks met.
| | Before | After | Plain OCR |
|---|---|---|---|
| Poppler | 0 of 110 | **108 of 110 (98.2%)** | 109 of 110 |
| PDFium (Chrome) | 0 of 110 | **108 of 110** | |

- **Page unchanged:** 0 pixels differ in both readers on the 119 pages compared (all pages of 7 files, 22 to 24 pages each of the 4 long ones).
- **Size and speed:** 311 pages, 82,610 words repaired, 74 left alone and listed, 252 marked doubtful, 35 seconds in all on an M-series MacBook with 8 GB.
- **The two misses:** कार्यों came out with its marks in the wrong order (our fault). The other word is typed with a different letter on the page (सम्बन्घित, a slip in the document) and our list had the usual spelling.

**Word by word against OCR (Tesseract, Hindi and English together, 300 dpi), on the same 11 pages:** both give the same Hindi word 1,893 times. They differ on 37 words that could be lined up. Each printed word was looked at with the two readings unlabelled: **the repaired text was right in 22, OCR in 13, both in 1, neither in 1.** Judged by Claude from the pictures, not by a Hindi speaker. Another 360 words couldn't be lined up, mostly English or picture text that only OCR reads, and 93 on the school notice, where OCR read 83 Hindi words against our 171 because the notice is printed on coloured bands.
The 13 include real faults of ours, mainly in small print of the Consumer Affairs file and headings of the 2026 Gazette. They are being fixed, so later scores on these files are not a fair test.

## The final code on all four sets, 30 Dec 2026, 23:55. Not a fair test
After test 4 more faults were fixed: the order of marks, half letters, and reused font names that turned some English into Hindi. The final version finds 146 of 150, 120 of 120, 99 of 100 and 109 of 110, and no pixel differs. These files were used to find the faults, so the scores for unseen files are the ones above: 119 of 120, 72 of 100 and 108 of 110.
Some of the words OCR won in test 4 were already wrong in the original, in modern fonts that this tool doesn't touch (for example प्रकाजित for प्रकाशित in the 2026 Gazette).
Across 38 PDFs, words whose marks can't occur in Hindi fell from 1,762 to 213. All 213 are listed for the user to check.

## Corrections, 31 Dec 2026, 00:21, after an independent review
- **How test 4's files were chosen.** The text above says the files were taken "in order, the first PDF of each publisher" and "by a rule, not by hand". That is wrong. The 16 files were picked by hand from the results of two web searches, and several publishers that ranked higher were passed over. What is true: they were picked, and the words fixed, before the tool was run on any of them, and the page in each file was chosen by a rule. The score stands.
- **The school notice.** The text above says OCR read 83 Hindi words against our 171 "because the notice is printed on coloured bands". Our 171 included English wrongly turned into Hindi, a fault fixed later (the final version gives 153), and the cause was never tested. That comparison is withdrawn.
- **The word check was not fully blind.** Two of the 37 words (सम्बन्घित and कार्यों) had been seen in the tool's output before, and one of them was settled by its stored characters because both readings look the same.
- **Unread words.** The tool said that words it couldn't read were left as they were. In fact their old text was removed along with the font's. Now it is written back, and a test checks this.
- **Pixel check.** The tool itself compares pages with PDFium only. The benchmark compares with PDFium and Poppler.
