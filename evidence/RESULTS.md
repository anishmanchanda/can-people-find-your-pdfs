# The test on government PDFs, 31 Dec 2026
Rules: SAMPLE.md and MARKS.md, written first. Raw results: sample/results.json. Run: sample/run.py, run2.py.
- **85 files** from ten government sites: ten each from eight, 4 from UPSC, 1 from Uttarakhand. The target was 100; the searches gave no more. Left out: 124 links that weren't PDFs, 15 that didn't download, 3 over 10 MB, 21 with too little Hindi to judge.
- **82 of 85 failed** (96%). 62 broken, 10 partly broken, 10 with no text at all. 3 fine.
- **Mark 1, no false accusations: passed.** All 82 proof words were compared with the page by eye: 82 of 82 are printed there as spelt. PDFium (Chrome), Poppler and Apple's PDFKit (Preview, Safari) each find 0 of the 82.
- **Mark 2, doesn't miss: couldn't be tested as written.** It needed 20 fine files and there were 3. Two words were checked by eye in two of them. In one, Chrome's reader misses some words that the other readers find. The checker calls that file fine, because it accuses only when every reader fails. So it leans towards saying "fine".
- **Mark 3, speed: passed.** Median 9.0 seconds a file, longest 25.5, with two running at once.
**Say:** "82 of 85 public PDFs we could judge". **Don't say:** 96% of all government PDFs. A search engine chose these, from ten sites, with one kind of search.

## Third repair test (31 December 2026, marks written first in MARKS.md)

Three files chosen at random (seed 2027) that no earlier test had used: 18 pages, 2,362 changed words.
- 100 random changes read by eye against the page: **99 right**. The miss: a box holding "उम्मीदवार को रिजर्व" got back only "उम्मीदवार".
- Right words spoilt among the 100: 0. Words findable before and lost after: 0. Pixels changed: 0.
- Mark (96 right, 0 spoilt, nothing lost, no pixel changed): passed.
- After this test, one crash was fixed (PDF titles with control characters stopped the repair of the CBSE file). It doesn't change which words are chosen.

## The second test again, on the final version

66 of 70 frozen words found (wrong letters 47/50, old font 10/10, scan 9/10). Same as before. 0 pixels changed.

## Visible words that search finds, before and after

All ten files from the second and third tests: **619 of 1,667 before, 1,619 of 1,667 after** (repair-share.json).
The same reading engine helps to repair and to count here, so this isn't independent. The readings by eye above are.

## Kinds of fault in the 85 files (kinds.json, sorted by the program)

wrong letters 34, old font 18, a scan read as English 17, scan with no text 11, picture of Hindi 1, not sorted 1, fine 3.
Three Madhya Pradesh files counted under "old font" also have wrong letters in a modern font.

## The 58-page yearly plan, repaired (31 December 2026)

Annual Programme 2026-27, the example at the top of the README. It took 4 minutes.
| Word | Before | After |
|---|---|---|
| हिंदी ("Hindi") | 0 | 163 |
| कार्यक्रम ("programme") | 0 | 26 |
| राजभाषा ("official language") | 144 | 144 |

PDFium (Chrome), Poppler and Apple's PDFKit (Preview) give the same counts. 0 of 58 pages look different.
