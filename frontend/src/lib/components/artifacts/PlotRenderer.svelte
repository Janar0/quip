<script lang="ts">
  import { evaluate } from '$lib/utils/matheval';
  import { theme, type ThemeName } from '$lib/stores/theme';

  interface PlotParam {
    name: string;
    label?: string;
    min: number;
    max: number;
    default: number;
    step: number;
  }

  interface PlotData {
    expression: string;
    xRange: [number, number];
    yRange?: [number, number] | null;
    params?: PlotParam[];
    showGrid?: boolean;
  }

  const PALETTE: Record<ThemeName, { bg: string; grid: string; axes: string; labels: string; curve: string }> = {
    dark: {
      bg: '#141519',
      grid: '#272932',
      axes: '#525663',
      labels: '#9b9fa9',
      curve: '#a5b4fc',
    },
    light: {
      bg: '#ffffff',
      grid: '#e5e7eb',
      axes: '#9ca3af',
      labels: '#585c68',
      curve: '#4353c9',
    },
  };

  let { data }: { data: PlotData } = $props();

  let canvas = $state<HTMLCanvasElement | undefined>(undefined);
  let paramValues = $state<Record<string, number>>({});
  let resizeTick = $state(0);
  let palette = $derived(PALETTE[$theme]);

  // Initialize param defaults
  $effect(() => {
    const defaults: Record<string, number> = {};
    for (const p of data.params ?? []) defaults[p.name] = p.default;
    paramValues = defaults;
  });

  // Redraw when split-pane or viewport resizes the canvas
  $effect(() => {
    const target = canvas;
    if (!target || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(() => {
      resizeTick += 1;
    });
    observer.observe(target);
    return () => observer.disconnect();
  });

  // Redraw on param, data, theme, or resize change
  $effect(() => {
    const currentTheme = $theme;
    void resizeTick;
    void data.expression;
    void data.xRange;
    void data.yRange;
    void data.showGrid;
    const currentParams = { ...paramValues };
    if (!canvas) return;
    drawPlot(canvas, currentTheme, currentParams);
  });

  function drawPlot(
    target: HTMLCanvasElement,
    currentTheme: ThemeName,
    currentParams: Record<string, number>,
  ) {
    const ctx = target.getContext('2d');
    if (!ctx) return;
    const colors = PALETTE[currentTheme];
    const dpr = window.devicePixelRatio || 1;
    const w = target.clientWidth;
    const h = target.clientHeight;
    if (w <= 0 || h <= 0) return;

    target.width = w * dpr;
    target.height = h * dpr;
    ctx.scale(dpr, dpr);

    ctx.clearRect(0, 0, w, h);

    // Background
    ctx.fillStyle = colors.bg;
    ctx.fillRect(0, 0, w, h);

    const [xMin, xMax] = data.xRange;
    const padding = 40;
    const plotW = w - padding * 2;
    const plotH = h - padding * 2;
    if (plotW <= 0 || plotH <= 0) return;

    // Calculate points
    const points: [number, number][] = [];
    const steps = Math.max(1, plotW);
    for (let i = 0; i <= steps; i++) {
      const x = xMin + (xMax - xMin) * (i / steps);
      try {
        const y = evaluate(data.expression, { ...currentParams, x });
        if (isFinite(y)) points.push([x, y]);
      } catch { /* skip bad point */ }
    }

    if (points.length === 0) return;

    // Y range
    const ys = points.map((p) => p[1]);
    let [yMin, yMax] = data.yRange ?? [Math.min(...ys), Math.max(...ys)];
    const yPad = (yMax - yMin) * 0.1 || 1;
    yMin -= yPad;
    yMax += yPad;

    function toCanvasX(x: number) { return padding + ((x - xMin) / (xMax - xMin)) * plotW; }
    function toCanvasY(y: number) { return padding + ((yMax - y) / (yMax - yMin)) * plotH; }

    // Grid
    if (data.showGrid !== false) {
      ctx.strokeStyle = colors.grid;
      ctx.lineWidth = 0.5;
      for (let i = 0; i <= 10; i++) {
        const x = xMin + (xMax - xMin) * (i / 10);
        const cx = toCanvasX(x);
        ctx.beginPath(); ctx.moveTo(cx, padding); ctx.lineTo(cx, h - padding); ctx.stroke();
      }
      for (let i = 0; i <= 8; i++) {
        const y = yMin + (yMax - yMin) * (i / 8);
        const cy = toCanvasY(y);
        ctx.beginPath(); ctx.moveTo(padding, cy); ctx.lineTo(w - padding, cy); ctx.stroke();
      }
    }

    // Axes
    ctx.strokeStyle = colors.axes;
    ctx.lineWidth = 1;
    if (yMin <= 0 && yMax >= 0) {
      const y0 = toCanvasY(0);
      ctx.beginPath(); ctx.moveTo(padding, y0); ctx.lineTo(w - padding, y0); ctx.stroke();
    }
    if (xMin <= 0 && xMax >= 0) {
      const x0 = toCanvasX(0);
      ctx.beginPath(); ctx.moveTo(x0, padding); ctx.lineTo(x0, h - padding); ctx.stroke();
    }

    // Curve
    ctx.strokeStyle = colors.curve;
    ctx.lineWidth = 2;
    ctx.beginPath();
    let started = false;
    for (const [x, y] of points) {
      const cx = toCanvasX(x);
      const cy = toCanvasY(y);
      if (cy < -1000 || cy > h + 1000) { started = false; continue; }
      if (!started) { ctx.moveTo(cx, cy); started = true; }
      else ctx.lineTo(cx, cy);
    }
    ctx.stroke();

    // Axis labels
    ctx.fillStyle = colors.labels;
    ctx.font = '11px system-ui';
    ctx.textAlign = 'center';
    for (let i = 0; i <= 10; i += 2) {
      const x = xMin + (xMax - xMin) * (i / 10);
      ctx.fillText(x.toFixed(1), toCanvasX(x), h - padding + 15);
    }
    ctx.textAlign = 'right';
    for (let i = 0; i <= 8; i += 2) {
      const y = yMin + (yMax - yMin) * (i / 8);
      ctx.fillText(y.toFixed(1), padding - 5, toCanvasY(y) + 4);
    }
  }
</script>

{#if data.params?.length}
  <div class="grid grid-cols-2 md:grid-cols-3 gap-x-4 gap-y-1 px-4 py-2">
    {#each data.params as param}
      <label class="text-xs space-y-0.5">
        <span class="text-muted">{param.label ?? param.name}: <strong>{paramValues[param.name] ?? param.default}</strong></span>
        <input
          type="range"
          class="w-full"
          style="accent-color: {palette.curve};"
          min={param.min}
          max={param.max}
          step={param.step}
          bind:value={paramValues[param.name]}
        />
      </label>
    {/each}
  </div>
{/if}

<canvas bind:this={canvas} class="w-full" style="height: 300px;"></canvas>

<p class="text-center text-xs text-subtle py-1.5">y = {data.expression}</p>
