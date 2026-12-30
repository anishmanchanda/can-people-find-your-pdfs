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
