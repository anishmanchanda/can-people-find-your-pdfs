# Submission text (Devfolio)

**Project name:** Zero Results

**Tagline:** The word is on the page. Search says it isn't. This fixes the file.

**The problem it solves**

On 21 September 2022 the Delhi Gazette announced a new police station for Kartavya Path. Search that Gazette for पुलिस (police) and you get zero results, with the word in front of you on the page.

Many Hindi PDFs were typed in old fonts such as Kruti Dev, which draw Hindi shapes over English letters. The page shows भारत, but the file stores "Hkkjr". Search, copy and screen readers all get the wrong text.

In June 2026 Dr. Nitin Kulkarni, Director of the ICFRE Rain Forest Research Institute, wrote to staff that such fonts cause "readability errors" and restrict access for visually impaired people who use screen readers. New documents are supposed to use Unicode now. The old PDFs stay broken.

Zero Results repairs the text inside the PDF and compares every page before saving, so the document looks exactly the same. On that Gazette page the same search now finds the word 4 times. Anyone who has to find, quote or read old Hindi circulars, gazettes and court papers can use it on one file or on a whole folder.

On 11 new files from two web searches, search found 0 of 110 listed words before the repair and 108 after. No pixel changed on the 119 pages compared.

**Challenges we ran into**

- Our third test failed: 72 of 100 words, when the mark we had set was 90. The tool knew old fonts by name, and one file used a font it had never heard of. It told the user the file was fine. Now it looks at the words and letter shapes, and says so when it doesn't know a font.
- The same code can mean different letters. A curly quote is श् in some fonts and ष् in others, so the tool compares the letter shapes inside the PDF.
- Preview on the Mac ignored our repaired text at first, because the invisible font had no depth below the line.
- OCR finds about as many words (109 of 110). We compared whole pages: they agreed on 1,893 Hindi words. Where they differed, our text was right 22 times and OCR 13.

**What it can't do**

It can't repair scans or old fonts with a different layout, such as Chanakya. Repairing a signed PDF breaks its signature, so it asks first. The test words and the comparison were judged by an AI from the page pictures, not by a Hindi speaker. Nobody outside the project has used it yet.

**AI use**

Claude and Codex wrote most of the code, tests and text under the entrant's direction. No AI model runs inside the tool. The voice in the video is synthetic. All code was written during the hackathon.

**Technologies:** Python, FastAPI, pikepdf, PDFium, fontTools, NumPy, HTML, CSS, JavaScript, Docker

**Links:** code https://github.com/anishmanchanda/hack-zero-results · live demo https://zero-results.onrender.com · video https://youtu.be/438A0sIGar4
