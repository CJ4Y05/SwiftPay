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
    stopCamera();
    document.getElementById("order-form").hidden = true;
    document.getElementById("order-done").hidden = false;
    document.getElementById("done-receipt").textContent = data.receipt_no;
    document.getElementById("done-total").textContent = peso.format(parseFloat(data.total));
    document.getElementById("done-change").textContent = peso.format(parseFloat(data.change));
    var printLink = document.getElementById("done-print");
    if (data.receipt_url) {
      printLink.href = data.receipt_url;
    } else {
      printLink.hidden = true;
    }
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

    // Find a product by its barcode and add it. Returns a message for the cashier.
  function addByBarcode(code) {
    if (finished) return { ok: false, text: "Start a new sale first" };

    var tile = Array.prototype.find.call(
      grid.querySelectorAll(".product"),
      function (t) { return t.dataset.barcode === code; }
    );
    if (!tile) return { ok: false, text: "No product with barcode " + code };
    if (tile.disabled) return { ok: false, text: tile.dataset.name + " is out of stock" };

    var line = cart[tile.dataset.id];
    if (line && line.qty >= line.stock) {
      return { ok: false, text: "No more stock for " + tile.dataset.name };
    }

    addToCart(tile);
    return { ok: true, text: "Added: " + tile.dataset.name };
  }

  // Barcode scanners (and typing) end with Enter
  barcodeBox.addEventListener("keydown", function (e) {
    if (e.key !== "Enter") return;
    e.preventDefault();
    var code = barcodeBox.value.trim();
    barcodeBox.value = "";
    if (!code) return;
    var result = addByBarcode(code);
    barcodeBox.placeholder = result.ok ? "Scan barcode" : result.text;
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

  // ---- Camera scanning (zxing-wasm) ----

  var cameraPanel = document.getElementById("camera-panel");
  var cameraBtn = document.getElementById("camera-btn");
  var cameraMsg = document.getElementById("camera-msg");
  var videoEl = document.getElementById("camera-video");
  var frameCanvas = document.createElement("canvas");
  var frameCtx = frameCanvas.getContext("2d", { willReadFrequently: true });

  var READ_OPTIONS = {
    formats: ["EAN13", "EAN8", "UPCA", "UPCE", "Code128", "Code39", "QRCode"],
    tryInvert: false,
    maxNumberOfSymbols: 1
  };

  var cameraStream = null;
  var cameraAttempt = 0; // changes on every start and stop, so a slow start can't turn the camera back on
  var scanTimer = null;
  var readerReady = null;
  var startedAt = 0;
  var lastCode = "";
  var lastSeen = 0;
  var lastResultAt = 0;
  var cameraInfo = "";

  function cameraMessage(text, kind) {
    cameraMsg.textContent = text;
    cameraMsg.className = "camera-msg" + (kind ? " " + kind : "");
  }

  function cartCount() {
    return Object.keys(cart).reduce(function (n, id) { return n + cart[id].qty; }, 0);
  }

  // Runs every time the camera reads a barcode
  function onScan(text) {
    var now = Date.now();
    // The same code still in front of the camera is ignored until it has been away a moment
    var repeat = text === lastCode && now - lastSeen < 1500;
    lastCode = text;
    lastSeen = now;
    if (repeat) return;

    var result = addByBarcode(text);
    var count = cartCount();
    var summary = result.ok
      ? " · Order: " + count + " item" + (count === 1 ? "" : "s") + ", " + money(totalCents)
      : "";
    cameraMessage(result.text + summary, result.ok ? "ok" : "bad");
    lastResultAt = now;
  }

  // Load the scanner engine (.wasm) once
  function prepareReader() {
    if (!readerReady) {
      readerReady = fetch(cameraPanel.dataset.wasmUrl)
        .then(function (res) {
          if (!res.ok) throw new Error("Could not load the scanner file");
          return res.arrayBuffer();
        })
        .then(function (buffer) {
          return ZXingWASM.prepareZXingModule({
            overrides: { wasmBinary: buffer },
            fireImmediately: true
          });
        })
        .catch(function (err) {
          readerReady = null; // allow a retry
          throw err;
        });
    }
    return readerReady;
  }

  function stopStream(stream) {
    if (stream) stream.getTracks().forEach(function (t) { t.stop(); });
  }

  function stopCamera() {
    cameraAttempt += 1;
    clearTimeout(scanTimer);
    stopStream(cameraStream);
    cameraStream = null;
    videoEl.srcObject = null;
    cameraPanel.hidden = true;
    cameraBtn.textContent = "Scan with camera";
  }

  function showLookingHint() {
    if (Date.now() - lastResultAt < 3000) return; // a scan message is still showing
    var seconds = (Date.now() - startedAt) / 1000;
    cameraMessage(
      "Camera " + cameraInfo + " · " +
      (seconds > 8
        ? "Still looking… fill most of the width with the barcode, keep it upright, and hold it steady until the bars look sharp."
        : "Looking for a barcode…")
    );
  }

  // Grab one picture from the video, look for a barcode, then repeat
  function scanFrame() {
    if (!cameraStream) return;
    var w = videoEl.videoWidth;
    var h = videoEl.videoHeight;
    if (videoEl.readyState < 2 || !w) {
      scanTimer = setTimeout(scanFrame, 100);
      return;
    }

    if (frameCanvas.width !== w) frameCanvas.width = w;
    if (frameCanvas.height !== h) frameCanvas.height = h;
    frameCtx.drawImage(videoEl, 0, 0, w, h);
    var image = frameCtx.getImageData(0, 0, w, h);

    ZXingWASM.readBarcodes(image, READ_OPTIONS)
      .then(function (results) {
        if (!cameraStream) return;
        if (results.length && results[0].text) onScan(results[0].text);
        else showLookingHint();
      })
      .catch(function (err) { console.error(err); })
      .then(function () {
        if (cameraStream) scanTimer = setTimeout(scanFrame, 100);
      });
  }

  function startCamera() {
    cameraPanel.hidden = false;
    cameraBtn.textContent = "Close camera";

    if (typeof ZXingWASM === "undefined") {
      cameraMessage("The scanner library did not load. Check the script tag and the vendor files.", "bad");
      return;
    }
    if (!window.isSecureContext || !navigator.mediaDevices) {
      cameraMessage("The camera only works on localhost or HTTPS.", "bad");
      return;
    }

    cameraMessage("Starting camera…");
    var attempt = ++cameraAttempt;
    var stream = null;

    navigator.mediaDevices.getUserMedia({
      audio: false,
      video: {
        facingMode: { ideal: "environment" },
        width: { ideal: 1920 },
        height: { ideal: 1080 }
      }
    })
      .then(function (s) {
        stream = s;
        if (attempt !== cameraAttempt) { stopStream(s); return false; } // closed meanwhile
        return prepareReader().then(function () { return true; });
      })
      .then(function (ready) {
        if (!ready) return;
        if (attempt !== cameraAttempt) { stopStream(stream); return; }

        cameraStream = stream;
        videoEl.srcObject = stream;

        var track = stream.getVideoTracks()[0];
        try {
          // Ask for continuous autofocus where the camera supports it
          track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }).catch(function () {});
        } catch (e) { /* not supported */ }
        var settings = track.getSettings();
                cameraInfo = settings.width ? settings.width + "×" + settings.height : "";

        return videoEl.play().then(function () {
          startedAt = Date.now();
          lastResultAt = 0;
          cameraMessage("Camera " + cameraInfo + ". Looking for a barcode…");
          scanFrame();
        });
      })
      .catch(function (err) {
        console.error(err);
        if (attempt !== cameraAttempt) return;
        stopStream(stream);
        cameraStream = null;
        cameraMessage("Could not start the camera or the scanner. Allow camera access and reload the page. If it keeps failing, press F12 and check the Console.", "bad");
      });
  }

  cameraBtn.addEventListener("click", function () {
    if (cameraPanel.hidden) startCamera(); else stopCamera();
  });
  document.getElementById("camera-close").addEventListener("click", stopCamera);