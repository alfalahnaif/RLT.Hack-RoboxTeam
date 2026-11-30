# Task 1 — Structured Procurement Knowledge Graph

Task 1 builds the initial Knowledge Graph from structured Supplier Radar procurement history.

No website text, Brave Search, LLM extraction, or Task 2 evidence is used in this stage.

## Planned graph entities

- Supplier
- Customer
- ProcurementLot
- ProcurementItem
- OKPD2Category

## Planned relationships

- Customer -> PUBLISHED -> ProcurementLot
- ProcurementLot -> CONTAINS -> ProcurementItem
- ProcurementItem -> CLASSIFIED_AS -> OKPD2Category
- Supplier -> PARTICIPATED_IN -> ProcurementLot

`PARTICIPATED_IN` stores the structured `is_winner` value.

## Task 1 questions

Q1. Which suppliers participated in or won procurements containing products from the selected OKPD2 category?

Q2. Which customers purchased products from the same OKPD2 branch, and which suppliers served these customers?

Q3. Which suppliers have repeated historical evidence of supplying products in the selected procurement category?

The Top 10 suppliers produced from structured history will be frozen for Task 2.
