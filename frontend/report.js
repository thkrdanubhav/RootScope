import {
  investigate,
  steps,
  calculations,
  exportAgent,
  resultTable,
} from "./agent.js";
import { plot, mount, table } from "./chart.js";
const $ = (s) => document.querySelector(s);
const all = (s) => Array.from(document.querySelectorAll(s));
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const count = (n) => n.toLocaleString("en-US");
const nice = (s) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
const date = (s) =>
  new Date(s + "T12:00").toLocaleDateString("en-GB", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
const paths = {
  menu: "M3 6h18M3 12h18M3 18h18",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M6 18 18 6",
  chart: "M4 3v17h17M9 15v-4m5 4V6m5 9V9",
  search: "M17 17l5 5M19 10.5a8.5 8.5 0 1 1-17 0 8.5 8.5 0 0 1 17 0",
  database:
    "M4 6v12c0 4 16 4 16 0V6M4 6c0-4.5 16-4.5 16 0S4 10.5 4 6M4 12c0 4 16 4 16 0",
  box: "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 4l9 5",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5",
  down: "M6 9l6 6 6-6",
  calendar: "M4 5h16v16H4zM4 10h16M8 3v4m8-4v4",
  filters:
    "M3 8h4m4 0h10M3 16h10m4 0h4 M11 8a2 2 0 1 1-4 0 2 2 0 1 1 4 0M17 16a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  note: "M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3",
  pen: "M4 16 17 3l4 4L8 20l-5 1 1-5zm10-10 4 4",
};
const icon = (n) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[n]}"/></svg>`;
all("[data-icon]").forEach((i) => (i.innerHTML = icon(i.dataset.icon)));
const main = $("#main"),
  dialog = $("#dialog");
let running,
  catalog,
  report,
  observer,
  version = 0,
  historyItems = [],
  previous = {};
try {
  historyItems = JSON.parse(localStorage.getItem("rs.history") || "[]");
} catch {}
function remember(data) {
  const entry = {
    question: data.question,
    ...data.filters,
    standard: data.mode !== "agent",
  };
  historyItems = [
    entry,
    ...historyItems.filter((h) => JSON.stringify(h) !== JSON.stringify(entry)),
  ].slice(0, 5);
  try {
    localStorage.setItem("rs.history", JSON.stringify(historyItems));
  } catch {}
  $("#recents").innerHTML =
    "<h3>Recent</h3>" +
    historyItems
      .map(
        (r, i) =>
          `<button data-recent="${i}" title="${esc(r.question)}">${esc(r.question)}</button>`,
      )
      .join("");
}
async function api(path, body) {
  const response = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }
      : {},
  );
  const data = await response.json();
  if (!response.ok)
    throw new Error(
      typeof data.detail === "string"
        ? data.detail
        : "Check your question and filters.",
    );
  return data;
}
const wait = (s) =>
  `<div class="waiting" role="status"><span class="spinner"></span>${esc(s)}</div>`;
function toggle(open) {
  document.body.classList.toggle("open", open);
  $("#menu").setAttribute("aria-expanded", open);
  if (open) $("aside .primary").focus();
}
function page(section, detail = "") {
  running?.abort();
  version++;
  observer?.disconnect();
  toggle(false);
  $("#announcement").textContent = "";
  $("#export").hidden = true;
  const labels = {
    home: "Investigations",
    search: "Review search",
    data: "Data & methods",
  };
  $("#crumb").innerHTML =
    esc(labels[section]) +
    (detail ? " <span>/</span><b>" + esc(detail) + "</b>" : "");
  for (const btn of all("nav button"))
    btn.classList.toggle("active", btn.dataset.action === section);
  document.title = (detail || labels[section]) + " · RootScope";
  window.scrollTo(0, 0);
  return version;
}
function filterFields(selected = {}, reviews = false) {
  const field = (name, title, list, label = (x) => x) =>
    `<label class="field">${title}<select name="${name}"><option value="">All ${title.toLowerCase()}</option>${list.map((x) => `<option value="${esc(x)}" ${selected[name] === x ? "selected" : ""}>${esc(label(x))}</option>`).join("")}</select></label>`;
  return (
    '<div class="filterset">' +
    field(
      "period",
      "Dates",
      ["2016", "2017", "2018", ...catalog.periods],
      (x) =>
        x.length === 4
          ? x
          : new Date(x + "-01T12:00").toLocaleDateString("en-GB", {
              month: "long",
              year: "numeric",
            }),
    ) +
    field(
      "state",
      "States",
      Object.keys(catalog.states),
      (x) => catalog.states[x],
    ) +
    field("category", "Categories", catalog.categories, nice) +
    (reviews
      ? field("rating", "Ratings", ["low", "high"], (x) =>
          x === "low" ? "1–2 stars" : "4–5 stars",
        )
      : "") +
    "</div>"
  );
}
function ask(initial = {}) {
  toggle(false);
  if (!catalog) return;
  $("#question").value = initial.question || "";
  $("#filters").innerHTML = filterFields(initial);
  $("#formError").textContent = "";
  $("#suggestions").open = !initial.question;
  $("#modalTitle").textContent = initial.question
    ? "Edit investigation"
    : "New investigation";
  dialog.showModal();
  $("#question").focus();
}
function reviewCard(r, i) {
  const timing =
    r.days_late == null
      ? nice(r.status)
      : r.days_late === 0
        ? "On time"
        : Math.abs(r.days_late) +
          (Math.abs(r.days_late) === 1 ? " day " : " days ") +
          (r.days_late > 0 ? "late" : "early");
  return `<article class="review" id="review-${i + 1}" tabindex="-1">
    <div><div class="stars" aria-label="${r.score} out of 5 stars">${"★".repeat(r.score)}<span>${"★".repeat(5 - r.score)}</span></div><small>${esc(catalog.states[r.state])}</small></div>
    <blockquote><b>[${i + 1}]</b><span lang="pt-BR">${esc(r.text)}</span>
    <div class="meta">${date(r.reviewed)} · ${esc(timing)}${r.contrast ? " · Comparison review" : ""}</div>
    <div hidden class="detail">Purchased ${date(r.purchased)} · Review score ${r.score}/5<br>Source ID &nbsp; ${esc(r.id)}<br>Cosine similarity ${r.similarity} · Keyword score ${r.bm25}</div></blockquote>
    <button data-row="${i + 1}" aria-expanded="false" aria-label="Details of review ${i + 1}">${icon("down")}</button></article>`;
}
function evidence(tab = "reviews") {
  const r = report;
  all(".tabs button").forEach((b) => {
    b.classList.toggle("active", b.dataset.tab === tab);
    b.setAttribute("aria-pressed", b.dataset.tab === tab);
  });
  const panel = $("#evidence");
  if (r.mode === "agent" && tab !== "reviews") {
    panel.innerHTML = tab === "calc" ? calculations(r, esc) : steps(r, esc);
    return;
  }
  if (tab === "reviews") {
    const info = {
      offline: "Local synthesis is offline. Showing the original reviews.",
      unavailable: "Synthesis was unavailable. Original reviews are below.",
      unverified:
        "The paraphrases did not pass validation. Check the original comments below.",
      no_matches: "No sufficiently close written reviews matched this group.",
    };
    panel.innerHTML =
      (r.findings.length
        ? '<div class="readings">' +
          r.findings
            .map(
              (f) =>
                `<p><small class="kicker">${r.reviews[f.source - 1].contrast ? "Comparison review" : "Review summary"} · ${r.reviews[f.source - 1].score}/5</small>${esc(f.text)}<button class="ref" data-ref="${f.source}" aria-label="Open review ${f.source}">${f.source}</button></p>`,
            )
            .join("") +
          "</div>"
        : `<p>${esc(info[r.generation])}</p>`) +
      (r.topic_check
        ? '<div class="crosscheck"><h3>Across the selected orders</h3><p>' +
          esc(r.topic_check.message) +
          "</p><small>Word matches can include praise or criticism. See Calculation for the search terms.</small></div>"
        : "") +
      r.reviews.map(reviewCard).join("");
  } else if (tab === "calc") {
    panel.innerHTML = `<h2>${esc(r.chart.metric)}</h2><p>${esc(r.note)}</p>${table(r.chart)}${r.topic_check ? "<h3>Review terms</h3><p>" + esc(r.topic_check.pattern.split("|").join(", ")) + "</p>" : ""}<details><summary>View SQL and parameters</summary><pre>${esc(r.sql.join(";\n\n"))}\n\nStandard filters (comparison values are marked separately): ${esc(JSON.stringify(r.parameters))}</pre></details>`;
  } else {
    panel.innerHTML = `<h2>Investigation steps</h2>
    <div class="panel"><h3>Measure · ${r.timings.metrics} ms</h3><p>Selected ${count(r.orders)} orders by purchase date and filters. Each order uses its latest rating. The chart groups results by ${r.chart.kind === "ranking" ? "rank" : r.chart.by_day ? "day" : "month"}.</p></div>
    <div class="panel"><h3>Retrieve · ${r.timings.retrieval} ms</h3><p>Ranked ${count(r.pool)} eligible written reviews for “${esc(r.term)}” using multilingual similarity and keyword matching. Combined both ranks and reduced repeated wording.${r.reviews.some((x) => x.contrast) ? " A second search checked a comparison group." : ""}</p></div>
    <div class="panel"><h3>Verify sources · ${r.timings.synthesis} ms</h3><p>${r.findings.length} English summaries linked to source reviews. Status: ${esc(r.generation)}. Similarity checks can miss errors. Inspect the original wording before relying on a summary.</p></div>
    <div class="panel"><h3>Next question</h3><p>${esc(r.check)}</p><button class="outline" data-action="ask">New investigation</button></div>`;
  }
}
function renderReport(r) {
  report = r;
  previous = { question: r.question, ...r.filters };
  remember(r);
  page("home", r.title);
  $("#export").hidden = false;
  const c = r.chart;
  const labels = [
    r.filters.period?.length === 7
      ? new Date(r.filters.period + "-01T12:00").toLocaleDateString("en-GB", {
          month: "short",
          year: "numeric",
        })
      : r.filters.period || "All dates",
    catalog.states[r.filters.state] || "All states",
    r.filters.category ? nice(r.filters.category) : "",
  ].filter(Boolean);
  if (r.mode === "agent") {
    main.innerHTML = `<h1>${esc(r.question)}</h1>
      <div class="scope"><button data-action="edit" class="outline">${icon("filters")}${esc(labels.join(" · "))}</button>
      <button data-action="edit" class="link">${icon("pen")}Edit</button>
      <span class="count">${count(r.orders)} orders before query conditions</span></div>
      <div class="answer"><div class="line">${icon("note")}<h2>Finding</h2></div><p>${esc(r.headline)}</p></div>
      ${r.results.map((result, i) => `<section class="result"><div class="between"><h2>${r.results.length > 1 ? "Result " + (i + 1) : "Query result"}</h2><button class="link" data-action="table">View SQL</button></div>${resultTable(result, esc)}</section>`).join("")}
      <div class="tabs">
      ${r.reviews.length ? `<button data-tab="reviews">Reviews <span class="badge">${r.reviews.length}</span></button>` : ""}
      <button data-tab="calc">SQL</button><button data-tab="method">Investigation steps</button></div>
      <section id="evidence" class="section"></section>`;
    evidence(r.reviews.length ? "reviews" : "method");
    $("#announcement").textContent = "Report ready. " + r.headline;
    return;
  }
  const plotted =
    c.kind === "trend"
      ? [c.points[0], c.points.at(-1)]
          .map((p) =>
            new Date(p.label + "T12:00").toLocaleDateString("en-GB", {
              month: "short",
              year: "numeric",
              ...(c.by_day ? { day: "numeric" } : {}),
            }),
          )
          .join(" – ")
      : "Ranked by " + c.metric.toLowerCase();
  main.innerHTML = `<h1>${esc(r.question)}</h1>
    <div class="scope"><button data-action="edit" class="outline">${icon("filters")}${esc(labels.join(" · "))}</button><button data-action="edit" class="link">${icon("pen")}Edit</button>
    <span class="count">${count(r.compare.length ? r.compare.reduce((v, b) => v + b.n, 0) : r.orders)} ${r.compare.length ? "rated deliveries" : "orders"}</span></div>
    <div class="overview">
      <section class="plot"><h2>${esc(c.metric)}</h2>${plot(r)}
      <div class="between chartfoot"><span>${esc(plotted)}</span><button class="link" data-action="table">View values</button></div></section>
      <section class="reading"><div class="line"><i>${icon("note")}</i><h2>Key finding</h2></div>
      <h3>${esc(r.headline)}</h3><p>${esc(r.description)}</p>
      <div class="note"><b>How to read this</b>${esc(r.note)}</div></section>
    </div>
    ${r.diagnosis ? '<div class="panel"><h2>What changed</h2><p>' + esc(r.diagnosis) + "</p></div>" : ""}
    <div class="tabs"><button data-tab="reviews">Reviews <span class="badge">${r.reviews.length}</span></button><button data-tab="calc">Calculation</button><button data-tab="method">Investigation steps</button></div>
    <section id="evidence" class="section"></section>`;
  observer = mount(c);
  evidence();
  $("#announcement").textContent = "Report ready. " + r.headline;
}
async function run({ standard = false, ...input }) {
  const v = page("home");
  previous = input;
  main.innerHTML =
    "<h1>" +
    esc(input.question) +
    "</h1>" +
    wait(
      standard
        ? "Checking orders and customer reviews…"
        : "Planning the investigation…",
    ) +
    '<div id="live" aria-live="polite"></div>';
  try {
    running = new AbortController();
    const result = standard
      ? await api("standard", input)
      : await investigate(input, running.signal, (step) => {
          if (v !== version) return;
          const entry = document.createElement("p");
          entry.textContent = step.label + " · " + step.detail;
          $("#live").append(entry);
          $(".waiting").lastChild.textContent =
            step.label === "Decision"
              ? step.detail + "…"
              : "Checking the results…";
        });
    if (v === version) renderReport(result);
  } catch (e) {
    if (v !== version) return;
    main.innerHTML = `<h1>Investigation incomplete</h1><p class="intro">${esc(e.message)}</p><button data-action="edit" class="primary">Edit question</button>`;
  }
}
function searchPage() {
  page("search");
  main.innerHTML = `<h1>Review search</h1><p class="intro">Search ${count(catalog.reviews)} original comments in English or Portuguese.</p>
    <form id="lookup"><div class="searchbar"><input type="search" name="question" minlength="2" maxlength="300" required aria-label="Search review text" placeholder="Try “missing parts”"><button class="primary">${icon("search")}Search</button></div>
    <div id="searchFilters">${filterFields({}, true)}</div></form>
    <div class="tools">${["Late delivery", "Wrong color", "Missing parts", "Refund", "Damaged packaging"].map((s) => `<button class="outline" data-term="${s}">${s}</button>`).join("")}</div><section id="matches" class="section" aria-live="polite"></section>`;
  $("#lookup").onsubmit = async (e) => {
    e.preventDefault();
    const v = ++version,
      box = $("#matches");
    box.innerHTML = wait("Ranking reviews…");
    const input = Object.fromEntries(new FormData(e.target));
    try {
      const data = await api("search", input);
      if (v !== version) return;

      box.innerHTML =
        `<p>${data.reviews.length ? "Showing " + data.reviews.length + " matches from " + count(data.pool) + " eligible comments." : "No close matches. Try another phrase or broaden the filters."}</p>` +
        data.reviews.map(reviewCard).join("");
    } catch (err) {
      box.textContent = err.message;
    }
  };
  $("#lookup input").focus();
}
function dataPage() {
  page("data");
  main.innerHTML = `<h1>Data &amp; methods</h1>
    <section class="panel"><h2>Brazilian retail orders</h2><p>Olist recorded ${count(catalog.orders)} purchases from 4 September 2016 through 17 October 2018. The archive includes 99,224 rating records and ${count(catalog.reviews)} reviews with text. Amounts are in Brazilian reais.</p><a href="https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce" target="_blank" rel="noopener">Olist on Kaggle</a> · <a href="https://creativecommons.org/licenses/by-nc-sa/4.0/" target="_blank" rel="noopener">CC BY-NC-SA 4.0</a></section>
    <section class="panel"><h2>New investigations</h2><p>LangGraph lets the local model (${esc(catalog.model)}) choose between writing SQL, searching reviews and answering. Each query runs on a read-only copy limited to the selected filters. Open SQL to check the calculation and Investigation steps to see which tools ran. The model can misunderstand a question or misinterpret a result. Check the grouping, dates and totals before using its answer.</p><p>Review examples come from latest written ratings on matching orders. Review search covers all comments. Standard reports in the sidebar use predefined calculations and can run when the model is offline.</p></section>
    <section class="panel"><h2>How we count</h2><p>We group items by order before joining tables. A category filter includes entire orders containing that category. The latest rating counts once per order. A low rating means one or two stars. A delivery is late if it arrives after the estimated calendar date.</p><p>All-date totals include the full archive. Standard monthly charts focus on January 2017 through August 2018 when available because edge months are sparse. Days and months without eligible orders are omitted. Rate denominators vary by period.</p></section>
    <section class="panel"><h2>Reading the evidence</h2><p>Keyword matching and multilingual vectors rank written reviews within each filter. Reviews are examples, not a survey of the population. Some were written before the shipment arrived. Follow each numbered citation to see its original wording and order reference.</p><p>The local summary engine is ${catalog.generation ? "available" : "offline"}. Numeric results come directly from local queries. There are no payment failure logs, margins or live operational records.</p></section>
    <section class="panel"><h2>On this device</h2><p>The last five questions are stored in this browser. Reopen a question to rerun it. This project caches review summaries on your device.</p><button class="outline" data-action="clear">Clear recent questions</button></section>`;
}
function download() {
  const r = report,
    c = r.chart;
  const text =
    r.mode === "agent"
      ? exportAgent(r)
      : [
          "RootScope · " + r.title,
          r.question,
          "Purchase period — " +
            (r.filters.period || "All dates") +
            " · State — " +
            (catalog.states[r.filters.state] || "All states") +
            " · Category — " +
            (nice(r.filters.category) || "All categories"),
          r.headline,
          r.description,
          r.note,
          r.diagnosis || "",
          "Next check — " + r.check,
          c.metric +
            (c.unit === "currency"
              ? " (BRL)"
              : c.unit === "percent"
                ? " (%)"
                : ""),
          [c.kind === "trend" ? "Period" : "Group", ...c.series, "Orders"].join(
            " | ",
          ),
          ...c.points.map((p) => [p.label, ...p.values, p.n].join(" | ")),
          "Review findings",
          r.topic_check?.message || "",
          ...r.findings.map((f) => f.text + " [" + f.source + "]"),
          ...r.reviews.map(
            (x, i) =>
              `[${i + 1}] ${x.id} · ${x.reviewed} · ${x.score}/5 · ${x.state}\n${x.text}`,
          ),
          "Olist · https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce · CC BY-NC-SA 4.0",
          "SQL",
          ...r.sql,
          "Parameters " + JSON.stringify(r.parameters),
        ];
  const link = document.createElement("a");
  link.href = URL.createObjectURL(
    new Blob([text.join("\n\n")], { type: "text/plain;charset=utf-8" }),
  );
  link.download = "rootscope-" + r.mode + ".txt";
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1200);
}
$("#form").onsubmit = (e) => {
  e.preventDefault();
  const question = $("#question").value.trim();
  if (question.length < 2) {
    $("#formError").textContent = "Enter a question.";
    return;
  }
  dialog.close();
  run({ question, ...Object.fromEntries(new FormData(e.target)) });
};
$("#menu").onclick = () => toggle(true);
$("#shade").onclick = () => toggle(false);
$("#export").onclick = download;
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") toggle(false);
});
document.addEventListener("click", (e) => {
  const b = e.target.closest("button,a.brand");
  if (!b || !catalog) return;
  const d = b.dataset;
  if (b.matches(".close")) dialog.close();
  if (b.matches(".brand") || d.action === "home") {
    e.preventDefault();
    if (report) renderReport(report);
    else run({ question: catalog.examples[0] });
  }
  if (d.action === "ask") ask();
  if (d.action === "edit") ask(previous);
  if (d.action === "search") searchPage();
  if (d.action === "data") dataPage();
  if (d.action === "clear") {
    historyItems = [];
    localStorage.removeItem("rs.history");
    $("#recents").innerHTML = "";
    b.textContent = "History cleared";
  }
  if (d.example !== undefined)
    run({ question: catalog.standard[d.example], standard: true });
  if (d.recent !== undefined) run(historyItems[d.recent]);
  if (d.suggest !== undefined) {
    $("#question").value = catalog.examples[d.suggest];
    $("#suggestions").open = false;
    $("#question").focus();
  }
  if (d.term) {
    $("#lookup input").value = d.term;
    $("#lookup").requestSubmit();
  }
  if (d.tab) evidence(d.tab);
  if (d.action === "table") {
    evidence("calc");
    $(".tabs").scrollIntoView({ block: "start" });
  }
  if (d.row || d.ref) {
    const row = $("#review-" + (d.row || d.ref)),
      detail = row.querySelector(".detail");
    detail.hidden = d.ref ? false : !detail.hidden;
    row.querySelector("button").setAttribute("aria-expanded", !detail.hidden);
    if (d.ref) {
      row.focus();
      row.scrollIntoView({ block: "center" });
      row.classList.add("flash");
      setTimeout(() => row.classList.remove("flash"), 1500);
    }
  }
});
async function init() {
  main.innerHTML = wait("Opening the order archive…");
  try {
    catalog = await api("catalog");
    $("#questions").innerHTML = catalog.examples
      .map(
        (q, i) =>
          `<button type="button" data-suggest="${i}">${esc(q)}</button>`,
      )
      .join("");
    $("#starters").innerHTML = [
      "Delivery & ratings",
      "Sales performance",
      "Category rankings",
      "Damaged products",
      "Regional delays",
      "Cancellations",
      "Payment methods",
      "Seller ratings",
      "Order volume",
    ]
      .map((s, i) => `<button data-example="${i}">${s}</button>`)
      .join("");
    await run(
      historyItems[0] ||
        (catalog.generation
          ? { question: catalog.examples[0] }
          : { question: catalog.standard[0], standard: true }),
    );
  } catch (e) {
    main.innerHTML =
      '<h1>Archive unavailable</h1><p class="intro">' +
      esc(e.message) +
      '</p><button class="outline" id="retry">Try again</button>';
    $("#retry").onclick = init;
  }
}
init();
