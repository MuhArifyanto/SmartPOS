document.addEventListener("DOMContentLoaded", () => {
  const buttons = document.querySelectorAll(".product-choice");
  const list = document.querySelector("#cart-items");
  const subtotalEl = document.querySelector("#cart-subtotal");
  const discountInput = document.querySelector("#discount");
  const discountPreviewEl = document.querySelector("#cart-discount-preview");
  const totalEl = document.querySelector("#cart-total");
  const paymentInput = document.querySelector("#payment");
  const changeEl = document.querySelector("#cart-change");
  const dataEl = document.querySelector("#cart-data");
  const form = document.querySelector("#checkout-form");
  const searchInput = document.querySelector("#kasir-search");

  if (!buttons.length || !list || !form) return;

  const cart = {};
  const money = (n) => "Rp" + Number(n || 0).toLocaleString("id-ID");

  function computeSummary() {
    let subtotal = 0;
    Object.values(cart).forEach((item) => {
      subtotal += item.price * item.qty;
    });

    const rawDiscount = parseInt(discountInput?.value || "0", 10);
    const discount = Number.isNaN(rawDiscount) ? 0 : rawDiscount;
    const total = Math.max(0, subtotal - Math.max(0, discount));

    const rawPayment = parseInt(paymentInput?.value || "0", 10);
    const payment = Number.isNaN(rawPayment) ? 0 : rawPayment;
    const change = payment - total;

    if (subtotalEl) subtotalEl.textContent = money(subtotal);
    if (discountPreviewEl) discountPreviewEl.textContent = "-" + money(Math.max(0, discount));
    if (totalEl) totalEl.textContent = money(total);
    if (changeEl) {
      if (!paymentInput?.value) {
        changeEl.textContent = "Rp0";
        changeEl.className = "fw-semibold num text-muted";
      } else if (change < 0) {
        changeEl.textContent = "Kurang " + money(Math.abs(change));
        changeEl.className = "fw-semibold num text-danger";
      } else {
        changeEl.textContent = money(change);
        changeEl.className = "fw-semibold num text-success";
      }
    }

    return { subtotal, discount, total, payment };
  }

  function draw() {
    list.innerHTML = "";
    const entries = Object.values(cart);

    if (!entries.length) {
      list.innerHTML =
        '<div class="empty-state py-3"><i class="bi bi-cart-x"></i><p class="mb-0 small">Belum ada produk di keranjang.</p></div>';
    } else {
      entries.forEach((item) => {
        const row = document.createElement("div");
        row.className = "cart-line d-flex justify-content-between align-items-center gap-2";
        row.innerHTML = `
          <div>
            <div class="fw-semibold">${item.name}</div>
            <small class="text-muted num">${money(item.price)} × ${item.qty} = <b>${money(item.price * item.qty)}</b></small>
          </div>
          <div class="d-flex align-items-center gap-1">
            <button type="button" class="btn btn-sm btn-outline-secondary" data-dec="${item.id}" title="Kurangi">−</button>
            <button type="button" class="btn btn-sm btn-outline-secondary" data-inc="${item.id}" title="Tambah">+</button>
            <button type="button" class="btn btn-sm btn-outline-danger" data-remove="${item.id}" title="Hapus">×</button>
          </div>
        `;
        list.append(row);
      });
    }

    dataEl.value = entries.map((i) => `${i.id}:${i.qty}`).join(",");
    computeSummary();
  }

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const id = btn.dataset.id;
      if (!cart[id]) {
        cart[id] = {
          id,
          name: btn.dataset.name,
          price: Number(btn.dataset.price),
          qty: 0,
          stock: Number(btn.dataset.stock),
        };
      }
      if (cart[id].qty < cart[id].stock) {
        cart[id].qty += 1;
      } else {
        alert(`Stok ${cart[id].name} hanya tersisa ${cart[id].stock}.`);
      }
      draw();
    });
  });

  list.addEventListener("click", (e) => {
    const incId = e.target.dataset.inc;
    const decId = e.target.dataset.dec;
    const remId = e.target.dataset.remove;

    if (incId && cart[incId]) {
      if (cart[incId].qty < cart[incId].stock) {
        cart[incId].qty += 1;
      } else {
        alert(`Stok ${cart[incId].name} maksimal ${cart[incId].stock}.`);
      }
      draw();
    } else if (decId && cart[decId]) {
      cart[decId].qty -= 1;
      if (cart[decId].qty <= 0) delete cart[decId];
      draw();
    } else if (remId && cart[remId]) {
      delete cart[remId];
      draw();
    }
  });

  if (discountInput) discountInput.addEventListener("input", computeSummary);
  if (paymentInput) paymentInput.addEventListener("input", computeSummary);

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      const term = searchInput.value.trim().toLowerCase();
      document.querySelectorAll(".product-item-col").forEach((col) => {
        const text = (col.dataset.search || "").toLowerCase();
        col.style.display = text.includes(term) ? "" : "none";
      });
    });
  }

  form.addEventListener("submit", (e) => {
    if (!Object.keys(cart).length) {
      e.preventDefault();
      alert("Keranjang masih kosong.");
      return;
    }
    const { subtotal, discount, total, payment } = computeSummary();
    if (discount < 0) {
      e.preventDefault();
      alert("Diskon tidak boleh bernilai negatif.");
      return;
    }
    if (discount > subtotal) {
      e.preventDefault();
      alert("Diskon tidak boleh melebihi subtotal transaksi.");
      return;
    }
    if (payment < total) {
      e.preventDefault();
      alert("Jumlah bayar masih kurang dari total transaksi.");
    }
  });

  draw();
});
