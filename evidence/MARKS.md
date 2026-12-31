# Marks for the checker, written 31 Dec 2026, 11:45, before any code
The checker says for each PDF: can a person find the words they see? It reads words from the page picture, then looks for them in the file's own text.
**Building set:** files from the first Gazette sample. Their results don't count.
**Test set:** 100 public PDFs with Hindi, 10 from each of 10 offices. Rule for choosing them is written in SAMPLE.md before searching.
1. **No false accusations.** For every file the checker calls broken, its one proof word is looked at by eye. At least 95% must be really printed on the page as the checker spells it AND really missing from the file's text. This is the mark that matters most: a wrong proof word accuses an office unfairly.
2. **Doesn't miss.** 20 files it calls fine are checked by hand: two words each, chosen by eye before searching. At least 18 of 20 must really be fine (both words found).
3. **Speed.** Under 15 seconds a file on this Mac (M2, 8 GB), median.
**If 1 fails, nothing is published until it passes on new files.** The share of broken files is reported whatever it is.

# Marks for repairing wrongly spelt files, written 31 Dec 2026, 11:50, before the code
Until now the tool repaired old fonts only. New: where a file's modern Hindi font stores wrong letters, take the word from the page picture, if two readings agree, and put it in the file as invisible text.
**Building set:** Gazette files. **Test set:** the first broken or partly broken file from each office in the sample that stores some Hindi letters (so not a scan), up to 10.
The repair reads the picture with OCR, so OCR may not be the judge. **I read 10 words a file by eye from the page picture, spread over the page, and write them down before searching anything.**
1. **Found after:** at least 90% of those words are found in the repaired file.
2. **Nothing lost:** no word on the list that was found before is missing after.
3. **Page unchanged:** 0 pixels differ on every page.
4. **No invented words:** of 50 words the repair changed, picked at random and compared with the picture by eye, at least 48 are right.
If any fails, the button stays off for these files and the entry says so.

## Repair, first test, 31 Dec 2026, about 12:10: FAILED
Six files, 60 words written by eye first (the 77-page SSC file wasn't run). **Found after repair: 18 of 60 (5 before). Mark was 90%.** By file, after: CBSE 8 of 10, UPSC 6, RBI 2, Official Language 1, Rajasthan 1, Madhya Pradesh 0. Pixels changed: 0. Nothing lost. The button stays off until a new version passes on **new** files. These seven now belong to the building set.

# Second repair test, written 31 Dec 2026, about 12:20, before the new version exists
**Files:** the next flagged file from each office after the ones used in test 1, in sample order, with 12 pages or fewer: wrong letters from the Official Language department, CBSE, SSC, RBI, Madhya Pradesh and Rajasthan; plus the first Uttar Pradesh file (old font) and the first Bihar file (scan read as English). Codex isn't told which files.
**Words:** ten per file, read by eye from page 1 and saved before the run. No names of people.
**Marks:** wrong letters: at least 54 of 60 found after. Old font: at least 9 of 10. Scan: at least 8 of 10 (a scan may be blurred). Nothing found before may be lost. 0 pixels changed. Of 50 random changes, at least 48 right by eye.
A kind that fails keeps its button off.
Skipped because I had already looked inside them while diagnosing: RBI 156239, CBSE a4431a and 410ac1, SSC f2f879, UP d32118.
**As fixed:** no Rajasthan file met the rule, so there are five wrong-letter files and 50 words; the mark is 45. The Official Language file was swapped for the next one, because it used the same template as a building file. UP and Bihar as planned.

## Second repair test, 31 Dec 2026, about 13:25
- **Wrong letters: 47 of 50 found after** (4 before). Mark 45: passed. **Old font: 10 of 10** (0 before): passed. **Scan read as English: 9 of 10** (0 before): passed. **0 pixels changed** on all 30 pages.
- **50 random changes by eye: 48 right.** Mark 48: just passed. Wrong: उत्तर became एत्तर, and की became को.
- **Not good enough anyway:** की was already right in the file, and the repair spoilt it. And one word on one page of the RBI file (जाएंगे) could be found before and not after, which breaks "nothing may be lost". Both must be fixed, then checked on files not used so far.

# Third repair test, written before the fix
Three files not used in any test, picked with seed 2027 from the flagged files that store Hindi letters and have 12 pages or fewer. **100 random changes** from them, compared by eye. Marks: at least 96 right; **0 cases where a right word was replaced by a wrong one**; the "lost" list empty; 0 pixels changed.

Third repair test: passed on 31 December 2026 (99 of 100, 0 spoilt, 0 lost, 0 pixels). Details in RESULTS.md.
