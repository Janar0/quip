<script lang="ts">
  import { locale } from 'svelte-i18n';
  import { safeWidgetUrl } from './url';

  interface FactItem {
    label: string;
    value: string;
  }

  interface EntityLink {
    label: string;
    url: string;
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function toText(value: unknown, ru = false): string {
    if (typeof value === 'string') return value.trim();
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    if (typeof value === 'boolean') return value ? (ru ? 'Да' : 'Yes') : (ru ? 'Нет' : 'No');
    return '';
  }

  const title = $derived(toText(data?.title));
  const subtitle = $derived(toText(data?.subtitle));
  const category = $derived(toText(data?.category));
  const description = $derived(toText(data?.description));
  const imageUrl = $derived(safeWidgetUrl(data?.image, true));

  const facts = $derived.by((): FactItem[] => {
    if (!Array.isArray(data?.facts)) return [];
    const ru = isRu;
    return data.facts
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((item) => ({
        label: toText(item.label, ru),
        value: toText(item.value, ru),
      }))
      .filter((item) => item.label || item.value);
  });

  const links = $derived.by((): EntityLink[] => {
    if (!Array.isArray(data?.links)) return [];
    return data.links
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((item) => {
        const url = safeWidgetUrl(item.url, false);
        if (!url) return null;
        return {
          label: toText(item.label) || url,
          url,
        };
      })
      .filter((item): item is EntityLink => item !== null);
  });
</script>

<div class="widget-entity my-1">
  {#if imageUrl}
    <div class="we-hero">
      <img
        src={imageUrl}
        alt={title || 'Entity image'}
        loading="lazy"
        referrerpolicy="no-referrer"
        class="we-hero-img"
      />
    </div>
  {/if}

  <div class="we-body">
    <div class="we-header">
      {#if title}
        <h3 class="we-title">{title}</h3>
      {/if}
      {#if category}
        <span class="we-badge">{category}</span>
      {/if}
    </div>

    {#if subtitle}
      <div class="we-subtitle">{subtitle}</div>
    {/if}

    {#if description}
      <p class="we-desc">{description}</p>
    {/if}

    {#if facts.length > 0}
      <dl class="we-facts">
        {#each facts as fact, idx (`${idx}-${fact.label}`)}
          <div class="we-fact">
            <dt class="we-fact-label">{fact.label}</dt>
            <dd class="we-fact-value">{fact.value}</dd>
          </div>
        {/each}
      </dl>
    {/if}

    {#if links.length > 0}
      <div class="we-links">
        {#each links as link, idx (`${idx}-${link.url}`)}
          <a href={link.url} target="_blank" rel="noopener noreferrer" class="we-link">
            {link.label} →
          </a>
        {/each}
      </div>
    {/if}
  </div>
</div>

<style>
  .widget-entity {
    overflow: hidden;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .we-hero {
    border-bottom: 1px solid var(--quip-border);
    background: var(--quip-bg);
  }

  .we-hero-img {
    width: 100%;
    max-height: 15rem;
    object-fit: cover;
    display: block;
  }

  .we-body {
    padding: 1.2rem 1.25rem;
  }

  .we-header {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 0.45rem 0.65rem;
  }

  .we-title {
    margin: 0;
    font-size: 1.2rem;
    font-weight: 700;
    line-height: 1.3;
    color: var(--quip-text);
  }

  .we-badge {
    font-size: 0.68rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--quip-link);
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    padding: 0.14rem 0.5rem;
    border-radius: 999px;
  }

  .we-subtitle {
    margin-top: 0.25rem;
    font-size: 0.85rem;
    color: var(--quip-text-dim);
  }

  .we-desc {
    margin: 0.7rem 0 0;
    font-size: 0.86rem;
    line-height: 1.55;
    color: var(--quip-text-dim);
  }

  .we-facts {
    margin: 0.9rem 0 0;
    display: flex;
    flex-direction: column;
  }

  .we-fact {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 1rem;
    padding: 0.45rem 0;
    border-top: 1px solid var(--quip-border);
  }

  .we-fact-label {
    font-size: 0.8rem;
    color: var(--quip-text-muted);
    flex-shrink: 0;
  }

  .we-fact-value {
    margin: 0;
    font-size: 0.84rem;
    font-weight: 600;
    color: var(--quip-text);
    text-align: right;
  }

  .we-links {
    display: flex;
    flex-wrap: wrap;
    gap: 0.85rem;
    margin-top: 0.85rem;
    padding-top: 0.75rem;
    border-top: 1px solid var(--quip-border);
  }

  .we-link {
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--quip-link);
    text-decoration: none;
    transition: opacity 140ms ease;
  }

  .we-link:hover {
    opacity: 0.8;
    text-decoration: underline;
  }
</style>
