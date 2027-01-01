<script lang="ts">
  import { locale } from 'svelte-i18n';
  import { safeWidgetUrl } from './url';

  interface IngredientItem {
    amount: string;
    unit: string;
    name: string;
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  let servingsOverride = $state.raw<{ forData: Record<string, unknown>; value: number } | null>(null);
  let doneOverride = $state.raw<{ forData: Record<string, unknown>; set: Set<number> } | null>(null);

  const NUMERIC_AMOUNT = /^-?\d+([.,]\d+)?$/;

  function formatAmount(n: number): string {
    if (!Number.isFinite(n)) return '';
    if (Number.isInteger(n)) return String(n);
    return String(Math.round(n * 100) / 100).replace(/\.?0+$/, '');
  }

  function normalizeText(value: unknown): string {
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    if (typeof value === 'string') return value.trim();
    return '';
  }

  const title = $derived(typeof data?.title === 'string' ? data.title.trim() : '');
  const description = $derived(
    typeof data?.description === 'string' ? data.description.trim() : '',
  );
  const prepTime = $derived(typeof data?.prep_time === 'string' ? data.prep_time.trim() : '');
  const cookTime = $derived(typeof data?.cook_time === 'string' ? data.cook_time.trim() : '');
  const notes = $derived(typeof data?.notes === 'string' ? data.notes.trim() : '');

  const baseServings = $derived.by(() => {
    const raw =
      typeof data?.servings === 'number'
        ? data.servings
        : typeof data?.servings === 'string'
          ? Number(data.servings)
          : NaN;
    return Number.isFinite(raw) && raw > 0 ? Math.round(raw) : 1;
  });

  const currentServings = $derived(
    servingsOverride && servingsOverride.forData === data ? servingsOverride.value : baseServings,
  );

  const doneSteps = $derived(
    doneOverride && doneOverride.forData === data ? doneOverride.set : new Set<number>(),
  );

  const heroImages = $derived.by((): string[] => {
    if (!Array.isArray(data?.images)) return [];
    return data.images
      .map((url) => safeWidgetUrl(url, true))
      .filter((url): url is string => url !== null)
      .slice(0, 4);
  });

  const ingredients = $derived.by((): IngredientItem[] => {
    if (!Array.isArray(data?.ingredients)) return [];
    return data.ingredients
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((item) => ({
        amount: normalizeText(item.amount),
        unit: typeof item.unit === 'string' ? item.unit.trim() : '',
        name: typeof item.name === 'string' ? item.name.trim() : '',
      }));
  });

  const steps = $derived.by((): string[] => {
    if (!Array.isArray(data?.steps)) return [];
    return data.steps
      .map((step) => (typeof step === 'string' ? step.trim() : ''))
      .filter((step) => step.length > 0);
  });

  const tags = $derived.by((): string[] => {
    if (!Array.isArray(data?.tags)) return [];
    return data.tags
      .map((tag) => (typeof tag === 'string' ? tag.trim() : ''))
      .filter((tag) => tag.length > 0);
  });

  function formatIngredientAmount(item: IngredientItem): string {
    const raw = item.amount;
    const unit = item.unit;
    if (NUMERIC_AMOUNT.test(raw) && currentServings !== baseServings) {
      const scaled = (parseFloat(raw.replace(',', '.')) * currentServings) / baseServings;
      const formatted = formatAmount(scaled);
      return unit ? `${formatted} ${unit}` : formatted;
    }
    if (!raw) return unit;
    return unit ? `${raw} ${unit}` : raw;
  }

  function changeServings(delta: number) {
    const next = Math.max(1, currentServings + delta);
    servingsOverride = { forData: data, value: next };
  }

  function toggleStep(idx: number) {
    const next = new Set(doneSteps);
    if (next.has(idx)) {
      next.delete(idx);
    } else {
      next.add(idx);
    }
    doneOverride = { forData: data, set: next };
  }
</script>

<div class="widget-recipe my-1">
  {#if heroImages.length > 0}
    <div class="wr-hero wr-hero-{heroImages.length}">
      {#each heroImages as imgUrl, idx (`${idx}-${imgUrl}`)}
        <img
          src={imgUrl}
          alt={title || 'Recipe image'}
          loading="lazy"
          class="wr-hero-img"
        />
      {/each}
    </div>
  {/if}

  <div class="wr-body">
    {#if title}
      <h2 class="wr-title">{title}</h2>
    {/if}
    {#if description}
      <p class="wr-desc">{description}</p>
    {/if}

    <div class="wr-controls">
      <div class="wr-servings">
        <span>{isRu ? 'Порции' : 'Servings'}</span>
        <div class="wr-serv-group">
          <button
            type="button"
            class="wr-serv-btn"
            aria-label={isRu ? 'Уменьшить порции' : 'Decrease servings'}
            disabled={currentServings <= 1}
            onclick={() => changeServings(-1)}
          >
            −
          </button>
          <span class="wr-serv-val">{currentServings}</span>
          <button
            type="button"
            class="wr-serv-btn"
            aria-label={isRu ? 'Увеличить порции' : 'Increase servings'}
            onclick={() => changeServings(1)}
          >
            +
          </button>
        </div>
      </div>

      {#if cookTime}
        <div class="wr-meta-pill">
          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
            <circle cx="12" cy="12" r="10" />
            <polyline points="12 6 12 12 16 14" />
          </svg>
          <span>{cookTime}</span>
        </div>
      {/if}

      {#if prepTime}
        <div class="wr-meta-pill">
          <span>{isRu ? 'подгот.' : 'prep'} {prepTime}</span>
        </div>
      {/if}
    </div>

    {#if ingredients.length > 0}
      <div class="wr-section">
        <div class="wr-section-title">{isRu ? 'Ингредиенты' : 'Ingredients'}</div>
        <ul class="wr-ingredients">
          {#each ingredients as item, idx (`${idx}-${item.name}`)}
            <li class="wr-ing">
              <span class="wr-ing-dot" aria-hidden="true"></span>
              {#if item.amount || item.unit}
                <span class="wr-ing-amount">{formatIngredientAmount(item)}</span>
              {/if}
              <span class="wr-ing-name">{item.name}</span>
            </li>
          {/each}
        </ul>
      </div>
    {/if}

    {#if steps.length > 0}
      <div class="wr-section">
        <div class="wr-section-title">{isRu ? 'Шаги' : 'Steps'}</div>
        <ol class="wr-steps">
          {#each steps as step, idx (`${idx}-${step}`)}
            {@const done = doneSteps.has(idx)}
            <li>
              <button
                type="button"
                class="wr-step"
                class:wr-step-done={done}
                aria-pressed={done}
                onclick={() => toggleStep(idx)}
              >
                <span class="wr-step-badge" aria-hidden="true">
                  <svg class="wr-step-hex" viewBox="0 0 24 24" fill="currentColor">
                    <polygon points="12,2 21.5,7 21.5,17 12,22 2.5,17 2.5,7" />
                  </svg>
                  {#if done}
                    <svg class="wr-step-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round">
                      <polyline points="5 13 10 18 19 7" />
                    </svg>
                  {:else}
                    <span class="wr-step-num">{idx + 1}</span>
                  {/if}
                </span>
                <span class="wr-step-text">{step}</span>
              </button>
            </li>
          {/each}
        </ol>
      </div>
    {/if}

    {#if notes}
      <div class="wr-notes">
        <div class="wr-section-title">{isRu ? 'Заметки' : 'Notes'}</div>
        <p class="wr-notes-text">{notes}</p>
      </div>
    {/if}

    {#if tags.length > 0}
      <div class="wr-tags">
        {#each tags as tag, idx (`${idx}-${tag}`)}
          <span class="wr-tag">{tag}</span>
        {/each}
      </div>
    {/if}
  </div>
</div>

<style>
  .widget-recipe {
    overflow: hidden;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wr-hero {
    display: grid;
    gap: 2px;
    background: var(--quip-border);
  }

  .wr-hero-1 {
    grid-template-columns: 1fr;
  }

  .wr-hero-2 {
    grid-template-columns: 1fr 1fr;
  }

  .wr-hero-3 {
    grid-template-columns: 2fr 1fr;
    grid-template-rows: 1fr 1fr;
  }

  .wr-hero-4 {
    grid-template-columns: 1fr 1fr;
    grid-template-rows: 1fr 1fr;
  }

  .wr-hero-img {
    width: 100%;
    height: 100%;
    object-fit: cover;
    display: block;
    aspect-ratio: 16 / 10;
    min-height: 7.5rem;
  }

  .wr-hero-1 .wr-hero-img {
    aspect-ratio: 21 / 9;
    max-height: 16rem;
  }

  .wr-hero-3 .wr-hero-img:first-child {
    grid-row: span 2;
    aspect-ratio: auto;
  }

  .wr-body {
    padding: 1.25rem 1.35rem;
  }

  .wr-title {
    font-size: 1.35rem;
    font-weight: 800;
    color: var(--quip-text);
    letter-spacing: -0.015em;
    margin: 0 0 0.3rem;
    line-height: 1.25;
  }

  .wr-desc {
    font-size: 0.85rem;
    color: var(--quip-text-dim);
    margin: 0 0 0.9rem;
    line-height: 1.5;
  }

  .wr-controls {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.65rem;
    margin-bottom: 1.15rem;
    padding-bottom: 0.85rem;
    border-bottom: 1px solid var(--quip-border);
  }

  .wr-servings {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.8rem;
    color: var(--quip-text-dim);
  }

  .wr-serv-group {
    display: inline-flex;
    align-items: center;
    gap: 0.45rem;
    padding: 0.18rem 0.5rem;
    border: 1px solid var(--quip-border);
    border-radius: 999px;
    background: var(--quip-bg);
  }

  .wr-serv-btn {
    font-size: 0.95rem;
    line-height: 1;
    padding: 0.1rem 0.35rem;
    color: var(--quip-text-dim);
    background: transparent;
    border: none;
    cursor: pointer;
    font-family: inherit;
    transition: color 120ms ease;
  }

  .wr-serv-btn:hover:not(:disabled) {
    color: var(--quip-text);
  }

  .wr-serv-btn:disabled {
    opacity: 0.4;
    cursor: default;
  }

  .wr-serv-val {
    font-weight: 700;
    color: var(--quip-text);
    min-width: 1.3em;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }

  .wr-meta-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.74rem;
    color: var(--quip-text-dim);
    padding: 0.25rem 0.65rem;
    border-radius: 999px;
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
  }

  .wr-section {
    margin-bottom: 1.15rem;
  }

  .wr-section-title {
    font-size: 0.7rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.08em;
    color: var(--quip-text-muted);
    margin-bottom: 0.55rem;
  }

  .wr-ingredients {
    list-style: none;
    margin: 0;
    padding: 0;
  }

  .wr-ing {
    display: flex;
    align-items: baseline;
    gap: 0.55rem;
    padding: 0.4rem 0;
    font-size: 0.86rem;
    color: var(--quip-text);
    border-bottom: 1px solid var(--quip-border);
  }

  .wr-ing:last-child {
    border-bottom: none;
  }

  .wr-ing-dot {
    width: 4px;
    height: 4px;
    border-radius: 999px;
    background: var(--quip-text-muted);
    flex-shrink: 0;
    transform: translateY(-2px);
  }

  .wr-ing-amount {
    font-weight: 600;
    color: var(--quip-link);
    min-width: 4rem;
    flex-shrink: 0;
    font-variant-numeric: tabular-nums;
  }

  .wr-ing-name {
    color: var(--quip-text);
  }

  .wr-steps {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .wr-step {
    width: 100%;
    text-align: left;
    display: flex;
    align-items: flex-start;
    gap: 0.75rem;
    padding: 0.45rem 0.5rem;
    border: none;
    background: transparent;
    color: inherit;
    font: inherit;
    cursor: pointer;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.6);
    transition: background-color 120ms ease;
  }

  .wr-step:hover {
    background: var(--quip-hover);
  }

  .wr-step:focus-visible {
    outline: 2px solid var(--quip-link);
    outline-offset: 2px;
  }

  .wr-step-badge {
    position: relative;
    width: 1.75rem;
    height: 1.75rem;
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    color: color-mix(in srgb, var(--quip-link) 18%, transparent);
    transition: color 140ms ease;
  }

  .wr-step-hex {
    width: 100%;
    height: 100%;
    display: block;
  }

  .wr-step-num {
    position: absolute;
    font-size: 0.74rem;
    font-weight: 700;
    color: var(--quip-link);
  }

  .wr-step-check {
    position: absolute;
    width: 0.95rem;
    height: 0.95rem;
    color: var(--quip-bg);
  }

  .wr-step-text {
    font-size: 0.86rem;
    line-height: 1.55;
    color: var(--quip-text);
    padding-top: 0.16rem;
    transition: color 140ms ease;
  }

  .wr-step-done .wr-step-badge {
    color: var(--quip-success);
  }

  .wr-step-done .wr-step-text {
    color: var(--quip-text-muted);
    text-decoration: line-through;
  }

  .wr-notes {
    margin-top: 0.5rem;
    padding: 0.8rem 0.95rem;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.65);
    background: var(--quip-hover);
    border-left: 2px solid var(--quip-link);
  }

  .wr-notes .wr-section-title {
    margin-bottom: 0.35rem;
  }

  .wr-notes-text {
    font-size: 0.82rem;
    color: var(--quip-text-dim);
    line-height: 1.55;
    margin: 0;
    white-space: pre-wrap;
  }

  .wr-tags {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.95rem;
    padding-top: 0.7rem;
    border-top: 1px solid var(--quip-border);
  }

  .wr-tag {
    font-size: 0.7rem;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    color: var(--quip-text-muted);
  }
</style>
