# Stock Management System — Code Audit Report

- **Date:** 2026-08-16
- **Scope:** All 10 Django apps (accounts, company, products, inventory, suppliers, customers, purchases, sales, payments, reports) + config, templates, static JS.
- **Verification performed:**
  - `python manage.py check` → no issues
  - `python manage.py makemigrations --check --dry-run` → no pending migrations
  - `python manage.py test` → **132 tests, all OK**
  - `smoke_test.py` → all pages render for all roles (earlier session)

Severity legend: Critical / High / Medium / Low.

---

## 1. Critical Bugs

None found. Core write paths (`post_sale`, `post_purchase`, `cancel_sale`, `cancel_purchase`, returns, `delete_sale`) all use `transaction.atomic()` + `select_for_update()` + status re-checks, and the model layer is protected by `CheckConstraint`s. No crash-level correctness bug was identified.

## 2. Accounting Bugs

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| A1 | **High** | `sales/services.py:248-258, 272-309`; `purchases/services.py:204-212, 224-258` | **Advance payment is never reversed on cancellation.** `post_sale`/`post_purchase` create a `CustomerPayment`/`SupplierPayment` for `paid_amount`, but `cancel_sale`/`cancel_purchase` only reverse stock. After cancel, the payment row remains → `Customer.receivables` / `Supplier.outstanding_balance` go negative (customer is owed money / supplier was overpaid) with no refund voucher and no ledger trail of the reversal. |
| A2 | **Medium** | `customers/views.py:123-137`; `suppliers/views.py:91-105` vs `sales/services.py:408-428`; `purchases/services.py:333-348` | **Two divergent payment paths.** "Receive payment" on the customer/supplier pages creates a raw `CustomerPayment`/`SupplierPayment` and never updates the linked `Sale`/`Purchase.paid_amount`. "Pay" on the invoice pages does update it. Result: `SUM(Sale.paid_amount)` in sales reports ≠ actual receipts; `payment_status` filters in `sale_list`/`purchase_list` go stale; `due_amount` is overstated; overpayment against the balance is not prevented (forms only check `amount > 0`). |
| A3 | Low | `customers/models.py:77-81` vs `customers/views.py:106-108` | **Receivables ≠ ledger balance.** `total_returns` sums `SaleReturnItem.line_total` (taxable, VAT excluded) while `customer_ledger` credits `SaleReturn.grand_total` (VAT included). Any VAT-bearing return makes the customer report balance disagree with the ledger. |
| A4 | Low | `sales/services.py:313-395` | Returned amount never touches `sale.paid_amount`/`payment_status` — a fully-returned, fully-paid sale stays `PAID` and `due_amount` is never recomputed. Correct only because `receivables` subtracts returns elsewhere; fragile. |

## 3. Inventory Bugs

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| I1 | **High** | `products/views.py:79-85`; `inventory/models.py:40` | **Hard product delete is dangerous.** For never-sold products, `product.delete()` cascades into `StockTransaction` (`on_delete=CASCADE`) and silently destroys all stock history. For sold products, `SaleItem.product` is `PROTECT` → unhandled `ProtectedError` → 500. Customers/suppliers use soft-delete; products should too. |
| I2 | Low | `inventory/models.py:36-38` | `TRANSFER_IN`/`TRANSFER_OUT` are in neither `POSITIVE_TYPES` nor `NEGATIVE_TYPES`, so `stock_for()` silently ignores them. Net-zero only holds if the pair is always created — nothing enforces that. |
| I3 | Low | `inventory/models.py:96-121, 135-148` | `StockAdjustment`/`StockTransfer` have no date field; the `StockTransaction.transaction_date` is always "today". Historical adjustments/transfers cannot be entered. |
| I4 | Low | `inventory/views.py:66` | Stock ledger silently truncates at `qs[:500]` with no pagination or "truncated" notice. |

## 4. Security Issues

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| S1 | Medium | `templates/sales/sale_form.html:64`, `templates/purchases/purchase_form.html:61`, `templates/inventory/transfer_form.html:36` | **Stored XSS via inline JSON.** `JSON.parse('{{ products_json|safe }}')` — `json.dumps` does not escape `</script>`, so a product name like `</script><script>…` breaks out of the script block. Product creators are privileged roles, but the payload persists and executes for every viewer. |
| S2 | Low | `config/settings.py:9-11` | `DEBUG` defaults to `True` and `SECRET_KEY` has a hardcoded dev fallback. Safe in dev, dangerous if the app is deployed without env vars. |
| S3 | Low | `config/settings.py` | No `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_SSL_REDIRECT` for HTTPS deployment. (`X_FRAME_OPTIONS` defaults to `DENY`, which is fine.) |
| S4 | Info | all views | Positive: no `@csrf_exempt`, all mutations gated by `role_required`, `sale_post`/`sale_cancel` correctly ADMIN/MANAGER-only. |

## 5. Database Problems

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| D1 | Medium | `purchases/services.py:35`; `customers/models.py:52-59`; `suppliers/models.py:42-50` | Number generators are read-last + increment, not atomic → concurrent creates collide on `unique` constraints → `IntegrityError` (invoice_no, return_number, customer_code, supplier_code). |
| D2 | Low | `payments/models.py:16` | `Expense.amount` has no `CheckConstraint` (form validates, DB doesn't). |
| D3 | Info | `sales/models.py:93`, `purchases/models.py:69` | No index on `SaleItem.product` / `PurchaseItem.product` — `product_sales_report` join scales poorly. |

## 6. Performance Problems

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| P1 | **Medium** | `inventory/context_processors.py:11-16` | **N+1 on every single page.** `low_stock_count()`/`out_of_stock_count()` iterate all products and each calls `is_low_stock` → `current_stock` → an aggregate query per product (2×N queries per request, globally). |
| P2 | **Medium** | `config/views.py:45-46, 51-56` | Dashboard: `sum(c.receivables for …)` = 3 aggregates per customer; `p.current_stock` per product. `inventory/services.py:97` already provides `get_current_stock_by_product()` (single query) — unused here. |
| P3 | Medium | `sales/views.py:73-85`; `purchases/views.py:25-40`; `inventory/views.py:160` | `_products_json` runs `current_stock` per product on every sale/purchase/transfer form load. |
| P4 | Low | `reports/views.py:129, 158, 277`; `products/views.py:24-26` | `stock_report`/`stock_valuation` compute stock per product; `product_sales_report` does one lookup per row; `product_list` low/out filter converts the queryset to a list (breaks lazy evaluation) + N+1. |
| P5 | Low | `config/views.py:62-66` | 7 separate aggregate queries for the chart — could be one grouped query. |
| P6 | Low | `sales/views.py:27`, `products/views.py:13`, `suppliers/views.py:12`, `customers/views.py:16` | No pagination on any list view. |

## 7. UI Problems

| # | Sev | File:Line | Problem |
|---|-----|-----------|---------|
| U1 | Low | `reports/views.py:89, 99` | `int(request.GET.get("year"))` raises `ValueError` → 500 on bad input (no try/except). |
| U2 | Low | `customers/views.py:65`; `suppliers/views.py:53` | Detail pages list DRAFT sales/purchases without a draft badge — they look like real revenue to a user. |
| U3 | Info | `products/models.py:67-70` | `is_low_stock` has an identical branch on both sides of `if self.opening_stock > 0` — dead code. |

## 8. Missing Tests

| Area | Gap |
|------|-----|
| Reports | No `reports/tests.py` at all — monthly totals, VAT, stock valuation, Excel exports, draft/cancelled exclusion, bad-year input (U1) |
| Payments/Expenses | No tests — create/edit/delete, negative amount, date validation |
| Products | No tests — create with opening stock, delete with/without sales history (I1), low-stock filters |
| Dashboard | No tests (`config/views.py`) |
| Payments on customer/supplier pages | No tests for `customer_payment_create`/`supplier_payment_create` overpayment or `paid_amount` divergence (A2) |
| Cancellation with advance payment | Would immediately catch A1 |
| Concurrency | No test for simultaneous `record_sale_payment` exceeding `due_amount` |

## 9. Recommended Fixes (priority order)

1. **A1** — In `cancel_sale`/`cancel_purchase`, create a reversing `CustomerPayment`/`SupplierPayment` (refund note) inside the same transaction, or refuse cancellation while `paid_amount > 0` until a refund is recorded.
2. **I1** — Replace `product.delete()` with soft-delete (`is_active = False`), consistent with customers/suppliers.
3. **A2** — Route customer/supplier-page payments through `record_sale_payment`/`record_purchase_payment` (allocating to the oldest due invoice) and cap amount at `due_amount`.
4. **Report filters** — exclude `DRAFT` from `purchase_report` and the purchase side of `vat_report`; exclude `DRAFT`+`CANCELLED` from `monthly_sales` and `product_sales_report` (sales side already correct).
5. **A3** — Make `Customer.receivables` use `SaleReturn.grand_total` so the report agrees with the ledger.
6. **P1/P2/P3** — Use `get_current_stock_by_product()` for sidebar counts, dashboard, and `_products_json`.
7. **S1** — Render `products_json` with `|escapejs` or in a `<script type="application/json">` block.
8. **D1** — Retry on `IntegrityError` in number generators, or use a DB sequence.
9. **A4-race** — Wrap `record_sale_payment`/`record_purchase_payment` in `select_for_update()` on the sale/purchase row (they are already atomic but not locked).
10. **U1** — try/except around year parsing; **expense_edit** (`payments/views.py:42-52`) is missing `validate_transaction_date` that `expense_create` has — add it for UPDATE-1 consistency.

## 10. Refactoring Suggestions

- **Unify the "two books"** (raw `CustomerPayment`/`SupplierPayment` rows vs `Sale.paid_amount`): introduce a single payment/ledger model (natural fit for UPDATE 2 — Chart of Accounts / cash book). `receivables` should then be computed once, from one source.
- **Batch stock reads** everywhere: stop calling `p.current_stock` in loops; centralize on `get_current_stock_by_product()` (already exists in `inventory/services.py:97`).
- **Shared document base class** for Sale/Purchase (status machine, advance payment, payment recording) to prevent the two modules drifting apart (A1/A2 already show drift).
- **Move date validation into forms/services** (`clean()` / shared service helper) instead of view-level try/except, so every create/edit path is consistent (expense_edit gap).
- **Add pagination** via a small shared mixin or `ListView` for all list views.
- **`recalculate_stock` command already exists** — run it periodically and add a reconciliation test asserting `SUM(StockTransaction)` matches `current_stock`.