# Held-out annotation guidelines

Annotate only the 87 passages in `blind_annotation_template.csv`. The file does not show model predictions, similarity scores, predicted categories, acceptance decisions, or keyword flags. Leave a passage as `unannotated` until you have read it. A blank fact field is not a negative label.

Set `annotation_status` to `completed` when the passage has been judged. If it contains no supplier role, product fact, or category that you can support, leave `facts` empty. That empty completed passage is different from a passage nobody has read.

A passage may contain more than one fact. Add one fact record per span. Copy the exact Russian characters into `span`, and set `start` and `end` to the character offsets in `russian_text`. The slice `russian_text[start:end]` must equal `span`.

## Supplier roles

Use a role label only when the website text supports that the supplier itself has the role.

- `MANUFACTURER` — the supplier says it manufactures the goods.
- `DISTRIBUTOR` — the supplier says it distributes the goods.
- `GENERAL_SUPPLIER` — the supplier says it supplies, sells wholesale, or offers the goods for sale without a more specific role.

`UNRESOLVED` means the evidence is not enough. Do not store it as a positive role. If the sentence names another company as the manufacturer, do not assign `MANUFACTURER` to the website operator.

Development example: «поставляет оборудование и расходные материалы» on https://officeconnect.ru/about/ supports `GENERAL_SUPPLIER` for the website operator.

## Product facts

Record the relation that the span supports. Do not collapse these into one “product” label.

- Product mention: the product is named, without a commercial act.
- Product sale: the supplier offers the product for purchase.
- Product supply: the supplier says it supplies the product.
- Product offer: the supplier offers the product without a stronger sale or supply statement.
- Product manufacturing: the supplier is the actor who manufactures it.
- Product distribution: the supplier distributes it.
- Product service: the supplier services it.
- Product refill: the supplier refills it.
- Product compatibility mention: the product is named as something another product works with.

Development examples:

- «обслуживание компьютеров» on https://officeconnect.ru/ supports a computer-service relation.
- «заправка картриджей» supports a refill relation.
- «поставляет компьютеры» supports a supply relation.
- «производство картриджей» supports manufacturing only when this supplier is the actor.
- «чернила для струйных принтеров» on https://pro100snab.ru/catalog/ofisnaya_tekhnika/ names compatible printers. It does not establish that the supplier sells printers.

Use `evidence_state` `positive`, `ambiguous`, or `out_of_scope`. Soap, hygiene, and other text outside computers and office equipment is `out_of_scope`.

## Categories

Use a code from the official OKPD2 titles available in the project taxonomy. Accept a broad code when the text supports that code and does not support one child. Do not force a leaf. If two codes remain plausible, record the fact as `ambiguous` and explain the uncertainty. Do not describe an inferred code as a code printed on the website.

You may abstain. Write the reason in `uncertainty`.

## Review

A second person may review a subset independently. Report agreement only after that second annotation exists. A translation prepared for the reviewer is not a second human judgment.
