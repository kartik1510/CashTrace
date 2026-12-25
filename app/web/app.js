// The review screen. Text from files (bank notes, names) is only ever set as text.
"use strict";

const byId = (id) => document.getElementById(id);
const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
const money = (value) => rupees.format(Number(value));
const paise = (value) => Math.round(Number(value) * 100);
const dates = new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" });
const day = (iso) => dates.format(new Date(`${iso}T00:00:00`));

const STATES = { REVIEW: "? Needs you", POSTED: "✓ Posted", UNMATCHED: "– Unmatched" };
const EMPTY = {
  REVIEW: "Nothing needs you. Add a bank statement, then match waiting payments.",
  UNMATCHED: "No unmatched payments.",
  POSTED: "Nothing has been posted yet.",
  "": "No payments yet. Add your invoices first, then a bank statement.",
};

const PAGE = 100;
const state = {
  token: sessionStorage.getItem("cashtrace-token"),
  status: "REVIEW",
  selected: null,
  offset: 0,
  total: 0,
};

function el(tag, options = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(options)) {
    if (key === "text") node.textContent = value;
    else if (key === "class") node.className = value;
    else if (key === "click") node.addEventListener("click", value);
    else node.setAttribute(key, value);
  }
  node.append(...children.filter(Boolean));
  return node;
}

function say(text, failed = false) {
  const box = byId("message");
  box.textContent = text;
  box.classList.toggle("error", failed);
}

async function api(path, { method = "GET", body, json = false } = {}) {
  const headers = { Authorization: `Bearer ${state.token}` };
  if (json) headers["Content-Type"] = "application/json";
  const response = await fetch(path, { method, body, headers });
  if (response.status === 401) {
    signOut("That token was not accepted.");
    throw new Error("Sign in again.");
  }
  if (response.headers.has("x-total-count")) state.total = Number(response.headers.get("x-total-count"));
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const where = data.line ? `Line ${data.line}: ` : "";
    throw new Error(where + (data.message || data.detail || `Request failed (${response.status}).`));
  }
  return data;
}

// Runs one action: button locked while it works, result or problem shown, screen reloaded.
// Nothing waits for it, so it returns nothing and deals with every failure itself.
function act(button, work) {
  const failed = (error) => say(error.message, true);
  button.disabled = true;
  work()
    .then((result) => say(result))
    .catch(failed)
    .then(() => {
      button.disabled = false;
      return state.token ? refresh() : null;
    })
    .catch(failed);
}

async function refresh() {
  const filter = state.status ? `&status=${state.status}` : "";
  const [summary, payments] = await Promise.all([
    api("/reports/summary"),
    api(`/payments?limit=${PAGE}&offset=${state.offset}${filter}`),
  ]);
  if (!payments.length && state.offset) {
    state.offset = Math.max(0, state.offset - PAGE);
    await refresh();
    return;
  }
  byId("total-received").textContent = money(summary.received);
  byId("total-owed").textContent = money(summary.outstanding);
  for (const span of document.querySelectorAll("[data-count]")) {
    span.textContent = summary.payments[span.dataset.count];
  }
  renderQueue(payments);
  if (state.selected) await show(state.selected);
  else byId("sheet").replaceChildren(el("p", { class: "empty", text: "Choose a payment to see where its money goes." }));
}

function renderQueue(payments) {
  const rows = payments.map((payment) =>
    el("li", {}, el("button", {
      type: "button",
      class: "row",
      "data-id": payment.id,
      "aria-current": String(payment.id === state.selected),
      click: () => {
        state.selected = payment.id;
        for (const row of document.querySelectorAll(".row")) {
          row.setAttribute("aria-current", String(Number(row.dataset.id) === payment.id));
        }
        show(payment.id)
          // On a phone the details sit below the list, so bring them into view.
          .then(() => {
            if (globalThis.matchMedia("(max-width: 820px)").matches) byId("sheet").scrollIntoView();
          })
          .catch((error) => say(error.message, true));
      },
    },
    el("span", { class: "note", text: payment.narration || "(no note)" }),
    el("span", { class: "amount", text: money(payment.amount) }),
    el("span", { class: "date", text: day(payment.value_date) }),
    el("span", { class: `state state-${payment.status}`, text: STATES[payment.status] }))));
  byId("payments").replaceChildren(...rows);
  const empty = byId("queue-empty");
  empty.textContent = EMPTY[state.status];
  empty.hidden = payments.length > 0;
  // Never let a long list look complete when it is not.
  byId("pager").hidden = state.total <= PAGE;
  byId("page-position").textContent = `${state.offset + 1} to ${state.offset + payments.length} of ${state.total}`;
  byId("page-back").disabled = state.offset === 0;
  byId("page-next").disabled = state.offset + payments.length >= state.total;
}

function turnPage(step) {
  state.offset = Math.max(0, state.offset + step);
  refresh().catch((error) => say(error.message, true));
}

function segment(kind, size) {
  const node = el("div", { class: `part ${kind}` });
  node.style.flexGrow = String(size);
  return node;
}

// Cash that arrived comes first; then what closes the invoices without reaching the bank.
function moneyStrip(payment, suggestion) {
  const parts = suggestion.lines
    .filter((line) => paise(line.cash))
    // Neighbouring invoices alternate two shades, in the strip and in the legend alike.
    .map((line, index) => [index % 2 ? "cash alt" : "cash", `${line.invoice_number} received`, paise(line.cash)]);
  const spare = paise(payment.amount) - parts.reduce((sum, part) => sum + part[2], 0);
  if (spare > 0) parts.push(["spare", "Not allocated", spare]);
  for (const line of suggestion.lines) {
    if (paise(line.tds)) parts.push(["tds", `${line.invoice_number} TDS held back`, paise(line.tds)]);
    if (paise(line.charge)) parts.push(["charge", `${line.invoice_number} bank charge`, paise(line.charge)]);
    if (paise(line.rounding)) parts.push(["rounding", `${line.invoice_number} rounding`, paise(line.rounding)]);
  }
  const label = parts.map(([, name, size]) => `${name} ${money(size / 100)}`).join(", ");
  return el("div", {},
    el("div", { class: "strip", role: "img", "aria-label": label },
      ...parts.map(([kind, , size]) => segment(kind, size))),
    el("ul", { class: "legend" }, ...parts.map(([kind, name, size]) =>
      el("li", {}, el("span", { class: `part ${kind}` }), el("span", { text: `${name} ${money(size / 100)}` })))));
}

function lineTable(suggestion) {
  // A column that would only show zeros is left out, so the table fits.
  const extras = [["TDS", "tds"], ["Charge", "charge"], ["Rounding", "rounding"]]
    .filter(([, field]) => suggestion.lines.some((line) => paise(line[field])));
  const head = ["Invoice", "Customer", "Paid as", "Received", ...extras.map(([title]) => title)];
  const rows = suggestion.lines.map((line) => el("tr", {}, ...[
    line.invoice_number,
    line.customer,
    line.pay_mode === "FULL" ? "In full" : "After TDS",
    money(line.cash),
    ...extras.map(([, field]) => money(line[field])),
  ].map((text) => el("td", { text }))));
  return el("div", { class: "table-wrap" }, el("table", {},
    el("thead", {}, el("tr", {}, ...head.map((text) => el("th", { scope: "col", text })))),
    el("tbody", {}, ...rows)));
}

function decideButtons(suggestion) {
  const post = (verb, done) => (event) => act(event.currentTarget, async () => {
    await api(`/suggestions/${suggestion.id}/${verb}`, { method: "POST" });
    return done;
  });
  return el("div", { class: "actions" },
    el("button", { type: "button", class: "primary", text: "Approve", click: post("approve", "Posted.") }),
    el("button", { type: "button", class: "danger", text: "Reject", click: post("reject", "Rejected.") }));
}

// Reversing takes two presses, so one slip cannot undo a posting.
function reverseButton(postingId) {
  let armed = false;
  return el("div", { class: "actions" }, el("button", {
    type: "button",
    class: "danger",
    text: "Reverse posting",
    click: (event) => {
      const button = event.currentTarget;
      if (!armed) {
        armed = true;
        button.textContent = "Press again to reverse";
        return;
      }
      act(button, async () => {
        await api(`/postings/${postingId}/reverse`, { method: "POST" });
        return "Reversed. The payment is back with you.";
      });
    },
  }));
}

// One open invoice a person can tick, with "after TDS" where a rate applies.
function choiceRow(invoice) {
  const pick = el("input", { type: "checkbox", class: "pick", value: invoice.number });
  const tds = paise(invoice.tds) ? el("input", { type: "checkbox", class: "tds-held" }) : null;
  return el("li", { "data-search": `${invoice.number} ${invoice.customer}`.toLowerCase() },
    el("label", {}, pick, el("span", { text: `${invoice.number}, ${invoice.customer}, owes ${money(invoice.owed)}` })),
    tds ? el("label", { class: "held" }, tds, el("span", { text: `TDS ${money(invoice.tds)} held back` })) : null);
}

function chooser(paymentId, invoices) {
  const list = el("ul", { class: "choices" }, ...invoices.map(choiceRow));
  const find = el("input", { type: "search", "aria-label": "Find by invoice or customer", placeholder: "Find by invoice or customer" });
  find.addEventListener("input", () => {
    for (const row of list.children) row.hidden = !row.dataset.search.includes(find.value.toLowerCase());
  });
  const post = el("button", { type: "button", class: "primary", text: "Post chosen invoices" });
  post.addEventListener("click", () => act(post, async () => {
    const lines = [...list.querySelectorAll(".pick:checked")].map((pick) => ({
      invoice_number: pick.value,
      after_tds: Boolean(pick.closest("li").querySelector(".tds-held:checked")),
    }));
    if (!lines.length) throw new Error("Tick at least one invoice.");
    await api(`/payments/${paymentId}/choose`, {
      method: "POST",
      body: JSON.stringify({ lines }),
      json: true,
    });
    return "Posted.";
  }));
  return el("div", {},
    el("p", { class: "meta", text: "Money is given to the ticked invoices from top to bottom. The last one can be part paid." }),
    find, list, el("div", { class: "actions" }, post));
}

// What a person can always do with a payment that is not posted yet.
function ownChoice(paymentId) {
  const holder = el("div", { class: "own-choice" });
  const again = el("button", { type: "button", text: "Match again" });
  again.addEventListener("click", () => act(again, async () => {
    await api(`/payments/${paymentId}/rematch`, { method: "POST" });
    return "Matched again. Nothing is posted until you approve.";
  }));
  const choose = el("button", { type: "button", text: "Choose invoices" });
  choose.addEventListener("click", async () => {
    choose.disabled = true;
    try {
      holder.append(chooser(paymentId, await api("/invoices/open")));
    } catch (error) {
      say(error.message, true);
      choose.disabled = false;
    }
  });
  holder.append(el("div", { class: "actions" }, again, choose));
  return holder;
}

function suggestionBlock(view, suggestion, position) {
  const title = suggestion.status === "APPROVED" ? "Posted as" : `Suggestion ${position}`;
  const stateWords = { PENDING: "", APPROVED: "", REJECTED: "Rejected", STALE: "Out of date" };
  return el("article", { class: "suggestion" },
    el("header", {},
      el("h3", { text: title }),
      el("span", { text: suggestion.source === "MANUAL" ? "chosen by hand" : `score ${suggestion.score}` }),
      el("span", { text: stateWords[suggestion.status] })),
    moneyStrip(view.payment, suggestion),
    lineTable(suggestion),
    suggestion.status === "PENDING" && view.payment.status !== "POSTED" ? decideButtons(suggestion) : null);
}

async function show(paymentId) {
  const view = await api(`/payments/${paymentId}/decision`);
  if (state.selected !== paymentId) return; // another payment was chosen meanwhile
  const { payment } = view;
  const posted = payment.status === "POSTED";
  const shown = view.suggestions.filter((s) => (posted ? s.status === "APPROVED" : s.status !== "APPROVED"));
  const why = { REVIEW: "Why it waits for you", UNMATCHED: "Why nothing matched", POSTED: "Notes" };
  byId("sheet").replaceChildren(...[
    el("h2", { text: money(payment.amount) }),
    el("p", { class: "meta", text: `Received ${day(payment.value_date)}. ${STATES[payment.status].slice(2)}.` }),
    el("p", { class: "narration", text: payment.narration || "(no note)" }),
    view.outcome === null
      ? el("p", { class: "empty", text: "Not matched yet. Press Match waiting payments." })
      : null,
    ...shown.map((suggestion, index) => suggestionBlock(view, suggestion, index + 1)),
    posted && view.posting_id ? reverseButton(view.posting_id) : null,
    posted ? null : ownChoice(payment.id),
    !posted && view.reasons.length
      ? el("section", { class: "reasons" },
          el("h3", { text: why[payment.status] }),
          el("ul", {}, ...view.reasons.map((text) => el("li", { text }))))
      : null,
  ].filter(Boolean));
}

function upload(input, path, noun) {
  const file = input.files[0];
  if (!file) return;
  const form = new FormData();
  form.append("file", file);
  act(byId("run"), async () => {
    const result = await api(path, { method: "POST", body: form });
    return `${result.added} ${noun} added, ${result.skipped} skipped.`;
  });
  input.value = "";
}

function signOut(problem = "") {
  state.token = null;
  state.selected = null;
  sessionStorage.removeItem("cashtrace-token");
  byId("app").hidden = true;
  byId("sign-in").hidden = false;
  byId("sign-in-error").textContent = problem;
}

async function enter() {
  const { user } = await api("/me");
  sessionStorage.setItem("cashtrace-token", state.token);
  byId("user-name").textContent = user;
  byId("sign-in").hidden = true;
  byId("app").hidden = false;
  await refresh();
}

byId("sign-in-form").addEventListener("submit", (event) => {
  event.preventDefault();
  state.token = byId("token").value.trim();
  byId("token").value = "";
  enter().catch((error) => { byId("sign-in-error").textContent = error.message; });
});
byId("sign-out").addEventListener("click", () => signOut());
byId("page-back").addEventListener("click", () => turnPage(-PAGE));
byId("page-next").addEventListener("click", () => turnPage(PAGE));
byId("invoices-file").addEventListener("change", (event) => upload(event.target, "/imports/invoices", "invoices"));
byId("statement-file").addEventListener("change", (event) => upload(event.target, "/imports/statements", "payments"));
byId("run").addEventListener("click", (event) => act(event.currentTarget, async () => {
  const result = await api("/matching/run", { method: "POST" });
  return `${result.auto} posted, ${result.review} need you, ${result.unmatched} unmatched.`;
}));
for (const button of document.querySelectorAll(".filters button")) {
  button.addEventListener("click", () => {
    state.status = button.dataset.status;
    state.selected = null;
    state.offset = 0;
    for (const other of document.querySelectorAll(".filters button")) {
      other.setAttribute("aria-pressed", String(other === button));
    }
    refresh().catch((error) => say(error.message, true));
  });
}
if (state.token) enter().catch(() => signOut());
