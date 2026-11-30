type User = { user_id: number; full_name: string; email: string; role: "ADMIN" | "CUSTOMER" };
type Category = { category_id: number; category_name: string };
type Product = Category & {
  product_id: number; product_name: string; sku: string; description: string | null;
  price: string; discount_percent: string; tax_percent: string; unit_total: string;
  stock: number; reorder_level: number; image_path: string | null;
};
type CartItem = Pick<Product, "product_id" | "product_name" | "stock" | "image_path"> & { quantity: number; line_total: string };
type Cart = { items: CartItem[]; total: string };
type Order = { order_id: number; order_date: string; order_status: string; total_amount: string; can_cancel: number };
type OrderDetail = Order & { items: Pick<CartItem, "product_name" | "quantity" | "line_total">[] };
type Row = Record<string, string | number | null>;

const select = <T extends HTMLElement>(selector: string): T => document.querySelector<T>(selector)!;
const main = select<HTMLElement>("#main");
const dialog = select<HTMLDialogElement>("#dialog");
const search = select<HTMLFormElement>("#search");
const query = select<HTMLInputElement>("#query");
const image = "/product-image.webp";
const money = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const date = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" });
const moneyText = (value: string | number) => money.format(Number(value));
const dateText = (value: string) => value ? date.format(new Date(value)) : "—";
const esc = (value: unknown) => String(value ?? "").replace(/[&<>"']/g, char =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]!);
const message = (error: unknown) => error instanceof Error ? error.message : "Something went wrong. Try again.";
const iconPaths: Record<string, string> = {
  search: '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 4.5 4.5"/>',
  user: '<circle cx="12" cy="8" r="3.5"/><path d="M5 21v-2a7 7 0 0 1 14 0v2"/>',
  bag: '<path d="M5 8h14l1 13H4L5 8Z"/><path d="M9 9V6a3 3 0 0 1 6 0v3"/>',
  box: '<path d="m3 7 9-4 9 4v10l-9 4-9-4V7Zm0 0 9 4 9-4m-9 4v10"/>',
  shield: '<path d="M12 22s8-4 8-12V6l-8-3-8 3v4c0 8 8 12 8 12Z"/><path d="m8.5 12 2.5 2.5 4.5-5"/>',
  list: '<path d="M7 5h13M7 12h13M7 19h13M3 5h.01M3 12h.01M3 19h.01"/>',
  close: '<path d="m6 6 12 12M18 6 6 18"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  minus: '<path d="M5 12h14"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3m3 0-1 13H7L6 7m4 4v5m4-5v5"/>',
};
const icon = (name: string) => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${iconPaths[name] ?? ""}</svg>`;
select("[data-icon=search]").innerHTML = icon("search");

async function api<T>(path: string, method = "GET", data?: unknown): Promise<T> {
  const response = await fetch(`/api/${path}`, {
    method,
    ...(method === "GET" ? {} : data instanceof FormData
      ? { headers: { "X-Storefront-Upload": "1" }, body: data }
      : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(data ?? {}) }),
  });
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.error ?? "The request could not be completed.");
  return result as T;
}

const CART_KEY = "everyday-guest-cart";
let guest: Record<string, number> = {};
try {
  const saved = JSON.parse(localStorage.getItem(CART_KEY) ?? "{}");
  if (saved && typeof saved === "object" && !Array.isArray(saved)) {
    for (const [id, quantity] of Object.entries(saved)) {
      if (/^\d+$/.test(id) && Number(id) <= 2147483647 && typeof quantity === "number"
          && Number.isInteger(quantity) && quantity > 0 && quantity <= 9999) guest[id] = quantity;
    }
  }
} catch { /* A browser can disable local storage. */ }
let user: User | null = null;
let products: Product[] = [];
let categories: Category[] = [];
let cart: Cart = { items: [], total: "0.00" };
let catalogError = "";
let category = 0;
let minPrice = "";
let maxPrice = "";
let onlyStock = false;
let sort = "featured";
let timer: number | undefined;
let renderVersion = 0;
let busy = false;
let lastConfirmation: number | undefined;
let modalInvoker: HTMLElement | null = null;
let previewUrl: string | undefined;
let ready = false;

function saveGuest() {
  try { localStorage.setItem(CART_KEY, JSON.stringify(guest)); } catch { /* Keep the in-memory cart. */ }
}

async function loadCatalog() {
  try {
    ({ products, categories } = await api<{ products: Product[]; categories: Category[] }>("catalog"));
    catalogError = "";
  } catch (error) { catalogError = message(error); }
}

async function loadCart() {
  if (user?.role === "CUSTOMER") cart = await api<Cart>("cart");
}

async function syncGuest() {
  if (user?.role !== "CUSTOMER" || !Object.keys(guest).length) return;
  const items = Object.entries(guest).map(([id, quantity]) => ({ product_id: Number(id), quantity }));
  const { skipped } = await api<{ skipped: number[] }>("cart/merge", "POST", { items });
  guest = {};
  saveGuest();
  if (skipped.length) notify("Unavailable products were removed from your guest cart.");
}

function notify(text: string) {
  select("#toast").textContent = text;
  window.clearTimeout(timer);
  timer = window.setTimeout(() => { select("#toast").textContent = ""; }, 4500);
}

const route = () => location.hash.slice(1) || "home";
function go(path: string) {
  if (route() === path) void render();
  else location.hash = path;
}

function accountNav() {
  const count = user?.role === "CUSTOMER"
    ? cart.items.reduce((sum, item) => sum + item.quantity, 0)
    : Object.values(guest).reduce((sum, quantity) => sum + quantity, 0);
  select("#account").innerHTML = `
    ${user?.role === "ADMIN" ? '<a class="nav-action" href="#admin/overview">Admin</a>' : ""}
    ${user?.role === "CUSTOMER" ? `<a class="nav-action" href="#orders">${icon("list")} My orders</a>` : ""}
    ${user ? `<button class="nav-action" data-action="logout" title="Signed in as ${esc(user.full_name)}">${icon("user")} Sign out</button>`
      : `<button class="nav-action" data-action="signin">${icon("user")} Sign in</button>`}
    ${user?.role !== "ADMIN" ? `<a class="nav-action" href="#cart">${icon("bag")} Cart <span class="cart-count">${count}</span></a>` : ""}`;
  select("#categories").innerHTML = [{ category_id: 0, category_name: "All products" }, ...categories]
    .map(item => `<button type="button" class="category-link" data-action="category" data-id="${item.category_id}" ${category === item.category_id && route() === "home" ? 'aria-current="true"' : ""}>${esc(item.category_name)}</button>`).join("");
}

function imageSource(path?: string | null) {
  return path ? `/product-images/${path.split("/").map(encodeURIComponent).join("/")}` : image;
}

function productPicture(path?: string | null, alt = "") {
  return `<div class="card-image"><img data-product-image src="${imageSource(path)}" alt="${esc(alt)}"></div>`;
}

document.addEventListener("error", event => {
  const target = event.target;
  if (target instanceof HTMLImageElement && target.hasAttribute("data-product-image") && target.getAttribute("src") !== image) {
    target.src = image;
  }
}, true);

function stockLabel(stock: number) {
  return stock > 0 ? `<span class="stock">${stock <= 5 ? `Only ${stock} left` : "In stock"}</span>`
    : '<span class="stock out">Out of stock</span>';
}

function productQuantity(id: number) {
  return user?.role === "CUSTOMER"
    ? cart.items.find(item => item.product_id === id)?.quantity ?? 0
    : guest[id] ?? 0;
}

function cartControl(product: Product, prominent = false) {
  if (user?.role === "ADMIN") return "";
  const { product_id: id, product_name: name, stock } = product;
  const count = productQuantity(id);
  const content = count ? `<div class="cart-stepper" role="group" aria-label="Cart quantity for ${esc(name)}">
      <button type="button" data-action="subtract" data-id="${id}" aria-label="${count === 1 ? "Remove" : "Decrease quantity of"} ${esc(name)}">${icon(count === 1 ? "trash" : "minus")}</button>
      <span class="cart-stepper-count">${count} in cart</span>
      <button type="button" data-action="add" data-id="${id}" aria-label="Add one more ${esc(name)}" ${count >= stock || count >= 9999 ? "disabled" : ""}>${icon("plus")}</button>
    </div>` : `<button class="button ${prominent ? "accent" : "quiet"}" data-action="add" data-id="${id}"
      aria-label="Add ${esc(name)} to cart" ${!stock ? "disabled" : ""}>${icon("bag")} Add to cart</button>`;
  return `<div class="product-cart-control" data-product-cart="${id}" data-prominent="${prominent}">${content}</div>`;
}

function productCard(product: Product) {
  return `<article class="card">
    <a class="card-image" href="#product/${product.product_id}" aria-label="View ${esc(product.product_name)}">
      <img data-product-image src="${imageSource(product.image_path)}" alt="" loading="lazy">
      ${Number(product.discount_percent) > 0 ? `<span class="discount">${Number(product.discount_percent)}% off</span>` : ""}
    </a>
    <div class="card-info">
      <p class="subtle">${esc(product.category_name)}</p>
      <h3><a href="#product/${product.product_id}">${esc(product.product_name)}</a></h3>
      <p class="price">${moneyText(product.unit_total)}</p>
      <p>${stockLabel(product.stock)}</p>
      ${cartControl(product)}
    </div>
  </article>`;
}

function home() {
  const keyword = query.value.trim().toLowerCase();
  const selected = categories.find(item => item.category_id === category);
  const filtered = products.filter(product =>
    (!category || category === product.category_id)
    && (!keyword || [product.product_name, product.category_name, product.description, product.sku]
      .some(field => field?.toLowerCase().includes(keyword)))
    && (!onlyStock || product.stock > 0)
    && (!minPrice || Number(product.unit_total) >= Number(minPrice))
    && (!maxPrice || Number(product.unit_total) <= Number(maxPrice)));
  if (sort === "low") filtered.sort((a, b) => Number(a.unit_total) - Number(b.unit_total));
  if (sort === "high") filtered.sort((a, b) => Number(b.unit_total) - Number(a.unit_total));
  if (sort === "name") filtered.sort((a, b) => a.product_name.localeCompare(b.product_name));
  const featured = products.find(product => /headphone/i.test(product.product_name));
  return `${!keyword && !category ? `
    <section class="hero" aria-label="Featured collection">
      <div class="hero-copy">
        <span class="eyebrow">Shop the catalog</span>
        <h1>Everyday finds,<br>better together.</h1>
        <p>From the tech you use to the things that make home feel like home.</p>
        <button class="button" data-action="browse">Explore products</button>
      </div>
      ${featured ? `<a class="hero-visual" href="#product/${featured.product_id}" aria-label="View ${esc(featured.product_name)}"><img data-product-image src="${imageSource(featured.image_path)}" alt="${esc(featured.product_name)}"></a>`
        : `<div class="hero-visual"><img src="${image}" alt="Black over-ear headphones"></div>`}
    </section>
    <div class="benefits"><span>${icon("box")} Live stock availability</span><span>${icon("bag")} Browse and add to cart as a guest</span><span>${icon("shield")} Demo checkout</span></div>` : ""}
    <section id="catalog" class="catalog" aria-labelledby="catalog-title">
      <aside class="filters">
        <h2>Filters</h2>
        <form id="filters">
          <fieldset><legend>Category</legend>
            ${[{ category_id: 0, category_name: "All products" }, ...categories].map(item =>
              `<label><input type="radio" name="category" value="${item.category_id}" ${category === item.category_id ? "checked" : ""}> ${esc(item.category_name)}</label>`).join("")}
          </fieldset>
          <fieldset><legend>Price range (₹)</legend>
            <div class="range"><input class="control" type="number" name="min" min="0" placeholder="Min" aria-label="Minimum price" value="${esc(minPrice)}">
            <input class="control" type="number" name="max" min="0" placeholder="Max" aria-label="Maximum price" value="${esc(maxPrice)}"></div>
            <button class="button quiet">Apply</button>
          </fieldset>
          <fieldset><legend>Availability</legend><label><input type="checkbox" name="stock" ${onlyStock ? "checked" : ""}> In stock only</label></fieldset>
        </form>
        <button class="text-link" data-action="clear">Clear filters</button>
      </aside>
      <div>
        <div class="catalog-heading">
          <div><h2 id="catalog-title">${keyword ? `Results for “${esc(query.value.trim())}”` : esc(selected?.category_name ?? "Shop all products")}</h2><p class="subtle">${filtered.length} ${filtered.length === 1 ? "product" : "products"}</p></div>
          <select id="sort" class="control" aria-label="Sort products">${Object.entries({ featured: "Featured", low: "Price: low to high", high: "Price: high to low", name: "Name: A to Z" })
            .map(([value, label]) => `<option value="${value}" ${value === sort ? "selected" : ""}>${label}</option>`).join("")}</select>
        </div>
        ${catalogError ? `<p class="error" role="alert">${esc(catalogError)}</p><button class="button quiet" data-action="retry">Retry catalog</button>`
          : filtered.length ? `<div class="cards">${filtered.map(productCard).join("")}</div>`
          : '<p class="notice">No products match. Try another search or clear your filters.</p>'}
      </div>
    </section>`;
}

function productPage(id: number) {
  const product = products.find(item => item.product_id === id);
  if (!product) return `<p class="notice">${esc(catalogError || "This product is unavailable.")} <a class="text-link" href="#home">Back to the catalog</a></p>`;
  return `<div class="page-heading"><a class="text-link" href="#home">All products</a></div>
    <section class="detail">
      ${productPicture(product.image_path, product.image_path ? product.product_name : "")}
      <div class="panel">
        <span class="eyebrow">${esc(product.category_name)}</span><h1>${esc(product.product_name)}</h1>
        <p class="subtle">SKU ${esc(product.sku)}</p>
        <p><strong class="price">${moneyText(product.unit_total)}</strong> <span class="subtle">including tax</span></p>
        <p>${stockLabel(product.stock)}</p>
        ${product.description ? `<p>${esc(product.description)}</p>` : ""}
        ${cartControl(product, true)}
      </div>
    </section>`;
}

function cartPage(checkout = false) {
  const items = user?.role === "CUSTOMER" ? cart.items : Object.entries(guest).map(([id, quantity]) => {
    const product = products.find(item => item.product_id === Number(id));
    return { product_id: Number(id), product_name: product?.product_name ?? "Unavailable product",
      stock: product?.stock ?? 0, image_path: product?.image_path ?? null, quantity,
      line_total: product ? (Number(product.price) * quantity * (1 - Number(product.discount_percent) / 100)
        * (1 + Number(product.tax_percent) / 100)).toFixed(2) : "0.00" };
  });
  const total = user?.role === "CUSTOMER" ? cart.total : items.reduce((sum, item) => sum + Number(item.line_total), 0);
  const unavailable = items.some(item => item.quantity > item.stock);
  return `<div class="page-heading"><div><h1>${checkout ? "Review your order" : "Shopping cart"}</h1><p class="subtle">${items.reduce((sum, item) => sum + item.quantity, 0)} items</p></div><a class="text-link" href="#home">Continue shopping</a></div>
    ${items.length === 0 ? '<p class="notice">Your cart is empty.</p>' : `<div class="cart-layout">
      <section class="panel" aria-label="Cart items">
        ${unavailable ? '<p class="error" role="alert">Some quantities exceed current stock. Update them before placing the order.</p>' : ""}
        ${items.map(item => `<article class="cart-line">
          ${productPicture(item.image_path)}<div><h3><a href="#product/${item.product_id}">${esc(item.product_name)}</a></h3>
          <p class="subtle">${item.quantity > item.stock ? `Only ${item.stock} available` : stockLabel(item.stock)}</p>
          <button class="text-link danger" data-action="remove" data-id="${item.product_id}">Remove</button></div>
          <input class="control quantity" data-id="${item.product_id}" type="number" min="1" max="9999" value="${item.quantity}" aria-label="Quantity for ${esc(item.product_name)}">
          <strong>${moneyText(item.line_total)}</strong>
        </article>`).join("")}
      </section>
      <aside class="panel summary"><h2>Order summary</h2>
        <p class="summary-row"><strong>Total</strong><strong>${moneyText(total)}</strong></p>
        <p class="subtle">Includes applicable tax.</p>
        ${checkout && user?.role === "CUSTOMER" ? `<form id="checkout">
          <label class="field">Demo payment <select name="payment"><option value="success">Simulate approval</option><option value="fail">Simulate decline</option></select></label>
          <p class="subtle">No payment details or real charge.</p>
          <p class="error" data-error hidden role="alert"></p>
          <button class="button accent" ${unavailable ? "disabled" : ""}>Place order</button>
        </form>` : `<button class="button accent" data-action="checkout" ${unavailable && user ? "disabled" : ""}>Continue to checkout</button>`}
      </aside>
    </div>`}`;
}

function showDialog(title: string, content: string) {
  if (!dialog.open) modalInvoker = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  dialog.setAttribute("aria-labelledby", "dialog-title");
  dialog.innerHTML = `<div class="dialog-heading"><h2 id="dialog-title">${esc(title)}</h2><button type="button" class="nav-action" data-action="close" aria-label="Close dialog">${icon("close")}</button></div>${content}`;
  if (!dialog.open) dialog.showModal();
  dialog.querySelector<HTMLElement>("input, select, textarea, .button")?.focus();
}

dialog.addEventListener("close", () => {
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = undefined;
  if (modalInvoker?.isConnected) modalInvoker.focus();
});

function passwordField(name: string, label: string, register: boolean) {
  const id = `auth-${name}`;
  return `<div class="field"><label for="${id}">${label}</label>
    <div class="password-control">
      <input id="${id}" name="${name}" type="password" autocomplete="${register ? "new-password" : "current-password"}" ${register ? 'minlength="8"' : ""} required>
      <button type="button" class="password-toggle" data-action="toggle-password" aria-controls="${id}" aria-label="Show ${label.toLowerCase()}">Show</button>
    </div></div>`;
}

function authForm(register = false, checkout = false) {
  showDialog(register ? "Create an account" : "Sign in", `
    ${checkout ? '<p class="subtle">Sign in or create an account to place your order. Your cart stays with you.</p>' : ""}
    <form id="auth" data-register="${register}" data-checkout="${checkout}">
      ${register ? '<label class="field">Full name <input name="full_name" autocomplete="name" maxlength="100" required></label>' : ""}
      <label class="field">Email <input name="email" type="email" autocomplete="email" maxlength="150" required></label>
      ${register ? '<label class="field">Phone (optional) <input name="phone" type="tel" autocomplete="tel" maxlength="20"></label>' : ""}
      ${passwordField("password", "Password", register)}
      ${register ? passwordField("confirm_password", "Confirm password", true) : ""}
      <p class="error" data-error hidden role="alert"></p>
      <div class="inline"><button class="button accent">${register ? "Create account" : "Sign in"}</button>
      <button type="button" class="text-link" data-action="switch-auth" data-register="${!register}" data-checkout="${checkout}">${register ? "Use an existing account" : "Create an account"}</button></div>
    </form>`);
}

async function orderHistory() {
  if (user?.role !== "CUSTOMER") return '<p class="notice">Sign in as a customer to view orders. <button class="text-link" data-action="signin">Sign in</button></p>';
  const { orders } = await api<{ orders: Order[] }>("orders");
  return `<div class="page-heading"><h1>My orders</h1><a class="text-link" href="#home">Continue shopping</a></div>
    <div class="stack">${orders.length ? orders.map(order => `<article class="panel order-card">
      <div><h2><a href="#order/${order.order_id}">Order #${order.order_id}</a></h2><span class="subtle">${dateText(order.order_date)}</span></div>
      <span class="status">${esc(order.order_status)}</span><strong>${moneyText(order.total_amount)}</strong>
      <a class="button quiet" href="#order/${order.order_id}">View order</a>
      ${order.can_cancel && order.order_status === "CONFIRMED" ? `<button class="button quiet danger" data-action="cancel-order" data-id="${order.order_id}">Cancel order</button>` : ""}
    </article>`).join("") : '<p class="notice">You have no orders yet.</p>'}</div>`;
}

async function orderPage(id: number) {
  const { order } = await api<{ order: OrderDetail }>(`orders/${id}`);
  return `<div class="page-heading"><h1>Order #${id}</h1><a class="text-link" href="#${user?.role === "ADMIN" ? "admin/orders" : "orders"}">Back to orders</a></div>
    ${lastConfirmation === id ? '<p class="success" role="status">Your demo order has been placed.</p>' : ""}
    <div class="panel">
      <p><span class="status">${esc(order.order_status)}</span> <span class="subtle">${dateText(order.order_date)}</span></p>
      <h2>Order items</h2>
      ${table(order.items, [["product_name", "Product"], ["quantity", "Quantity"], ["line_total", "Line total", moneyText]])}
      <p class="summary-row"><strong>Order total</strong><strong>${moneyText(order.total_amount)}</strong></p>
    </div>`;
}

type Column = [key: string, label: string, format?: (value: string | number) => string];
function table(rows: Row[], columns: Column[], actions?: (row: Row) => string) {
  if (!rows.length) return '<p class="notice">No records to show.</p>';
  return `<div class="table-wrap"><table><thead><tr>
    ${columns.map(([, label]) => `<th scope="col">${esc(label)}</th>`).join("")}${actions ? '<th scope="col">Actions</th>' : ""}
    </tr></thead><tbody>${rows.map(row => `<tr>${columns.map(([key, , format]) => `<td>${row[key] === null ? "—" : esc(format ? format(row[key] ?? "") : row[key])}</td>`).join("")}
    ${actions ? `<td><div class="inline">${actions(row)}</div></td>` : ""}</tr>`).join("")}</tbody></table></div>`;
}

const adminSections = {
  overview: "Overview", products: "Products", customers: "Customers", orders: "Orders",
  inventory: "Inventory", payments: "Payments", audit: "Audit log", reports: "Reports",
};
type Section = keyof typeof adminSections;
const dateColumn = (value: string | number) => dateText(String(value));
const columns: Record<string, Column[]> = {
  products: [["product_name", "Product"], ["sku", "SKU"], ["category_name", "Category"], ["price", "Base price", moneyText], ["stock", "In stock"]],
  customers: [["user_id", "ID"], ["full_name", "Customer"], ["email", "Email"], ["phone", "Phone"], ["created_at", "Joined", dateColumn]],
  orders: [["order_id", "Order"], ["full_name", "Customer"], ["order_status", "Status"], ["total_amount", "Total", moneyText], ["order_date", "Placed", dateColumn]],
  inventory: [["product_name", "Product"], ["quantity", "Available"], ["reorder_level", "Reorder level"], ["updated_at", "Last updated", dateColumn]],
  payments: [["payment_id", "Payment"], ["order_id", "Order"], ["payment_method", "Method"], ["payment_status", "Status"], ["amount", "Amount", moneyText], ["payment_date", "Date", dateColumn]],
  audit: [["audit_id", "ID"], ["actor_user_id", "Actor"], ["entity_type", "Entity"], ["entity_id", "Record"], ["action_type", "Action"], ["old_value", "Previous"], ["new_value", "Current"], ["changed_at", "Date", dateColumn]],
};
const nextStatus: Record<string, string> = { PENDING: "CONFIRMED", CONFIRMED: "SHIPPED", SHIPPED: "DELIVERED" };
let reportDates = { start: "", end: "" };
let inventoryRows: Row[] = [];

async function adminPage(section: Section) {
  if (user?.role !== "ADMIN") return '<p class="notice">Administrator access is required. <button class="text-link" data-action="signin">Sign in</button></p>';
  if (!(section in adminSections) || !Object.hasOwn(adminSections, section)) section = "overview";
  let content: string;
  if (section === "overview") {
    const { metrics } = await api<{ metrics: Record<string, number> }>("admin/overview");
    content = `<div class="metrics">${Object.entries({ products: "Products", orders: "Orders", customers: "Customers", low_stock: "Low-stock products" })
      .map(([key, label]) => `<article class="panel metric"><span class="subtle">${label}</span><strong>${metrics[key]}</strong></article>`).join("")}</div>`;
  } else if (section === "reports") {
    const reports = await api<{ revenue: Row[]; top_products: Row[]; low_stock: Row[] }>(`admin/reports?${new URLSearchParams(reportDates)}`);
    content = `<div class="stack">
      <form id="report-dates" class="panel inline">
        <label for="report-start">From</label><input id="report-start" class="control" name="start" type="date" value="${esc(reportDates.start)}">
        <label for="report-end">To</label><input id="report-end" class="control" name="end" type="date" value="${esc(reportDates.end)}">
        <button class="button quiet">Apply dates</button><p class="error" data-error hidden role="alert"></p>
      </form>
      <section class="panel"><h2>Revenue by month</h2>${table(reports.revenue, [["month", "Month"], ["revenue", "Revenue", moneyText]])}</section>
      <section class="panel"><h2>Top-selling products</h2>${table(reports.top_products, [["product_name", "Product"], ["units_sold", "Units sold"]])}</section>
      <section class="panel"><h2>Current low stock</h2>${table(reports.low_stock, [["product_name", "Product"], ["quantity", "Available"], ["reorder_level", "Reorder level"]])}</section>
    </div>`;
  } else {
    const { rows, movements } = await api<{ rows: Row[]; movements?: Row[] }>(`admin/${section}`);
    if (section === "inventory") inventoryRows = rows;
    const actions = section === "products" ? (row: Row) => `<button class="button quiet" data-action="edit-product" data-id="${row.product_id}">Edit</button>`
      : section === "inventory" ? (row: Row) => `<button class="button quiet" data-action="edit-stock" data-id="${row.product_id}">Adjust stock</button>`
      : section === "orders" ? (row: Row) => {
          const next = nextStatus[String(row.order_status)];
          return `<a class="button quiet" href="#order/${row.order_id}">View</a>${next ? `<button class="button quiet" data-action="order-status" data-id="${row.order_id}" data-status="${next}">${next === "CONFIRMED" ? "Confirm" : next === "SHIPPED" ? "Mark shipped" : "Mark delivered"}</button>` : ""}`;
        } : undefined;
    content = table(rows, columns[section], actions);
    if (movements) {
      content = `<div class="stack">${content}<section class="panel"><h2>Recent stock movements</h2>
        ${table(movements, [["product_name", "Product"], ["movement_type", "Movement"],
          ["quantity", "Quantity"], ["order_id", "Order"], ["remarks", "Remarks"], ["movement_date", "Date", dateColumn]])}
        </section></div>`;
    }
  }
  return `<div class="page-heading"><div><p class="subtle">Store administration</p><h1>${adminSections[section]}</h1></div>
      ${section === "products" ? '<button class="button accent" data-action="edit-product">Add product</button>' : ""}</div>
    <div class="admin-layout"><nav class="panel admin-menu" aria-label="Admin controls">${Object.entries(adminSections).map(([key, label]) =>
      `<a href="#admin/${key}" ${section === key ? 'aria-current="page"' : ""}>${label}</a>`).join("")}</nav><div class="admin-content">${content}</div></div>`;
}

function productForm(id: number) {
  const product = products.find(item => item.product_id === id);
  showDialog(product ? "Edit product" : "Add product", `<form id="product-form" data-id="${id || ""}">
    <div class="product-image-field">
      <img id="product-image-preview" data-product-image data-current-src="${imageSource(product?.image_path)}"
        src="${imageSource(product?.image_path)}" alt="Product image preview">
      <label class="field">${product?.image_path ? "Replace product image" : "Upload product image"}
        <input type="file" name="image" accept="image/jpeg,image/png,image/webp" aria-describedby="product-image-help">
        <span class="subtle" id="product-image-help">Optional · JPEG, PNG or WebP · up to 5 MB</span>
      </label>
    </div>
    <label class="field">Name <input name="product_name" required maxlength="150" value="${esc(product?.product_name)}"></label>
    <label class="field">SKU <input name="sku" required maxlength="50" value="${esc(product?.sku)}"></label>
    <label class="field">Category <select name="category_id" required>${categories.map(category =>
      `<option value="${category.category_id}" ${category.category_id === product?.category_id ? "selected" : ""}>${esc(category.category_name)}</option>`).join("")}</select></label>
    <label class="field">Description <textarea name="description" rows="3" maxlength="5000">${esc(product?.description)}</textarea></label>
    <div class="inline">${([["price", "Price (₹)", "99999999.99"], ["discount_percent", "Discount (%)", "100"], ["tax_percent", "Tax (%)", "999.99"]] as const).map(([key, label, max]) =>
      `<label class="field">${label}<input name="${key}" type="number" min="0" max="${max}" step=".01" required value="${esc(product?.[key] ?? "0")}"></label>`).join("")}</div>
    <p class="error" data-error hidden role="alert"></p><button class="button accent">Save product</button></form>`);
}

function stockForm(id: number) {
  const item = inventoryRows.find(row => row.product_id === id);
  if (!item) return;
  showDialog("Adjust stock", `<p>${esc(item.product_name)}</p><form id="stock-form" data-id="${id}" data-quantity="${item.quantity}">
    <label class="field">Available quantity <input name="quantity" type="number" min="0" max="1000000" value="${item.quantity}" required></label>
    <label class="field">Reorder level <input name="reorder_level" type="number" min="0" max="1000000" value="${item.reorder_level}" required></label>
    <p class="error" data-error hidden role="alert"></p><button class="button accent">Save stock</button></form>`);
}

async function render() {
  if (!ready) return;
  const version = ++renderVersion;
  const path = route();
  const [page, key] = path.split("/");
  accountNav();
  try {
    let content: string;
    if (page === "cart" || page === "checkout") {
      if (user?.role === "ADMIN") { go("admin/overview"); return; }
      content = cartPage(page === "checkout");
    } else if (page === "product") content = productPage(Number(key));
    else if (page === "orders") content = await orderHistory();
    else if (page === "order") content = await orderPage(Number(key));
    else if (page === "admin") content = await adminPage((key || "overview") as Section);
    else content = home();
    if (version === renderVersion) main.innerHTML = content;
  } catch (error) {
    if (version === renderVersion) main.innerHTML = `<p class="error" role="alert">${esc(message(error))}</p><a class="text-link" href="#home">Go to the storefront</a>`;
  }
}

async function quantity(id: number, value: number) {
  if (!Number.isInteger(value) || value < 0 || value > 9999) throw new Error("Enter a quantity between 1 and 9999.");
  if (user?.role === "CUSTOMER") cart = await api<Cart>(`cart/${id}`, "PUT", { quantity: value });
  else {
    if (value) guest[id] = value;
    else delete guest[id];
    saveGuest();
  }
  if (route() === "cart" || route() === "checkout") await render();
  else accountNav();
}

function browse() {
  if (route() !== "home") {
    location.hash = "home";
    window.addEventListener("hashchange", () => window.requestAnimationFrame(() => select("#catalog")?.scrollIntoView()), { once: true });
  } else {
    void render();
    select("#catalog")?.scrollIntoView();
  }
}

async function clickAction(control: HTMLButtonElement) {
  const id = Number(control.dataset.id);
  switch (control.dataset.action) {
    case "browse": browse(); break;
    case "category": category = id; query.value = ""; browse(); break;
    case "clear": category = 0; minPrice = ""; maxPrice = ""; onlyStock = false; sort = "featured"; query.value = ""; browse(); break;
    case "retry": await loadCatalog(); await render(); break;
    case "add":
    case "subtract": {
      const adding = control.dataset.action === "add";
      const current = productQuantity(id);
      const product = products.find(item => item.product_id === id);
      if (!product) throw new Error("This product is no longer available.");
      if (adding && current >= Math.min(product.stock, 9999)) throw new Error("You’ve reached the available quantity for this product.");
      const hadFocus = document.activeElement === control;
      const oldControl = control.closest<HTMLElement>("[data-product-cart]");
      await quantity(id, Math.max(0, current + (adding ? 1 : -1)));
      if (oldControl?.isConnected) {
        const template = document.createElement("template");
        template.innerHTML = cartControl(product, oldControl.dataset.prominent === "true");
        const updatedControl = template.content.firstElementChild!;
        updatedControl.classList.toggle("cart-control-updated", adding);
        oldControl.replaceWith(updatedControl);
        if (hadFocus) {
          const replacement = updatedControl.querySelector<HTMLButtonElement>(`[data-action="${control.dataset.action}"]:not(:disabled)`)
            ?? updatedControl.querySelector<HTMLButtonElement>("button:not(:disabled)");
          replacement?.focus({ preventScroll: true });
        }
      }
      notify(adding ? "Added to your cart." : current > 1 ? "Cart quantity updated." : "Removed from your cart.");
      break;
    }
    case "remove": await quantity(id, 0); notify("Removed from your cart."); break;
    case "checkout":
      if (!user) authForm(false, true);
      else { await syncGuest(); await loadCart(); go("checkout"); }
      break;
    case "signin": authForm(); break;
    case "switch-auth": authForm(control.dataset.register === "true", control.dataset.checkout === "true"); break;
    case "toggle-password": {
      const fieldId = control.getAttribute("aria-controls");
      const input = fieldId ? document.getElementById(fieldId) : null;
      if (!(input instanceof HTMLInputElement)) break;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      control.textContent = show ? "Hide" : "Show";
      control.setAttribute("aria-label", `${show ? "Hide" : "Show"} ${input.labels?.[0]?.textContent?.toLowerCase() ?? "password"}`);
      break;
    }
    case "close": dialog.close(); break;
    case "logout":
      await api("logout", "POST");
      user = null; lastConfirmation = undefined;
      cart = { items: [], total: "0.00" };
      go("home"); notify("You signed out."); break;
    case "edit-product": productForm(id); break;
    case "edit-stock": stockForm(id); break;
    case "order-status":
      await api(`admin/orders/${id}`, "PUT", { status: control.dataset.status });
      await render(); notify("Order status updated."); break;
    case "cancel-order":
      showDialog(`Cancel order #${id}?`, `<p>The demo payment will be refunded and the items returned to stock.</p>
        <form id="cancel-form" data-id="${id}"><p class="error" data-error hidden role="alert"></p>
        <div class="inline"><button class="button accent">Confirm cancellation</button><button type="button" class="button quiet" data-action="close">Keep order</button></div></form>`);
      break;
  }
}

document.addEventListener("click", async event => {
  if (!(event.target instanceof Element)) return;
  const control = event.target.closest<HTMLButtonElement>("button[data-action]");
  if (!control || control.disabled || busy) return;
  busy = true;
  try { await clickAction(control); }
  catch (error) { notify(message(error)); }
  finally { busy = false; }
});

document.addEventListener("change", async event => {
  const input = event.target;
  if (!(input instanceof HTMLInputElement || input instanceof HTMLSelectElement)) return;
  if (input instanceof HTMLInputElement && input.type === "file" && input.closest("#product-form")) {
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    const file = input.files?.[0];
    const preview = select<HTMLImageElement>("#product-image-preview");
    const tooLarge = Boolean(file && file.size > 5 * 1024 * 1024);
    input.setCustomValidity(tooLarge ? "Choose an image up to 5 MB." : "");
    previewUrl = file && !tooLarge ? URL.createObjectURL(file) : undefined;
    preview.src = previewUrl ?? preview.dataset.currentSrc ?? image;
    if (tooLarge) input.reportValidity();
    return;
  }
  if (input.id === "sort") { sort = input.value; await render(); select("#sort").focus(); }
  if (input.closest("#filters") && input.name === "category") {
    category = Number(input.value); await render(); select(`#filters [name=category][value="${category}"]`).focus();
  }
  if (input.closest("#filters") && input instanceof HTMLInputElement && input.name === "stock") {
    onlyStock = input.checked; await render(); select("#filters [name=stock]").focus();
  }
  if (input.classList.contains("quantity") && input instanceof HTMLInputElement) {
    if (busy) return;
    busy = true;
    try {
      if (!input.reportValidity() || !input.value) { await render(); return; }
      await quantity(Number(input.dataset.id), Number(input.value));
    } catch (error) { notify(message(error)); await render(); }
    finally { busy = false; }
  }
});

function showError(form: HTMLFormElement, error: unknown) {
  const target = form.querySelector<HTMLElement>("[data-error]");
  if (!target) { notify(message(error)); return; }
  target.textContent = message(error);
  target.hidden = false;
}

async function submit(form: HTMLFormElement) {
  const fields = Object.fromEntries(new FormData(form).entries()) as Record<string, string>;
  switch (form.id) {
    case "auth": {
      const wantedCheckout = form.dataset.checkout === "true";
      if (form.dataset.register === "true" && fields.password !== fields.confirm_password) {
        form.querySelector<HTMLInputElement>("[name=confirm_password]")?.focus();
        throw new Error("The passwords don’t match. Enter the same password in both fields.");
      }
      ({ user } = await api<{ user: User }>(form.dataset.register === "true" ? "register" : "login", "POST", fields));
      dialog.close();
      if (user.role === "ADMIN") { go("admin/overview"); return; }
      try { await syncGuest(); await loadCart(); }
      catch (error) { notify(message(error)); go("cart"); return; }
      go(wantedCheckout ? "checkout" : route() === "admin/overview" ? "home" : route());
      break;
    }
    case "checkout": {
      const quote = cart.items.map(item => [item.product_id, item.quantity, item.line_total]);
      let orderId: number;
      try {
        ({ order_id: orderId } = await api<{ order_id: number }>("checkout", "POST", { quote, payment: fields.payment }));
      } catch (error) {
        await loadCart().catch(() => {});
        await render();
        showError(select("#checkout") ?? form, error);
        if (!document.querySelector("#checkout")) notify(message(error));
        return;
      }
      lastConfirmation = orderId;
      cart = { items: [], total: "0.00" };
      await loadCatalog();
      go(`order/${orderId}`);
      break;
    }
    case "cancel-form":
      await api(`orders/${form.dataset.id}/cancel`, "POST");
      dialog.close(); await loadCatalog(); await render(); notify("Order cancelled and stock returned."); break;
    case "product-form":
      await api(form.dataset.id ? `admin/products/${form.dataset.id}` : "admin/products", form.dataset.id ? "PUT" : "POST", new FormData(form));
      dialog.close(); await loadCatalog(); await render(); notify("Product saved."); break;
    case "stock-form":
      await api(`admin/inventory/${form.dataset.id}`, "PUT", { quantity: Number(fields.quantity), reorder_level: Number(fields.reorder_level), expected_quantity: Number(form.dataset.quantity) });
      dialog.close(); await loadCatalog(); await render(); notify("Inventory updated."); break;
    case "report-dates":
      if (fields.start && fields.end && fields.start > fields.end) throw new Error("The start date must be on or before the end date.");
      reportDates = { start: fields.start, end: fields.end }; await render(); break;
    case "filters":
      if (fields.min && fields.max && Number(fields.min) > Number(fields.max)) throw new Error("Minimum price cannot exceed maximum price.");
      minPrice = fields.min; maxPrice = fields.max; browse(); break;
    case "search":
      category = 0; browse(); break;
  }
}

document.addEventListener("submit", async event => {
  if (!(event.target instanceof HTMLFormElement)) return;
  event.preventDefault();
  if (busy) return;
  const form = event.target;
  const button = form.querySelector<HTMLButtonElement>("button:not([type=button])");
  busy = true;
  if (button) button.disabled = true;
  try { await submit(form); }
  catch (error) { showError(form, error); }
  finally { busy = false; if (button) button.disabled = false; }
});

window.addEventListener("hashchange", () => {
  if (route() !== "home") window.scrollTo(0, 0);
  void render().then(() => main.focus({ preventScroll: true }));
});

async function start() {
  await Promise.all([loadCatalog(), api<{ user: User | null }>("session").then(result => { user = result.user; }).catch(error => notify(message(error)))]);
  try { await syncGuest(); await loadCart(); } catch (error) { notify(message(error)); }
  ready = true;
  await render();
}

void start();
