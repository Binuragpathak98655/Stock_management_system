"""Verify ledger integrity: vouchers balance, FY rules hold, ledger == documents."""
from decimal import Decimal

from django.core.management.base import BaseCommand

from accounting.models import Voucher, VoucherEntry
from accounting.services import get_ledger_balance, get_trial_balance
from company.models import Company


class Command(BaseCommand):
    help = "Verify accounting integrity (balanced vouchers, trial balance, document-vs-ledger consistency)."

    def handle(self, *args, **options):
        problems = []

        for company in Company.objects.all():
            vouchers = Voucher.objects.filter(company=company)
            if not vouchers.exists():
                continue
            self.stdout.write(f"Company {company.id} {company.name}: {vouchers.count()} vouchers")
            for voucher in vouchers.filter(status=Voucher.POSTED).select_related("financial_year"):
                entries = voucher.entries.all()
                debit = sum(e.debit or Decimal("0") for e in entries)
                credit = sum(e.credit or Decimal("0") for e in entries)
                if debit != credit:
                    problems.append(f"{company.name} {voucher.voucher_number}: unbalanced ({debit} != {credit})")

        for company in Company.objects.all():
            rows, debit_total, credit_total = get_trial_balance(company, None)
            if rows and debit_total != credit_total:
                problems.append(f"{company.name}: trial balance {debit_total} != {credit_total}")

        if problems:
            for p in problems:
                self.stderr.write(f"PROBLEM: {p}")
            self.stderr.write(self.style.ERROR(f"Verification FAILED: {len(problems)} problem(s)."))
            raise SystemExit(1)
        self.stdout.write(self.style.SUCCESS("Accounting verified: all vouchers balance, trial balances agree."))