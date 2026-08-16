# StockSys — Stock Management System

A complete, production-ready inventory management system built with **Django 5.2 + Bootstrap 5**.
Handles products, purchases (draft → posted → cancelled/returned), sales, stock ledger, suppliers,
customers, payments, expenses, profit/loss and Excel/PDF reports — all with an immutable
**stock-transaction ledger** for a full audit trail.

---

## Features

### Company & Financial Year (ERP foundation)
- Multi-company-ready master records with a default company
- Nepal **Bikram Sambat (BS) calendar** — verified AD⇄BS conversion service
  (`company/nepali_calendar.py`), including officially corrected month tables
  for 2081–2084
- Fiscal years stored in AD with auto-computed BS bounds (e.g. FY 2082/83 =
  Shrawan 1, 2082 … Ashadh end, 2083), one active year per company
- Active **company selector** and **financial year selector** in the top bar
  (session-based, per user)
- **Transaction date validation**: purchases, sales, payments, expenses and
  stock movements are rejected when dated outside the active financial year
  or into a closed year (no-op until a financial year is configured, so
  existing data is never affected)
- Admin screens under `Company & FY` for company / financial year CRUD,
  BS-date entry and year closing

### Dashboard
- Total products, current stock value (at cost), today's purchases/sales totals
- Low-stock & out-of-stock alerts, receivables/payables summary
- Sales chart (last 7 days) and recent sales/purchases lists
- All stock figures come from the **stock ledger**, never from `Product.opening_stock`

### Product Management
- Name, SKU, barcode, category, brand, unit, purchase/selling price, minimum stock level,
  opening stock, image, active/inactive status

### Purchase Management (draft workflow)
- Purchase invoice (auto `PUR-0001`), supplier, date, line items, per-item discount **and** header discount,
  VAT rate (default 13%, configurable per line/invoice), grand total, paid amount, payment status
- **Draft purchases never touch stock** — only **Post Purchase** creates `PURCHASE` ledger entries
- Posted purchases can be **cancelled** (reversing ledger entry, history preserved) or **returned**
  (server-side limits: cannot return more than the remaining returnable quantity)
- Payments recorded against supplier balance; `due = grand_total - paid_amount`, over-payment rejected
- Printable invoice (`Print / PDF` via print CSS)

### Sales Management (draft workflow)
- Sales invoice (auto `SAL-0001`), customer, date, **sale type (Cash / Credit)**, line items with
  per-item discount % and VAT % (default 13%), header discount, taxable amount, VAT, grand total,
  paid amount, payment status
- **Draft sales never touch stock** — only **Post Sale** validates stock availability and deducts it
  (`SALE` ledger entries). Stock availability is checked under row locks, so concurrent posts cannot
  oversell
- **Cash sales are auto-paid** (paid = grand total); **credit sales** record a due balance and are
  rejected when they exceed the customer's **credit limit** (0 = no credit allowed)
- Posted sales can be **cancelled** (reversing `SALE_RETURN` entries; blocked if returns exist) or
  **returned** — each return creates a `RTN-0001` return document with `SaleReturn`/`SaleReturnItem`,
  server-side remaining-quantity limits, and restores stock. Fully-returned sales become `RETURNED`
- Customer receivables = opening + posted sales − payments − returns; per-product **sales history**
  (`/products/<id>/sales-history/`) and customer **account ledger** (`/customers/<id>/ledger/`)
- Profit is computed **net of VAT**: `profit = taxable_amount − qty × unit_cost`
  (cost is snapshotted at sale time), `cogs = Σ qty × unit_cost`

### Stock / Inventory (real ledger)
- **`Product.opening_stock` is only the initial quantity** — current stock is always
  `SUM(signed StockTransaction quantities)`
- Stock ledger with running balance: opening, purchase, sale, purchase return, sale return,
  adjustment in/out, damage, transfer in/out
- Per-product ledger page (`/inventory/product/<id>/`) with Qty In / Qty Out / Balance / Unit Cost / Total Cost
- Stock valuation at cost (`current quantity × current purchase cost` — not FIFO/weighted-average)
- Stock adjustments, damaged-goods entries and transfers between warehouses
- Low-stock and out-of-stock alerts

### Customers & Suppliers
- Customer code (auto `CUS-0001`), type (Individual/Business), PAN/VAT number, mobile, credit limit,
  opening balance, contact details; supplier code (auto `SUP-0001`), PAN/VAT number, credit limit,
  opening balance, contact details
- Soft delete (deactivate) only — customers/suppliers with history are never hard-deleted
- Customer receivables = opening + posted sales − payments − returns; supplier outstanding
  balance = opening + posted purchases − payments − returns
- Customer account ledger page (`/customers/<id>/ledger/`) with running balance

### Payments
- Supplier payments, customer payments, expenses (with all standard payment methods)

### Audit Trail
- `accounts.AuditLog` records `PURCHASE_CREATED / PURCHASE_POSTED / PURCHASE_CANCELLED / PURCHASE_RETURNED`
  and `SALE_CREATED / SALE_POSTED / SALE_CANCELLED / SALE_RETURNED`
- `StockTransaction` is immutable in Django Admin (read-only, no add/edit/delete)

### Reports (Excel export + Print/PDF)
- Sales report (date range, with **COGS / gross profit / VAT totals**) · Monthly sales ·
  Purchase report · Stock report
- Product-wise sales · Profit/Loss (net of VAT) · VAT/Tax · Supplier report · Customer report · Stock valuation
- Draft and cancelled sales are excluded from sales/profit/VAT figures

---

## Tech Stack

| Layer      | Choice                                             |
|------------|----------------------------------------------------|
| Backend    | Python 3.12 + Django 5.2                           |
| Database   | SQLite (dev, default) · PostgreSQL (production, via `.env`) |
| Frontend   | Django Templates + Bootstrap 5 + Bootstrap Icons + Chart.js, custom CSS |
| Auth       | Django Auth + role-based permissions               |
| Exports    | openpyxl (Excel), print-ready HTML templates (PDF) |
| Admin      | Django Admin (`/admin/`) for all models            |

---

## The Stock Ledger (core design)

Stock is **never** a manually edited number. Every movement is a `StockTransaction`:

```
PURCHASE ──► PurchaseItem ──► StockTransaction (+) ──► Product stock
SALE     ──► SaleItem     ──► StockTransaction (-) ──► Product stock
```

**Sign convention:** quantities are stored as **positive magnitudes**; the transaction type decides the effect:

```
POSITIVE_TYPES (+): OPENING, PURCHASE, SALE_RETURN, ADJUSTMENT_IN
NEGATIVE_TYPES (-): SALE, PURCHASE_RETURN, ADJUSTMENT_OUT, DAMAGE
TRANSFER_IN / TRANSFER_OUT: neutral at product level (audit only)
current_stock = SUM(signed quantity) over the ledger
```

```
Product: Laptop          Opening:         10
                         Purchase:        +20
                         Sale:             -5
                         Purchase Return:  -2
                         Current:          23
```

New stock-affecting features (e.g. transfer between warehouses with real stock effects) are added
by introducing a new transaction type — no schema redesign needed.

---

## Purchase Workflow

1. **Create draft** (`/purchases/add/`) — line items with quantity, unit cost, discount % and VAT %.
   Drafts have **no stock effect**.
2. **Post Purchase** (`/purchases/<id>/post/`) — atomically creates `PURCHASE` ledger entries and marks
   the invoice `POSTED`. Double-posting is prevented (status re-checked with `select_for_update`).
3. **Return** (`/purchases/<id>/return/`) — only on posted purchases; creates `PURCHASE_RETURN`
   entries; limited to the remaining returnable quantity per product. Fully-returned purchases
   become `RETURNED`.
4. **Cancel** (`/purchases/<id>/cancel/`) — only on posted purchases **without** returns; creates
   reversing `PURCHASE_RETURN` entries (history is never deleted). Drafts may be deleted outright.

All financial math (per-line discount, VAT, totals) is computed **server-side** in
`purchases/services.py`; the JavaScript totals are display-only.

### VAT calculation

```
gross_amount    = quantity × unit_cost
discount_amount = gross × discount_percent / 100
taxable_amount  = gross − discount_amount
vat_amount      = taxable × vat_rate / 100
line_total      = taxable + vat_amount

subtotal        = Σ gross
discount        = Σ line discounts + header discount
taxable         = subtotal − discount
VAT             = Σ vat_amount
grand_total     = taxable + VAT
```

VAT is **not hardcoded**: the default is 13.00% but every purchase line and invoice carries its own
configurable rate.

## Sales Workflow

1. **Create draft** (`/sales/add/`) — customer, sale type, line items with quantity, unit price,
   discount % and VAT %. Cash sales lock paid = grand total. Drafts have **no stock effect**.
2. **Post Sale** (`/sales/<id>/post/` — Admin/Manager only) — atomically validates stock availability
   (product rows locked with `select_for_update`) and the credit limit for credit sales, creates
   `SALE` ledger entries and marks the invoice `POSTED`. Double-posting is prevented.
3. **Return** (`/sales/<id>/return/` — Admin/Manager only) — only on posted sales; creates a
   `RTN-0001` return document (`SaleReturn` + `SaleReturnItem`) and `SALE_RETURN` ledger entries;
   limited to the remaining returnable quantity per product. Fully-returned sales become `RETURNED`.
4. **Cancel** (`/sales/<id>/cancel/` — Admin/Manager only) — only on posted sales **without**
   returns; creates reversing `SALE_RETURN` entries (history is never deleted). Drafts may be
   deleted outright; staff can create drafts but only Admin/Manager can post/cancel/return.

All financial math (per-line discount, VAT, totals) is computed **server-side** in
`sales/services.py`; the JavaScript totals are display-only. Profit is reported **net of VAT**
(taxable revenue − cost), so a 5-unit sale at 60,000 with 50,000 cost and 13% VAT shows
revenue 300,000, COGS 250,000, gross profit 50,000 and VAT 39,000.

---

## Project Structure

```
Stock_management_system/
├── manage.py
├── config/                # settings, urls, wsgi, asgi, dashboard view
├── accounts/              # custom User (roles), AuditLog, auth, permission decorators
├── company/               # Company + FinancialYear, BS calendar, date validation, selectors
├── products/              # Product, Category, Unit, Brand (+ seed command)
├── inventory/             # StockTransaction ledger, stock query API, adjustments, transfers
│   └── management/commands/  # create_opening_stock_transactions, recalculate_stock
├── purchases/             # Purchase, PurchaseItem, PurchaseReturn (+ services.py = business rules)
├── sales/                 # Sale, SaleItem, SaleReturn (+ services.py)
├── suppliers/             # Supplier, SupplierPayment
├── customers/             # Customer, CustomerPayment
├── payments/              # Expense
├── reports/               # report views + Excel export utils
├── templates/             # Bootstrap templates per module
├── static/                # app.css, items.js (invoice line items), transfer.js
├── media/                 # product images
└── smoke_test.py          # GET-every-page smoke test for all roles
```

---

## Setup (development)

```bash
# 1. Clone & enter the project
cd Stock_management_system

# 2. Create & activate a virtual environment
python -m venv .venv
.venv\Scripts\activate          # Windows
source .venv/bin/activate      # Linux/macOS

# 3. Install dependencies
pip install -r requirements.txt

# 4. Run migrations
python manage.py migrate

# 5. Start the server
python manage.py runserver
```

Open http://127.0.0.1:8000 — sign in with the seeded credentials below.

> Windows PowerShell: use `.venv\Scripts\python.exe manage.py ...` if the venv is not activated.

### Seed demo data (optional but recommended)

```bash
python manage.py seed
```

This creates users, 8 products, units, categories, brands, suppliers, customers,
warehouses, and a demo purchase + sale with full stock ledger entries.

| Username   | Password     | Role       |
|------------|--------------|------------|
| `admin`    | `admin123`   | Admin      |
| `manager`  | `manager123` | Manager    |
| `accountant` | `accountant123` | Accountant |
| `staff`    | `staff123`   | Staff      |

> Change these passwords before any real use.

---

## Roles & Permissions

| Capability              | Admin | Manager | Accountant | Staff |
|-------------------------|:-----:|:-------:|:----------:|:-----:|
| Dashboard / products / stock view | ✅ | ✅ | ✅ | ✅ |
| Users management        | ✅ | — | — | — |
| Purchases (create/post/return/pay) | ✅ | ✅ | ✅ | — |
| Cancel / delete purchase, supplier deactivate | ✅ | ✅ | — | — |
| Sales (create draft)    | ✅ | ✅ | — | ✅ |
| Post / cancel / return sale, customer deactivate | ✅ | ✅ | — | — |
| Payments & expenses     | ✅ | ✅ | ✅ | — |
| Inventory adjustments/transfers | ✅ | ✅ | — | — |
| Reports                 | ✅ | ✅ | ✅ | — |

Role logic lives in `accounts/models.py` (`User.can_manage_*` properties) and
`accounts/decorators.py` (`role_required`). Posting/cancelling/returning is enforced
**server-side**, not just by hiding buttons.

---

## Using PostgreSQL (production)

Copy `.env.example` to `.env` and set the database variables — the app automatically
switches from SQLite to PostgreSQL when `DB_NAME` is present:

```env
DJANGO_SECRET_KEY=change-me
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=yourdomain.com
DB_NAME=stock_management
DB_USER=postgres
DB_PASSWORD=postgres
DB_HOST=localhost
DB_PORT=5432
```

```bash
python manage.py migrate
python manage.py collectstatic --noinput
```

---

## Management Commands

```bash
# Create OPENING stock transactions from Product.opening_stock (idempotent —
# safe to run repeatedly; products with an existing OPENING entry are skipped)
python manage.py create_opening_stock_transactions

# Diagnostic stock reconciliation (read-only, never modifies records)
python manage.py recalculate_stock
```

---

## Tests

```bash
python manage.py test
```

Covers (132 tests): supplier CRUD/codes/soft-delete; customer codes/credit limits/soft-delete/ledger;
draft purchases and sales don't affect stock; posting increases/decreases stock; double-posting is
rejected; cancellation reverses stock; sale return limits and full-return `RETURNED` status; cash
sales auto-paid; credit-limit enforcement; per-item discount + VAT calculation; cost snapshot at
sale time; profit net of VAT; payment statuses and balances; opening-stock command idempotency;
stock services and running balance; low/out-of-stock; audit trail events; security
(unauthenticated redirects, staff cannot post/cancel/delete); BS⇄AD conversion anchors, round-trips
and invalid dates; company default uniqueness; financial-year BS bounds, one-active-year rule,
date validation (outside year / closed year), selectors, and purchase/sale/expense integration
with the active financial year.

`python smoke_test.py` logs in as every role and GETs every page in the app
to catch template/view errors quickly.

---

## Useful Commands

```bash
python manage.py createsuperuser      # extra admin account
python manage.py seed                 # demo data (idempotent)
python manage.py create_opening_stock_transactions   # opening ledger entries
python manage.py recalculate_stock    # diagnostic reconciliation
python manage.py makemigrations       # after model changes
python manage.py migrate
python manage.py collectstatic        # production static files
python manage.py check                # system checks
```

---

## Deployment Checklist

1. Create `.env` with a strong `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=False`, `ALLOWED_HOSTS`.
2. Set up PostgreSQL and run migrations.
3. `collectstatic` and serve via gunicorn/uWSGI behind Nginx (or a Django-friendly PaaS/Docker).
4. Configure media uploads and static file serving (e.g. whitenoise/Nginx).
5. Take regular database backups; seed passwords were only for development.
6. Run `manage.py test` in CI before each release.