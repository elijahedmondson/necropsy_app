# Collection protocol — for review before data collection starts

Everything the application does at the bench comes from `app/protocol.py`,
which I built from the 2016 GRSD SOP and Attachment B of 80JSC026Q0003. It is
plain data, so anything here can be changed without touching application logic.

Changes to the first three sections are cheap now and expensive once necropsies
begin, because they alter what gets recorded per animal.

---

## 1. The sample list conflates collection with embedding

**This is the one I most need you to settle.** Writing the list out in full
made a problem visible that I had not seen while building it.

The current list generates roughly **14 FFPE cassettes for a baseline mouse**.
The SOP budgets **three per mouse on average**. Those cannot both be right, and
I think I have modelled two different things as one.

Reading the 2016 SOP again, it describes two separate stages:

- **Day 1, collection.** Organs go into *"a small container with formalin"* —
  one container per mouse, labelled with the mouse number. Only the mandibular
  and sublingual chain plus the left mammary gland go into an actual cassette
  at this stage.
- **Day 3, trimming.** *"Trim any abnormalities seen at necropsy into
  cassette(s)"* and submit to VTH. Brain sections go into a cassette but are
  explicitly **not** submitted unless there is a lesion.

So in the old study, most tissue sat in formalin and only lesions were embedded.
That is where the three-cassette average comes from.

The new scope changes this. Attachment B requires, for **every** mouse:

> block 1 — colon, heart, kidney, liver; block 2 — coronal head sections to
> include Harderian glands, eye, hippocampus, and cerebellum; block 3 — lung,
> thyroid, and ovary

Three standard blocks per mouse, plus extra blocks for masses. That matches the
three-cassette budget exactly.

**What I think the model should be, for you to confirm or correct:**

| Stage | What it is | How many |
|---|---|---|
| Collection | Tissues into a labelled formalin container per mouse | 1–2 containers |
| Standard blocks | BTSC blocks 1, 2, 3 — embedded for every mouse | 3 cassettes |
| Lesion blocks | Masses and abnormalities, with adjacent normal tissue | as needed |
| Frozen / RNAlater | Satellite set, and tumour aliquots when material allows | per protocol |

If that is right, the bench checklist should list **tissues collected into
formalin** — which is a short list the prosector ticks — and **blocks** should
be a separate step at trimming, which the application already models
separately under Histopathology. At the moment the bench list presents every
tissue as its own cassette, which would have the technicians labelling
fourteen cassettes per mouse.

Tell me which way to take it and I will restructure the list.

---

## 2. Tissues that currently appear twice

Consequences of the same confusion. Each of these is one piece of tissue
appearing as two checklist items:

| Tissue | Appears as | |
|---|---|---|
| Head and brain | "Head / skull with brain" (Formical) | and "Block 2 — coronal head sections" |
| Heart | inside "Pluck" | and inside "Block 1" |
| Lung, thyroid | inside "Pluck" | and inside "Block 3" |
| Colon | inside "Gastrointestinal tract" | and inside "Block 1" |
| Kidney | "Kidney with adrenal, left/right" | and inside "Block 1" |
| Liver | "Liver (median lobe with gallbladder, plus lateral lobe)" | and inside "Block 1" |
| Ovary / testis | inside "Reproductive tract" | and inside "Block 3" |

These resolve themselves once collection and embedding are separated.

---

## 3. Spleen is not in any BTSC block

Attachment B's three blocks are colon/heart/kidney/liver, head sections, and
lung/thyroid/gonad. **No spleen, no lymph node, no thymus.**

For a study whose primary endpoints include leukemia and lymphoma-free
survival, and where the SOP singles out splenomegaly and thymic masses as the
lymphoma cue, that looks like an omission in the contract rather than an
intention.

The application currently collects spleen separately, into local
histopathology rather than BTSC. Worth raising with the Space Radiation
Element — if lymphoid tissue should be in the BTSC set, better to know before
3,500 mice have been processed without it.

---

## 4. The male gonad

Attachment B names the ovary in both the frozen (left) and fixed (right)
satellite lists and names no male gonad. The application substitutes the
**testis** for males.

That seemed clearly right, but it is my reading rather than something the
contract says. Confirm with the SRE before the first male satellite necropsy.

---

## 5. Smaller decisions I made, each easy to change

**Satellite selection.** Attachment B asks for ten mice per group *"that
survive to 800 days of age"*. Survivors are not knowable in advance, so
automatic assignment picks the oldest living animals in each group and sex, and
the selection can be revised as the study runs. An alternative is to flag more
than ten per group and let attrition sort it out.

**What counts as a tumour-free survival event.** A tumour is observed only at
necropsy, so there is no onset time. Time is age at death; the event is
presence of that tumour class at necropsy. Metastases are excluded from
incidence so one tumour that spread is not counted twice. This matches the
earlier GRSD study.

**Round cell tumours in the leukemia/lymphoma curve.** Histiocytic sarcoma and
mast cell tumours are classed as *round cell* rather than *leukemia/lymphoma*,
but the survival export counts both toward the leukemia/lymphoma-free curve.
Say if you would rather they sat with solid tumours or in a third category.

**Cassette labelling.** Front and right side: mouse number and cassette number
(`193-1`, `193-2`). Left side: study and date. Straight from the SOP.

**Gross findings capture** organ, finding, three dimensions, count, colour,
consistency, description, suspected-neoplasm and photographed flags. If that is
too much to type with a mouse open, I can reduce it to organ, finding, greatest
dimension and description, with the rest optional.

**Body condition** is scored 1–5 with the standard descriptions. **Autolysis**
is none / mild / moderate / marked.

---

## 6. The diagnosis vocabulary

168 seeded terms from INHAND and the STP consensus, weighted toward neoplasms
of irradiated outbred mice: Harderian gland adenoma and adenocarcinoma, the
lymphoma subtypes, myeloid leukemia, hepatocellular and lung tumours, ovarian
granulosa cell and tubulostromal tumours, pituitary adenoma, osteosarcoma.

It is editable in the application and free text is always accepted, so nothing
is blocked by a missing term. But the `tumour class` on each term decides which
survival curve it feeds, so the classifications are worth a read:

- **solid** → solid-tumour-free survival
- **leukemia/lymphoma** → leukemia and lymphoma-free survival
- **round cell** → currently also counted in the leukemia/lymphoma curve

**Histopathology → Vocabulary** lists all 168 with their classes.

---

## 7. What I have not built

- **Cataract scoring.** The Edmondson 2020 data file includes it, and the scope
  mentions phenotypic data on cataract development. There is a `Cataract` term
  in the vocabulary but no scoring workflow. Say if you want a graded slit-lamp
  score captured per animal over time.
- **Neurobehavioural testing.** The scope defers CNS work to visiting
  investigators under the hoteling arrangement. Nothing is modelled.
- **Body weights over time as a curve.** Weights are recorded per observation
  but there is no weight-trajectory view.
- **The CSU low dose rate cohort.** Group definitions exist (`LDR-γ-150`,
  `LDR-n-45`, `CSU-CTRL-SH`, `CSU-CTRL-VIV`, `GCR-45-FX`) but no animals. They
  import into a second cohort whenever those animals exist.

---

## How to mark this up

Reply with whatever you want changed — section numbers are enough. Section 1 is
the one that needs a decision before anything else; the rest can follow.
