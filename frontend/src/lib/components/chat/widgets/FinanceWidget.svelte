<script lang="ts">
  import { locale } from 'svelte-i18n';

  interface MetricItem {
    label: string;
    value: string;
  }

  type Direction = 'up' | 'down' | 'flat';

  interface SparklineGeometry {
    linePoints: string;
    areaPoints: string;
    singlePoint: { cx: number; cy: number } | null;
  }

  const CHART_W = 240;
  const CHART_H = 56;
  const PAD_X = 4;
  const PAD_Y = 6;
  const PLOT_W = CHART_W - PAD_X * 2;
  const PLOT_H = CHART_H - PAD_Y * 2;
  const MID_Y = PAD_Y + PLOT_H / 2;

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function toText(value: unknown): string {
    if (typeof value === 'string') return value.trim();
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    return '';
  }

  function toFiniteNumber(value: unknown): number | null {
    if (typeof value === 'number') {
      return Number.isFinite(value) ? value : null;
    }
    if (typeof value === 'string') {
      const trimmed = value.trim();
      if (!trimmed) return null;
      const parsed = Number(trimmed);
      return Number.isFinite(parsed) ? parsed : null;
    }
    return null;
  }

  const symbol = $derived(toText(data?.symbol));
  const name = $derived(toText(data?.name));
  const price = $derived(toText(data?.price) || '—');
  const currency = $derived(toText(data?.currency));
  const change = $derived(toText(data?.change));
  const changePercent = $derived(toText(data?.change_percent));
  const period = $derived(toText(data?.period));
  const updatedAt = $derived(toText(data?.updated_at));

  const direction = $derived.by((): Direction => {
    const raw = toText(data?.direction).toLowerCase();
    if (raw === 'up' || raw === 'down' || raw === 'flat') return raw;
    const sample = change || changePercent;
    if (sample.startsWith('+') || sample.startsWith('▲')) return 'up';
    if (sample.startsWith('-') || sample.startsWith('−') || sample.startsWith('▼')) return 'down';
    const numeric = toFiniteNumber(sample.replace(/%$/, ''));
    if (numeric !== null) {
      if (numeric > 0) return 'up';
      if (numeric < 0) return 'down';
    }
    return 'flat';
  });

  const deltaLabel = $derived.by(() => {
    if (change && changePercent) return `${change} (${changePercent})`;
    return change || changePercent;
  });

  const arrow = $derived(direction === 'up' ? '▲' : direction === 'down' ? '▼' : '•');

  const sparkline = $derived.by((): SparklineGeometry | null => {
    if (!Array.isArray(data?.series)) return null;
    const values = data.series
      .map(toFiniteNumber)
      .filter((v): v is number => v !== null);
    if (values.length === 0) return null;

    if (values.length === 1) {
      const startX = PAD_X.toFixed(2);
      const endX = (CHART_W - PAD_X).toFixed(2);
      const y = MID_Y.toFixed(2);
      return {
        linePoints: `${startX},${y} ${endX},${y}`,
        areaPoints: `${startX},${(CHART_H - PAD_Y).toFixed(2)} ${startX},${y} ${endX},${y} ${endX},${(CHART_H - PAD_Y).toFixed(2)}`,
        singlePoint: { cx: CHART_W / 2, cy: MID_Y },
      };
    }

    const min = Math.min(...values);
    const max = Math.max(...values);
    const span = max - min;
    const coords = values.map((v, i) => {
      const x = PAD_X + (i / (values.length - 1)) * PLOT_W;
      const y = span === 0 ? MID_Y : PAD_Y + PLOT_H - ((v - min) / span) * PLOT_H;
      return { x, y };
    });

    if (coords.some((pt) => !Number.isFinite(pt.x) || !Number.isFinite(pt.y))) {
      return null;
    }

    const linePoints = coords.map((pt) => `${pt.x.toFixed(2)},${pt.y.toFixed(2)}`).join(' ');
    const bottomY = (CHART_H - PAD_Y).toFixed(2);
    const firstX = coords[0].x.toFixed(2);
    const lastX = coords[coords.length - 1].x.toFixed(2);
    const areaPoints = `${firstX},${bottomY} ${linePoints} ${lastX},${bottomY}`;

    return {
      linePoints,
      areaPoints,
      singlePoint: null,
    };
  });

  const metrics = $derived.by((): MetricItem[] => {
    if (!Array.isArray(data?.metrics)) return [];
    return data.metrics
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((item) => ({
        label: toText(item.label),
        value: toText(item.value),
      }))
      .filter((item) => item.label || item.value);
  });
</script>

<div class="widget-finance my-1">
  <div class="wf-head">
    <div class="wf-identity">
      {#if symbol}
        <div class="wf-symbol">{symbol}</div>
      {/if}
      {#if name}
        <div class="wf-name">{name}</div>
      {/if}
    </div>
    {#if period}
      <span class="wf-period">{period}</span>
    {/if}
  </div>

  <div class="wf-price-row">
    <span class="wf-price">{price}</span>
    {#if currency}
      <span class="wf-currency">{currency}</span>
    {/if}
    <span class="wf-delta wf-{direction}" data-direction={direction}>
      <span aria-hidden="true">{arrow}</span>
      <span>{deltaLabel || (direction === 'flat' ? '0.00%' : '')}</span>
    </span>
  </div>

  {#if sparkline}
    <div class="wf-chart wf-{direction}">
      <svg
        viewBox="0 0 {CHART_W} {CHART_H}"
        preserveAspectRatio="none"
        class="wf-svg"
        role="img"
        aria-label={isRu ? 'График динамики цены' : 'Price trend sparkline'}
      >
        <polygon points={sparkline.areaPoints} class="wf-area" />
        <polyline
          points={sparkline.linePoints}
          fill="none"
          stroke="currentColor"
          stroke-width="2"
          stroke-linecap="round"
          stroke-linejoin="round"
        />
        {#if sparkline.singlePoint}
          <circle
            cx={sparkline.singlePoint.cx}
            cy={sparkline.singlePoint.cy}
            r="3"
            fill="currentColor"
          />
        {/if}
      </svg>
    </div>
  {/if}

  {#if metrics.length > 0}
    <dl class="wf-metrics">
      {#each metrics as metric, idx (`${idx}-${metric.label}`)}
        <div class="wf-metric">
          <dt class="wf-metric-label">{metric.label}</dt>
          <dd class="wf-metric-value">{metric.value}</dd>
        </div>
      {/each}
    </dl>
  {/if}

  {#if updatedAt}
    <div class="wf-updated">{isRu ? 'Обновлено:' : 'Updated:'} {updatedAt}</div>
  {/if}
</div>

<style>
  .widget-finance {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wf-head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 0.75rem;
  }

  .wf-identity {
    min-width: 0;
  }

  .wf-symbol {
    font-size: 1.15rem;
    font-weight: 800;
    color: var(--quip-text);
    line-height: 1.2;
    letter-spacing: -0.01em;
  }

  .wf-name {
    margin-top: 0.15rem;
    font-size: 0.82rem;
    color: var(--quip-text-dim);
  }

  .wf-period {
    font-size: 0.7rem;
    font-weight: 600;
    color: var(--quip-text-muted);
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    padding: 0.14rem 0.5rem;
    border-radius: 999px;
    flex-shrink: 0;
  }

  .wf-price-row {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 0.45rem 0.55rem;
    margin-top: 0.7rem;
  }

  .wf-price {
    font-size: 1.95rem;
    font-weight: 800;
    line-height: 1.1;
    color: var(--quip-text);
    letter-spacing: -0.02em;
    font-variant-numeric: tabular-nums;
  }

  .wf-currency {
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--quip-text-muted);
  }

  .wf-delta {
    display: inline-flex;
    align-items: center;
    gap: 0.28rem;
    font-size: 0.8rem;
    font-weight: 700;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    font-variant-numeric: tabular-nums;
    border: 1px solid var(--quip-border);
    background: var(--quip-hover);
    color: var(--quip-text-muted);
  }

  .wf-up {
    color: var(--quip-success);
  }

  .wf-delta.wf-up {
    background: color-mix(in srgb, var(--quip-success) 14%, var(--quip-bg));
    border-color: color-mix(in srgb, var(--quip-success) 35%, var(--quip-border));
  }

  .wf-down {
    color: var(--quip-error);
  }

  .wf-delta.wf-down {
    background: color-mix(in srgb, var(--quip-error) 14%, var(--quip-bg));
    border-color: color-mix(in srgb, var(--quip-error) 35%, var(--quip-border));
  }

  .wf-flat {
    color: var(--quip-text-muted);
  }

  .wf-chart {
    margin-top: 0.85rem;
    padding: 0.45rem 0.55rem;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.65);
    background: var(--quip-bg);
    border: 1px solid var(--quip-border);
  }

  .wf-svg {
    display: block;
    width: 100%;
    height: 3.5rem;
  }

  .wf-area {
    fill: currentColor;
    opacity: 0.12;
  }

  .wf-metrics {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(7.25rem, 1fr));
    gap: 0.65rem 0.85rem;
    margin: 0.9rem 0 0;
    padding-top: 0.75rem;
    border-top: 1px solid var(--quip-border);
  }

  .wf-metric-label {
    font-size: 0.72rem;
    color: var(--quip-text-muted);
  }

  .wf-metric-value {
    margin: 0.12rem 0 0;
    font-size: 0.88rem;
    font-weight: 700;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
  }

  .wf-updated {
    margin-top: 0.7rem;
    font-size: 0.72rem;
    color: var(--quip-text-muted);
  }
</style>
