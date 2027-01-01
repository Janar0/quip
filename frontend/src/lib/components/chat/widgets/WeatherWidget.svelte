<script lang="ts">
  interface ForecastDay {
    day: string;
    tempMax: string;
    tempMin: string;
    condition: string;
    iconEmoji: string;
  }

  let { data }: { data: Record<string, unknown> } = $props();

  function formatDisplay(value: unknown, suffix = ''): string {
    if (value === null || value === undefined || value === '') return '—';
    const text = String(value).trim();
    if (!text || text === '—') return '—';
    return suffix ? `${text}${suffix}` : text;
  }

  const errorMessage = $derived(
    typeof data?.error === 'string' && data.error.trim() ? data.error.trim() : '',
  );
  const city = $derived(
    typeof data?.city === 'string' && data.city.trim() ? data.city.trim() : 'Weather',
  );
  const condition = $derived(
    typeof data?.condition === 'string' ? data.condition.trim() : '',
  );
  const iconEmoji = $derived(
    typeof data?.icon_emoji === 'string' && data.icon_emoji.trim()
      ? data.icon_emoji.trim()
      : '🌤️',
  );
  const tempDisplay = $derived(formatDisplay(data?.temp, '°C'));
  const feelsLikeDisplay = $derived(formatDisplay(data?.feels_like, '°'));
  const humidityDisplay = $derived(formatDisplay(data?.humidity, '%'));
  const windDisplay = $derived.by(() => {
    const speed = formatDisplay(data?.wind_speed, ' m/s');
    const dir = typeof data?.wind_dir === 'string' ? data.wind_dir.trim() : '';
    if (speed === '—') return '—';
    return dir ? `${speed} ${dir}` : speed;
  });
  const pressureDisplay = $derived(formatDisplay(data?.pressure, ' mmHg'));

  const forecast = $derived.by((): ForecastDay[] => {
    if (!Array.isArray(data?.forecast)) return [];
    return data.forecast.slice(0, 5).map((raw) => {
      const item = raw && typeof raw === 'object' ? (raw as Record<string, unknown>) : {};
      return {
        day: typeof item.day === 'string' ? item.day.trim() : '',
        tempMax: formatDisplay(item.temp_max, '°'),
        tempMin: formatDisplay(item.temp_min, '°'),
        condition: typeof item.condition === 'string' ? item.condition.trim() : '',
        iconEmoji:
          typeof item.icon_emoji === 'string' && item.icon_emoji.trim()
            ? item.icon_emoji.trim()
            : '🌤️',
      };
    });
  });
</script>

<div class="widget-weather my-1">
  {#if errorMessage}
    <div class="ww-error">{errorMessage}</div>
  {:else}
    <div class="ww-header">
      <div class="ww-city">{city}</div>
      {#if condition}
        <div class="ww-condition">{condition}</div>
      {/if}
    </div>

    <div class="ww-current">
      <div class="ww-main">
        <span class="ww-icon" aria-hidden="true">{iconEmoji}</span>
        <span class="ww-temp">{tempDisplay}</span>
      </div>
      <div class="ww-details">
        <div class="ww-detail-row">
          <span class="ww-label">Feels like</span>
          <span class="ww-val">{feelsLikeDisplay}</span>
        </div>
        <div class="ww-detail-row">
          <span class="ww-label">Humidity</span>
          <span class="ww-val">{humidityDisplay}</span>
        </div>
        <div class="ww-detail-row">
          <span class="ww-label">Wind</span>
          <span class="ww-val">{windDisplay}</span>
        </div>
        <div class="ww-detail-row">
          <span class="ww-label">Pressure</span>
          <span class="ww-val">{pressureDisplay}</span>
        </div>
      </div>
    </div>

    {#if forecast.length > 0}
      <div class="ww-forecast" style="grid-template-columns: repeat({forecast.length}, minmax(0, 1fr));">
        {#each forecast as item, idx (`${idx}-${item.day}`)}
          <div class="ww-day" title={item.condition || undefined}>
            <div class="ww-day-name">{item.day}</div>
            <div class="ww-day-icon" aria-hidden="true">{item.iconEmoji}</div>
            <div class="ww-day-temp">{item.tempMax}</div>
            <div class="ww-day-min">{item.tempMin}</div>
          </div>
        {/each}
      </div>
    {/if}
  {/if}
</div>

<style>
  .widget-weather {
    padding: 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .ww-error {
    font-size: 0.85rem;
    color: var(--quip-error);
  }

  .ww-header {
    display: flex;
    align-items: baseline;
    flex-wrap: wrap;
    gap: 0.5rem 0.65rem;
    margin-bottom: 0.9rem;
  }

  .ww-city {
    font-size: 1.15rem;
    font-weight: 700;
    color: var(--quip-text);
    line-height: 1.25;
  }

  .ww-condition {
    font-size: 0.82rem;
    color: var(--quip-text-dim);
  }

  .ww-current {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 1rem 1.25rem;
    padding: 0.9rem 1rem;
    margin-bottom: 0.9rem;
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.75);
  }

  .ww-main {
    display: flex;
    align-items: center;
    gap: 0.75rem;
  }

  .ww-icon {
    font-size: 2.5rem;
    line-height: 1;
  }

  .ww-temp {
    font-size: 2.35rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    line-height: 1;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
  }

  .ww-details {
    display: flex;
    flex-direction: column;
    gap: 0.28rem;
    flex: 1;
    min-width: 11rem;
  }

  .ww-detail-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.75rem;
    font-size: 0.78rem;
  }

  .ww-label {
    color: var(--quip-text-muted);
  }

  .ww-val {
    color: var(--quip-text-dim);
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    text-align: right;
  }

  .ww-forecast {
    display: grid;
    gap: 0.25rem;
    padding-top: 0.75rem;
    border-top: 1px solid var(--quip-border);
  }

  .ww-day {
    text-align: center;
    padding: 0.5rem 0.25rem;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.6);
    transition: background-color 140ms ease;
  }

  .ww-day:hover {
    background: var(--quip-hover);
  }

  .ww-day-name {
    font-size: 0.72rem;
    font-weight: 500;
    color: var(--quip-text-muted);
    margin-bottom: 0.25rem;
  }

  .ww-day-icon {
    font-size: 1.35rem;
    line-height: 1.1;
    margin-bottom: 0.2rem;
  }

  .ww-day-temp {
    font-size: 0.88rem;
    font-weight: 700;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
  }

  .ww-day-min {
    font-size: 0.72rem;
    color: var(--quip-text-muted);
    font-variant-numeric: tabular-nums;
  }
</style>
