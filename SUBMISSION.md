**Name:** Can people find your PDFs?

**Tagline:** It finds the words you can see in a PDF and search can't.

**Track:** Community and Social Good

## The problem

The Government of India publishes a yearly plan for using Hindi in its official work. The 2026-27 plan has 58 pages. Search it for हिंदी, the word "Hindi", and you get 0 results. The word is printed on the cover.

The page looks right, but the file underneath holds the wrong letters. Search uses those letters, and so do copy and paste and screen readers. The office that published it sees a normal page, so it has no reason to check.

## How common it is

We checked 85 public Hindi PDFs from ten government sites, chosen by rules we wrote first. In 82 of them, search missed words you can plainly see. We compared one example word from each of the 82 with its page, and all 82 were there. Then we searched for those words in three PDF readers, and each found none. This is a small sample from ten sites, not a national rate.

## What it does

Drop in your PDFs. The tool reads words from the picture of each page, then searches the file for them. For each file that fails, it shows one word you can see and search can't find, so anyone can check the claim in seconds. It runs in your browser and your files stay on your computer.

A second tool repairs files. In that 58-page plan, search went from 0 results for हिंदी to 163. In ten other test files, search went from finding 619 of 1,667 words to 1,619, and no pixel on any page changed in our comparison. We compared 100 random corrections with the page, and 99 were right.

## How it differs

We gave nine failing files, picked by hand, to IndicPDF's free analyser. It called all nine "Unicode, text layer present". A tool on Apify also compares pages with their text, but its page doesn't mention Hindi or repair.

## The business

Checking is free. The first buyer is a company that builds a department's website and is preparing it for certification against the government's website rules, which ask for OCR on scanned PDFs. We'd test ₹5,000 for a report on every PDF on one site, then ₹999 a month to watch for new ones. We have no customers and haven't yet asked a web company if it would pay. The one-page brief has the costs and the plan for the next three months.

## What went wrong

Our first repair for wrong letters failed its own test: 18 of 60 words. We rebuilt it and tested again on files it hadn't seen. Our browser version also called two good files broken, because it used only one PDF reader. Now a file fails only if two readers can't find the word.

## Tools and AI

Python, Tesseract and tesseract.js, PDFium, pdf.js, pikepdf, Poppler, FastAPI and GitHub Pages. The tool calls no AI service. Claude (Anthropic) planned the project, ran the tests, compared the words with the page pictures and wrote the text. Codex (OpenAI) wrote most of the code. The voice in the video is synthetic (Kokoro).

## Work from before this event

The repair for old fonts was built on 30 and 31 December 2026 and entered in HackMAS 2026 as Zero Results. The checker, the browser version, the 85-file test, the repairs for wrong letters and scans, and the business brief were made for VentureForge.

## Team

Anish Manchanda, working alone, entered the project, directed the work and is responsible for it.
