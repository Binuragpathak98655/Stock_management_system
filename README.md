# StockSys — Stock Management System

A complete, production-ready inventory management system built with **Django 5.2 + Bootstrap 5**.
Handles products, purchases, sales, stock ledger, suppliers, customers, payments, expenses,
profit/loss and Excel/PDF reports — all with an immutable **stock-transaction ledger** for a full
audit trail.

---

## Features

### Dashboard
- Total products, current stock value (at cost), today's purchases/sales totals
- Low-stock & out-of-stock alerts, receivables/payables summary
- Sales chart (last 7 days) and recent sales/purchases lists

### Product Management
- Name, SKU, barcode, category, brand, unit, purchase/selling price, minimum stock level,
  opening stock, image, active/inactive status

### Purchase Management
- Purchase invoice (auto `PUR-0001`), supplier, date, line items, discount, VAT rate,
  grand total, paid amount, payment status (Paid / Partial / Unpaid)
- **Purchase increases stock automatically** (ledger entry)
- Purchase returns decrease stock; payments recorded against supplier balance

### Sales Management
- Sales invoice (auto `SAL-0001`), customer, date, line items, discount, VAT rate,
  grand total, paid amount, payment status
- **Sale decreases stock automatically** (ledger entry), rejected if stock is insufficient
- Sale returns restore stock; payments recorded against customer receivables

### Stock / Inventory
- Current stock per product with status (OK / Low / Out)
- **Stock ledger** — every movement with running balance: opening, purchase, sale,
  purchase return, sale return, adjustment in/out, damage, transfer in/out
- Stock adjustments and damaged-goods entries
- Stock transfers between warehouses (neutral at product level, recorded for audit)
- Low-stock and out-of-stock alerts

### Customers & Suppliers
- Full details, opening balance, purchase/sales history, payments, outstanding balance /
  receivables calculation

### Payments
- Supplier payments, customer payments, expenses (with all standard payment methods)

### Reports (Excel export + Print/PDF)
- Sales report (date range) · Monthly sales · Purchase report · Stock report
- Product-wise sales · Profit/Loss · VAT/Tax · Supplier report · Customer report · Stock valuation
- Every report has a one-click **Excel (.xlsx)** export and a print view (browser → PDF)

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

Previous stock = Σ(+) − Σ(−) over the ledger, so current stock is always provable.

```
Product: Laptop          Opening:   10
                         Purchase:  +20
                         Sale:       -5
                         Damaged:    -1
                         Current:    24
```

Transaction types: `OPENING, PURCHASE, SALE, PURCHASE_RETURN, SALE_RETURN,
ADJUSTMENT_IN, ADJUSTMENT_OUT, DAMAGE, TRANSFER_IN, TRANSFER_OUT`.

New stock-affecting features are added simply by introducing a new transaction type —
no schema redesign needed.

---

## Project Structure

```
Stock_management_system/
├── manage.py
├── config/                # settings, urls, wsgi, asgi, dashboard view
├── accounts/              # custom User (roles), auth, permission decorators
├── products/              # Product, Category, Unit, Brand (+ seed command)
├── inventory/             # StockTransaction ledger, adjustments, transfers, warehouses
│                          #   services.py = stock write API (atomic)
├── purchases/             # Purchase, PurchaseItem, PurchaseReturn (+ services.py)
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
| Purchases (create/pay/return) | ✅ | ✅ | ✅ | — |
| Sales (create/return)   | ✅ | ✅ | — | ✅ |
| Payments & expenses     | ✅ | ✅ | ✅ | — |
| Inventory adjustments/transfers | ✅ | ✅ | — | — |
| Reports                 | ✅ | ✅ | ✅ | — |
| Delete records          | ✅ | ✅ (restricted) | — | — |

Role logic lives in `accounts/models.py` (`User.can_manage_*` properties) and
`accounts/decorators.py` (`role_required`).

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

## Tests

```bash
python manage.py test
```

Covers the critical stock math: opening + purchase + sale, insufficient-stock rejection,
returns, payments/balances, and delete-reverses-stock (10 tests).

`python smoke_test.py` logs in as every role and GETs every page in the app (248 checks)
to catch template/view errors quickly.

---

## Useful Commands

```bash
python manage.py createsuperuser      # extra admin account
python manage.py seed                 # demo data (idempotent)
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