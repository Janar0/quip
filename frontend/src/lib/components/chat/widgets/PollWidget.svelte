<script lang="ts">
  import { locale } from 'svelte-i18n';

  interface PollOptionInput {
    label: string;
    description: string;
    baseVotes: number;
    basePercent: number | null;
  }

  interface PollOptionView {
    label: string;
    description: string;
    votes: number;
    percent: number;
    selected: boolean;
  }

  let { data }: { data: Record<string, unknown> } = $props();
  const isRu = $derived(($locale ?? '').toLowerCase().startsWith('ru'));

  function ruVotesWord(count: number): string {
    const mod100 = Math.abs(count) % 100;
    const mod10 = mod100 % 10;
    if (mod100 >= 11 && mod100 <= 19) return 'голосов';
    if (mod10 === 1) return 'голос';
    if (mod10 >= 2 && mod10 <= 4) return 'голоса';
    return 'голосов';
  }

  let voteChoice = $state.raw<{ forData: Record<string, unknown>; index: number } | null>(null);

  const selectedIndex = $derived(
    voteChoice && voteChoice.forData === data ? voteChoice.index : null,
  );
  const question = $derived(typeof data?.question === 'string' ? data.question.trim() : '');

  const parsedOptions = $derived.by((): PollOptionInput[] => {
    if (!Array.isArray(data?.options)) return [];
    return data.options
      .filter((item): item is Record<string, unknown> => Boolean(item && typeof item === 'object'))
      .map((item) => {
        const rawVotes =
          typeof item.votes === 'number' && Number.isFinite(item.votes) && item.votes >= 0
            ? Math.round(item.votes)
            : 0;
        const rawPercent =
          typeof item.percent === 'number' && Number.isFinite(item.percent)
            ? Math.max(0, Math.min(100, Math.round(item.percent)))
            : null;
        return {
          label: typeof item.label === 'string' ? item.label.trim() : '',
          description: typeof item.description === 'string' ? item.description.trim() : '',
          baseVotes: rawVotes,
          basePercent: rawPercent,
        };
      });
  });

  const baseSum = $derived(parsedOptions.reduce((sum, item) => sum + item.baseVotes, 0));
  const baseTotal = $derived.by(() => {
    if (baseSum > 0) return baseSum;
    if (
      typeof data?.total_votes === 'number' &&
      Number.isFinite(data.total_votes) &&
      data.total_votes > 0
    ) {
      return Math.round(data.total_votes);
    }
    return 0;
  });

  const totalVotes = $derived(selectedIndex !== null ? baseTotal + 1 : baseTotal);

  const options = $derived.by((): PollOptionView[] =>
    parsedOptions.map((item, idx) => {
      const selected = selectedIndex === idx;
      const votes = item.baseVotes + (selected ? 1 : 0);
      let percent: number;
      if (selectedIndex !== null) {
        percent = totalVotes > 0 ? Math.round((votes / totalVotes) * 100) : 0;
      } else if (item.basePercent !== null) {
        percent = item.basePercent;
      } else {
        percent = baseTotal > 0 ? Math.round((votes / baseTotal) * 100) : 0;
      }
      return {
        label: item.label,
        description: item.description,
        votes,
        percent: Math.max(0, Math.min(100, percent)),
        selected,
      };
    }),
  );

  function selectOption(index: number) {
    voteChoice =
      selectedIndex === index ? null : { forData: data, index };
  }
</script>

<div class="widget-poll my-1">
  {#if question}
    <div class="wpl-question">{question}</div>
  {/if}

  <div class="wpl-options">
    {#each options as option, idx (`${idx}-${option.label}`)}
      <button
        type="button"
        class="wpl-option"
        class:wpl-selected={option.selected}
        aria-pressed={option.selected}
        onclick={() => selectOption(idx)}
      >
        <div class="wpl-option-header">
          <span class="wpl-label">{option.label}</span>
          <span class="wpl-percent">{option.percent}%</span>
        </div>
        {#if option.description}
          <div class="wpl-desc">{option.description}</div>
        {/if}
        <div class="wpl-bar-track" aria-hidden="true">
          <div class="wpl-bar" style="width: {option.percent}%"></div>
        </div>
        {#if option.votes > 0 || totalVotes > 0}
          <div class="wpl-votes">
            {isRu
              ? `${option.votes} ${ruVotesWord(option.votes)}`
              : `${option.votes} ${option.votes === 1 ? 'vote' : 'votes'}`}
          </div>
        {/if}
      </button>
    {/each}
  </div>

  {#if totalVotes > 0}
    <div class="wpl-total">
      {isRu
        ? `Всего ${totalVotes} ${ruVotesWord(totalVotes)}`
        : `${totalVotes} total ${totalVotes === 1 ? 'vote' : 'votes'}`}
    </div>
  {/if}
</div>

<style>
  .widget-poll {
    padding: 1.2rem 1.25rem;
    background: var(--quip-bg-raised);
    border: 1px solid var(--quip-border);
    border-radius: var(--quip-radius, 0.75rem);
    color: var(--quip-text);
  }

  .wpl-question {
    font-size: 1.05rem;
    font-weight: 700;
    color: var(--quip-text);
    margin-bottom: 0.85rem;
    line-height: 1.35;
  }

  .wpl-options {
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
  }

  .wpl-option {
    width: 100%;
    text-align: left;
    padding: 0.78rem 0.9rem;
    border-radius: calc(var(--quip-radius, 0.75rem) * 0.7);
    border: 1px solid var(--quip-border);
    background: var(--quip-bg);
    color: inherit;
    font: inherit;
    cursor: pointer;
    transition: border-color 140ms ease, background-color 140ms ease;
  }

  .wpl-option:hover {
    background: var(--quip-hover);
  }

  .wpl-option:focus-visible {
    outline: 2px solid var(--quip-link);
    outline-offset: 2px;
  }

  .wpl-selected {
    border-color: var(--quip-link);
    background: color-mix(in srgb, var(--quip-link) 10%, var(--quip-bg));
  }

  .wpl-option-header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.75rem;
    margin-bottom: 0.25rem;
  }

  .wpl-label {
    font-size: 0.9rem;
    font-weight: 600;
    color: var(--quip-text);
  }

  .wpl-percent {
    font-size: 0.85rem;
    font-weight: 700;
    color: var(--quip-link);
    font-variant-numeric: tabular-nums;
    flex-shrink: 0;
  }

  .wpl-desc {
    font-size: 0.78rem;
    color: var(--quip-text-dim);
    margin-bottom: 0.45rem;
    line-height: 1.4;
  }

  .wpl-bar-track {
    height: 6px;
    border-radius: 999px;
    background: var(--quip-hover);
    overflow: hidden;
  }

  .wpl-bar {
    height: 100%;
    border-radius: 999px;
    background: var(--quip-link);
    transition: width 240ms ease;
  }

  .wpl-votes {
    margin-top: 0.3rem;
    font-size: 0.72rem;
    color: var(--quip-text-muted);
    font-variant-numeric: tabular-nums;
  }

  .wpl-total {
    margin-top: 0.75rem;
    padding-top: 0.6rem;
    border-top: 1px solid var(--quip-border);
    font-size: 0.75rem;
    color: var(--quip-text-muted);
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
</style>
