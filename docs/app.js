const STORAGE_KEY = "snm-prakashan-books";
const USERS_KEY = "snm-prakashan-users";
const SESSION_KEY = "snm-prakashan-session";
const STOCK_TRACKING_KEY = "snm-prakashan-stock-tracking";
const app = document.getElementById("app");
const title = document.getElementById("page-title");
const flash = document.getElementById("flash");

const seed = [
  {id:1,title:"Python Programming",author:"John Smith",category:"Programming",isbn:"978000000001",quantity:15,price:450,supplier:"ABC Books"},
  {id:2,title:"Database Systems",author:"Jane Doe",category:"Computer Science",isbn:"978000000002",quantity:8,price:520,supplier:"XYZ Suppliers"},
  {id:3,title:"Web Development",author:"Alex Brown",category:"Programming",isbn:"978000000003",quantity:3,price:399,supplier:"ABC Books"}
];

function loadBooks() {
  try {
    const value = JSON.parse(localStorage.getItem(STORAGE_KEY));
    if (Array.isArray(value)) return value;
  } catch (_) {}
  localStorage.setItem(STORAGE_KEY, JSON.stringify(seed));
  return seed;
}
let books = loadBooks();
function localDate() {
  const date = new Date();
  return `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,"0")}-${String(date.getDate()).padStart(2,"0")}`;
}
function loadStockTracking() {
  try {
    const tracking = JSON.parse(localStorage.getItem(STOCK_TRACKING_KEY));
    if (tracking && typeof tracking.trackingStart === "string"
      && Array.isArray(tracking.openings) && Array.isArray(tracking.movements)) return tracking;
  } catch (_) {}
  return null;
}
let stockTracking = loadStockTracking();
function saveStockTracking() {
  localStorage.setItem(STOCK_TRACKING_KEY, JSON.stringify(stockTracking));
}
function recordStockMovement(book, movementType, quantity) {
  if (quantity <= 0) return;
  stockTracking.movements.push({
    bookId: book.id,
    bookTitle: book.title,
    movementType,
    quantity,
    date: localDate()
  });
  saveStockTracking();
}
function addStockOpening(book, quantity) {
  const capturedAt = localDate();
  stockTracking.openings.push({bookId:book.id,bookTitle:book.title,quantity:0,capturedAt});
  recordStockMovement(book, "adjustment_in", quantity);
  saveStockTracking();
}
function initializeStockTracking() {
  const today = localDate();
  if (!stockTracking) {
    stockTracking = {
      trackingStart: today,
      openings: books.map(book => ({
        bookId: book.id,
        bookTitle: book.title,
        quantity: Number(book.quantity),
        capturedAt: today
      })),
      movements: []
    };
    saveStockTracking();
    return;
  }
  const openingIds = new Set(stockTracking.openings.map(opening => opening.bookId));
  books.filter(book => !openingIds.has(book.id)).forEach(book => addStockOpening(book, Number(book.quantity)));
}
initializeStockTracking();
function save() { localStorage.setItem(STORAGE_KEY, JSON.stringify(books)); }
function money(value) { return `₹${Number(value).toFixed(2)}`; }
function normalizeISBN(value) { return String(value || "").replace(/[^0-9Xx]/g,"").toUpperCase(); }
function validISBN(value) { return /^(97[89]\d{10}|\d{9}[\dX])$/.test(normalizeISBN(value)); }
function findByISBN(value) { value = normalizeISBN(value); return books.find(book => normalizeISBN(book.isbn) === value); }
function notify(message) { flash.textContent = message; flash.hidden = false; setTimeout(() => flash.hidden = true, 3500); }

function getUsers() {
  try {
    const users = JSON.parse(localStorage.getItem(USERS_KEY));
    return Array.isArray(users) ? users : [];
  } catch (_) { return []; }
}

function getSession() {
  try { return JSON.parse(localStorage.getItem(SESSION_KEY)); }
  catch (_) { return null; }
}

async function hashPassword(password, salt) {
  const encoder = new TextEncoder();
  const baseKey = await crypto.subtle.importKey("raw", encoder.encode(password), "PBKDF2", false, ["deriveBits"]);
  const bits = await crypto.subtle.deriveBits({
    name: "PBKDF2",
    salt: encoder.encode(salt),
    iterations: 100000,
    hash: "SHA-256"
  }, baseKey, 256);
  return Array.from(new Uint8Array(bits), byte => byte.toString(16).padStart(2, "0")).join("");
}

function showAuth(mode) {
  document.body.classList.add("auth-mode");
  const isRegister = mode === "register";
  app.innerHTML = `
    <div class="auth-page">
      <section class="auth-card">
        <span class="eyebrow">SNM PRAKASHAN</span>
        <h1>${isRegister ? "Create Account" : "Welcome Back"}</h1>
        <p class="subtitle">${isRegister ? "Register to manage the book inventory." : "Sign in to manage the book inventory."}</p>
        <form id="auth-form" class="auth-form">
          ${isRegister ? `<label>Full Name<input name="name" autocomplete="name" required></label>` : ""}
          <label>Email<input name="email" type="email" autocomplete="email" required></label>
          <label>Password<input name="password" type="password" autocomplete="${isRegister ? "new-password" : "current-password"}" minlength="6" required></label>
          ${isRegister ? `<label>Confirm Password<input name="confirm" type="password" autocomplete="new-password" minlength="6" required></label>` : ""}
          <div id="auth-error" class="auth-error" hidden></div>
          <button class="btn primary" type="submit">${isRegister ? "Register" : "Login"}</button>
        </form>
        <p class="auth-switch">${isRegister ? "Already have an account?" : "New user?"}
          <a href="#${isRegister ? "login" : "register"}">${isRegister ? "Login" : "Register"}</a>
        </p>
      </section>
    </div>`;
  document.title = `${isRegister ? "Register" : "Login"} | SNM Prakashan`;

  document.getElementById("auth-form").addEventListener("submit", async event => {
    event.preventEvent?.();
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    const error = document.getElementById("auth-error");
    error.hidden = true;

    if (isRegister) {
      if (data.password !== data.confirm) {
        error.textContent = "Passwords do not match.";
        error.hidden = false;
        return;
      }
      const users = getUsers();
      const email = data.email.trim().toLowerCase();
      if (users.some(user => user.email === email)) {
        error.textContent = "An account with this email already exists.";
        error.hidden = false;
        return;
      }
      const salt = `${Date.now()}-${email}`;
      const passwordHash = await hashPassword(data.password, salt);
      users.push({name:data.name.trim(),email,passwordHash,salt});
      localStorage.setItem(USERS_KEY, JSON.stringify(users));
      localStorage.setItem(SESSION_KEY, JSON.stringify({name:data.name.trim(),email}));
      location.hash = "#dashboard";
      return;
    }

    const email = data.email.trim().toLowerCase();
    const isDefaultAdmin = email === "snmpublication@gmail.com" && data.password === "admin123";
    if (isDefaultAdmin) {
      localStorage.setItem(SESSION_KEY, JSON.stringify({name:"Administrator",email}));
      location.hash = "#dashboard";
      return;
    }

    const user = getUsers().find(item => item.email === email);
    if (!user || await hashPassword(data.password, user.salt) !== user.passwordHash) {
      error.textContent = "Invalid email or password.";
      error.hidden = false;
      return;
    }
    localStorage.setItem(SESSION_KEY, JSON.stringify({name:user.name,email:user.email}));
    location.hash = "#dashboard";
  });
}

function showInventoryLayout() {
  document.body.classList.remove("auth-mode");
  document.title = "SNM Prakashan | Book Inventory";
  const session = getSession();
  if (session) {
    const header = document.querySelector("header");
    let account = header.querySelector(".account-actions");
    if (!account) {
      account = document.createElement("div");
      account.className = "account-actions";
      header.insertBefore(account, header.querySelector(".btn.primary"));
    }
    account.innerHTML = `<span>${escapeHtml(session.name)}</span><button type="button" class="logout-button" id="logout">Logout</button>`;
    document.getElementById("logout").addEventListener("click", () => {
      localStorage.removeItem(SESSION_KEY);
      location.hash = "#login";
    });
  }
}

function dashboard() {
  title.textContent = "Dashboard";
  const stock = books.reduce((sum,book) => sum + Number(book.quantity),0);
  const value = books.reduce((sum,book) => sum + Number(book.quantity) * Number(book.price),0);
  const low = books.filter(book => Number(book.quantity) <= 5).length;
  app.innerHTML = `<p class="subtitle">Overview of your book inventory.</p>
    <div class="stats">
      <div class="stat"><span class="statlabel">Title Count</span><div class="number">${books.length}</div><span class="hint">Distinct books</span></div>
      <div class="stat"><span class="statlabel">Total Stock</span><div class="number">${stock}</div><span class="hint">Copies available</span></div>
      <div class="stat"><span class="statlabel">Low Stock</span><div class="number">${low}</div><span class="hint">At or below 5 copies</span></div>
      <div class="stat"><span class="statlabel">Inventory Value</span><div class="number">${money(value)}</div><span class="hint">Current stock value</span></div>
    </div>${table(books.slice().reverse().slice(0,6), true)}`;
}

function table(rows, recent=false) {
  return `<section class="panel"><div class="panelhead"><div><h2>${recent ? "Recent Books" : "All Books"}</h2><p>${rows.length} result(s)</p></div>${recent ? "" : `<div class="search"><input id="search" placeholder="Search title, author, ISBN…"><button class="btn" id="search-button">Search</button></div>`}</div>
    <div class="tablewrap"><table><thead><tr><th>Book details</th><th>Category</th><th>Supplier</th><th>Stock</th><th>Price</th><th>Actions</th></tr></thead><tbody>
    ${rows.map(book => `<tr><td><strong>${escapeHtml(book.title)}</strong><small>${escapeHtml(book.author)} · ISBN ${escapeHtml(book.isbn || "—")}</small></td><td>${escapeHtml(book.category)}</td><td>${escapeHtml(book.supplier || "—")}</td><td><span class="pill ${book.quantity<=5?"low":"good"}">${book.quantity}</span></td><td>${money(book.price)}</td><td class="actions"><a class="link" href="#edit/${book.id}">Edit</a><button class="delete" data-delete="${book.id}">Delete</button></td></tr>`).join("") || `<tr><td colspan="6">No books found.</td></tr>`}</tbody></table></div></section>`;
}

function booksPage() {
  title.textContent = "Books Inventory";
  app.innerHTML = `<p class="subtitle">Manage your catalog, quantities, and stock movements.</p>${table(books)}`;
  const search = document.getElementById("search");
  const renderSearch = () => {
    const q = search.value.toLowerCase();
    const rows = books.filter(book => [book.title,book.author,book.isbn].join(" ").toLowerCase().includes(q));
    app.innerHTML = `<p class="subtitle">Manage your catalog, quantities, and stock movements.</p>${table(rows)}`;
    const newSearch = document.getElementById("search");
    newSearch.value = q;
    newSearch.addEventListener("input", renderSearch);
  };
  search.addEventListener("input", renderSearch);
  bindDeleteButtons();
}

function escapeHtml(value) {
  const element = document.createElement("span");
  element.textContent = value == null ? "" : value;
  return element.innerHTML;
}

function bindDeleteButtons() {
  document.querySelectorAll("[data-delete]").forEach(button => button.addEventListener("click", () => {
    if (!confirm("Delete this book?")) return;
    const book = books.find(item => item.id === Number(button.dataset.delete));
    if (book) recordStockMovement(book, "adjustment_out", Number(book.quantity));
    books = books.filter(book => book.id !== Number(button.dataset.delete));
    save(); notify("Book deleted."); route();
  }));
}

function formPage(id) {
  const book = id ? books.find(item => item.id === Number(id)) : null;
  title.textContent = book ? "Edit Book" : "Add New Book";
  app.innerHTML = `<p class="subtitle">Enter book details and stock information.</p>
    <section class="panel formpanel"><form id="book-form" class="bookform">
      <label>Book Title *<input name="title" required value="${escapeHtml(book?.title || "")}"></label>
      <label>Author *<input name="author" required value="${escapeHtml(book?.author || "")}"></label>
      <label>Category<input name="category" value="${escapeHtml(book?.category || "General")}"></label>
      <label>ISBN<input name="isbn" id="isbn" value="${escapeHtml(book?.isbn || "")}"></label>
      <label>Quantity<input name="quantity" type="number" min="0" required value="${book?.quantity ?? 0}"></label>
      <label>Unit Price (₹)<input name="price" type="number" min="0" step="0.01" required value="${book?.price ?? 0}"></label>
      <label class="wide">Supplier<input name="supplier" value="${escapeHtml(book?.supplier || "")}"></label>
      <div class="formactions"><a class="btn" href="#books">Cancel</a><button class="btn primary">Save Book</button></div>
    </form></section>
    <section class="panel scanner" style="margin-top:18px"><h2>ISBN Barcode</h2><div class="scanner-actions"><button type="button" class="btn primary" id="start-camera">Scan with camera</button><button type="button" class="btn" id="stop-camera" hidden>Stop</button></div><div id="reader" class="reader" hidden></div><p class="scanner-status" id="scanner-status">Camera or HID scanner can fill the ISBN field.</p></section>`;
  document.getElementById("book-form").addEventListener("submit", event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    if (!data.title.trim() || !data.author.trim()) return;
    const record = {...data,title:data.title.trim(),author:data.author.trim(),isbn:normalizeISBN(data.isbn),quantity:Math.max(0,Number(data.quantity)),price:Math.max(0,Number(data.price))};
    if (book) {
      const quantityChange = record.quantity - Number(book.quantity);
      Object.assign(book,record);
      if (quantityChange > 0) recordStockMovement(book, "adjustment_in", quantityChange);
      if (quantityChange < 0) recordStockMovement(book, "adjustment_out", Math.abs(quantityChange));
    } else {
      record.id = Math.max(0,...books.map(item => item.id),...stockTracking.openings.map(item => item.bookId))+1;
      books.push(record);
      addStockOpening(record, record.quantity);
    }
    save(); notify(book ? "Book updated." : "Book added."); location.hash = "#books";
  });
  setupScanner(document.getElementById("isbn"), "start-camera", "stop-camera", "reader", "scanner-status");
}

let activeCamera = null;
async function stopCamera(readerId) {
  if (activeCamera) { try { await activeCamera.stop(); } catch (_) {} activeCamera.clear(); activeCamera=null; }
  const reader=document.getElementById(readerId); if(reader) reader.hidden=true;
}

function setupScanner(isbnInput,startId,stopId,readerId,statusId,onMatch) {
  const start=document.getElementById(startId), stop=document.getElementById(stopId), reader=document.getElementById(readerId), status=document.getElementById(statusId);
  start?.addEventListener("click", async () => {
    if (!window.Html5Qrcode) { status.textContent="Camera library unavailable."; return; }
    reader.hidden=false; start.hidden=true; stop.hidden=false;
    activeCamera=new Html5Qrcode(readerId);
    try {
      await activeCamera.start({facingMode:"environment"},{fps:10,qrbox:{width:280,height:180},formatsToSupport:[Html5QrcodeSupportedFormats.EAN_13,Html5QrcodeSupportedFormats.EAN_8]},async code=>{
        const isbn=normalizeISBN(code); if(validISBN(isbn)) { isbnInput.value=isbn; status.textContent=`Scanned ISBN ${isbn}.`; if(onMatch) onMatch(findByISBN(isbn)); }
        else status.textContent="Scanned barcode is not a valid ISBN.";
        await stopCamera(readerId); start.hidden=false; stop.hidden=true;
      });
    } catch (_) { status.textContent="Could not access the camera."; await stopCamera(readerId); start.hidden=false; stop.hidden=true; }
  });
  stop?.addEventListener("click",async()=>{await stopCamera(readerId);start.hidden=false;stop.hidden=true;});
  let buffer="",last=0;
  document.onkeydown=event=>{
    if(event.key==="Enter"&&buffer.length>=10){event.preventDefault();const isbn=normalizeISBN(buffer);if(validISBN(isbn)){isbnInput.value=isbn;status.textContent=`Scanned ISBN ${isbn}.`;if(onMatch)onMatch(findByISBN(isbn));}buffer="";}
    if(/^[0-9Xx]$/.test(event.key)){const now=Date.now();if(now-last>80)buffer="";buffer+=event.key;last=now;}
  };
}

function stockPage(action) {
  title.textContent=action==="purchase"?"Purchase Books":"Sell Books";
  app.innerHTML=`<p class="subtitle">Purchase or sell books manually or with a barcode.</p>
    <section class="panel manual"><h2>Manual Entry</h2><form id="manual-form" class="manual-grid">
      <label>Book<select id="manual-isbn" required><option value="">Select a book</option>${books.map(book=>`<option value="${book.isbn}" ${!book.isbn?"disabled":""}>${escapeHtml(book.title)} — ${escapeHtml(book.isbn)} (Stock: ${book.quantity})</option>`).join("")}</select></label>
      <label>Quantity<input id="manual-amount" type="number" min="1" value="1" required></label>
      <button class="btn ${action==="purchase"?"primary":"danger"}">${action==="purchase"?"Purchase Stock":"Sell Stock"}</button>
    </form></section>
    <section class="panel scanner" style="margin-top:18px"><h2>Barcode Entry</h2><div class="scanner-actions"><button type="button" class="btn primary" id="start-camera">Scan with camera</button><button type="button" class="btn" id="stop-camera" hidden>Stop</button></div><div id="reader" class="reader" hidden></div><p class="scanner-status" id="scanner-status">Waiting for barcode.</p>
      <form id="scan-form" class="scanner-form" hidden><label>Book<input id="scanned-book" readonly></label><label>Quantity<input id="scan-amount" type="number" min="1" value="1" required></label><button class="btn ${action==="purchase"?"primary":"danger"}">${action==="purchase"?"Purchase":"Sell"}</button></form>
    </section>`;
  document.getElementById("manual-form").addEventListener("submit",event=>{event.preventDefault();stockAction(action,normalizeISBN(document.getElementById("manual-isbn").value),Number(document.getElementById("manual-amount").value));});
  const barcodeInput={value:""};
  setupScanner(barcodeInput,"start-camera","stop-camera","reader","scanner-status",book=>{
    if(!book){document.getElementById("scanner-status").textContent="No matching inventory book.";document.getElementById("scan-form").hidden=true;return;}
    document.getElementById("scanned-book").value=`${book.title} — Stock: ${book.quantity}`;document.getElementById("scan-form").hidden=false;
  });
  document.getElementById("scan-form").addEventListener("submit",event=>{
    event.preventDefault();const book=findByISBN(barcodeInput.value);if(book)stockAction(action,book.isbn,Number(document.getElementById("scan-amount").value));
  });
  document.getElementByListener = null;
}

function stockAction(action,isbn,amount) {
  if(!Number.isInteger(amount)||amount<=0){notify("Enter a positive quantity.");return;}
  const book=findByISBN(isbn);
  if(!book){notify("No matching inventory book.");return;}
  if(action==="sell"&&amount>book.quantity){notify(`Not enough stock for ${book.title}.`);return;}
  book.quantity += action==="purchase"?amount:-amount;
  recordStockMovement(book, action==="purchase"?"purchase":"sale", amount);
  save();notify(`${action==="purchase"?"Purchased":"Sold"} ${amount} copy/copies of ${book.title}.`);
  location.hash="#books";
}

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value)) return false;
  const parsed = new Date(`${value}T00:00:00Z`);
  return !Number.isNaN(parsed.getTime()) && parsed.toISOString().slice(0,10) === value;
}

function invoiceStockPage(requestedFrom, requestedTo) {
  title.textContent = "Invoice Stock Report";
  const today = localDate();
  const trackingStart = stockTracking.trackingStart || today;
  let dateFrom = requestedFrom || trackingStart;
  let dateTo = requestedTo || today;
  let notice = `Stock movement tracking starts on ${trackingStart}; earlier movements are unavailable in this browser demo.`;

  if (!validDate(dateFrom)) dateFrom = trackingStart;
  if (!validDate(dateTo)) dateTo = today;
  if (dateFrom < trackingStart) {
    dateFrom = trackingStart;
    notice = `Stock movement history is available only from ${trackingStart}.`;
  }
  const validRange = dateFrom <= dateTo;
  const rows = validRange
    ? stockTracking.openings
      .filter(opening => opening.capturedAt <= dateTo)
      .map(opening => {
        const movements = stockTracking.movements.filter(
          movement => movement.bookId === opening.bookId && movement.date <= dateTo
        );
        const inRange = movements.filter(movement => movement.date >= dateFrom);
        const beforeRange = movements.filter(movement => movement.date < dateFrom);
        const total = (type, list) => list
          .filter(movement => movement.movementType === type)
          .reduce((sum,movement) => sum + movement.quantity, 0);
        const openingQuantity = opening.quantity
          + total("purchase", beforeRange) + total("adjustment_in", beforeRange)
          - total("sale", beforeRange) - total("adjustment_out", beforeRange);
        const purchased = total("purchase", inRange);
        const sold = total("sale", inRange);
        const adjustmentIn = total("adjustment_in", inRange);
        const adjustmentOut = total("adjustment_out", inRange);
        const latestMovement = movements[movements.length - 1];
        const currentBook = books.find(book => book.id === opening.bookId);
        return {
          bookTitle: currentBook?.title || latestMovement?.bookTitle || opening.bookTitle,
          openingQuantity,
          purchased,
          sold,
          adjustmentIn,
          adjustmentOut,
          closingQuantity: openingQuantity + purchased + adjustmentIn - sold - adjustmentOut
        };
      })
      .sort((left,right) => left.bookTitle.localeCompare(right.bookTitle))
    : [];
  const summary = rows.reduce((result,row) => {
    result.openingQuantity += row.openingQuantity;
    result.purchased += row.purchased;
    result.sold += row.sold;
    result.adjustmentIn += row.adjustmentIn;
    result.adjustmentOut += row.adjustmentOut;
    result.closingQuantity += row.closingQuantity;
    return result;
  }, {openingQuantity:0,purchased:0,sold:0,adjustmentIn:0,adjustmentOut:0,closingQuantity:0});

  app.innerHTML = `<p class="subtitle">See opening stock, purchases, sales, adjustments, and closing stock by book.</p>
    <div class="report-note">${escapeHtml(notice)}</div>
    <section class="panel formpanel">
      <form class="invoice-filters" id="invoice-stock-filters">
        <label>From date<input type="date" name="date_from" value="${dateFrom}" required></label>
        <label>To date<input type="date" name="date_to" value="${dateTo}" required></label>
        <div class="invoice-filter-actions">
          <a class="btn" href="#invoice-stock">Reset</a>
          <button class="btn primary" type="submit">Apply Dates</button>
        </div>
      </form>
    </section>
    <section class="stats report-stats">
      <div class="stat"><div class="statlabel">Opening units</div><div class="number">${summary.openingQuantity}</div></div>
      <div class="stat"><div class="statlabel">Purchased</div><div class="number">${summary.purchased}</div></div>
      <div class="stat"><div class="statlabel">Sold</div><div class="number">${summary.sold}</div></div>
      <div class="stat"><div class="statlabel">Closing units</div><div class="number">${summary.closingQuantity}</div></div>
    </section>
    <section class="panel">
      <div class="panelhead"><div><h2>Stock Movement Summary</h2><p>${dateFrom} through ${dateTo} · Other stock in/out includes manual adjustments.</p></div></div>
      <div class="tablewrap"><table>
        <thead><tr><th>Book</th><th>Opening stock</th><th>Purchased</th><th>Sold</th><th>Other stock in</th><th>Other stock out</th><th>Closing stock</th></tr></thead>
        <tbody>${rows.map(row => `<tr>
          <td><strong>${escapeHtml(row.bookTitle)}</strong></td>
          <td>${row.openingQuantity}</td><td>${row.purchased}</td><td>${row.sold}</td>
          <td>${row.adjustmentIn}</td><td>${row.adjustmentOut}</td><td><strong>${row.closingQuantity}</strong></td>
        </tr>`).join("") || `<tr><td colspan="7">${validRange ? "No stock records are available for this date range." : "Choose a valid date range to view stock movements."}</td></tr>`}</tbody>
        ${rows.length ? `<tfoot><tr><th>Total</th><th>${summary.openingQuantity}</th><th>${summary.purchased}</th><th>${summary.sold}</th><th>${summary.adjustmentIn}</th><th>${summary.adjustmentOut}</th><th>${summary.closingQuantity}</th></tr></tfoot>` : ""}
      </table></div>
    </section>`;

  document.getElementById("invoice-stock-filters").addEventListener("submit", event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.currentTarget));
    location.hash = `#invoice-stock/${data.date_from}/${data.date_to}`;
  });
}

function route() {
  const [page,routeId,dateFrom]=location.hash.slice(1).split("/");
  if(page==="login"||page==="register"){
    showAuth(page);
    return;
  }
  if(!getSession()){
    location.hash="#login";
    return;
  }
  showInventoryLayout();
  document.querySelectorAll("[data-nav]").forEach(link=>link.classList.toggle("active",link.dataset.nav===location.hash.slice(1).split("/")[0]));
  if(page==="books")booksPage();
  else if(page==="add")formPage();
  else if(page==="edit")formPage(routeId);
  else if(page==="purchase")stockPage("purchase");
  else if(page==="sell")stockPage("sell");
  else if(page==="invoice-stock")invoiceStockPage(routeId,dateFrom);
  else dashboard();
}
window.addEventListener("hashchange",route);
route();
