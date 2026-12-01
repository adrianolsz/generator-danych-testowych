"use strict";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const CATEGORIES = ["Osoba", "Kontakt i adres", "Firma", "Finanse", "Inne"];
const DEFAULT_RECORD_FIELDS = ["first_name", "last_name", "pesel", "birth_date", "email", "phone_mobile", "full_address"];
let FIELDS = [];

// ------------------------------------------------------------------ pomocnicze
function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.toggle("error", isError);
  t.classList.add("show");
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove("show"), isError ? 5000 : 1800);
}

async function copy(text) {
  try {
    await navigator.clipboard.writeText(text);
  } catch {
    const ta = Object.assign(document.createElement("textarea"), { value: text });
    document.body.appendChild(ta); ta.select(); document.execCommand("copy"); ta.remove();
  }
  const shown = text.length > 40 ? text.slice(0, 40) + "…" : text;
  toast(`Skopiowano: ${shown || "(pusty ciąg)"}`);
}

async function api(url, options = {}) {
  const res = await fetch(url, options);
  if (!res.ok) {
    let msg = `Błąd ${res.status}`;
    try {
      const body = await res.json();
      msg = typeof body.detail === "string" ? body.detail
        : Array.isArray(body.detail) ? body.detail.map((d) => `${d.loc.slice(-1)[0]}: ${d.msg}`).join("; ") : msg;
    } catch { /* odpowiedź nie-JSON */ }
    throw new Error(msg);
  }
  return res;
}
const getJSON = async (url) => (await api(url)).json();
const postJSON = async (url, body) => (await api(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
})).json();

function filenameFrom(res, fallback) {
  const cd = res.headers.get("Content-Disposition") || "";
  const star = cd.match(/filename\*=UTF-8''([^;]+)/i);
  if (star) return decodeURIComponent(star[1]);
  const plain = cd.match(/filename="([^"]+)"/i);
  return plain ? plain[1] : fallback;
}

async function downloadResponse(res, fallbackName) {
  const blob = await res.blob();
  const a = Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: filenameFrom(res, fallbackName) });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 10000);
  return blob;
}

function busy(btn, on) { if (btn) btn.disabled = on; }

function formatBytes(n) {
  if (n >= 1024 ** 2) return `${(n / 1024 ** 2).toFixed(2)} MB`;
  if (n >= 1024) return `${(n / 1024).toFixed(2)} KB`;
  return `${n} B`;
}

// ------------------------------------------------------------------ zakładki
$$(".tab").forEach((tab) => tab.addEventListener("click", () => {
  $$(".tab").forEach((t) => t.classList.toggle("active", t === tab));
  $$(".panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${tab.dataset.tab}`));
  history.replaceState(null, "", `#${tab.dataset.tab}`);
}));
const initialTab = location.hash.slice(1);
if (initialTab) $(`.tab[data-tab="${initialTab}"]`)?.click();

// ------------------------------------------------------------------ szybki generator
function renderQuick() {
  const grid = $("#quick-grid");
  grid.innerHTML = CATEGORIES.map((cat) => `
    <div class="card"><h2>${esc(cat)}</h2>
      ${FIELDS.filter((f) => f.category === cat).map((f) => `
        <div class="qfield" data-key="${f.key}">
          <span class="label" title="${esc(f.hint)}">${esc(f.label)}</span>
          <span class="qvalue" title="Kliknij, aby skopiować"></span>
          <button class="toggle-invalid" title="Wartość niepoprawna" ${f.supports_invalid ? "" : "disabled"}>✗</button>
          <button class="icon-btn regen" title="Wygeneruj ponownie">↻</button>
        </div>`).join("")}
    </div>`).join("");

  $$(".qfield", grid).forEach((row) => {
    const key = row.dataset.key;
    $(".qvalue", row).addEventListener("click", (e) => copy(e.currentTarget.textContent));
    $(".regen", row).addEventListener("click", () => regenQuick(row));
    $(".toggle-invalid", row).addEventListener("click", (e) => {
      e.currentTarget.classList.toggle("on");
      regenQuick(row);
    });
    row.dataset.key = key;
  });
}

function setQuickValue(row, value, reason) {
  const v = $(".qvalue", row);
  v.textContent = value;
  v.classList.toggle("invalid", !!reason);
  $(".qreason", row)?.remove();
  if (reason) row.insertAdjacentHTML("beforeend", `<span class="qreason">⚠ ${esc(reason)}</span>`);
}

const quickDateFormat = () => $("#quick-date-format").value;

// --- spójność: płeć / data urodzenia / wiek -> PESEL, imię, nazwisko, e-mail, login
const quickRow = (key) => $(`.qfield[data-key="${key}"]`);
const rowText = (key) => $(".qvalue", quickRow(key) ?? document.createElement("div"))?.textContent ?? "";
const rowInvalid = (row) => $(".toggle-invalid", row).classList.contains("on");

function toIso(s, fmt) {
  const m = fmt === "pl" ? /^(\d{2})\.(\d{2})\.(\d{4})$/.exec(s) : /^(\d{4})-(\d{2})-(\d{2})$/.exec(s);
  if (!m) return null;
  const [y, mo, d] = fmt === "pl" ? [+m[3], +m[2], +m[1]] : [+m[1], +m[2], +m[3]];
  const dt = new Date(y, mo - 1, d);
  return dt.getFullYear() === y && dt.getMonth() === mo - 1 && dt.getDate() === d
    ? `${String(y).padStart(4, "0")}-${String(mo).padStart(2, "0")}-${String(d).padStart(2, "0")}` : null;
}

async function syncPerson(change) {
  const fmt = quickDateFormat();
  const gender = rowText("gender");
  if (gender !== "K" && gender !== "M") return;
  const age = Number(rowText("age"));
  const updates = await postJSON("/api/person/sync", {
    change, gender, date_format: fmt,
    birth_date: toIso(rowText("birth_date"), fmt),
    age: change === "age" && Number.isFinite(age) ? age : null,
    first_name: rowText("first_name"), last_name: rowText("last_name"),
  });
  for (const [key, value] of Object.entries(updates)) {
    const row = quickRow(key);
    if (!row) continue;
    // zmieniona przed chwilą wartość źródłowa i pola celowo niepoprawne (✗) zostają bez zmian
    if (rowInvalid(row) && !(change === "age" && key === "birth_date")) continue;
    if (change === "age" && key === "birth_date") $(".toggle-invalid", row).classList.remove("on");
    setQuickValue(row, String(value), null);
  }
}

async function regenQuick(row) {
  const invalid = rowInvalid(row);
  const key = row.dataset.key;
  try {
    const data = await getJSON(`/api/generate/${key}?invalid=${invalid}&date_format=${quickDateFormat()}`);
    setQuickValue(row, data.values[0].value, data.values[0].reason);
    if (!invalid && ["gender", "birth_date", "age"].includes(key)) await syncPerson(key);
  } catch (e) { toast(e.message, true); }
}

async function quickAll() {
  const rows = $$(".qfield");
  try {
    const data = await postJSON("/api/records", {
      fields: FIELDS.map((f) => ({ key: f.key })), count: 1, options: { date_format: quickDateFormat() },
    });
    const record = data.rows[0];
    rows.forEach((row) => setQuickValue(row, record[row.dataset.key], null));
    await Promise.all(rows.filter((r) => $(".toggle-invalid", r).classList.contains("on")).map(regenQuick));
  } catch (e) { toast(e.message, true); }
}
$("#quick-all").addEventListener("click", quickAll);
$("#quick-date-format").addEventListener("change", quickAll);

// ------------------------------------------------------------------ rekordy
function renderRecordFields() {
  $("#rec-fields").innerHTML = CATEGORIES.map((cat) => `
    <div class="rec-cat">${esc(cat)}</div>
    ${FIELDS.filter((f) => f.category === cat).map((f) => `
      <div class="rec-field" data-key="${f.key}">
        <label title="${esc(f.hint)}"><input type="checkbox" class="use" ${DEFAULT_RECORD_FIELDS.includes(f.key) ? "checked" : ""}> ${esc(f.label)}</label>
        ${f.supports_invalid ? `<label class="inv" title="Generuj wartości celowo niepoprawne"><input type="checkbox" class="invalid"> niepoprawne</label>` : ""}
      </div>`).join("")}`).join("");
}

function recordConfig() {
  const seed = $("#rec-seed").value;
  return {
    fields: $$(".rec-field").filter((r) => $(".use", r).checked)
      .map((r) => ({ key: r.dataset.key, invalid: !!$(".invalid", r)?.checked })),
    count: Number($("#rec-count").value),
    seed: seed === "" ? null : Number(seed),
    options: {
      min_age: Number($("#rec-min-age").value), max_age: Number($("#rec-max-age").value),
      date_format: $("#rec-date-format").value, password_length: Number($("#rec-pwd-len").value),
    },
    format: $("#rec-format").value,
    headers: $("#rec-headers").value,
    delimiter: $("#rec-delimiter").value,
    table: $("#rec-table").value,
  };
}

function applyRecordConfig(cfg) {
  const selected = new Map((cfg.fields || []).map((f) => [f.key, f.invalid]));
  $$(".rec-field").forEach((r) => {
    $(".use", r).checked = selected.has(r.dataset.key);
    const inv = $(".invalid", r);
    if (inv) inv.checked = !!selected.get(r.dataset.key);
  });
  $("#rec-count").value = cfg.count ?? 10;
  $("#rec-seed").value = cfg.seed ?? "";
  const o = cfg.options || {};
  $("#rec-min-age").value = o.min_age ?? 18;
  $("#rec-max-age").value = o.max_age ?? 80;
  $("#rec-date-format").value = o.date_format ?? "iso";
  $("#rec-pwd-len").value = o.password_length ?? 12;
  $("#rec-format").value = cfg.format ?? "csv";
  $("#rec-headers").value = cfg.headers ?? "keys";
  $("#rec-delimiter").value = cfg.delimiter ?? ";";
  $("#rec-table").value = cfg.table ?? "test_data";
  updateFormatOptions();
}

function updateFormatOptions() {
  const fmt = $("#rec-format").value;
  $(".opt-csv").classList.toggle("hidden", fmt !== "csv");
  $(".opt-sql").classList.toggle("hidden", fmt !== "sql");
}
$("#rec-format").addEventListener("change", updateFormatOptions);

function checkFieldsSelected(cfg) {
  if (!cfg.fields.length) { toast("Zaznacz przynajmniej jedno pole.", true); return false; }
  return true;
}

$("#rec-select-all").addEventListener("click", () => $$(".rec-field .use").forEach((c) => (c.checked = true)));
$("#rec-select-none").addEventListener("click", () => $$(".rec-field .use").forEach((c) => (c.checked = false)));

let lastPreviewSeed = null;
$("#rec-seed-clear").addEventListener("click", () => { $("#rec-seed").value = ""; });
$("#rec-pin-seed").addEventListener("click", () => {
  if (lastPreviewSeed === null) return;
  $("#rec-seed").value = lastPreviewSeed;
  toast(`Ustawiono seed ${lastPreviewSeed} – pobrany plik będzie zawierał te same dane co podgląd`);
});

$("#rec-preview").addEventListener("click", async (e) => {
  const cfg = recordConfig();
  if (!checkFieldsSelected(cfg)) return;
  // „Nowy podgląd” zawsze losuje nowy seed – wpisany seed jest używany tylko przy pobieraniu pliku.
  cfg.seed = null;
  const btn = e.currentTarget;
  busy(btn, true);
  try {
    const previewCount = Math.min(cfg.count, 50);
    const data = await postJSON("/api/records", { ...cfg, count: previewCount });
    lastPreviewSeed = data.seed;
    $("#rec-pin-seed").hidden = false;
    const invalidKeys = new Set(cfg.fields.filter((f) => f.invalid).map((f) => f.key));
    $("#rec-table-preview").innerHTML =
      `<thead><tr>${data.columns.map((c) => `<th>${esc(c.label)}${invalidKeys.has(c.key) ? " ✗" : ""}</th>`).join("")}</tr></thead>
       <tbody>${data.rows.map((r) => `<tr>${data.columns.map((c) => `<td class="mono">${esc(r[c.key])}</td>`).join("")}</tr>`).join("")}</tbody>`;
    $("#rec-preview-info").textContent = `– ${data.rows.length} z ${cfg.count} rekordów, seed ${data.seed}`;
    $("#rec-preview-card").hidden = false;
    $("#rec-status").textContent = `Seed tego podglądu: ${data.seed}. Kliknij „Użyj seeda tego podglądu”, aby pobrać plik z tymi samymi danymi.`;
  } catch (err) { toast(err.message, true); } finally { busy(btn, false); }
});

$("#rec-download").addEventListener("click", async (e) => {
  const cfg = recordConfig();
  if (!checkFieldsSelected(cfg)) return;
  const btn = e.currentTarget;
  busy(btn, true);
  $("#rec-status").textContent = "Generowanie…";
  try {
    const res = await api("/api/export", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(cfg) });
    const seed = res.headers.get("X-Seed");
    const blob = await downloadResponse(res, `dane_testowe.${cfg.format}`);
    $("#rec-status").textContent = `Pobrano ${cfg.count} rekordów (${formatBytes(blob.size)}), seed ${seed}.`;
  } catch (err) {
    $("#rec-status").textContent = "";
    toast(err.message, true);
  } finally { busy(btn, false); }
});

// --- szablony
let TEMPLATES = [];
async function loadTemplates(selectId) {
  TEMPLATES = await getJSON("/api/templates");
  $("#tpl-list").innerHTML = `<option value="">— wybierz zapisany szablon —</option>` +
    TEMPLATES.map((t) => `<option value="${t.id}">${esc(t.name)} (${t.config.fields?.length ?? 0} pól)</option>`).join("");
  if (selectId) $("#tpl-list").value = selectId;
}
$("#tpl-load").addEventListener("click", () => {
  const t = TEMPLATES.find((x) => String(x.id) === $("#tpl-list").value);
  if (!t) return toast("Wybierz szablon z listy.", true);
  applyRecordConfig(t.config);
  $("#tpl-name").value = t.name;
  toast(`Wczytano szablon „${t.name}”`);
});
$("#tpl-save").addEventListener("click", async () => {
  const name = $("#tpl-name").value.trim();
  if (!name) return toast("Podaj nazwę szablonu.", true);
  const cfg = recordConfig();
  if (!checkFieldsSelected(cfg)) return;
  if (TEMPLATES.some((t) => t.name === name) && !confirm(`Szablon „${name}” już istnieje. Nadpisać?`)) return;
  try {
    const saved = await postJSON("/api/templates", { name, config: cfg });
    await loadTemplates(saved.id);
    toast(`Zapisano szablon „${name}”`);
  } catch (err) { toast(err.message, true); }
});
$("#tpl-delete").addEventListener("click", async () => {
  const t = TEMPLATES.find((x) => String(x.id) === $("#tpl-list").value);
  if (!t) return toast("Wybierz szablon z listy.", true);
  if (!confirm(`Usunąć szablon „${t.name}”?`)) return;
  try {
    await api(`/api/templates/${t.id}`, { method: "DELETE" });
    await loadTemplates();
    toast("Usunięto szablon");
  } catch (err) { toast(err.message, true); }
});

// ------------------------------------------------------------------ wartości brzegowe
const INVISIBLE_RANGES = [[0x00, 0x08], [0x0b, 0x1f], [0x7f, 0x9f], [0xa0, 0xa0], [0xad, 0xad], [0x200b, 0x200f],
  [0x2028, 0x202e], [0x2060, 0x2060], [0xfeff, 0xfeff]];
const isInvisible = (ch) => INVISIBLE_RANGES.some(([a, b]) => ch.codePointAt(0) >= a && ch.codePointAt(0) <= b);
const INVISIBLE = { [Symbol.replace]: (str, fn) => [...str].map((ch) => (isInvisible(ch) ? fn(ch) : ch)).join("") };
function visualize(value) {
  const MAX = 300;
  const cut = value.length > MAX ? value.slice(0, MAX) : value;
  let html = esc(cut)
    .replace(INVISIBLE, (c) => `<span class="inv-char">⟨U+${c.charCodeAt(0).toString(16).toUpperCase().padStart(4, "0")}⟩</span>`)
    .replace(/\t/g, '<span class="inv-char">⟨TAB⟩</span>')
    .replace(/\n/g, '<span class="inv-char">⟨LF⟩</span>')
    .replace(/^ | $/g, '<span class="inv-char">·</span>');
  if (value === "") html = '<span class="inv-char">(pusty ciąg)</span>';
  if (value.length > MAX) html += ` <span class="muted">… (całość: ${value.length} znaków)</span>`;
  return html;
}

let EDGE = [];
function renderEdge() {
  const q = $("#edge-filter").value.toLowerCase();
  const rows = EDGE.filter((c) => !q || [c.category, c.name, c.description, c.value].join(" ").toLowerCase().includes(q));
  let lastCat = null;
  const html = [];
  rows.forEach((c) => {
    if (c.category !== lastCat) {
      html.push(`<tr class="cat-row"><td colspan="4">${esc(c.category)}</td></tr>`);
      lastCat = c.category;
    }
    html.push(`<tr><td>${esc(c.name)}</td><td class="val" data-i="${EDGE.indexOf(c)}" title="Kliknij, aby skopiować">${visualize(c.value)}</td>
      <td class="len">${[...c.value].length} zn.</td><td class="muted">${esc(c.description)}</td></tr>`);
  });
  $("#edge-table").innerHTML = `<thead><tr><th>Przypadek</th><th>Wartość</th><th>Długość</th><th>Oczekiwanie / uwagi</th></tr></thead><tbody>${html.join("")}</tbody>`;
  $$("#edge-table td.val").forEach((td) => td.addEventListener("click", () => copy(EDGE[td.dataset.i].value)));
}
$("#edge-filter").addEventListener("input", renderEdge);

for (const [formId, path] of [["edge-strings", "strings"], ["edge-numbers", "numbers"], ["edge-dates", "dates"]]) {
  $(`#${formId}`).addEventListener("submit", async (e) => {
    e.preventDefault();
    const params = new URLSearchParams([...new FormData(e.currentTarget)].filter(([, v]) => v !== ""));
    try {
      EDGE = await getJSON(`/api/edge-cases/${path}?${params}`);
      $("#edge-filter").value = "";
      $("#edge-result-card").hidden = false;
      renderEdge();
    } catch (err) { toast(err.message, true); }
  });
}

// ------------------------------------------------------------------ pliki
async function initFiles() {
  const formats = await getJSON("/api/files/formats");
  const groups = [...new Set(formats.map((f) => f.group))];
  $("#file-format").innerHTML = groups.map((g) => `<optgroup label="${esc(g)}">${formats.filter((f) => f.group === g)
    .map((f) => `<option value="${f.key}" data-image="${f.image}">${esc(f.label)}</option>`).join("")}</optgroup>`).join("");
  const update = () => {
    const isImage = $("#file-format").selectedOptions[0]?.dataset.image === "true";
    $$(".img-only").forEach((el) => el.classList.toggle("hidden", !isImage));
  };
  $("#file-format").addEventListener("change", update);
  update();
}

$$(".presets button").forEach((b) => b.addEventListener("click", () => {
  const form = $("#file-form");
  form.size.value = b.dataset.size;
  form.unit.value = b.dataset.unit;
}));

$("#file-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.currentTarget;
  const btn = $("button.primary", form);
  const params = new URLSearchParams([...new FormData(form)].filter(([, v]) => v !== ""));
  const status = $("#file-status");
  status.innerHTML = `<span class="muted">Generowanie…</span>`;
  busy(btn, true);
  try {
    const res = await api(`/api/files/generate?${params}`);
    const note = res.headers.get("X-Note");
    const blob = await downloadResponse(res, `plik.${form.format.value}`);
    status.innerHTML = `<div class="result ok">✔ Pobrano plik ${esc(filenameFrom(res, ""))} – ${blob.size.toLocaleString("pl-PL")} B (${formatBytes(blob.size)})
      ${note ? `<br><span class="muted">ℹ ${esc(decodeURIComponent(note))}</span>` : ""}</div>`;
  } catch (err) {
    status.innerHTML = `<div class="result err">✖ ${esc(err.message)}</div>`;
  } finally { busy(btn, false); }
});

// ------------------------------------------------------------------ walidator
async function initValidator() {
  const types = await getJSON("/api/validate/types");
  $("#val-type").insertAdjacentHTML("beforeend", types.map((t) => `<option value="${t.key}">${esc(t.label)}</option>`).join(""));
}
const INFO_LABELS = { plec: "Płeć", data_urodzenia: "Data urodzenia", urzad_skarbowy_kod: "Kod urzędu skarbowego", typ: "Typ",
  seria: "Seria", wystawca: "Wystawca", kraj: "Kraj", numer_rozliczeniowy: "Numer rozliczeniowy", bank: "Bank" };

$("#val-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const value = $("#val-value").value;
  if (!value.trim()) return;
  try {
    const r = await postJSON("/api/validate", { value, type: $("#val-type").value });
    const info = Object.entries(r.info || {});
    $("#val-result").innerHTML = `
      <div class="result ${r.valid ? "ok" : "err"}">
        <strong>${r.valid ? "✔ Poprawny" : "✖ Niepoprawny"}</strong> ${r.type_label ? `– ${esc(r.type_label)}` : ""}
        ${r.errors.length ? `<ul>${r.errors.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}
        ${info.length ? `<dl>${info.map(([k, v]) => `<dt>${esc(INFO_LABELS[k] || k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
      </div>`;
  } catch (err) { toast(err.message, true); }
});

// ------------------------------------------------------------------ start
(async function init() {
  try {
    FIELDS = await getJSON("/api/fields");
    renderQuick();
    renderRecordFields();
    updateFormatOptions();
    await Promise.all([quickAll(), loadTemplates(), initFiles(), initValidator()]);
  } catch (e) { toast(`Nie udało się załadować aplikacji: ${e.message}`, true); }
})();
