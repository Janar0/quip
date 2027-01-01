<script lang="ts">
  import { locale } from 'svelte-i18n';

  interface SpecRow {
    label: string;
    value: string;
  }

  interface ComparisonItem {
    name: string;
    subtitle: string;
    badge: string;
    price: string;
    score: string;
    pros: string[];
    cons: string[];
    specs: SpecRow[];
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function toText(value: unknown): string {
    if (typeof value === 'string') return value.trim();
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    return '';
  }

  function toStringList(value: unknown): string[] {
    if (!Array.isArray(value)) return [];
    return value.map(toText).filter((entry) => entry.length > 0);
  }

  const title = $derived(toText(data?.title));
  const subtitle = $derived(toText(data?.subtitle));
  const verdict = $derived(toText(data?.verdict));

  const items = $derived.by((): ComparisonItem[] => {
    if (!Array.isArray(data?.items)) return [];
    return data.items
      .filter((raw): raw is Record<string, unknown> => Boolean(raw && typeof raw === 'object'))
      .map((raw) => {
        const specs = Array.isArray(raw.specs)
          ? raw.specs
              .filter((s): s is Record<string, unknown> => Boolean(s && typeof s === 'object'))
              .map((s) => ({
                label: toText(s.label),
                value: toText(s.value),
              }))
              .filter((s) => s.label || s.value)
          : [];
        return {
          name: toText(raw.name),
          subtitle: toText(raw.subtitle),
          badge: toText(raw.badge),
          price: toText(raw.price),
          score: toText(raw.score),
          pros: toStringList(raw.pros),
          cons: toStringList(raw.cons),
          specs,
        };
      });
  });
</script>

<div class="widget-comparison my-1">
  {#if title || subtitle}
    <div class="wcm-header">
      {#if title}
        <h3 class="wcm-title">{title}</h3>
      {/if}
      {#if subtitle}
        <div class="wcm-subtitle">{subtitle}</div>
      {/if}
    </div>
  {/if}

  {#if items.length > 0}
    <div class="wcm-grid">
      {#each items as item, idx (`${idx}-${item.name}`)}
        <article class="wcm-item" class:wcm-featured={Boolean(item.badge)}>
          <div class="wcm-item-head">
            <div class="wcm-name">{item.name}</div>
            {#if item.badge}
              <span class="wcm-badge">{item.badge}</span>
            {/if}
          </div>

          {#if item.subtitle}
            <div class="wcm-item-sub">{item.subtitle}</div>
          {/if}

          {#if item.price || item.score}
            <div class="wcm-meta">
              {#if item.price}
                <span class="wcm-price">{item.price}</span>
              {/if}
              {#if item.score}
                <span class="wcm-score">{item.score}</span>
              {/if}
            </div>
          {/if}

          {#if item.specs.length > 0}
            <dl class="wcm-specs">
              {#each item.specs as spec, sIdx (`${sIdx}-${spec.label}`)}
                <div class="wcm-spec">
                  <dt class="wcm-spec-label">{spec.label}</dt>
                  <dd class="wcm-spec-value">{spec.value}</dd>
                </div>
              {/each}
            </dl>
          {/if}

          {#if item.pros.length > 0}
            <ul class="wcm-list wcm-pros" aria-label={isRu ? 'Плюсы' : 'Pros'}>
              {#each item.pros as pro, pIdx (`${pIdx}-${pro}`)}
                <li class="wcm-list-row">
                  <span class="wcm-mark" aria-hidden="true">+</span>
                  <span>{pro}</span>
                </li>
              {/each}
            </ul>
          {/if}

          {#if item.cons.length > 0}
            <ul class="wcm-list wcm-cons" aria-label={isRu ? 'Минусы' : 'Cons'}>
              {#each item.cons as con, cIdx (`${cIdx}-${con}`)}
                <li class="wcm-list-row">
                  <span class="wcm-mark" aria-hidden="true">−</span>
                  <span>{con}</span>
                </li>
              {/each}
            </ul>
          {/if}
        </article>
      {/each}
    </div>
  {/if}

  {#if verdict}
    <div class="wcm-verdict">
      <span class="wcm-verdict-label">{isRu ? 'Итог' : 'Verdict'}</span>
      <p class="wcm-verdict-text">{verdict}</p>
    </div>
  {/if}
</div>

<style>
  .widget-comparison {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wcm-header {
    margin-bottom: 0.9rem;
  }

  .wcm-title {
    margin: 0;
    font-size: 1.12rem;
    font-weight: 700;
    line-height: 1.3;
    color: var(--quip-text);
  }

  .wcm-subtitle {
    margin-top: 0.2rem;
    font-size: 0.82rem;
    color: var(--quip-text-dim);
  }

  .wcm-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(12.5rem, 1fr));
    gap: 0.75rem;
  }

  .wcm-item {
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
    padding: 0.9rem;
    background: var(--quip-bg);
    border: 1px solid var(--quip-border);
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.7);
  }

  .wcm-featured {
    border-color: color-mix(in srgb, var(--quip-link) 45%, var(--quip-border));
  }

  .wcm-item-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.35rem 0.5rem;
  }

  .wcm-name {
    font-size: 0.95rem;
    font-weight: 700;
    color: var(--quip-text);
    line-height: 1.25;
  }

  .wcm-badge {
    font-size: 0.65rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--quip-link);
    background: color-mix(in srgb, var(--quip-link) 12%, var(--quip-hover));
    border: 1px solid color-mix(in srgb, var(--quip-link) 30%, var(--quip-border));
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
  }

  .wcm-item-sub {
    font-size: 0.78rem;
    color: var(--quip-text-dim);
    line-height: 1.4;
  }

  .wcm-meta {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.35rem 0.6rem;
  }

  .wcm-price {
    font-size: 1.05rem;
    font-weight: 800;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
  }

  .wcm-score {
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--quip-link);
    font-variant-numeric: tabular-nums;
  }

  .wcm-specs {
    margin: 0;
    display: flex;
    flex-direction: column;
  }

  .wcm-spec {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.6rem;
    padding: 0.3rem 0;
    border-top: 1px solid var(--quip-border);
    font-size: 0.76rem;
  }

  .wcm-spec-label {
    color: var(--quip-text-muted);
  }

  .wcm-spec-value {
    margin: 0;
    font-weight: 600;
    color: var(--quip-text);
    text-align: right;
  }

  .wcm-list {
    list-style: none;
    margin: 0;
    padding: 0.35rem 0 0;
    border-top: 1px solid var(--quip-border);
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.78rem;
    line-height: 1.4;
  }

  .wcm-list-row {
    display: flex;
    align-items: flex-start;
    gap: 0.4rem;
  }

  .wcm-mark {
    font-weight: 700;
    flex-shrink: 0;
  }

  .wcm-pros {
    color: var(--quip-success);
  }

  .wcm-cons {
    color: var(--quip-error);
  }

  .wcm-verdict {
    margin-top: 0.9rem;
    padding: 0.72rem 0.9rem;
    background: var(--quip-hover);
    border-left: 3px solid var(--quip-link);
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.55);
  }

  .wcm-verdict-label {
    display: block;
    font-size: 0.68rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--quip-text-muted);
    margin-bottom: 0.2rem;
  }

  .wcm-verdict-text {
    margin: 0;
    font-size: 0.84rem;
    line-height: 1.45;
    color: var(--quip-text);
  }
</style>
