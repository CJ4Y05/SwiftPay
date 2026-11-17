(function () {
  "use strict";

  var peso = new Intl.NumberFormat("en-PH", { style: "currency", currency: "PHP" });

  // Prices already include 12% VAT, so the VAT part of a total is 12/112 of it
  var VAT_PART = 12 / 112;

  // The cart: { productId: { id, name, cents, stock, qty } }
  // Money is kept in centavos (whole numbers) to avoid rounding errors.
  var cart = {};
  var activeCategory = "";
  var method = "cash";
  var totalCents = 0;
  var busy = false;      // true while a sale is being sent
  var finished = false;  // true after a sale is saved

  var grid = document.getElementById("product-grid");
  var searchBox = document.getElementById("search");
  var barcodeBox = document.getElementById("barcode");
  var filters = document.getElementById("filters");
  var linesBox = document.getElementById("cart-lines");
  var emptyNote = document.getElementById("cart-empty");
  var orderCard = document.getElementById("order-card");
  var methods = document.getElementById("methods");
  var cashFields = document.getElementById("cash-fields");
  var receivedBox = document.getElementById("received");
  var changeEl = document.getElementById("change");
  var refField = document.getElementById("ref-field");
  var referenceBox = document.getElementById("reference");
  var payBtn = document.getElementById("pay-btn");
  var errorBox = document.getElementById("pay-error");

  function money(cents) {
    return peso.format(cents / 100);
  }

  // Build elements with textContent, so product names can never inject HTML
  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function qtyButton(symbol, action, label) {
    var b = el("button", "", symbol);
    b.type = "button";
    b.dataset.act = action;
    b.setAttribute("aria-label", label);
    return b;
  }

  function setText(id, cents) {
    document.getElementById(id).textContent = money(cents);
  }

  function receivedCents() {
    var n = parseFloat(receivedBox.value.replace(/[^0-9.]/g, ""));
    return isNaN(n) ? 0 : Math.round(n * 100);
  }

  function showError(message) {
    errorBox.textContent = message;
    errorBox.hidden = false;
  }

  // Enable or disable the Pay button and update the change
  function updatePay() {
    var hasItems = Object.keys(cart).length > 0;
    var ok = hasItems && !busy;

    if (method === "cash") {
      var change = receivedCents() - totalCents;
      changeEl.textContent = money(Math.max(change, 0));
      ok = ok && change >= 0;
    }

    payBtn.disabled = !ok;
    payBtn.textContent = hasItems ? "Pay " + money(totalCents) : "Pay";
  }

  function render() {
    linesBox.textContent = "";
    var subtotal = 0;
    var ids = Object.keys(cart);

    ids.forEach(function (id) {
      var line = cart[id];
      subtotal += line.cents * line.qty;

      var row = el("div", "cart-line");
      row.dataset.id = id;

      var info = el("div", "cart-info");
      info.appendChild(el("b", "", line.name));
      info.appendChild(el("span", "muted", money(line.cents) + " each"));

      var qty = el("div", "qty");
      qty.appendChild(qtyButton("−", "dec", "Decrease quantity"));
      qty.appendChild(el("span", "", String(line.qty)));
      qty.appendChild(qtyButton("+", "inc", "Increase quantity"));

      row.appendChild(info);
      row.appendChild(qty);
      row.appendChild(el("b", "", money(line.cents * line.qty)));
      linesBox.appendChild(row);
    });

    totalCents = subtotal; // no discounts yet
    emptyNote.hidden = ids.length > 0;
    errorBox.hidden = true;
    setText("subtotal", subtotal);
    setText("vat", Math.round(subtotal * VAT_PART));
    setText("total", totalCents);
    updatePay();
  }

  function addToCart(tile) {
    if (finished) return;
    var id = tile.dataset.id;
    if (!cart[id]) {
      cart[id] = {
        id: id,
        name: tile.dataset.name,
        cents: Math.round(parseFloat(tile.dataset.price) * 100),
        stock: parseInt(tile.dataset.stock, 10),
        qty: 0
      };
    }
    if (cart[id].qty < cart[id].stock) cart[id].qty += 1;
    render();
  }

  function applyFilters() {
    var q = searchBox.value.trim().toLowerCase();
    grid.querySelectorAll(".product").forEach(function (tile) {
      var textOk = !q || tile.dataset.search.indexOf(q) !== -1;
      var categoryOk = !activeCategory || tile.dataset.category === activeCategory;
      tile.hidden = !(textOk && categoryOk);
    });
  }

  // ---- Sending the sale ----

  function csrfToken() {
    return document.querySelector("[name=csrfmiddlewaretoken]").value;
  }

  function showDone(data) {
    finished = true;
    document.getElementById("order-form").hidden = true;
    document.getElementById("order-done").hidden = false;
    document.getElementById("done-receipt").textContent = data.receipt_no;
    document.getElementById("done-total").textContent = peso.format(parseFloat(data.total));
    document.getElementById("done-change").textContent = peso.format(parseFloat(data.change));
  }

  function stopBusy() {
    busy = false;
    updatePay();
  }

  payBtn.addEventListener("click", function () {
    if (busy || finished) return;
    busy = true;
    errorBox.hidden = true;
    updatePay();

    var amount = method === "cash" ? receivedCents() : totalCents;
    var body = {
      cart: Object.keys(cart).map(function (id) {
        return { product_id: id, quantity: cart[id].qty };
      }),
      payments: [{
        method: method,
        amount: (amount / 100).toFixed(2),
        reference: referenceBox.value.trim()
      }]
    };

    fetch(orderCard.dataset.payUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
      body: JSON.stringify(body)
    })
      .then(function (res) {
        return res.json().then(
          function (data) { return { status: res.status, ok: res.ok, data: data }; },
          function () { return { status: res.status, ok: false, data: {} }; }
        );
      })
      .then(function (result) {
        if (result.ok) {
          showDone(result.data);
          return;
        }
        if (result.status === 400 || result.status === 403) {
          showError(result.data.error || "The sale could not be completed.");
        } else {
          showError("Something went wrong. Check the sales list before trying again.");
        }
        stopBusy();
      })
      .catch(function () {
        showError("Connection problem. The sale may or may not have been saved. Check the sales list before trying again.");
        stopBusy();
      });
  });

  // ---- Clicks and typing ----

  grid.addEventListener("click", function (e) {
    var tile = e.target.closest(".product");
    if (tile && !tile.disabled) addToCart(tile);
  });

  linesBox.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    var id = btn.closest(".cart-line").dataset.id;
    var line = cart[id];
    if (btn.dataset.act === "inc" && line.qty < line.stock) line.qty += 1;
    if (btn.dataset.act === "dec") {
      line.qty -= 1;
      if (line.qty <= 0) delete cart[id];
    }
    render();
  });

  filters.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    activeCategory = btn.dataset.category;
    filters.querySelectorAll("button").forEach(function (b) {
      b.classList.toggle("light", b !== btn);
    });
    applyFilters();
  });

  searchBox.addEventListener("input", applyFilters);

  // Barcode scanners type the code and press Enter
  barcodeBox.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    e.preventDefault();
    var code = barcodeBox.value.trim();
    barcodeBox.value = "";
    if (!code) return;
    var tile = Array.prototype.find.call(
      grid.querySelectorAll(".product"),
      function (t) { return t.dataset.barcode === code; }
    );
    if (tile && !tile.disabled) {
      addToCart(tile);
      barcodeBox.placeholder = "Scan barcode";
    } else {
      barcodeBox.placeholder = "Not available: " + code;
    }
  });

  // Payment method buttons
  methods.addEventListener("click", function (e) {
    var btn = e.target.closest("button");
    if (!btn) return;
    method = btn.dataset.method;
    methods.querySelectorAll("button").forEach(function (b) {
      b.classList.toggle("light", b !== btn);
    });
    cashFields.hidden = method !== "cash";
    refField.hidden = method === "cash";
    updatePay();
  });

  receivedBox.addEventListener("input", updatePay);

  document.getElementById("clear-cart").addEventListener("click", function () {
    cart = {};
    render();
  });

  // After a sale, reload so stock numbers come fresh from the server
  document.getElementById("new-sale").addEventListener("click", function () {
    window.location.reload();
  });

  render();
})();