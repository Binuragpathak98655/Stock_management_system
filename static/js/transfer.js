/* Line-item form for stock transfers. */
(function () {
  const PRODUCTS = window.PRODUCTS_DATA || [];

  function addRow() {
    const tbody = document.querySelector('#transferItems tbody');
    const row = document.createElement('tr');
    row.innerHTML = `
      <td>
        <input type="hidden" name="product_id[]" value="">
        <input type="text" class="form-control form-control-sm" placeholder="Search product..." list="transferProductList">
        <datalist id="transferProductList"></datalist>
      </td>
      <td class="available text-end text-muted small">—</td>
      <td><input type="number" step="0.001" min="0.001" name="quantity[]" class="form-control form-control-sm"></td>
      <td><a href="#" class="btn btn-sm btn-outline-danger remove-row"><i class="bi bi-x"></i></a></td>`;
    tbody.appendChild(row);
    const nameInput = row.querySelector('input[list]');
    const hidden = row.querySelector('input[name="product_id[]"]');
    const datalist = row.querySelector('datalist');
    const qtyInput = row.querySelector('input[name="quantity[]"]');
    const availCell = row.querySelector('.available');

    datalist.innerHTML = PRODUCTS.map(p => `<option value="${p.name}" data-id="${p.id}" data-stock="${p.stock}"></option>`).join('');

    nameInput.addEventListener('input', function () {
      const opt = [...datalist.options].find(o => o.value === this.value);
      if (opt) {
        hidden.value = opt.dataset.id;
        availCell.textContent = opt.dataset.stock;
        qtyInput.max = opt.dataset.stock;
        qtyInput.title = `Available: ${opt.dataset.stock}`;
      }
    });
    qtyInput.addEventListener('blur', function () {
      const max = parseFloat(this.max);
      if (max && parseFloat(this.value) > max) {
        alert(`Available stock: ${max}`);
        this.value = max;
      }
    });
    row.querySelector('.remove-row').addEventListener('click', ev => { ev.preventDefault(); row.remove(); });
  }

  document.getElementById('addTransferRow').addEventListener('click', ev => { ev.preventDefault(); addRow(); });
  addRow();
})();