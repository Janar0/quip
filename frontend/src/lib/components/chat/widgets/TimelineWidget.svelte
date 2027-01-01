<script lang="ts">
  type EventStatus = 'done' | 'active' | 'upcoming';

  interface TimelineEvent {
    date: string;
    title: string;
    description: string;
    status: EventStatus;
  }

  let { data }: { data: Record<string, unknown> } = $props();

  function toText(value: unknown): string {
    if (typeof value === 'string') return value.trim();
    if (typeof value === 'number' && Number.isFinite(value)) return String(value);
    return '';
  }

  function normalizeStatus(value: unknown): EventStatus {
    const raw = toText(value).toLowerCase();
    if (raw === 'done' || raw === 'active' || raw === 'upcoming') return raw;
    return 'upcoming';
  }

  const title = $derived(toText(data?.title));
  const subtitle = $derived(toText(data?.subtitle));

  const events = $derived.by((): TimelineEvent[] => {
    if (!Array.isArray(data?.events)) return [];
    return data.events
      .filter((raw): raw is Record<string, unknown> => Boolean(raw && typeof raw === 'object'))
      .map((raw) => ({
        date: toText(raw.date),
        title: toText(raw.title),
        description: toText(raw.description),
        status: normalizeStatus(raw.status),
      }));
  });
</script>

<div class="widget-timeline my-1">
  {#if title || subtitle}
    <div class="wt-header">
      {#if title}
        <h3 class="wt-title">{title}</h3>
      {/if}
      {#if subtitle}
        <div class="wt-subtitle">{subtitle}</div>
      {/if}
    </div>
  {/if}

  {#if events.length > 0}
    <ol class="wt-events">
      {#each events as event, idx (`${idx}-${event.date}-${event.title}`)}
        <li class="wt-event wt-{event.status}" data-status={event.status}>
          <span class="wt-marker" aria-hidden="true">
            {#if event.status === 'done'}
              <svg width="9" height="9" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round">
                <polyline points="5 13 10 18 19 7" />
              </svg>
            {:else if event.status === 'active'}
              <span class="wt-marker-core"></span>
            {/if}
          </span>
          <div class="wt-content">
            {#if event.date}
              <div class="wt-date">{event.date}</div>
            {/if}
            {#if event.title}
              <div class="wt-event-title">{event.title}</div>
            {/if}
            {#if event.description}
              <p class="wt-desc">{event.description}</p>
            {/if}
          </div>
        </li>
      {/each}
    </ol>
  {/if}
</div>

<style>
  .widget-timeline {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wt-header {
    margin-bottom: 0.9rem;
  }

  .wt-title {
    margin: 0;
    font-size: 1.12rem;
    font-weight: 700;
    line-height: 1.3;
    color: var(--quip-text);
  }

  .wt-subtitle {
    margin-top: 0.2rem;
    font-size: 0.82rem;
    color: var(--quip-text-dim);
  }

  .wt-events {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
  }

  .wt-event {
    position: relative;
    display: flex;
    gap: 0.85rem;
    padding-bottom: 1rem;
  }

  .wt-event:last-child {
    padding-bottom: 0;
  }

  .wt-event:not(:last-child)::before {
    content: '';
    position: absolute;
    left: 0.5rem;
    top: 1.15rem;
    bottom: 0;
    width: 2px;
    background: var(--quip-border);
    transform: translateX(-50%);
  }

  .wt-done:not(:last-child)::before {
    background: color-mix(in srgb, var(--quip-success) 55%, var(--quip-border));
  }

  .wt-marker {
    position: relative;
    z-index: 1;
    margin-top: 0.12rem;
    width: 1rem;
    height: 1rem;
    flex-shrink: 0;
    border-radius: 999px;
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--quip-bg);
    border: 2px solid var(--quip-border-strong);
    color: var(--quip-bg);
  }

  .wt-done .wt-marker {
    background: var(--quip-success);
    border-color: var(--quip-success);
  }

  .wt-active .wt-marker {
    border-color: var(--quip-link);
    background: color-mix(in srgb, var(--quip-link) 18%, var(--quip-bg));
  }

  .wt-marker-core {
    width: 0.42rem;
    height: 0.42rem;
    border-radius: 999px;
    background: var(--quip-link);
  }

  .wt-content {
    min-width: 0;
    flex: 1;
  }

  .wt-date {
    font-size: 0.72rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--quip-text-muted);
  }

  .wt-active .wt-date {
    color: var(--quip-link);
  }

  .wt-event-title {
    margin-top: 0.1rem;
    font-size: 0.92rem;
    font-weight: 700;
    color: var(--quip-text);
    line-height: 1.3;
  }

  .wt-upcoming .wt-event-title {
    color: var(--quip-text-dim);
  }

  .wt-desc {
    margin: 0.2rem 0 0;
    font-size: 0.82rem;
    line-height: 1.45;
    color: var(--quip-text-dim);
  }
</style>
