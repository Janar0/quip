<script lang="ts">
  let { data }: { data: Record<string, unknown> } = $props();

  function displayValue(value: unknown): string {
    if (value === null || value === undefined || value === '') return '—';
    return String(value);
  }

  const category = $derived(typeof data?.category === 'string' ? data.category.trim() : '');
  const fromValue = $derived(displayValue(data?.from_value));
  const fromUnit = $derived(typeof data?.from_unit === 'string' ? data.from_unit.trim() : '');
  const fromLabel = $derived(typeof data?.from_label === 'string' ? data.from_label.trim() : '');
  const toValue = $derived(displayValue(data?.to_value));
  const toUnit = $derived(typeof data?.to_unit === 'string' ? data.to_unit.trim() : '');
  const toLabel = $derived(typeof data?.to_label === 'string' ? data.to_label.trim() : '');
  const formula = $derived(typeof data?.formula === 'string' ? data.formula.trim() : '');
</script>

<div class="widget-converter my-1">
  {#if category}
    <div class="wc-cat">{category}</div>
  {/if}

  <div class="wc-row">
    <div class="wc-side">
      <div class="wc-value">{fromValue}</div>
      {#if fromUnit}
        <div class="wc-unit">{fromUnit}</div>
      {/if}
      {#if fromLabel}
        <div class="wc-label">{fromLabel}</div>
      {/if}
    </div>

    <div class="wc-arrow" aria-hidden="true">
      <svg
        width="24"
        height="24"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.75"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        <path d="M5 12h14" />
        <path d="M13 5l7 7-7 7" />
      </svg>
    </div>

    <div class="wc-side">
      <div class="wc-value wc-result">{toValue}</div>
      {#if toUnit}
        <div class="wc-unit">{toUnit}</div>
      {/if}
      {#if toLabel}
        <div class="wc-label">{toLabel}</div>
      {/if}
    </div>
  </div>

  {#if formula}
    <div class="wc-formula">{formula}</div>
  {/if}
</div>

<style>
  .widget-converter {
    padding: 1.25rem;
    text-align: center;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wc-cat {
    font-size: 0.68rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--quip-text-muted);
    margin-bottom: 0.75rem;
  }

  .wc-row {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 1rem;
  }

  .wc-side {
    flex: 1;
    min-width: 0;
    max-width: 14rem;
  }

  .wc-value {
    font-size: 2rem;
    font-weight: 800;
    line-height: 1.15;
    letter-spacing: -0.02em;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
    overflow-wrap: anywhere;
  }

  .wc-result {
    color: var(--quip-link);
  }

  .wc-unit {
    font-size: 0.95rem;
    font-weight: 600;
    color: var(--quip-text-dim);
    margin-top: 0.15rem;
  }

  .wc-label {
    font-size: 0.75rem;
    color: var(--quip-text-muted);
    margin-top: 0.15rem;
  }

  .wc-arrow {
    color: var(--quip-text-muted);
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .wc-formula {
    margin-top: 0.9rem;
    padding-top: 0.7rem;
    border-top: 1px solid var(--quip-border);
    font-size: 0.78rem;
    color: var(--quip-text-muted);
  }
</style>
