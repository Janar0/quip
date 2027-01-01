<script lang="ts">
  import { theme, type ThemeName } from '$lib/stores/theme';

  interface ChartDataset {
    label: string;
    data: number[];
    color?: string;
  }

  interface ChartData {
    chartType: string;
    labels: string[];
    datasets: ChartDataset[];
    options?: { stacked?: boolean; showLegend?: boolean };
  }

  const PALETTE: Record<ThemeName, { legend: string; tick: string; grid: string; accent: string }> = {
    dark: {
      legend: '#a1a5b0',
      tick: '#858996',
      grid: 'rgba(255, 255, 255, 0.08)',
      accent: '#a5b4fc',
    },
    light: {
      legend: '#525663',
      tick: '#606472',
      grid: 'rgba(15, 17, 22, 0.09)',
      accent: '#4353c9',
    },
  };

  let { data }: { data: ChartData } = $props();
  let canvas = $state<HTMLCanvasElement | undefined>(undefined);

  $effect(() => {
    const targetCanvas = canvas;
    const currentData = data;
    const currentTheme = $theme;
    if (!targetCanvas) return;

    const palette = PALETTE[currentTheme];
    let cancelled = false;
    let chart: { destroy(): void } | undefined;

    (async () => {
      const { Chart, registerables } = await import('chart.js');
      if (cancelled || !targetCanvas) return;
      Chart.register(...registerables);

      const isPie = currentData.chartType === 'pie' || currentData.chartType === 'doughnut';

      chart = new Chart(targetCanvas, {
        type: currentData.chartType as 'bar',
        data: {
          labels: currentData.labels,
          datasets: currentData.datasets.map((d) => ({
            label: d.label,
            data: d.data,
            backgroundColor: isPie
              ? d.data.map((_, i) => `hsl(${(i * 360) / d.data.length}, 65%, ${currentTheme === 'dark' ? 58 : 48}%)`)
              : (d.color ?? palette.accent) + '80',
            borderColor: d.color ?? palette.accent,
            borderWidth: isPie ? 0 : 2,
            tension: 0.3,
          })),
        },
        options: {
          responsive: true,
          maintainAspectRatio: true,
          plugins: {
            legend: {
              display: currentData.options?.showLegend ?? true,
              labels: { color: palette.legend, font: { size: 11 } },
            },
          },
          scales: isPie
            ? {}
            : {
                x: {
                  ticks: { color: palette.tick },
                  grid: { color: palette.grid },
                  stacked: currentData.options?.stacked ?? false,
                },
                y: {
                  ticks: { color: palette.tick },
                  grid: { color: palette.grid },
                  stacked: currentData.options?.stacked ?? false,
                },
              },
        },
      });
    })();

    return () => {
      cancelled = true;
      chart?.destroy();
      chart = undefined;
    };
  });
</script>

<div class="p-3">
  <canvas bind:this={canvas}></canvas>
</div>
