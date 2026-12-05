# Annotation policy proposal (draft v0.1, not approved)

**Status:** this is a proposal for the project owner's review. Nothing here has been applied to any label file. Items marked **[DECISION]** have no basis in the dataset documentation or in the observed labelling practice, so they need approval. They are listed again in `PHASE2_DECISIONS_REQUIRED.md`.

## 1. What the dataset itself establishes

- **Documentation.** The data is a Roboflow export, `ying2001/20250731-ppe2286-m0ega`, licensed CC BY 4.0, and probably related to Mendeley dataset `zkzghjvpn2` v6. The project page lists the four class names only. The earlier review (`runs/PPE/quality_review/annotation_proposal_20261119_01/`) found that **no source defines** any of the following:
  - the meaning of each class
  - how far a box should extend
  - how much of an object must be visible
  - whether every visible person must be labelled

  The raw export is not on this machine.
- **Class map:** 0 Helmet, 1 NoHelmet, 2 NoVest, 3 Vest. It is consistent across every YAML and the code.
- **Earlier human decisions:** none exist. Every earlier review note is marked provisional (not human-verified), and the human review sheets are blank.

So this policy is built from **observed labelling practice**, measured read-only on 2,286 train, valid and test images, plus the open questions it leaves.

## 2. Observed labelling practice

| Observation | Evidence | Confidence |
|---|---|---|
| The four classes are **two independent attributes per person**: head status (Helmet / NoHelmet) and torso status (Vest / NoVest) | Head-class boxes are near-square (median h/w 1.18–1.21, median area 0.8–0.9% of the image). Torso-class boxes are taller (median h/w 1.36–1.37, area 2.9–3.8%). | High |
| **Head boxes cover the whole head including the face**, for both Helmet and NoHelmet, not just the helmet | Visual sample of head boxes; 00269 (earlier review) | High |
| **Torso boxes run roughly shoulder to waist or hip.** A minority cover most of the body. | Visual sample of 10 NoVest and 10 Vest crops; whole-body NoVest boxes seen in a torso-only image | Medium; extents vary |
| **NoVest is used on ordinary clothing**: shirts, T-shirts, dark jackets, business suits | Visual sample | High |
| **Vest is used on hi-vis garments**: fluorescent yellow, green or orange vests, mesh vests, and dark or red vests with retroreflective strips | Visual sample | High |
| **Every person is labelled regardless of role.** Officials in suits get NoHelmet / NoVest. | e.g. 02707 and many official-visit photos | Medium |
| **Annotation scope differs per image.** 39% of all images carry only head labels, 21% only torso labels, and 40% both (test-clean: 145 head-only, 73 torso-only, 116 both). Head-only images visibly contain torsos (often with vests), and torso-only images visibly contain helmets. | Statistics over all splits; contact sheets of 15 head-only and 10 torso-only test images | High |
| **Source families differ.** `reflectivevest*` images carry only Vest labels; numeric-named and `helmet_jacket*` images mix all three scopes. | Statistics per filename family | High |
| **Even within the scope an image uses, some people are unlabelled** (e.g. 00239: 4 visible people, 1 head label; 00791). | Contact sheets | Medium; prevalence unknown |

**Consequence.** Many "missing" labels are probably **scope gaps**: the image was annotated for only one attribute. That is different from an annotator overlooking a person, and the review must record the two separately. In test-clean, 102 of the 166 background-type NoVest false positives at conf > 0.25 are in head-only images.

## 3. Core principle: confirmed absence is not the same as insufficient evidence

A violation class (NoHelmet, NoVest) requires **positive visual evidence that the PPE is absent**: the part of the body where the PPE would be is visible enough to see that it is not there. When that region cannot be seen, the correct outcome is **no label**, recorded in the review as `uncertain` with `insufficient_evidence = yes`. It is never a violation label.

Positive PPE classes (Helmet, Vest) need only enough visibility to recognise the PPE. Seeing part of a helmet or vest is enough.

This asymmetry matches the project's runtime rule: MISSING only on explicit NoHelmet / NoVest evidence, otherwise UNKNOWN.

## 4. Class definitions

### Helmet (0)
- **Label when:** an industrial safety helmet (hard hat) is **worn on the head** and is recognisable. Partial visibility is enough, including from behind or the side.
- **Box (observed):** the whole visible head including the helmet and face. Proposed: visible extent only **[DECISION D5]**.
- **Do not label:** helmets held in the hand, hung up, lying on a table or worn by mannequins and posters. The head of the person is then judged on its own.
- **Other helmets** (bicycle, motorcycle, sports) **[DECISION D2]**. Proposed default: `uncertain`, with the case tag `non_hard_hat_helmet`.

### NoHelmet (1)
- **Label when:** the **top of the head is visible** and clearly has no hard hat: bare head, with hair or scalp visible.
- **Caps, hats, hoods, headscarves, turbans and beanies** **[DECISION D2]**. The dataset gives no convention, and Phase 1 found Helmet↔NoHelmet confusions on caps. Proposed default until decided: `uncertain`, with case tag `soft_headwear`. The pilot will measure how often this occurs.
- **Do not label** when the top of the head is hidden (occluded, cut off by the image edge, or too blurred or small to judge): `uncertain` with `insufficient_evidence = yes`.
- **Box:** the same head extent as Helmet.

### Vest (3)
- **Label when:** a high-visibility garment worn on the torso is recognisable from fluorescent fabric and/or retroreflective strips (observed practice). Partial visibility is enough.
- **Hi-vis jackets, coveralls and uniforms with reflective strips that are not vests** **[DECISION D3]**. Observed practice includes dark or red garments with strips labelled Vest, but coveralls specifically were not seen. Proposed default: `uncertain`, with case tag `hivis_non_vest_garment`.
- **Do not label:** a vest that is carried or hung up and not worn.
- **Box (observed):** shoulders to waist or hip of the visible torso.

### NoVest (2)
- **Label when:** **enough of the torso (shoulders and chest at minimum) is visible** to see that no hi-vis garment is worn. Ordinary shirts, suits, jackets and T-shirts were NoVest in observed practice.
- **Brightly coloured ordinary clothing** (orange T-shirt, yellow raincoat) with no reflective strips **[DECISION D3]**. Proposed default: `uncertain`, with case tag `vest_like_clothing`.
- **Do not label** when the torso is mostly hidden (behind objects, held plans, other people, desks or the image edge): `uncertain` with `insufficient_evidence = yes`. This is the A1 / 00016 pattern from the earlier review.
- **Box:** the same torso extent as Vest.

## 5. General rules

| Situation | Proposed rule |
|---|---|
| **Occlusion** | Use the asymmetric rule in §3. Positive classes may be labelled from partial evidence; negative classes need the relevant region visible. Box the visible part. |
| **Image boundary** | The same rule applies to the part inside the frame. The box is clipped to the image. |
| **Small or distant people** | Label only if the decision can be made at **native resolution and 100% zoom**. Otherwise `uncertain` with case tag `too_small`. The box size is recorded automatically, so a minimum size can be set from the pilot data rather than invented. **[DECISION D4]** |
| **Partial visibility of a person** | Head and torso are judged **independently**. A person can have a head label and no torso label, or the reverse. |
| **Several people close together** | One head box and one torso box per person. Boxes may overlap, but **no box may span two people**. If ownership of a garment or helmet cannot be told apart, use `uncertain`. |
| **Back views** | Helmet and Vest are usually recognisable from behind. NoHelmet is decidable from behind when the back and top of the head are visible. NoVest is decidable from behind when the back is visible and shows no hi-vis garment or strips. **[DECISION D6]** confirms. |
| **Who is labelled** | Observed: every real person in the scene, whatever their role. People in posters, screens, reflections and billboards: proposed **not labelled** **[DECISION D7]**. |
| **Augmented images** (flipped, rotated, colour-shifted Roboflow copies) | Label as normal. |
| **Ambiguity** | Never force a label. Use `uncertain`, add a case tag, and write a short note. |

## 6. Annotation scope (the most important open question) [DECISION D1]

Two standards are possible:
- **(A) Exhaustive:** every assessable person gets both a head label and a torso label in every image.
- **(B) Scope as annotated:** each image is judged only for the attributes it already carries (head-only images for heads only, and so on).

**Proposal for the audit:** reviewers record completeness **separately for each attribute and image**: "head labels complete?" and "torso labels complete?", each answered yes / no / not applicable. That way the audit measures both:
1. omissions **inside** an image's scope, which are clear annotation errors under either standard
2. gaps **outside** its scope, which are errors only under standard (A)

Which standard the benchmark should follow (and therefore how evaluation should treat predictions outside an image's scope) is a separate later decision. It is not made here.

## 7. Case tags (recorded during review so the pilot can quantify each open question)
`soft_headwear`, `non_hard_hat_helmet`, `carried_ppe`, `hivis_non_vest_garment`, `vest_like_clothing`, `back_view`, `head_top_hidden`, `torso_occluded`, `image_edge`, `too_small`, `crowd_overlap`, `motion_blur_or_dark`, `poster_or_reflection`, `box_extent_amodal`, `whole_body_box`, `duplicate_label`.
