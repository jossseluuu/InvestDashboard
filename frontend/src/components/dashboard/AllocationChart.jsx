import {
  Chart as ChartJS,
  ArcElement,
  Tooltip,
  Legend,
} from "chart.js";
import { Doughnut } from "react-chartjs-2";

ChartJS.register(ArcElement, Tooltip, Legend);

const PALETTE = [
  "#2563EB",
  "#16A34A",
  "#DC2626",
  "#9CA3AF",
  "#D97706",
  "#7C3AED",
  "#0891B2",
];

const MAX_SEGMENTS = 7;

export default function AllocationChart({ assets }) {
  if (!assets.length) {
    return (
      <div className="card">
        <p className="card-title">Allocation</p>
        <div className="state-center">No assets</div>
      </div>
    );
  }

  const totalValue = assets.reduce(
    (s, a) => s + (a.current_value ?? a.avg_cost * a.quantity),
    0
  );

  const sorted = [...assets].sort((a, b) => {
    const av = a.current_value ?? a.avg_cost * a.quantity;
    const bv = b.current_value ?? b.avg_cost * b.quantity;
    return bv - av;
  });

  const top = sorted.slice(0, MAX_SEGMENTS);
  const rest = sorted.slice(MAX_SEGMENTS);

  const segments = top.map((a) => ({
    label: a.ticker,
    value: a.current_value ?? a.avg_cost * a.quantity,
  }));

  if (rest.length > 0) {
    segments.push({
      label: "Others",
      value: rest.reduce((s, a) => s + (a.current_value ?? a.avg_cost * a.quantity), 0),
    });
  }

  const data = {
    labels: segments.map((s) => s.label),
    datasets: [
      {
        data: segments.map((s) => +((s.value / totalValue) * 100).toFixed(2)),
        backgroundColor: PALETTE.slice(0, segments.length),
        borderWidth: 0,
        hoverOffset: 4,
      },
    ],
  };

  const options = {
    responsive: true,
    cutout: "65%",
    plugins: {
      legend: {
        position: "bottom",
        labels: {
          font: { size: 12, family: "Inter" },
          color: "#6B6B6B",
          padding: 12,
          usePointStyle: true,
          pointStyleWidth: 8,
        },
      },
      tooltip: {
        callbacks: {
          label: (ctx) => ` ${ctx.label}: ${ctx.parsed.toFixed(1)}%`,
        },
      },
    },
  };

  return (
    <div className="card">
      <p className="card-title">Allocation</p>
      <Doughnut data={data} options={options} />
    </div>
  );
}
