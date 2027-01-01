<script lang="ts">
  import { locale } from 'svelte-i18n';
  import { safeWidgetUrl } from './url';

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function parseCoord(value: unknown, min: number, max: number): number | null {
    let num: number;
    if (typeof value === 'number') {
      num = value;
    } else if (typeof value === 'string' && value.trim() !== '') {
      num = Number(value.trim());
    } else {
      return null;
    }
    if (!Number.isFinite(num) || num < min || num > max) return null;
    return num;
  }

  const name = $derived(typeof data?.name === 'string' ? data.name.trim() : '');
  const address = $derived(typeof data?.address === 'string' ? data.address.trim() : '');
  const category = $derived(typeof data?.category === 'string' ? data.category.trim() : '');
  const description = $derived(
    typeof data?.description === 'string' ? data.description.trim() : '',
  );
  const hours = $derived(typeof data?.hours === 'string' ? data.hours.trim() : '');
  const phone = $derived(typeof data?.phone === 'string' ? data.phone.trim() : '');
  const ratingDisplay = $derived(
    data?.rating === null || data?.rating === undefined || data?.rating === ''
      ? ''
      : String(data.rating).trim(),
  );

  const websiteUrl = $derived(safeWidgetUrl(data?.website, false));
  const lat = $derived(parseCoord(data?.lat, -90, 90));
  const lon = $derived(parseCoord(data?.lon, -180, 180));
  const mapUrl = $derived(
    lat !== null && lon !== null
      ? safeWidgetUrl(
          `https://www.openstreetmap.org/?mlat=${encodeURIComponent(String(lat))}&mlon=${encodeURIComponent(String(lon))}#map=16/${lat}/${lon}`,
          false,
        )
      : null,
  );
</script>

<div class="widget-places my-1">
  <div class="wp-header">
    <div class="wp-name">{name}</div>
    {#if category}
      <span class="wp-badge">{category}</span>
    {/if}
  </div>

  {#if ratingDisplay}
    <div class="wp-rating">
      <span class="wp-stars" aria-hidden="true">★</span>
      <span>{ratingDisplay}</span>
    </div>
  {/if}

  {#if description}
    <p class="wp-desc">{description}</p>
  {/if}

  {#if address || hours || phone}
    <div class="wp-details">
      {#if address}
        <div class="wp-row">
          <svg class="wp-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M21 10c0 7-9 13-9 13s-9-6-9-13a9 9 0 0 1 18 0z" />
            <circle cx="12" cy="10" r="3" />
          </svg>
          <span>{address}</span>
        </div>
      {/if}
      {#if hours}
        <div class="wp-row">
          <svg class="wp-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <circle cx="12" cy="12" r="10" />
            <polyline points="12 6 12 12 16 14" />
          </svg>
          <span>{hours}</span>
        </div>
      {/if}
      {#if phone}
        <div class="wp-row">
          <svg class="wp-icon" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6A19.79 19.79 0 0 1 2.12 4.18 2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.12.9.33 1.77.62 2.6a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.48-1.19a2 2 0 0 1 2.11-.45c.83.29 1.7.5 2.6.62A2 2 0 0 1 22 16.92z" />
          </svg>
          <span>{phone}</span>
        </div>
      {/if}
    </div>
  {/if}

  {#if websiteUrl || mapUrl}
    <div class="wp-links">
      {#if websiteUrl}
        <a href={websiteUrl} target="_blank" rel="noopener noreferrer" class="wp-link">
          {isRu ? 'Сайт →' : 'Website →'}
        </a>
      {/if}
      {#if mapUrl}
        <a href={mapUrl} target="_blank" rel="noopener noreferrer" class="wp-link">
          OpenStreetMap →
        </a>
      {/if}
    </div>
  {/if}
</div>

<style>
  .widget-places {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wp-header {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 0.45rem 0.6rem;
    margin-bottom: 0.35rem;
  }

  .wp-name {
    font-size: 1.12rem;
    font-weight: 700;
    color: var(--quip-text);
    line-height: 1.3;
  }

  .wp-badge {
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

  .wp-rating {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--quip-text);
    margin-bottom: 0.5rem;
  }

  .wp-stars {
    color: var(--quip-warning);
  }

  .wp-desc {
    font-size: 0.85rem;
    color: var(--quip-text-dim);
    margin: 0 0 0.75rem;
    line-height: 1.5;
  }

  .wp-details {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
  }

  .wp-row {
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    font-size: 0.82rem;
    color: var(--quip-text-muted);
    line-height: 1.4;
  }

  .wp-icon {
    flex-shrink: 0;
    margin-top: 0.15rem;
    color: var(--quip-text-dim);
  }

  .wp-links {
    display: flex;
    flex-wrap: wrap;
    gap: 0.85rem;
    margin-top: 0.85rem;
    padding-top: 0.75rem;
    border-top: 1px solid var(--quip-border);
  }

  .wp-link {
    font-size: 0.82rem;
    font-weight: 600;
    color: var(--quip-link);
    text-decoration: none;
    transition: opacity 140ms ease;
  }

  .wp-link:hover {
    opacity: 0.8;
    text-decoration: underline;
  }
</style>
