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
