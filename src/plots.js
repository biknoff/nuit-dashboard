// Plotly chart helpers — dark theme tuned to match styles.css.
const PLOT_LAYOUT_BASE = {
  paper_bgcolor: "#161b22",
  plot_bgcolor: "#161b22",
  font: { color: "#e6edf3", family: "-apple-system, system-ui, sans-serif", size: 12 },
  margin: { l: 50, r: 20, t: 20, b: 40 },
  xaxis: { gridcolor: "#30363d", zerolinecolor: "#30363d" },
  yaxis: { gridcolor: "#30363d", zerolinecolor: "#30363d" },
  bargap: 0.05,
};

const PLOT_CONFIG = { displayModeBar: false, responsive: true };

export function histogram(divId, values, xtitle, percentiles = true) {
  const trace = {
    x: values,
    type: "histogram",
    marker: { color: "#58a6ff" },
    nbinsx: 40,
  };
  const layout = JSON.parse(JSON.stringify(PLOT_LAYOUT_BASE));
  layout.xaxis.title = xtitle;
  layout.yaxis.title = "Count";
  const shapes = [];
  if (percentiles && values.length > 1) {
    const sorted = [...values].sort((a, b) => a - b);
    const p = (q) => sorted[Math.floor(q * (sorted.length - 1))];
    [["P10", p(0.1)], ["P50", p(0.5)], ["P90", p(0.9)]].forEach(([name, v]) => {
      shapes.push({
        type: "line", x0: v, x1: v, y0: 0, y1: 1, yref: "paper",
        line: { color: "#f0883e", width: 1, dash: "dash" },
      });
      layout.annotations = (layout.annotations || []).concat([{
        x: v, y: 1, yref: "paper", text: name, showarrow: false,
        font: { size: 10, color: "#f0883e" }, yshift: 10,
      }]);
    });
    layout.shapes = shapes;
  }
  Plotly.newPlot(divId, [trace], layout, PLOT_CONFIG);
}
