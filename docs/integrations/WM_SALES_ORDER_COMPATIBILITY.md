# WM Compatibility — Sales-Order Relational Source

**Contract:** `wm.sales-operations/1.0`  
**Status:** Design integration; implementation and runtime tests NOT_RUN.  
**Meaning:** WM = Waste Management, the numeric-only measurement plane for waste, shrink, retries, regeneration, verification, recovery, duplication, and unaccounted material.

## Purpose

The sales-order relational model supplied for ULPA integration is a compatible **business-process measurement source** for WM. It is not a new WM authority, a Workflow Manager, or a replacement for the existing WM measurement specification. The source database remains authoritative for its own sales records; WM receives only explicitly measured, privacy-safe numeric aggregates.

The detailed entity/field map and ULPA boundary are maintained in the ULPA repository's `docs/integrations/sales-order-schema-ulpa-wm.md`.

## Data flow

```text
SALESORDERHEADER ─┬─ SALESORDERDETAIL ─ PRODUCT ─ CATEGORY / MODEL
                  └─ CUSTOMER ─ CUSTOMERADDRESS ─ ADDRESS
                         |
                 source-side joins only
                         |
             privacy filter + aggregation
                         |
                WM numeric measurements
                         |
               SCAR evidence reference
                         |
              read-only operations view

Actual AI provider invocation ──> ULPA invocation event
                                  (separate lane)
```

## WM measurement classes

| Class | Candidate measure | Source support |
|---|---|---|
| Throughput | Order count, order-line count, ordered quantity | Present in header/detail; source precision and units still require DDL validation |
| Financial reconciliation | Header subtotal, line-total sum, delta, discounts, freight, tax, total due | Present; currency and decimal precision must be confirmed from source DDL |
| Timing | Order-to-due and order-to-ship elapsed time | Dates exist; nulls, timezone semantics, and status semantics require validation |
| Duplicate processing | Duplicate order/event processing | Not proven by this schema alone; requires source event IDs/idempotency evidence |
| Shrink / recovery / discard | Actual quantity lost, discarded, recovered, or unaccounted | Not present; requires a separate authoritative inventory/fulfillment measurement |
| AI utilization | Provider calls, input/output tokens, retries, repair, billed cost | Not present in sales schema; ULPA serving instrumentation and provider evidence remain authoritative |

## Non-inference rules

- A discount is not waste.
- A cancelled/closed status is not proof of waste or recovery.
- A mismatch between header subtotal and line totals is a reconciliation variance, not automatically a loss.
- Ordered quantity is not shipped, returned, fulfilled, or discarded quantity.
- A retry count is not a token-shrink measurement or savings claim.
- Catalog `StandardCost` and `ListPrice` are not realized expenditure or provider billing evidence.
- Missing values remain null/unknown; never coerce them to zero.
- Do not count `TotalDue` again on top of subtotal, tax, and freight.

## Privacy contract

The adapter must aggregate inside the source boundary. Customer identifiers, names, account numbers, addresses, postal codes, raw order/line IDs, payment-card fields, product descriptions, comments, and raw rows must not enter WM, ULPA, or SCAR. Use opaque, non-reversible snapshot references. Apply small-group suppression before publishing dimensions that could identify a person or account.

## Separation from ULPA

WM can measure business-process numerations from the sales source. ULPA records one event for each actual AI provider invocation. An order is not an invocation; an order line is not an invocation. If an order workflow makes several AI calls, ULPA records each actual call with a unique `invocation_ref`. If it makes none, it produces no ULPA provider event.

## Gate status

| Gate | Status |
|---|---|
| Source DDL and key/precision validation | NOT_RUN |
| Source-side privacy aggregation and leakage tests | NOT_RUN |
| Decimal arithmetic and reconciliation tests | NOT_RUN |
| Direct measurement source for each WM shrink/recovery metric | NOT_RUN |
| ULPA event isolation and exact invocation cardinality | NOT_RUN |
| Durable SCAR evidence and independent verification | NOT_RUN |

**Decision:** compatible as an additive WM source adapter with strict ULPA lane separation. This document does not claim that a database connector, ETL job, WM runtime hook, or production ledger path has been implemented or tested.
