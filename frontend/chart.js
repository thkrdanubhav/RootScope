const colors = ["#11745f", "#7387ab"];
const count = (x) => x.toLocaleString("en-US", { maximumFractionDigits: 1 });
const value = (x, unit) =>
  x == null
    ? "—"
    : unit === "currency"
      ? "R$ " +
        x.toLocaleString("en-US", {
          minimumFractionDigits: 2,
          maximumFractionDigits: 2,
        })
      : count(x) + (unit === "percent" ? "%" : "");
const period = (label, day) =>
  new Date(label + "T12:00").toLocaleDateString(
    "en-GB",
    day
      ? { month: "short", day: "numeric" }
      : { month: "short", year: "2-digit" },
  );
const esc = (s) =>
  String(s)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;");
export function table(chart) {
  return (
    '<div class="scroll"><table><thead><tr><th>' +
    (chart.kind === "trend" ? "Purchase period" : "Group") +
    "</th><th>Orders</th>" +
    chart.series.map((s) => "<th>" + esc(s) + "</th>").join("") +
    "</tr></thead><tbody>" +
    chart.points
      .map(
        (p) =>
          "<tr><td>" +
          esc(
            chart.kind === "trend"
              ? period(p.label, chart.by_day)
              : p.key?.length === 32
                ? p.key
                : p.label,
          ) +
          "</td><td>" +
          count(p.n) +
          "</td>" +
          p.values
            .map((n) => "<td>" + value(n, chart.unit) + "</td>")
            .join("") +
          "</tr>",
      )
      .join("") +
    "</tbody></table></div>"
  );
}

export function plot(report) {
  const c = report.chart,
    p = c.points;
  if (c.kind === "ranking") {
    const max = Math.max(1, ...p.map((r) => r.values[0]));
    return (
      '<div class="barlist">' +
      p
        .map(
          (r) =>
            `<div class="bar"><span>${esc(r.label)}</span><div class="track"><div style="width:${(100 * r.values[0]) / max}%"></div></div><b>${value(r.values[0], c.unit)}</b></div>`,
        )
        .join("") +
      "</div>"
    );
  }
  const summary = report.compare.length
    ? report.compare
    : [
        {
          label: new Date(p.at(-1).label + "T12:00").toLocaleDateString(
            "en-GB",
            {
              year: "numeric",
              month: "short",
              ...(c.by_day ? { day: "numeric" } : {}),
            },
          ),
          value: p.at(-1).values[0],
        },
      ];
  return (
    '<div class="numline">' +
    summary
      .map(
        (r, i) =>
          `<div><div class="legend" style="--color:${colors[i]}">${esc(r.label)}</div><strong>${value(r.value, c.unit)}</strong></div>`,
      )
      .join("") +
    '</div><div class="graph"><svg role="img" aria-label="Trend over time. All plotted values are available in Calculation."></svg><output class="tip" hidden></output></div>'
  );
}

export function mount(chart) {
  const svg = document.querySelector(".graph svg");
  if (!svg) return;
  const tip = svg.nextElementSibling,
    p = chart.points;
  const draw = () => {
    const w = svg.clientWidth,
      h = svg.clientHeight;
    if (w < 80) return;
    const left = chart.unit === "currency" ? 62 : 40,
      right = w - 20;
    const x = (i) =>
      p.length === 1
        ? (left + right) / 2
        : left + ((right - left) * i) / (p.length - 1);
    const peak = Math.max(1, ...p.flatMap((r) => r.values));
    const raw = peak / 4,
      step = 10 ** Math.floor(Math.log10(raw));
    const max =
      chart.unit === "percent" && peak > 70
        ? 100
        : Math.ceil((raw / step) * 2) * step * 2;
    const y = (n) => h - 29 - ((h - 43) * n) / max;
    const label = (n) =>
      chart.unit === "currency"
        ? "R$ " +
          Intl.NumberFormat("en-US", {
            notation: "compact",
            maximumFractionDigits: 1,
          }).format(n)
        : value(n, chart.unit);
    const parts = [];
    for (let j = 0; j <= 4; j++) {
      let v = (max * j) / 4;
      parts.push(
        `<line x1="${left}" x2="${right}" y1="${y(v)}" y2="${y(v)}" stroke="#e3e9e6" stroke-dasharray="${j ? "3 4" : "0"}"/><text x="${left - 9}" y="${y(v) + 4}" text-anchor="end">${label(v)}</text>`,
      );
    }
    const ticks = Math.min(p.length, Math.max(2, Math.floor((w - left) / 75)));
    for (let j = 0; j < ticks; j++) {
      const i =
        ticks === 1 ? 0 : Math.round((j * (p.length - 1)) / (ticks - 1));
      parts.push(
        `<text x="${x(i)}" y="${h - 4}" text-anchor="middle">${period(p[i].label, chart.by_day)}</text>`,
      );
    }
    chart.series.forEach((name, s) => {
      let path = "",
        gap = true;
      p.forEach((r, i) => {
        const n = r.values[s];
        if (n === null) {
          gap = true;
          return;
        }
        path += (gap ? "M" : "L") + x(i) + " " + y(n) + " ";
        gap = false;
        parts.push(
          `<circle cx="${x(i)}" cy="${y(n)}" r="${i === p.length - 1 ? 3.8 : 2.2}" fill="${colors[s]}"/>`,
        );
      });
      parts.push(
        `<path d="${path}" fill="none" stroke="${colors[s]}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>`,
      );
    });
    svg.innerHTML =
      parts.join("") +
      '<line id="cursor" stroke="#8a9c96" y1="10" y2="' +
      (h - 29) +
      '" opacity="0"/>';
    svg.onpointermove = (e) => {
      const i = Math.max(
        0,
        Math.min(
          p.length - 1,
          Math.round(
            ((e.clientX - svg.getBoundingClientRect().left - left) /
              (right - left)) *
              (p.length - 1),
          ),
        ),
      );
      const cursor = svg.querySelector("#cursor");
      cursor.setAttribute("opacity", "1");
      cursor.setAttribute("x1", x(i));
      cursor.setAttribute("x2", x(i));
      tip.textContent = [
        period(p[i].label, chart.by_day),
        ...chart.series.map(
          (n, s) => n + "    " + value(p[i].values[s], chart.unit),
        ),
        count(p[i].n) + " orders",
      ].join("\n");
      tip.hidden = false;
      tip.style.left =
        Math.min(
          w - tip.offsetWidth,
          Math.max(0, x(i) + (x(i) > w / 2 ? -tip.offsetWidth - 10 : 10)),
        ) + "px";
      tip.style.top = "12px";
    };
    svg.onpointerleave = () => {
      tip.hidden = true;
      svg.querySelector("#cursor").setAttribute("opacity", "0");
    };
  };
  const observer = new ResizeObserver(draw);
  observer.observe(svg);
  draw();
  return observer;
}
