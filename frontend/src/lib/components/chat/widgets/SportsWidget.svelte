<script lang="ts">
  import { locale } from 'svelte-i18n';

  interface MatchSide {
    name: string;
    score: string;
    logoLetter: string;
  }

  interface TeamStanding {
    pos: string;
    name: string;
    played: string;
    won: string;
    drawn: string;
    lost: string;
    gd: string;
    points: string;
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function displayValue(value: unknown): string {
    if (value === null || value === undefined || value === '') return '—';
    return String(value);
  }

  function parseSide(raw: unknown): MatchSide | null {
    if (!raw || typeof raw !== 'object') return null;
    const obj = raw as Record<string, unknown>;
    const name = typeof obj.name === 'string' ? obj.name.trim() : '';
    const letter =
      typeof obj.logo_letter === 'string' && obj.logo_letter.trim()
        ? obj.logo_letter.trim().slice(0, 2)
        : name.slice(0, 1).toUpperCase();
    return {
      name: name || '—',
      score: displayValue(obj.score),
      logoLetter: letter || '•',
    };
  }

  const league = $derived(typeof data?.league === 'string' ? data.league.trim() : '');
  const metaLine = $derived(
    [data?.season, data?.date]
      .filter((v): v is string => typeof v === 'string' && v.trim().length > 0)
      .map((v) => v.trim())
      .join(' · '),
  );
  const status = $derived(typeof data?.status === 'string' ? data.status.trim() : '');
  const home = $derived(parseSide(data?.home));
  const away = $derived(parseSide(data?.away));

  const events = $derived.by((): string[] => {
    if (!Array.isArray(data?.events)) return [];
    return data.events
      .map((item) => (typeof item === 'string' ? item.trim() : ''))
      .filter((item) => item.length > 0);
  });

  const teams = $derived.by((): TeamStanding[] => {
    if (!Array.isArray(data?.teams)) return [];
    return data.teams
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((row) => ({
        pos: displayValue(row.pos),
        name: typeof row.name === 'string' && row.name.trim() ? row.name.trim() : '—',
        played: displayValue(row.played),
        won: displayValue(row.won),
        drawn: displayValue(row.drawn),
        lost: displayValue(row.lost),
        gd: displayValue(row.gd),
        points: displayValue(row.points),
      }));
  });
</script>

<div class="widget-sports my-1">
  {#if league || metaLine}
    <div class="ws-top">
      {#if league}
        <span class="ws-badge">{league}</span>
      {/if}
      {#if metaLine}
        <span class="ws-meta">{metaLine}</span>
      {/if}
    </div>
  {/if}

  {#if home || away}
    <div class="ws-match">
      <div class="ws-team">
        <div class="ws-logo" aria-hidden="true">{home?.logoLetter ?? '•'}</div>
        <div class="ws-team-name">{home?.name ?? '—'}</div>
      </div>

      <div class="ws-score-box">
        <div class="ws-score">
          <span>{home?.score ?? '—'}</span>
          <span class="ws-dash">—</span>
          <span>{away?.score ?? '—'}</span>
        </div>
        {#if status}
          <div class="ws-status">{status}</div>
        {/if}
      </div>

      <div class="ws-team">
        <div class="ws-logo" aria-hidden="true">{away?.logoLetter ?? '•'}</div>
        <div class="ws-team-name">{away?.name ?? '—'}</div>
      </div>
    </div>
  {/if}

  {#if events.length > 0}
    <div class="ws-events">
      {#each events as event, idx (`${idx}-${event}`)}
        <div class="ws-event">{event}</div>
      {/each}
    </div>
  {/if}

  {#if teams.length > 0}
    <div class="ws-table-wrap">
      <table class="ws-table">
        <thead>
          <tr>
            <th>#</th>
            <th>{isRu ? 'Команда' : 'Team'}</th>
            <th class="ws-num">{isRu ? 'И' : 'P'}</th>
            <th class="ws-num">{isRu ? 'В' : 'W'}</th>
            <th class="ws-num">{isRu ? 'Н' : 'D'}</th>
            <th class="ws-num">{isRu ? 'П' : 'L'}</th>
            <th class="ws-num">{isRu ? 'РМ' : 'GD'}</th>
            <th class="ws-num">{isRu ? 'О' : 'Pts'}</th>
          </tr>
        </thead>
        <tbody>
          {#each teams as team, idx (`${idx}-${team.name}`)}
            <tr>
              <td class="ws-pos">{team.pos}</td>
              <td class="ws-t-name">{team.name}</td>
              <td class="ws-num">{team.played}</td>
              <td class="ws-num">{team.won}</td>
              <td class="ws-num">{team.drawn}</td>
              <td class="ws-num">{team.lost}</td>
              <td class="ws-num">{team.gd}</td>
              <td class="ws-num ws-t-pts">{team.points}</td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}
</div>

<style>
  .widget-sports {
    padding: 1.15rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .ws-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 0.4rem 0.75rem;
    margin-bottom: 0.65rem;
  }

  .ws-badge {
    display: inline-block;
    font-size: 0.68rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--quip-link);
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    padding: 0.2rem 0.55rem;
    border-radius: 999px;
  }

  .ws-meta {
    font-size: 0.75rem;
    color: var(--quip-text-muted);
  }

  .ws-match {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    padding: 0.75rem 0;
  }

  .ws-team {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.4rem;
    flex: 1;
    min-width: 0;
  }

  .ws-logo {
    width: 2.5rem;
    height: 2.5rem;
    border-radius: 999px;
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.05rem;
    font-weight: 800;
    color: var(--quip-text);
  }

  .ws-team-name {
    font-size: 0.85rem;
    font-weight: 600;
    color: var(--quip-text);
    text-align: center;
    overflow-wrap: anywhere;
  }

  .ws-score-box {
    text-align: center;
    flex-shrink: 0;
  }

  .ws-score {
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 1.85rem;
    font-weight: 800;
    letter-spacing: -0.02em;
    color: var(--quip-text);
    font-variant-numeric: tabular-nums;
  }

  .ws-dash {
    color: var(--quip-text-muted);
    margin: 0 0.35rem;
  }

  .ws-status {
    display: inline-block;
    margin-top: 0.25rem;
    padding: 0.1rem 0.5rem;
    border-radius: 999px;
    font-size: 0.68rem;
    font-weight: 600;
    color: var(--quip-link);
    background: var(--quip-hover);
    border: 1px solid var(--quip-border);
  }

  .ws-events {
    margin-top: 0.65rem;
    padding-top: 0.65rem;
    border-top: 1px solid var(--quip-border);
    display: flex;
    flex-direction: column;
    gap: 0.2rem;
  }

  .ws-event {
    font-size: 0.8rem;
    color: var(--quip-text-dim);
  }

  .ws-table-wrap {
    margin-top: 0.65rem;
    overflow-x: auto;
  }

  .ws-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.8rem;
    font-variant-numeric: tabular-nums;
  }

  .ws-table th {
    color: var(--quip-text-muted);
    font-weight: 600;
    padding: 0.45rem 0.45rem;
    border-bottom: 1px solid var(--quip-border);
    text-align: left;
    white-space: nowrap;
  }

  .ws-table td {
    color: var(--quip-text);
    padding: 0.45rem 0.45rem;
    border-bottom: 1px solid var(--quip-border);
    white-space: nowrap;
  }

  .ws-table tbody tr:last-child td {
    border-bottom: none;
  }

  .ws-table tbody tr:hover {
    background: var(--quip-hover);
  }

  .ws-num {
    text-align: right;
  }

  .ws-pos {
    color: var(--quip-text-muted);
  }

  .ws-t-name {
    font-weight: 600;
    color: var(--quip-text);
  }

  .ws-t-pts {
    font-weight: 700;
    color: var(--quip-link);
  }
</style>
