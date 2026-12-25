document.addEventListener("DOMContentLoaded", () => {
  // Delegasi konfirmasi aman untuk seluruh form dengan atribut data-confirm
  document.querySelectorAll("form[data-confirm]").forEach((confirmForm) => {
    confirmForm.addEventListener("submit", (e) => {
      const message = confirmForm.dataset.confirm || "Yakin ingin melanjutkan?";
      if (!window.confirm(message)) {
        e.preventDefault();
      }
    });
  });

  // Delegasi tombol cetak tanpa inline onclick (mendukung CSP ketat)
  document.querySelectorAll("[data-print]").forEach((printBtn) => {
    printBtn.addEventListener("click", () => window.print());
  });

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

  function createEmptyCartState() {
    const empty = document.createElement("div");
    empty.className = "empty-state py-3";
    const icon = document.createElement("i");
    icon.className = "bi bi-cart-x";
    const text = document.createElement("p");
    text.className = "mb-0 small";
    text.textContent = "Belum ada produk di keranjang.";
    empty.append(icon, text);
    return empty;
  }

  function createCartButton(label, dataAttr, id, className, title) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = className;
    btn.dataset[dataAttr] = id;
    btn.title = title;
    btn.textContent = label;
    return btn;
  }

  function draw() {
    list.innerHTML = "";
    const entries = Object.values(cart);

    if (!entries.length) {
      list.append(createEmptyCartState());
    } else {
      entries.forEach((item) => {
        const row = document.createElement("div");
        row.className = "cart-line d-flex justify-content-between align-items-center gap-2";

        const info = document.createElement("div");
        const nameEl = document.createElement("div");
        nameEl.className = "fw-semibold";
        nameEl.textContent = item.name;

        const detailEl = document.createElement("small");
        detailEl.className = "text-muted num";
        detailEl.append(`${money(item.price)} × ${item.qty} = `);
        const lineTotalEl = document.createElement("b");
        lineTotalEl.textContent = money(item.price * item.qty);
        detailEl.append(lineTotalEl);
        info.append(nameEl, detailEl);

        const actions = document.createElement("div");
        actions.className = "d-flex align-items-center gap-1";
        actions.append(
          createCartButton("−", "dec", item.id, "btn btn-sm btn-outline-secondary", "Kurangi"),
          createCartButton("+", "inc", item.id, "btn btn-sm btn-outline-secondary", "Tambah"),
          createCartButton("×", "remove", item.id, "btn btn-sm btn-outline-danger", "Hapus")
        );

        row.append(info, actions);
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
    const incBtn = e.target.closest("[data-inc]");
    const decBtn = e.target.closest("[data-dec]");
    const remBtn = e.target.closest("[data-remove]");
    const incId = incBtn?.dataset.inc;
    const decId = decBtn?.dataset.dec;
    const remId = remBtn?.dataset.remove;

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

  // Client-side pagination pada daftar produk kasir agar keranjang tidak hilang saat pindah halaman
  const productCols = Array.from(document.querySelectorAll(".product-item-col"));
  const paginationList = document.querySelector("#kasir-pagination");
  const pageInfoEl = document.querySelector("#kasir-page-info");
  const paginationFooter = document.querySelector("#kasir-pagination-footer");
  const emptySearchEl = document.querySelector("#kasir-empty-search");
  const PER_PAGE = 8;
  let currentPage = 1;

  function createPageItem(label, targetPage, { active = false, disabled = false } = {}) {
    const li = document.createElement("li");
    li.className = "page-item";
    if (active) li.classList.add("active");
    if (disabled) li.classList.add("disabled");

    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = "page-link num";
    btn.textContent = label;
    if (disabled) {
      btn.disabled = true;
    } else {
      btn.addEventListener("click", () => {
        currentPage = targetPage;
        renderProductPage();
      });
    }
    li.append(btn);
    return li;
  }

  function renderProductPage() {
    if (!productCols.length) return;
    const term = (searchInput?.value || "").trim().toLowerCase();
    const matched = productCols.filter((col) => {
      const text = (col.dataset.search || "").toLowerCase();
      return text.includes(term);
    });

    const totalItems = matched.length;
    const totalPages = Math.max(1, Math.ceil(totalItems / PER_PAGE));
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    const startIdx = (currentPage - 1) * PER_PAGE;
    const endIdx = startIdx + PER_PAGE;
    const visibleSet = new Set(matched.slice(startIdx, endIdx));

    productCols.forEach((col) => {
      col.style.display = visibleSet.has(col) ? "" : "none";
    });

    if (emptySearchEl) {
      emptySearchEl.classList.toggle("d-none", totalItems > 0);
    }

    if (paginationFooter) {
      paginationFooter.classList.toggle("d-none", totalItems === 0);
    }

    if (pageInfoEl) {
      if (totalItems > 0) {
        const displayStart = startIdx + 1;
        const displayEnd = Math.min(endIdx, totalItems);
        pageInfoEl.textContent = `Menampilkan ${displayStart}–${displayEnd} dari ${totalItems} produk (Halaman ${currentPage} dari ${totalPages})`;
      } else {
        pageInfoEl.textContent = "";
      }
    }

    if (paginationList) {
      paginationList.innerHTML = "";
      if (totalPages > 1) {
        paginationList.append(
          createPageItem("« Prev", currentPage - 1, { disabled: currentPage <= 1 })
        );
        for (let p = 1; p <= totalPages; p += 1) {
          paginationList.append(
            createPageItem(String(p), p, { active: p === currentPage })
          );
        }
        paginationList.append(
          createPageItem("Next »", currentPage + 1, { disabled: currentPage >= totalPages })
        );
      }
    }
  }

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      currentPage = 1;
      renderProductPage();
    });
    // Cegah tombol Enter di kolom pencarian tidak sengaja mengirim transaksi
    searchInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") e.preventDefault();
    });
  }

  renderProductPage();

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
