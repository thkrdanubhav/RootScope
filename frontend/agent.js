// Stream public events only. Questions and retrieved text are always rendered as text.
export async function investigate(input, signal, onStep) {
  const response = await fetch("/api/investigate/stream", {
    method: "POST",
    body: JSON.stringify(input),
    headers: { "Content-Type": "application/json" },
    signal,
  });
  if (!response.ok) {
    const { detail } = await response.json();
    throw new Error(
      typeof detail === "string" ? detail : "Check your question and filters.",
    );
  }
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    const lines = (buffer + value).split("\n");
    buffer = lines.pop();
    for (const line of lines) {
      if (!line) continue;
      const event = JSON.parse(line);
      if (event.error) throw new Error(event.error);
      if (event.report) return event.report;
      onStep(event.step);
    }
  }
  throw new Error(
    "The investigation stopped before a report was ready. Try again.",
  );
}

const fmt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 6 });
const label = (s) =>
  s.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());
export function resultTable(result, esc) {
  const { columns, rows } = result;
  const max = columns.map((_, i) =>
    Math.max(0, ...rows.map((r) => (typeof r[i] === "number" ? r[i] : 0))),
  );
  const cells = rows
    .map(
      (row) =>
        "<tr>" +
        row
          .map((x, i) => {
            const bar =
              i > 0 &&
              rows.length > 1 &&
              typeof x === "number" &&
              x > 0 &&
              max[i] > 0;
            const style = bar
              ? ' class="measure" style="--share:' + (x / max[i]) * 100 + '%"'
              : "";
            return (
              "<td" +
              style +
              ">" +
              esc(typeof x === "number" ? fmt.format(x) : (x ?? "—")) +
              "</td>"
            );
          })
          .join("") +
        "</tr>",
    )
    .join("");
  return (
    '<div class="scroll aggregate"><table><thead><tr>' +
    columns.map((c) => "<th>" + esc(label(c)) + "</th>").join("") +
    "</tr></thead><tbody>" +
    cells +
    "</tbody></table></div>" +
    (result.truncated
      ? "<p>Showing the first 100 rows. Narrow the question to see more detail.</p>"
      : "")
  );
}
export function steps(r, esc) {
  return (
    "<h2>Investigation steps</h2><p>LangGraph · " +
    esc(r.model) +
    " · " +
    (r.duration_ms / 1000).toFixed(1) +
    " s</p>" +
    r.trace
      .map(
        (s, i) =>
          '<div class="panel"><h3>' +
          (i + 1) +
          " &nbsp; " +
          esc(s.label) +
          " · " +
          s.ms +
          ' ms</h3><p class="trace">' +
          esc(s.detail) +
          "</p></div>",
      )
      .join("")
  );
}
export function calculations(r, esc) {
  return (
    "<h2>Executed SQL</h2><p>All queries use the selected purchase filters. Each table has a different unit of analysis. Orders count purchases, items count individual products and payments count payment records.</p>" +
    r.results
      .map(
        (result, i) =>
          "<h3>Result " + (i + 1) + "</h3><pre>" + esc(result.sql) + "</pre>",
      )
      .join("") +
    r.searches
      .map(
        (s) =>
          "<h3>Reviews " +
          s.first +
          "–" +
          s.last +
          " · " +
          esc(s.term) +
          "</h3><pre>" +
          esc(s.sql) +
          "</pre>",
      )
      .join("")
  );
}
export function exportAgent(r) {
  return [
    "RootScope · Investigation",
    r.question,
    JSON.stringify(r.filters),
    r.headline,
    ...r.results.map((result) =>
      [
        result.sql,
        result.columns.join(" | "),
        ...result.rows.map((row) => row.join(" | ")),
        result.truncated ? "First 100 rows" : "",
      ].join("\n"),
    ),
    ...r.searches.map((s) => s.term + "\n" + s.sql),
    ...r.findings.map((f) => f.text + " [" + f.source + "]"),
    ...r.reviews.map(
      (x, i) =>
        "[" +
        (i + 1) +
        "] " +
        x.id +
        " · " +
        x.reviewed +
        " · " +
        x.score +
        "/5 · " +
        x.state +
        "\n" +
        x.text,
    ),
    ...r.trace.map((step) => step.label + " — " + step.detail),
    "Olist · https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce · CC BY-NC-SA 4.0",
  ].join("\n\n");
}
