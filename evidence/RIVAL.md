# IndicPDF's free analyser on the same files (31 December 2026)

Ten public files, uploaded one at a time to https://www.indicpdf.in/analyse with the language left on "Auto detect".
The files were chosen by hand to cover five offices, not at random. Nine have text that search can't match; one is fine.
All ten got the same headline: "Unicode, text layer present", "No legacy font found".

| File | Our check: words found | Our verdict | What IndicPDF added |
|---|---|---|---|
| Official language yearly plan, 58 pages | हिंदी: 0 matches in three readers | broken | "pages 28–29 are image-only"; spelling "Not checked" |
| UPSC exam calendar | 20 of 56 | broken, wrong letters | 0 invalid sequences |
| RBI press release | 54 of 122 | broken, wrong letters | 0 invalid sequences |
| CBSE notice on two exams | 60 of 112 | partly broken, wrong letters | 0 invalid sequences |
| SSC answer key notice | 51 of 131 | broken, wrong letters | 0 invalid sequences |
| Official language circular | 68 of 183 | broken, wrong letters | 0 invalid sequences |
| RBI exam guide | 193 of 425 | broken, wrong letters | 1 invalid sequence (one word) |
| Uttar Pradesh press note | 0 of 187 | broken, old font | "Latin 100%", 0 invalid sequences |
| CBSE advisory | 89 of 148 | partly broken, wrong letters | 0 invalid sequences |
| SSC notice | 10 of 10 | fine | 0 invalid sequences |

What this shows: on these nine files, that analyser didn't tell the user that search fails.
What it doesn't show: how often this happens in general, or how good its paid conversion and OCR are. We didn't test those.
The invalid-sequence line describes the text its Word converter produces, not the PDF's own text.
