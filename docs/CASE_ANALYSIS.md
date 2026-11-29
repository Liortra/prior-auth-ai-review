# Case analysis – PA-2025-847291 (ground truth for tests)

Manual review of the five sample documents in `data/case_PA-2025-847291/`.
The integration test asserts these values.

## Documents and doc_type

| File | doc_type |
|---|---|
| 01_Prior_Auth_Request_Form.pdf | prior_auth_form |
| 02_Clinical_Notes_H_and_P.pdf | clinical_notes |
| 03_CT_Chest_Report.pdf | ct_report |
| 04_Laboratory_Results.pdf | lab_results |
| 05_Pulmonary_Function_Tests.pdf | pft |

No PET-CT report is attached (SUVmax appears only in the form and the clinical notes).

## Expected extracted values

| Field | Value | Source(s) |
|---|---|---|
| case_id | PA-2025-847291 | form ("Tracking #") |
| patient_name | Margaret A. Johnson | all ("JOHNSON, MARGARET A.") |
| date_of_birth | 1952-03-15 | all |
| mrn | 847291 | notes, CT, lab, PFT (not on form) |
| requesting_provider | David Chen, MD | form, notes |
| procedure | Robotic-Assisted Transbronchial Lung Biopsy | form |
| cpt_codes | 31629, 31632, 77012 | form |
| icd10_codes | R91.1, F17.211, J44.9, Z77.22 | form |
| requested_date | 2025-12-10 | form ("Requested DOS: December 10, 2025") |
| facility | UC Davis Medical Center, Sacramento, CA | form |
| nodule_location | right upper lobe, posterior segment | CT, notes, form ("segment 2") |
| nodule_size | 18 x 15 mm | CT (form/notes say "18mm") |
| nodule_max_diameter_mm | 18 | all |
| nodule_characteristics | part-solid, spiculated margins, 12 mm solid component | CT, notes |
| lung_rads | 4B | CT, notes, form |
| suv_max | 4.2 | notes, form |
| malignancy_risk | Brock 68%, Mayo 71% (max 71) | form; notes has Brock 68% |
| fev1_percent | 62 (pre-BD) | PFT, notes, form |
| dlco_percent | 58 | PFT, notes |
| PT / INR / PTT | 12.1 s / 1.0 / 28.4 s | lab |
| platelets_k | 245 | lab |
| coagulation | Normal ("No evidence of coagulopathy") | lab, notes ("PT/INR normal") |
| tissue_sampling_recommended | True | CT ("tissue sampling recommended"), notes ("tissue diagnosis is warranted"), form ("tissue diagnosis is required") |
| procedure_rationale | Peripheral RUL lesion not accessible by conventional bronchoscopy; robotic approach lowers pneumothorax risk vs CT-guided transthoracic biopsy given COPD (FEV1 62%) | form, notes |
| pending_items | EKG | notes ("EKG - to be obtained") |

## Expected criteria
| Criterion | Status |
|---|---|
| SUSPICIOUS_NODULE | PASS (Lung-RADS 4B, risk 71%) |
| TISSUE_SAMPLING_RECOMMENDED | PASS |
| PROCEDURE_MATCHES_FINDINGS | PASS |
| NO_CONTRAINDICATION | PASS (INR 1.0, PLT 245, PTT 28.4, FEV1 62%) |

## Expected flags (none material)
| Code | Severity | Why |
|---|---|---|
| PET_REPORT_MISSING | minor | SUVmax cited, no PET report in the package (form checkbox lists it) |
| CPT_ADDITIONAL_LOBE_UNSUPPORTED | minor | 31632 = "each additional lobe", but the suspicious target is in the RUL only (the 4 mm LLL nodule is "likely benign") |
| CPT_NAVIGATION_CODE_MISSING | minor | robotic navigational bronchoscopy usually billed with +31627 |
| AGE_INCONSISTENT | minor | form, notes and CT history say 72; DOB 1952-03-15 → 73 on each document date (PFT correctly says 73) |
| PENDING_PREPROCEDURE_ITEMS | info | EKG not yet obtained |

Also noted, not implemented as a flag: the form says the nodule was first seen
on a chest X-ray on 10/01/2025; the CT and notes describe discovery on the
annual low-dose screening CT on 10/15/2025.

## Expected decision
`APPROVE` – all four criteria pass, no material flags.
