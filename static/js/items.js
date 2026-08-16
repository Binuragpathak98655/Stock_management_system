/* Bill entry engine for purchase/sale forms.
   - Fast product search (name, barcode, SKU, HS code) with keyboard nav
   - HS code / description / unit / package auto-fill from the product
   - Package columns (package quantity may legitimately be 0)
   - Server-side is the source of truth; totals here are display-only
   - Shortcuts: F2 date, F4 party, Ctrl+S save draft, Enter adds next row */
(function () {
  const PRODUCTS = window.PRODUCTS_DATA || [];
  const PARTIES = window.PARTIES_DATA || [];
  const DEFAULT_VAT = window.DEFAULT_VAT_RATE || 13;

  function fmt(n) {
    return (parseFloat(n) || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function productMatches(p, q) {
    const hay = (p.search + ' ' + (p.description || '')).toLowerCase();
    return q.split(/\s+/).every(part => hay.includes(part));
  }

  function buildSearchInput(type, row) {
    const wrap = document.createElement('div');
    wrap.className = 'product-search';
    wrap.innerHTML = `
      <input type="text" class="form-control form-control-sm product-name" placeholder="Type product name / barcode / SKU / HS code..." autocomplete="off">
      <div class="search-results" hidden></div>`;
    const input = wrap.querySelector('.product-name');
    const results = wrap.querySelector('.search-results');
    let highlight = 0;
    let open = false;

    function close() { open = false; results.hidden = true; }

    function renderMatches() {
      const q = input.value.trim();
      const matches = PRODUCTS.filter(p => (q ? productMatches(p, q) : true)).slice(0, 25);
      results.innerHTML = '';
      if (!matches.length) { close(); return; }
      open = true;
      results.hidden = false;
      highlight = 0;
      matches.forEach((p, i) => {
        const div = document.createElement('div');
        div.className = 'search-result' + (i === 0 ? ' active' : '');
        div.innerHTML = `<span class="result-name">${p.name}</span>
          <span class="result-meta">${[p.sku, p.hsCode, p.barcode].filter(Boolean).join(' · ') || ''}</span>`;
        div.addEventListener('mousedown', ev => { ev.preventDefault(); select(p); });
        div.addEventListener('mouseenter', () => {
          highlight = i;
          [...results.children].forEach((el, j) => el.classList.toggle('active', j === highlight));
        });
        results.appendChild(div);
      });
    }

    function select(p) {
      row.querySelector('input[name="product_id[]"]').value = p.id;
      row.querySelector('input[name="hs_code[]"]').value = p.hsCode || '';
      row.querySelector('input[name="description[]"]').value = p.description || p.name;
      row.querySelector('input[name="unit[]"]').value = p.unit || '';
      row.querySelector('input[name="package_unit[]"]').value = p.pkgUnit || '';
      row.querySelector('input[name="package_quantity[]"]').value = p.pkgUnit ? '1' : '0';
      const priceEl = row.querySelector('input[name="unit_price[]"]');
      priceEl.value = (type === 'sale' ? p.sellingPrice : p.purchasePrice).toFixed(2);
      input.value = p.name;
      close();
      const qty = row.querySelector('input[name="quantity[]"]');
      qty.title = type === 'sale' ? `Available stock: ${p.stock}` : '';
      qty.focus();
      qty.select();
      updateTotals(type);
    }

    input.addEventListener('input', renderMatches);
    input.addEventListener('focus', renderMatches);
    input.addEventListener('keydown', ev => {
      if (open) {
        const items = [...results.children];
        if (ev.key === 'ArrowDown') { ev.preventDefault(); highlight = Math.min(highlight + 1, items.length - 1); }
        else if (ev.key === 'ArrowUp') { ev.preventDefault(); highlight = Math.max(highlight - 1, 0); }
        else if (ev.key === 'Enter') { ev.preventDefault(); const p = PRODUCTS.find(p => p.id === items[highlight]?.dataset.id); if (p) select(p); return; }
        else if (ev.key === 'Escape') { close(); return; }
        items.forEach((el, j) => el.classList.toggle('active', j === highlight));
        return;
      }
      if (ev.key === 'Escape') { input.blur(); }
    });
    document.addEventListener('click', ev => { if (!wrap.contains(ev.target)) close(); });
    return wrap;
  }

  function addRow(type) {
    const tbody = document.querySelector(`#${type}Items tbody`);
    const tr = document.createElement('tr');
    tr.innerHTML = `
      <td class="row-no text-center">${tbody.children.length + 1}</td>
      <td style="min-width:260px">
        <input type="hidden" name="product_id[]" value="">
        <div class="product-search-host"></div>
      </td>
      <td><input type="text" name="hs_code[]" class="form-control form-control-sm" placeholder="HS"></td>
      <td style="min-width:200px"><input type="text" name="description[]" class="form-control form-control-sm" placeholder="Description"></td>
      <td><input type="number" step="0.001" min="0.001" name="quantity[]" class="form-control form-control-sm qty" value="1"></td>
      <td style="width:80px"><input type="text" name="unit[]" class="form-control form-control-sm" placeholder="Unit"></td>
      <td><input type="number" step="0.001" min="0" name="package_quantity[]" class="form-control form-control-sm pkg-qty" value="0"></td>
      <td style="width:80px"><input type="text" name="package_unit[]" class="form-control form-control-sm" placeholder="Pkg unit"></td>
      <td><input type="number" step="0.01" min="0" name="unit_price[]" class="form-control form-control-sm price" value="0"></td>
      <td><input type="number" step="0.01" min="0" max="100" name="discount_percent[]" class="form-control form-control-sm disc" value="0"></td>
      <td><input type="number" step="0.01" min="0" name="vat_rate[]" class="form-control form-control-sm vat" value="${DEFAULT_VAT}"></td>
      <td class="line-amount text-end text-nowrap">0.00</td>
      <td><a href="#" class="btn btn-sm btn-outline-danger remove-row" title="Remove row"><i class="bi bi-x"></i></a></td>`;
    tbody.appendChild(tr);
    tr.querySelector('.product-search-host').appendChild(buildSearchInput(type, tr));

    tr.querySelector('.remove-row').addEventListener('click', ev => {
      ev.preventDefault();
      tr.remove();
      renumber(type);
      updateTotals(type);
    });

    const inputs = ['qty', 'price', 'disc', 'vat', 'pkg-qty'].map(cls => tr.querySelector('.' + cls)).filter(Boolean);
    inputs.forEach(el => el.addEventListener('input', () => updateTotals(type)));

    const price = tr.querySelector('.price');
    tr.querySelector('input[name="quantity[]"]').addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { ev.preventDefault(); price.focus(); price.select(); }
    });
    price.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { ev.preventDefault(); addRow(type); }
    });
    return tr;
  }

  function renumber(type) {
    document.querySelectorAll(`#${type}Items tbody tr`).forEach((tr, i) => {
      tr.querySelector('.row-no').textContent = i + 1;
    });
  }

  function updateTotals(type) {
    const tbody = document.querySelector(`#${type}Items tbody`);
    if (!tbody) return;
    let subtotal = 0, totalDiscount = 0, totalVat = 0;
    const unitTotals = {};
    tbody.querySelectorAll('tr').forEach(tr => {
      const qty = parseFloat(tr.querySelector('.qty').value) || 0;
      const price = parseFloat(tr.querySelector('.price').value) || 0;
      const gross = qty * price;
      const discPct = parseFloat(tr.querySelector('.disc').value) || 0;
      const vatPct = parseFloat(tr.querySelector('.vat').value) || 0;
      const discAmt = gross * discPct / 100;
      const taxable = gross - discAmt;
      const vatAmt = taxable * vatPct / 100;
      subtotal += gross;
      totalDiscount += discAmt;
      totalVat += vatAmt;
      tr.querySelector('.line-amount').textContent = fmt(taxable + vatAmt);
      const unit = tr.querySelector('input[name="unit[]"]').value.trim();
      if (unit) unitTotals[unit] = (unitTotals[unit] || 0) + qty;
    });
    const discount = (parseFloat(document.getElementById(type + 'Discount')?.value) || 0) + totalDiscount;
    const taxable = subtotal - discount;
    const grand = taxable + totalVat;
    const set = (id, v) => { const el = document.getElementById(id); if (el) el.textContent = fmt(v); };
    set(type + 'Subtotal', subtotal);
    set(type + 'Discount', discount);
    set(type + 'Taxable', taxable);
    set(type + 'Tax', totalVat);
    set(type + 'GrandTotal', grand);
    const unitSummary = Object.entries(unitTotals).map(([u, q]) => `${q} ${u}`).join(' + ');
    const unitEl = document.getElementById(type + 'UnitTotals');
    if (unitEl) unitEl.textContent = unitSummary ? `Total Quantity: ${unitSummary}` : '';
    syncCashPaid(type);
  }

  function syncCashPaid(type) {
    const saleType = document.querySelector('select[name="sale_type"]');
    const paidEl = document.querySelector('input[name="paid_amount"]');
    if (!saleType || !paidEl) return;
    if (saleType.value === 'CASH') {
      const grand = parseFloat(document.getElementById(type + 'GrandTotal')?.textContent.replace(/,/g, '')) || 0;
      paidEl.value = grand.toFixed(2);
      paidEl.disabled = true;
      paidEl.title = 'Cash sales are fully paid automatically';
    } else {
      paidEl.disabled = false;
      paidEl.title = '';
    }
  }

  function wirePartyPan(type) {
    const name = type === 'sale' ? 'customer' : 'supplier';
    const select = document.querySelector(`select[name="${name}"]`);
    const panInput = document.querySelector('input[name="party_pan"]');
    if (!select || !panInput) return;
    const apply = () => {
      const party = PARTIES.find(p => p.id === parseInt(select.value, 10));
      if (party) panInput.value = party.pan || '';
    };
    select.addEventListener('change', apply);
    apply();
  }

  function wireBsDate(type) {
    // Tally-style: the BS (Miti) date is the editable field; the AD date
    // input stays hidden and is filled in by converting the BS date.
    const name = type === 'sale' ? 'sale_date' : 'purchase_date';
    const dateInput = document.querySelector('input[name="' + name + '"]');
    const bsInput = document.getElementById(type + 'BsDate');
    if (!dateInput || !bsInput) return;

    const setBs = bs => { if (bs) bsInput.value = bs; };

    const convertBsToAd = () => {
      const bs = bsInput.value.trim();
      if (!bs) return;
      fetch(`/billing/convert-date/?bs=${encodeURIComponent(bs)}`)
        .then(r => r.json())
        .then(d => { dateInput.value = d.ad || ''; })
        .catch(() => {});
    };
    const convertAdToBs = () => {
      if (!dateInput.value) return;
      fetch(`/billing/convert-date/?date=${encodeURIComponent(dateInput.value)}`)
        .then(r => r.json())
        .then(d => setBs(d.bs))
        .catch(() => {});
    };

    const localToday = () => {
      const t = new Date();
      return `${t.getFullYear()}-${String(t.getMonth() + 1).padStart(2, '0')}-${String(t.getDate()).padStart(2, '0')}`;
    };

    bsInput.addEventListener('input', convertBsToAd);
    bsInput.addEventListener('change', convertBsToAd);
    bsInput.addEventListener('blur', convertBsToAd);
    bsInput.addEventListener('keydown', ev => {
      if (ev.key === 'Enter') { ev.preventDefault(); convertBsToAd(); }
    });

    // Guard against a fast submit racing the async conversion: if the BS
    // date is filled but the hidden AD date is still empty, convert first
    // and then submit (the server also converts BS -> AD as a fallback).
    let conversionAttempted = false;
    const form = document.querySelector('form');
    form?.addEventListener('submit', ev => {
      const bs = bsInput.value.trim();
      if (!bs || dateInput.value || conversionAttempted) return;
      conversionAttempted = true;
      ev.preventDefault();
      fetch(`/billing/convert-date/?bs=${encodeURIComponent(bs)}`)
        .then(r => r.json())
        .then(d => { dateInput.value = d.ad || ''; })
        .catch(() => {})
        .finally(() => form.requestSubmit());
    });
    bsInput.addEventListener('input', () => { conversionAttempted = false; });

    // On load: if the form already has an AD date (edit / re-render after an
    // error) show its BS equivalent, otherwise default to today.
    if (dateInput.value) {
      convertAdToBs();
    } else {
      fetch(`/billing/convert-date/?date=${encodeURIComponent(localToday())}`)
        .then(r => r.json())
        .then(d => { setBs(d.bs); convertBsToAd(); })
        .catch(() => {});
    }
  }

  function wireShortcuts(type) {
    const bsInput = document.getElementById(type + 'BsDate');
    const partySelect = document.querySelector('select[name="' + (type === 'sale' ? 'customer' : 'supplier') + '"]');
    document.addEventListener('keydown', ev => {
      const tag = document.activeElement?.tagName;
      const typing = tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT';
      if (ev.key === 'F2') { ev.preventDefault(); bsInput?.focus(); }
      else if (ev.key === 'F4') { ev.preventDefault(); partySelect?.focus(); }
      else if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 's') {
        if (typing) { ev.preventDefault(); document.querySelector('form')?.requestSubmit(); }
      }
    });
  }

  window.initItemsForm = function (type) {
    addRow(type);
    const addBtn = document.getElementById('add' + type.charAt(0).toUpperCase() + type.slice(1) + 'Row');
    addBtn?.addEventListener('click', ev => { ev.preventDefault(); addRow(type); });
    ['discount', 'tax_rate'].forEach(name => {
      document.querySelector(`input[name="${name}"]`)?.addEventListener('input', () => updateTotals(type));
    });
    document.querySelector('select[name="sale_type"]')?.addEventListener('change', () => updateTotals(type));
    wirePartyPan(type);
    wireBsDate(type);
    wireShortcuts(type);
  };

  window.formatMoney = fmt;
})();