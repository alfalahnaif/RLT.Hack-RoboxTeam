# Annotation guidelines

These passages come only from company websites that the identity review accepted. Registry and directory pages are not in this set. The blank fields are for a human annotator. Do not copy a machine guess into them.

## What to mark

- `role_label`: the role the passage itself supports, such as manufacturer, distributor, or supplier. Leave the field blank when the passage does not state a role.
- `product_concept_label`: the product or product class named in the passage. A cartridge refill is not cartridge manufacturing. A branded product for sale is not, by itself, an authorized distributorship. A product shown on a page is not evidence that it is in stock.
- `entity_link_label`: the supplier INN when the passage is about that supplier's own business. Leave it blank when the passage is about a customer, partner, or manufacturer.
- `evidence_valid`: `yes` when the passage can support a later question, otherwise `no`.

One passage keeps the wording of one page. Do not merge it with another page.

## Splits

`split_manifest.json` divides passages for later development and evaluation. Passages from the same company can appear in both splits. That division does not show that a model will work on a company it has not seen.

## Gate 6 annotation

The held-out file contains 87 passages. The project proposal mentioned about 100 human-checked passages. Do not copy or invent passages to reach 100. A blank field means the passage has not been annotated. It is not a negative label. A passage can be marked as containing no relevant fact.

Leave `role_label`, `product_concept_label`, `entity_link_label`, `evidence_valid`, `annotator`, and `notes` blank until a person fills them. Do not copy a baseline, an embedding score, or a model output into those fields.

Development examples, for the guideline only:

- «Компания участвует в закупках по 44-ФЗ, поставляет оборудование и расходные материалы» on `https://officeconnect.ru/about/` supports a general-supplier statement. It does not say the company manufactures the equipment.
- «Заправка и восстановление лазерных картриджей» is a service. It is not manufacturing and it is not an OKPD2 code printed by the site.
- «Купить офисная техника оптом» supports a wholesale-supply statement. A catalogue row is not evidence that the item is in stock.
- A manufacturer name in a product title belongs to that manufacturer, not to the website operator.

## Scoring protocol

Use this protocol only after the human fields are filled. Do not compute precision, recall, or F1 before that.

- Role classification: exact match on the allowed labels `MANUFACTURER`, `DISTRIBUTOR`, `GENERAL_SUPPLIER`, and `UNRESOLVED`. A passage may support more than one label. An authorized-distributor mark is separate and requires the words that state authorization.
- Product extraction: exact match on the annotated Russian span, then a lemma match on the normalized concept. A missed span is a miss. An extra span is a false extraction.
- Entity matching: the supplier node id and INN must be the operator of the page. A third-party company mentioned in the text is not a match.
- Category linking: an OKPD2 code counts only when the annotator recorded that code. An inferred code is not a code the website stated. A broad code is not a more specific code. No code is a valid outcome.

The preliminary `relevant` flag in the corpus is a keyword flag. It is not a human gold label.

## Mentions and relations

A product word and a supplier-product relation are different facts. «Обслуживание компьютеров» can state a service relation. «Заправка картриджей» can state a refill relation. «Поставляет компьютеры» can state supply. «Для струйных принтеров» can mention printers as a compatibility phrase without stating that those printers are the product being sold. A word with no such cue stays an unresolved relation. An OKPD2 code, including a cartridge code, is an inference from the taxonomy and is never a code printed by the website.

Gate 6B keeps the Gate 6 files in `data/extraction/`. Its own outputs are in `data/extraction_v2/`. Human fields stay blank.
