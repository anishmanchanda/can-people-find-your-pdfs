# Disclosures

**When.** All project code was written after the official start (30 December 2026, 18:00 IST). The first file is from 18:04, and the history of this repository shows the order. No code from earlier projects was used.

**AI use.** Claude (Anthropic) chose the approach, set the pass marks, read the test words from the page pictures, wrote the scoring scripts, tested the tool and wrote the text. Codex (OpenAI) wrote most of the code in this repository from Claude's written briefs. Anish Manchanda entered the project, directed the work and is responsible for it. The voice in the video is synthetic (Kokoro).

**No AI model runs in the product.** It is ordinary code with a table of letter codes.

**Tests.** The scoring scripts and word lists were kept apart from the code that Codex could change. After a test had been used to fix the tool, its files no longer counted as unseen, and a new set was used. The words were read by an AI, not by a Hindi speaker.

**Outside users.** Nobody outside the project has tried it yet.

**Libraries.** pikepdf (MPL 2.0), pypdfium2 (Apache 2.0 or BSD 3-Clause) with PDFium, fontTools (MIT), NumPy (BSD), Pillow (HPND), FastAPI (MIT), Uvicorn (BSD), pytest (MIT). Poppler and Tesseract with its Hindi data were used only for testing.

**Data.** Public PDFs, linked in SOURCES.md and not redistributed, except two pages of the Delhi Gazette used as the sample.
