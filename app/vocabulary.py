"""Seed diagnosis vocabulary.

Terms follow the INHAND / Society of Toxicologic Pathology nomenclature for
mouse lesions (www.toxpath.org/inhand.asp), weighted toward the neoplasms
that appear in irradiated outbred mice. The list is a starting point, not a
constraint: the vocabulary is editable in the application, and every
histopathology finding also accepts free text so a pathologist is never
blocked by a missing term.

Tuple layout:
    (term, organ system, organ, category, malignancy, tumor class)

``tumor_class`` drives the tumor-free survival analyses required by the scope
of work. "leukemia/lymphoma" feeds the leukemia/lymphoma-free survival curve;
"solid" feeds the solid-tumor-free curve.
"""
from __future__ import annotations

Term = tuple[str, str, str, str, str, str]

NEO = "neoplastic"
NON = "non-neoplastic"
BEN = "benign"
MAL = "malignant"
UNC = "uncertain"
NA = "not applicable"
SOLID = "solid"
ROUND = "round cell"
LEUK = "leukemia/lymphoma"


SEED_DIAGNOSES: list[Term] = [
    # ---- Hematopoietic and lymphoid -----------------------------------
    ("Lymphoma, lymphoblastic", "Hematopoietic and lymphoid", "Thymus", NEO, MAL, LEUK),
    ("Lymphoma, follicular", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, LEUK),
    ("Lymphoma, diffuse large B-cell", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, LEUK),
    ("Lymphoma, marginal zone", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, LEUK),
    ("Lymphoma, T-cell", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, LEUK),
    ("Lymphoma, B-cell", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, LEUK),
    ("Lymphoma, histiocytic sarcoma type", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, ROUND),
    ("Histiocytic sarcoma", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, ROUND),
    ("Myeloid leukemia", "Hematopoietic and lymphoid", "Bone marrow", NEO, MAL, LEUK),
    ("Granulocytic leukemia", "Hematopoietic and lymphoid", "Bone marrow", NEO, MAL, LEUK),
    ("Erythroid leukemia", "Hematopoietic and lymphoid", "Bone marrow", NEO, MAL, LEUK),
    ("Mast cell tumor", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, ROUND),
    ("Plasma cell tumor", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, ROUND),
    ("Hemangioma", "Hematopoietic and lymphoid", "Spleen", NEO, BEN, SOLID),
    ("Hemangiosarcoma", "Hematopoietic and lymphoid", "Spleen", NEO, MAL, SOLID),
    ("Extramedullary hematopoiesis", "Hematopoietic and lymphoid", "Spleen", NON, NA, NA),
    ("Lymphoid hyperplasia", "Hematopoietic and lymphoid", "Spleen", NON, NA, NA),
    ("Lymphoid atrophy", "Hematopoietic and lymphoid", "Thymus", NON, NA, NA),
    ("Amyloidosis", "Hematopoietic and lymphoid", "Spleen", NON, NA, NA),
    ("Myelofibrosis", "Hematopoietic and lymphoid", "Bone marrow", NON, NA, NA),

    # ---- Special senses: Harderian gland ------------------------------
    ("Adenoma", "Special senses", "Harderian gland", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Special senses", "Harderian gland", NEO, MAL, SOLID),
    ("Hyperplasia", "Special senses", "Harderian gland", NON, NA, NA),
    ("Cataract", "Special senses", "Eye", NON, NA, NA),
    ("Retinal atrophy", "Special senses", "Eye", NON, NA, NA),
    ("Phthisis bulbi", "Special senses", "Eye", NON, NA, NA),
    ("Corneal mineralization", "Special senses", "Eye", NON, NA, NA),
    ("Otitis media", "Special senses", "Ear and ear canal", NON, NA, NA),

    # ---- Respiratory ---------------------------------------------------
    ("Bronchioloalveolar adenoma", "Respiratory", "Lung", NEO, BEN, SOLID),
    ("Bronchioloalveolar carcinoma", "Respiratory", "Lung", NEO, MAL, SOLID),
    ("Adenocarcinoma", "Respiratory", "Lung", NEO, MAL, SOLID),
    ("Metastatic neoplasm", "Respiratory", "Lung", NEO, MAL, SOLID),
    ("Alveolar histiocytosis", "Respiratory", "Lung", NON, NA, NA),
    ("Interstitial fibrosis", "Respiratory", "Lung", NON, NA, NA),
    ("Perivascular inflammation", "Respiratory", "Lung", NON, NA, NA),
    ("Pneumonia", "Respiratory", "Lung", NON, NA, NA),

    # ---- Digestive: liver ----------------------------------------------
    ("Hepatocellular adenoma", "Digestive", "Liver", NEO, BEN, SOLID),
    ("Hepatocellular carcinoma", "Digestive", "Liver", NEO, MAL, SOLID),
    ("Hepatoblastoma", "Digestive", "Liver", NEO, MAL, SOLID),
    ("Cholangioma", "Digestive", "Liver", NEO, BEN, SOLID),
    ("Cholangiocarcinoma", "Digestive", "Liver", NEO, MAL, SOLID),
    ("Hemangiosarcoma", "Digestive", "Liver", NEO, MAL, SOLID),
    ("Eosinophilic focus of cellular alteration", "Digestive", "Liver", NON, NA, NA),
    ("Basophilic focus of cellular alteration", "Digestive", "Liver", NON, NA, NA),
    ("Clear cell focus of cellular alteration", "Digestive", "Liver", NON, NA, NA),
    ("Hepatocellular hypertrophy", "Digestive", "Liver", NON, NA, NA),
    ("Hepatocellular necrosis", "Digestive", "Liver", NON, NA, NA),
    ("Biliary hyperplasia", "Digestive", "Liver", NON, NA, NA),
    ("Hematopoiesis", "Digestive", "Liver", NON, NA, NA),

    # ---- Digestive: gastrointestinal -----------------------------------
    ("Squamous cell papilloma", "Digestive", "Stomach (glandular and squamous)", NEO, BEN, SOLID),
    ("Squamous cell carcinoma", "Digestive", "Stomach (glandular and squamous)", NEO, MAL, SOLID),
    ("Adenoma", "Digestive", "Small intestine", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Digestive", "Small intestine", NEO, MAL, SOLID),
    ("Adenoma", "Digestive", "Colon", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Digestive", "Colon", NEO, MAL, SOLID),
    ("Gastrointestinal stromal tumor", "Digestive", "Small intestine", NEO, MAL, SOLID),
    ("Acinar cell adenoma", "Digestive", "Pancreas", NEO, BEN, SOLID),
    ("Acinar cell carcinoma", "Digestive", "Pancreas", NEO, MAL, SOLID),
    ("Islet cell adenoma", "Digestive", "Pancreas", NEO, BEN, SOLID),
    ("Inflammation", "Digestive", "Colon", NON, NA, NA),
    ("Ulceration", "Digestive", "Stomach (glandular and squamous)", NON, NA, NA),

    # ---- Urinary --------------------------------------------------------
    ("Renal tubule adenoma", "Urinary", "Kidney", NEO, BEN, SOLID),
    ("Renal tubule carcinoma", "Urinary", "Kidney", NEO, MAL, SOLID),
    ("Nephroblastoma", "Urinary", "Kidney", NEO, MAL, SOLID),
    ("Lipoma", "Urinary", "Kidney", NEO, BEN, SOLID),
    ("Transitional cell papilloma", "Urinary", "Urinary bladder", NEO, BEN, SOLID),
    ("Transitional cell carcinoma", "Urinary", "Urinary bladder", NEO, MAL, SOLID),
    ("Chronic progressive nephropathy", "Urinary", "Kidney", NON, NA, NA),
    ("Tubular degeneration", "Urinary", "Kidney", NON, NA, NA),
    ("Glomerulonephropathy", "Urinary", "Kidney", NON, NA, NA),
    ("Nephrocalcinosis", "Urinary", "Kidney", NON, NA, NA),
    ("Hydronephrosis", "Urinary", "Kidney", NON, NA, NA),

    # ---- Reproductive: female -------------------------------------------
    ("Granulosa cell tumor", "Reproductive", "Ovary", NEO, MAL, SOLID),
    ("Tubulostromal adenoma", "Reproductive", "Ovary", NEO, BEN, SOLID),
    ("Tubulostromal carcinoma", "Reproductive", "Ovary", NEO, MAL, SOLID),
    ("Luteoma", "Reproductive", "Ovary", NEO, BEN, SOLID),
    ("Teratoma", "Reproductive", "Ovary", NEO, BEN, SOLID),
    ("Cystadenoma", "Reproductive", "Ovary", NEO, BEN, SOLID),
    ("Ovarian atrophy", "Reproductive", "Ovary", NON, NA, NA),
    ("Ovarian cyst", "Reproductive", "Ovary", NON, NA, NA),
    ("Endometrial stromal polyp", "Reproductive", "Uterus", NEO, BEN, SOLID),
    ("Endometrial stromal sarcoma", "Reproductive", "Uterus", NEO, MAL, SOLID),
    ("Endometrial adenocarcinoma", "Reproductive", "Uterus", NEO, MAL, SOLID),
    ("Leiomyoma", "Reproductive", "Uterus", NEO, BEN, SOLID),
    ("Leiomyosarcoma", "Reproductive", "Uterus", NEO, MAL, SOLID),
    ("Hemangioma", "Reproductive", "Uterus", NEO, BEN, SOLID),
    ("Cystic endometrial hyperplasia", "Reproductive", "Uterus", NON, NA, NA),
    ("Hydrometra", "Reproductive", "Uterus", NON, NA, NA),

    # ---- Reproductive: male ---------------------------------------------
    ("Interstitial cell tumor", "Reproductive", "Testis", NEO, BEN, SOLID),
    ("Seminoma", "Reproductive", "Testis", NEO, MAL, SOLID),
    ("Teratoma", "Reproductive", "Testis", NEO, BEN, SOLID),
    ("Seminiferous tubule degeneration", "Reproductive", "Testis", NON, NA, NA),
    ("Atrophy", "Reproductive", "Testis", NON, NA, NA),
    ("Adenoma", "Reproductive", "Seminal vesicle", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Reproductive", "Prostate", NEO, MAL, SOLID),
    ("Hyperplasia", "Reproductive", "Prostate", NON, NA, NA),
    ("Inflammation", "Reproductive", "Prostate", NON, NA, NA),

    # ---- Integument and mammary ------------------------------------------
    ("Adenoma", "Integument", "Mammary gland", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Integument", "Mammary gland", NEO, MAL, SOLID),
    ("Adenoacanthoma", "Integument", "Mammary gland", NEO, MAL, SOLID),
    ("Fibroadenoma", "Integument", "Mammary gland", NEO, BEN, SOLID),
    ("Hyperplasia", "Integument", "Mammary gland", NON, NA, NA),
    ("Squamous cell papilloma", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Squamous cell carcinoma", "Integument", "Skin and subcutis", NEO, MAL, SOLID),
    ("Basal cell tumor", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Trichoepithelioma", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Keratoacanthoma", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Fibroma", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Fibrosarcoma", "Integument", "Skin and subcutis", NEO, MAL, SOLID),
    ("Melanoma", "Integument", "Skin and subcutis", NEO, MAL, SOLID),
    ("Hemangioma", "Integument", "Skin and subcutis", NEO, BEN, SOLID),
    ("Hemangiosarcoma", "Integument", "Skin and subcutis", NEO, MAL, SOLID),
    ("Adenoma", "Integument", "Preputial / clitoral gland", NEO, BEN, SOLID),
    ("Adenocarcinoma", "Integument", "Preputial / clitoral gland", NEO, MAL, SOLID),
    ("Dermatitis", "Integument", "Skin and subcutis", NON, NA, NA),
    ("Ulceration", "Integument", "Skin and subcutis", NON, NA, NA),

    # ---- Endocrine ---------------------------------------------------------
    ("Follicular cell adenoma", "Endocrine", "Thyroid", NEO, BEN, SOLID),
    ("Follicular cell carcinoma", "Endocrine", "Thyroid", NEO, MAL, SOLID),
    ("C-cell adenoma", "Endocrine", "Thyroid", NEO, BEN, SOLID),
    ("C-cell carcinoma", "Endocrine", "Thyroid", NEO, MAL, SOLID),
    ("Follicular cell hyperplasia", "Endocrine", "Thyroid", NON, NA, NA),
    ("Cortical adenoma", "Endocrine", "Adrenal", NEO, BEN, SOLID),
    ("Cortical carcinoma", "Endocrine", "Adrenal", NEO, MAL, SOLID),
    ("Pheochromocytoma", "Endocrine", "Adrenal", NEO, BEN, SOLID),
    ("Malignant pheochromocytoma", "Endocrine", "Adrenal", NEO, MAL, SOLID),
    ("Subcapsular cell hyperplasia", "Endocrine", "Adrenal", NON, NA, NA),
    ("Pars distalis adenoma", "Endocrine", "Pituitary", NEO, BEN, SOLID),
    ("Pars distalis carcinoma", "Endocrine", "Pituitary", NEO, MAL, SOLID),
    ("Pars intermedia adenoma", "Endocrine", "Pituitary", NEO, BEN, SOLID),

    # ---- Musculoskeletal -----------------------------------------------------
    ("Osteosarcoma", "Musculoskeletal", "Vertebrae / spine", NEO, MAL, SOLID),
    ("Osteosarcoma", "Musculoskeletal", "Hindlimb and joints", NEO, MAL, SOLID),
    ("Osteoma", "Musculoskeletal", "Hindlimb and joints", NEO, BEN, SOLID),
    ("Chondrosarcoma", "Musculoskeletal", "Hindlimb and joints", NEO, MAL, SOLID),
    ("Rhabdomyosarcoma", "Musculoskeletal", "Skeletal muscle", NEO, MAL, SOLID),
    ("Fibrosarcoma", "Musculoskeletal", "Skeletal muscle", NEO, MAL, SOLID),
    ("Degeneration", "Musculoskeletal", "Skeletal muscle", NON, NA, NA),

    # ---- Cardiovascular --------------------------------------------------------
    ("Hemangioma", "Cardiovascular", "Heart", NEO, BEN, SOLID),
    ("Hemangiosarcoma", "Cardiovascular", "Heart", NEO, MAL, SOLID),
    ("Schwannoma", "Cardiovascular", "Heart", NEO, MAL, SOLID),
    ("Myocardial degeneration", "Cardiovascular", "Heart", NON, NA, NA),
    ("Myocardial fibrosis", "Cardiovascular", "Heart", NON, NA, NA),
    ("Cardiomyocyte hypertrophy", "Cardiovascular", "Heart", NON, NA, NA),
    ("Perivascular fibrosis", "Cardiovascular", "Heart", NON, NA, NA),
    ("Valvular endocardiosis", "Cardiovascular", "Heart", NON, NA, NA),
    ("Arteritis", "Cardiovascular", "Great vessels", NON, NA, NA),

    # ---- Nervous -----------------------------------------------------------------
    ("Astrocytoma", "Nervous", "Brain", NEO, MAL, SOLID),
    ("Oligodendroglioma", "Nervous", "Brain", NEO, MAL, SOLID),
    ("Meningioma", "Nervous", "Brain", NEO, BEN, SOLID),
    ("Ependymoma", "Nervous", "Brain", NEO, MAL, SOLID),
    ("Choroid plexus tumor", "Nervous", "Brain", NEO, BEN, SOLID),
    ("Malignant peripheral nerve sheath tumor", "Nervous", "Peripheral nerve", NEO, MAL, SOLID),
    ("Hydrocephalus", "Nervous", "Brain", NON, NA, NA),
    ("Gliosis", "Nervous", "Brain", NON, NA, NA),
    ("Mineralization", "Nervous", "Brain", NON, NA, NA),

    # ---- General / multi-organ ---------------------------------------------------
    ("No significant lesion", "", "", NON, NA, NA),
    ("Autolysis, not diagnostic", "", "", NON, NA, NA),
    ("Metastatic neoplasm", "", "", NEO, MAL, SOLID),
    ("Neoplasm, undifferentiated", "", "", NEO, MAL, SOLID),
    ("Sarcoma, not otherwise specified", "", "", NEO, MAL, SOLID),
    ("Carcinoma, not otherwise specified", "", "", NEO, MAL, SOLID),
    ("Inflammation", "", "", NON, NA, NA),
    ("Necrosis", "", "", NON, NA, NA),
    ("Hyperplasia", "", "", NON, NA, NA),
    ("Atrophy", "", "", NON, NA, NA),
    ("Hemorrhage", "", "", NON, NA, NA),
    ("Fibrosis", "", "", NON, NA, NA),
    ("Mineralization", "", "", NON, NA, NA),
    ("Amyloidosis", "", "", NON, NA, NA),
]


def seed_count() -> int:
    return len(SEED_DIAGNOSES)
