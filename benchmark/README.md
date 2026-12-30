# Benchmark

`bench.py` scores the four word lists in `words/`. `versus.py` makes and scores the blind word check against OCR. Its answers are in `word-check-key.json` and `word-check-judged.txt`.

The PDFs aren't included. Download them from the links in `../SOURCES.md` into `test-pdfs/` (test 1), `holdout/` (tests 2 and 3) and `fourth/` (test 4), named as in the word lists. Five links are withheld because those pages list private people, so the scores for those five files can't be reproduced from this repository alone. Repair each into `out/`, `out-unseen/`, `out-third/` or `out-fourth/` under its short name, for example `out-fourth/crpf.pdf`. Then run `python3 bench.py --fourth`. You need Poppler, and Tesseract with Hindi data in `tessdata/`.
