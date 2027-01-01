<script lang="ts">
  import { locale } from 'svelte-i18n';

  type Priority = 'high' | 'medium' | 'low' | '';

  interface ChecklistItemInput {
    key: string;
    label: string;
    detail: string;
    initialChecked: boolean;
    priority: Priority;
  }

  interface ChecklistItemView extends ChecklistItemInput {
    checked: boolean;
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function priorityLabel(p: Priority, ru: boolean): string {
    if (!ru) return p;
    if (p === 'high') return 'высокий';
    if (p === 'medium') return 'средний';
    if (p === 'low') return 'низкий';
    return p;
  }

  let checkedOverride = $state.raw<{
    forData: Record<string, unknown>;
    overrides: Map<number, boolean>;
  } | null>(null);

  function toText(value: unknown): string {
    if (typeof value === 'string') return value.trim();
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    return '';
  }

  function normalizePriority(value: unknown): Priority {
    const raw = toText(value).toLowerCase();
    if (raw === 'high' || raw === 'medium' || raw === 'low') return raw;
    return '';
  }

  const title = $derived(toText(data?.title));
  const description = $derived(toText(data?.description));

  const baseItems = $derived.by((): ChecklistItemInput[] => {
    if (!Array.isArray(data?.items)) return [];
    return data.items
      .filter((raw): raw is Record<string, unknown> => Boolean(raw && typeof raw === 'object'))
      .map((raw, idx) => ({
        key: `${idx}-${toText(raw.id) || toText(raw.label)}`,
        label: toText(raw.label),
        detail: toText(raw.detail),
        initialChecked: Boolean(raw.checked),
        priority: normalizePriority(raw.priority),
      }));
  });

  const activeOverrides = $derived(
    checkedOverride && checkedOverride.forData === data ? checkedOverride.overrides : null,
  );

  const items = $derived.by((): ChecklistItemView[] =>
    baseItems.map((item, idx) => ({
      ...item,
      checked: activeOverrides?.has(idx) ? Boolean(activeOverrides.get(idx)) : item.initialChecked,
    })),
  );

  const totalCount = $derived(items.length);
  const checkedCount = $derived(items.filter((item) => item.checked).length);
  const progressPercent = $derived(
    totalCount > 0 ? Math.round((checkedCount / totalCount) * 100) : 0,
  );

  function toggleItem(idx: number) {
    const current = items[idx]?.checked ?? false;
    const next = new Map(activeOverrides ?? []);
    next.set(idx, !current);
    checkedOverride = { forData: data, overrides: next };
  }
</script>

<div class="widget-checklist my-1">
  <div class="wcl-header">
    <div class="wcl-header-text">
      {#if title}
        <h3 class="wcl-title">{title}</h3>
      {/if}
      {#if description}
        <div class="wcl-desc">{description}</div>
      {/if}
    </div>
    {#if totalCount > 0}
      <span class="wcl-progress-text">{checkedCount}/{totalCount}</span>
    {/if}
  </div>

  {#if totalCount > 0}
    <div
      class="wcl-track"
      role="progressbar"
      aria-valuenow={checkedCount}
      aria-valuemin={0}
      aria-valuemax={totalCount}
    >
      <div class="wcl-bar" style="width: {progressPercent}%"></div>
    </div>

    <ul class="wcl-items">
      {#each items as item, idx (item.key)}
        <li>
          <button
            type="button"
            role="checkbox"
            aria-checked={item.checked}
            class="wcl-item"
            class:wcl-checked={item.checked}
            onclick={() => toggleItem(idx)}
          >
            <span class="wcl-box" aria-hidden="true">
              {#if item.checked}
                <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
                  <polyline points="5 13 10 18 19 7" />
                </svg>
              {/if}
            </span>
            <span class="wcl-body">
              <span class="wcl-row">
                <span class="wcl-label">{item.label}</span>
                {#if item.priority}
                  <span class="wcl-priority wcl-priority-{item.priority}">{priorityLabel(item.priority, isRu)}</span>
                {/if}
              </span>
              {#if item.detail}
                <span class="wcl-detail">{item.detail}</span>
              {/if}
            </span>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</div>

<style>
  .widget-checklist {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wcl-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 0.75rem;
  }

  .wcl-header-text {
    min-width: 0;
  }

  .wcl-title {
    margin: 0;
    font-size: 1.12rem;
    font-weight: 700;
    line-height: 1.3;
    color: var(--quip-text);
  }

  .wcl-desc {
    margin-top: 0.2rem;
    font-size: 0.82rem;
    color: var(--quip-text-dim);
  }

  .wcl-progress-text {
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--quip-link);
    font-variant-numeric: tabular-nums;
    padding: 0.14rem 0.55rem;
    border-radius: 999px;
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    flex-shrink: 0;
  }

  .wcl-track {
    margin-top: 0.75rem;
    height: 6px;
    border-radius: 999px;
    background: var(--quip-hover);
    overflow: hidden;
  }

  .wcl-bar {
    height: 100%;
    border-radius: 999px;
    background: var(--quip-success);
    transition: width 220ms ease;
  }

  .wcl-items {
    list-style: none;
    margin: 0.85rem 0 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
  }

  .wcl-item {
    width: 100%;
    display: flex;
    align-items: flex-start;
    gap: 0.65rem;
    text-align: left;
    padding: 0.65rem 0.78rem;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.65);
    border: 1px solid var(--quip-border);
    background: var(--quip-bg);
    color: inherit;
    font: inherit;
    cursor: pointer;
    transition: background-color 140ms ease, border-color 140ms ease;
  }

  .wcl-item:hover {
    background: var(--quip-hover);
  }

  .wcl-item:focus-visible {
    outline: 2px solid var(--quip-link);
    outline-offset: 2px;
  }

  .wcl-box {
    width: 1.1rem;
    height: 1.1rem;
    margin-top: 0.1rem;
    flex-shrink: 0;
    border-radius: 0.3rem;
    border: 1.5px solid var(--quip-border-strong);
    background: var(--quip-bg);
    color: var(--quip-bg);
    display: flex;
    align-items: center;
    justify-content: center;
    transition: background-color 140ms ease, border-color 140ms ease;
  }

  .wcl-checked .wcl-box {
    background: var(--quip-success);
    border-color: var(--quip-success);
  }

  .wcl-body {
    min-width: 0;
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }

  .wcl-row {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.35rem 0.5rem;
  }

  .wcl-label {
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--quip-text);
    line-height: 1.35;
  }

  .wcl-checked .wcl-label {
    color: var(--quip-text-muted);
    text-decoration: line-through;
  }

  .wcl-priority {
    font-size: 0.65rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    padding: 0.08rem 0.42rem;
    border-radius: 999px;
    border: 1px solid var(--quip-border);
    background: var(--quip-hover);
    color: var(--quip-text-muted);
    flex-shrink: 0;
  }

  .wcl-priority-high {
    color: var(--quip-error);
    border-color: color-mix(in srgb, var(--quip-error) 35%, var(--quip-border));
    background: color-mix(in srgb, var(--quip-error) 12%, var(--quip-bg));
  }

  .wcl-priority-medium {
    color: var(--quip-warning);
    border-color: color-mix(in srgb, var(--quip-warning) 35%, var(--quip-border));
    background: color-mix(in srgb, var(--quip-warning) 12%, var(--quip-bg));
  }

  .wcl-priority-low {
    color: var(--quip-text-muted);
  }

  .wcl-detail {
    font-size: 0.78rem;
    color: var(--quip-text-dim);
    line-height: 1.4;
  }
</style>
