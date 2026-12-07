// Dashboard page: data from /api/v1/analytics/ 
// I initially included more charts, but some of them didn't provide much useful information
// with our current dataset. I decided to focus on revenue, booking trends and package popularity
// I also added data labels so users can read the values without hovering over each chart

import Chart from "chart.js/auto";
import ChartDataLabels from "chartjs-plugin-datalabels"; 

type Row = Record<string, string | number>;

// set colors  
const RUST = "#883d2c";
const TEAL = "#2f5d62";
const OCHRE = "#b8862f";
const INK = "#20241f";
const INK_MUTED = "#5b5e57";
const RULE = "#d8d2c3";
const FONT = '"Source Sans 3 Variable", "Source Sans 3", Arial, sans-serif';

// Use shorter currency labels on the charts to save space, but show the full amount in tooltips and KPI cards.
const money = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const shortMoney = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1 });

// time format change
function monthName(month: string | number) {
  const [year, m] = String(month).split("-").map(Number);
  return new Date(year, m - 1, 1).toLocaleDateString("en-US", { month: "short", year: "numeric" });
}

// loading state management when fetching data
function setStatus(key: string, text: string) {
  const el = document.querySelector<HTMLElement>(`[data-status="${key}"]`);
  if (!el) return;
  el.textContent = text;
  el.hidden = text === "";
}

function setCard(key: string, text: string) {
  const el = document.querySelector<HTMLElement>(`[data-card="${key}"]`);
  if (el) el.textContent = text;
}

export async function enhanceAnalytics() {
  const root = document.getElementById("analytics");
  if (!root) return; 

  let data;
  try {
    const response = await fetch(root.dataset.url ?? "");
    if (!response.ok) throw new Error(String(response.status));
    data = await response.json();
  } catch {
    for (const key of ["monthly_revenue", "destinations", "packages", "trend"]) {
      setStatus(key, "Could not load the data. Refresh to try again.");
    }
    for (const key of ["total_revenue", "total_bookings", "total_passengers", "package_adoption_percent"]) {
      setCard(key, "–");
    }
    return;
  }

  // 4 KPI cards 
  const s = data.summary;
  setCard("total_revenue", money.format(s.total_revenue));
  setCard("total_bookings", String(s.total_bookings));
  setCard("total_passengers", String(s.total_passengers));
  setCard("package_adoption_percent", `${Number(s.package_adoption_percent).toFixed(1)}%`);


  Chart.register(ChartDataLabels);
  Chart.defaults.font.family = FONT;
  Chart.defaults.font.size = 13;
  Chart.defaults.color = INK_MUTED;
  Chart.defaults.borderColor = RULE;
  Chart.defaults.maintainAspectRatio = false;
  // Each chart only has one dataset, so a legend isn't necessary
  Chart.defaults.plugins.legend.display = false;

  // labels points or bars
  const labelAbove = { anchor: "end", align: "top", offset: 4, color: INK, font: { weight: 600, size: 12 } };
  const labelRight = { anchor: "end", align: "right", offset: 4, color: INK, font: { weight: 600, size: 12 } };

  // draw the chart
  function draw(key: string, rows: Row[], valueKey: string, config: any) {
    const canvas = document.getElementById(`chart-${key}`) as HTMLCanvasElement | null;
    if (!canvas) return;
    let total = 0;
    for (const row of rows) total += Number(row[valueKey]);
    if (total === 0) {
      setStatus(key, "No data yet.");
      return;
    }
    setStatus(key, "");
    new Chart(canvas, config);
  }

  // Monthly revenue 
  const months: Row[] = data.monthly_revenue;
  draw("monthly_revenue", months, "revenue", {
    type: "line",
    data: {
      labels: months.map((r) => monthName(r.month)),
      datasets: [{
        label: "Revenue",
        data: months.map((r) => r.revenue),
        borderColor: RUST,
        backgroundColor: "rgba(136, 61, 44, 0.12)",
        fill: true,
        tension: 0, // straight lines: monthly totals, no values in between
        pointRadius: 4,
        pointBackgroundColor: RUST,
      }],
    },
    options: {
      layout: { padding: { top: 24, left: 16, right: 24 } },
      scales: { y: { beginAtZero: true, ticks: { callback: (v: number) => shortMoney.format(v) } }, x: { grid: { display: false } } },
      plugins: {
        tooltip: { callbacks: { label: (c: any) => money.format(c.parsed.y) } },
        datalabels: { ...labelAbove, formatter: (v: number) => shortMoney.format(v) },
      },
    },
  });

  // Revenue by destination 
  const destinations: Row[] = data.revenue_by_destination;
  draw("destinations", destinations, "revenue", {
    type: "bar",
    data: {
      labels: destinations.map((r) => r.destination),
      datasets: [{ label: "Revenue", data: destinations.map((r) => r.revenue), backgroundColor: TEAL }],
    },
    options: {
      indexAxis: "y", 
      layout: { padding: { right: 70 } },
      scales: { x: { beginAtZero: true, ticks: { callback: (v: number) => shortMoney.format(v) } }, y: { grid: { display: false } } },
      plugins: {
        tooltip: { callbacks: { label: (c: any) => money.format(c.parsed.x) } },
        datalabels: { ...labelRight, formatter: (v: number) => money.format(v) },
      },
    },
  });

  // Package popularity 
  const packages: Row[] = data.packages;
  draw("packages", packages, "sold", {
    type: "bar",
    data: {
      labels: packages.map((r) => r.package),
      datasets: [{ label: "Passengers", data: packages.map((r) => r.sold), backgroundColor: OCHRE }],
    },
    options: {
      indexAxis: "y",
      layout: { padding: { right: 30 } },
      scales: { x: { beginAtZero: true, ticks: { precision: 0 } }, y: { grid: { display: false } } },
      plugins: { datalabels: labelRight },
    },
  });

  // Booking trend chart
  const bookings: Row[] = data.bookings_by_month;
  draw("trend", bookings, "bookings", {
    type: "line",
    data: {
      labels: bookings.map((r) => monthName(r.month)),
      datasets: [{
        label: "Bookings",
        data: bookings.map((r) => r.bookings),
        borderColor: RUST,
        backgroundColor: "rgba(136, 61, 44, 0.12)",
        fill: true,
        tension: 0, // straight lines: monthly totals, no values in between
        pointRadius: 3,
      }],
    },
    options: {
      layout: { padding: { top: 28, left: 8, right: 16 } },
      scales: { y: { beginAtZero: true, ticks: { precision: 0 } }, x: { grid: { display: false } } },
      plugins: { datalabels: labelAbove },
    },
  });
}
