/* Shared logic for invoice line-item forms (purchases, sales, transfers). */
(function () {
  const PRODUCTS = window.PRODUCTS_DATA || [];

  function fmt(n) {
    return (parseFloat(n) || 0).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  }

  function addRow(type) {
    const tbody = document.querySelector(`#${type}Items tbody`);
    const row = document.createElement('tr');
    row.innerHTML = `
      <td>
        <input type="hidden" name="product_id[]" value="">
        <input type="text" class="form-control form-control-sm" placeholder="Search product..." list="${type}ProductList">
        <datalist id="${type}ProductList"></datalist>
      </td>
      <td class="text-muted small">—</td>
      <td><input type="number" step="0.001" min="0.001" name="quantity[]" class="form-control form-control-sm qty" value="1"></td>
      <td><input type="number" step="0.01" min="0" name="unit_price[]" class="form-control form-control-sm price" value="0"></td>
      <td class="line-total text-end text-nowrap">0.00</td>
      <td><a href="#" class="btn btn-sm btn-outline-danger remove-row"><i class="bi bi-x"></i></a></td>`;
    tbody.appendChild(row);
    const nameInput = row.querySelector('input[list]');
    const hidden = row.querySelector('input[name="product_id[]"]');
    const datalist = row.querySelector('datalist');
    const priceInput = row.querySelector('.price');
    const qtyInput = row.querySelector('.qty');

    datalist.innerHTML = PRODUCTS.map(p => `<option value="${p.name}" data-id="${p.id}" data-price="${p.sellingPrice}" data-stock="${p.stock}"></option>`).join('');

    nameInput.addEventListener('input', function () {
      const opt = [...datalist.options].find(o => o.value === this.value);
      if (opt) {
        hidden.value = opt.dataset.id;
        priceInput.value = opt.dataset.price;
        qtyInput.step = '0.001';
        qtyInput.setAttribute('max', opt.dataset.stock);
        qtyInput.title = `Available stock: ${opt.dataset.stock}`;
      } else if (PRODUCTS.length === 0) {
        hidden.value = this.value;
      }
    });

    row.querySelector('.remove-row').addEventListener('click', ev => {
      ev.preventDefault();
      row.remove();
      updateTotals(type);
    });

    [qtyInput, priceInput].forEach(el => el.addEventListener('input', () => updateTotals(type)));
    if (type === 'sale') {
      qtyInput.addEventListener('blur', function () {
        const max = parseFloat(this.getAttribute('max'));
        const val = parseFloat(this.value);
        if (max && val > max) {
          alert(`Available stock: ${max}`);
          this.value = max;
          updateTotals(type);
        }
      });
    }
  }

  function updateTotals(type) {
    const tbody = document.querySelector(`#${type}Items tbody`);
    if (!tbody) return;
    let subtotal = 0;
    tbody.querySelectorAll('tr').forEach(tr => {
      const qty = parseFloat(tr.querySelector('.qty').value) || 0;
      const price = parseFloat(tr.querySelector('.price').value) || 0;
      const total = qty * price;
      tr.querySelector('.line-total').textContent = fmt(total);
      subtotal += total;
    });
    const discount = parseFloat(document.getElementById(type + 'Discount')?.value) || 0;
    const taxRate = parseFloat(document.getElementById(type + 'TaxRate')?.value) || 0;
    const taxable = subtotal - discount;
    const tax = taxable * taxRate / 100;
    const grand = taxable + tax;
    const subEl = document.getElementById(type + 'Subtotal');
    const taxEl = document.getElementById(type + 'Tax');
    const grandEl = document.getElementById(type + 'GrandTotal');
    if (subEl) subEl.textContent = subtotal.toFixed(2);
    if (taxEl) taxEl.textContent = tax.toFixed(2);
    if (grandEl) grandEl.textContent = grand.toFixed(2);
  }

  window.initItemsForm = function (type) {
    addRow(type);
    const addBtn = document.getElementById('add' + type.charAt(0).toUpperCase() + type.slice(1) + 'Row');
    addBtn?.addEventListener('click', ev => { ev.preventDefault(); addRow(type); });
    ['discount', 'tax_rate'].forEach(name => {
      const el = document.querySelector(`input[name="${name}"]`);
      el?.addEventListener('input', () => updateTotals(type));
    });
  };

  window.formatMoney = fmt;
})();