# Case documents (not included)

Place the five PDFs of the case here. They are the assignment author's material, so they are not part of the
repository (`data/**/*.pdf` is git-ignored).

Expected files (the application classifies documents by content, so names do not matter for the CLI and the UI;
the PDF-based tests look for these names and are skipped if they are missing):

- `01_Prior_Auth_Request_Form.pdf`
- `02_Clinical_Notes_H_and_P.pdf`
- `03_CT_Chest_Report.pdf`
- `04_Laboratory_Results.pdf`
- `05_Pulmonary_Function_Tests.pdf`

Then run `python -m pa_review data/case_PA-2025-847291`; the expected result is `APPROVE`.
