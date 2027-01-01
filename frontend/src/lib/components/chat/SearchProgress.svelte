<script lang="ts">
  import { t } from 'svelte-i18n';
  import { untilFound } from '$lib/actions/until-found';
  import { fly, fade } from 'svelte/transition';
  import { D2, easeOut } from '$lib/motion';
  import type { ToolExecution } from '$lib/stores/sandbox';

  let {
    executions,
    showSourceLinks = true,
  }: { executions: ToolExecution[]; showSourceLinks?: boolean } = $props();

  let allDone = $derived(executions.every((e) => e.status !== 'running'));
  let hasError = $derived(executions.some((e) => e.status === 'error'));
  let hasPartial = $derived(executions.some((e) => e.result?.status === 'partial' || !!e.result?.warning));

  let manualExpanded = $state<boolean | null>(null);
  let expanded = $derived(manualExpanded ?? (!allDone || showSourceLinks || hasError || hasPartial));
  let bodyOpen = $derived(expanded || !allDone);

  interface SearchResultItem {
    title: string;
    url: string;
    snippet?: string;
  }

  function parseArgs(exec: ToolExecution): Record<string, string> {
    try {
      return JSON.parse(exec.arguments ?? '{}');
    } catch {
      return {};
    }
  }

  function getResults(exec: ToolExecution): SearchResultItem[] {
    if (
      exec.name !== 'web_search'
      || !Array.isArray(exec.result?.results)
      || !['success', 'partial'].includes(String(exec.result?.status))
    ) return [];

    return exec.result.results.flatMap((item: unknown) => {
      if (!item || typeof item !== 'object' || !('url' in item)) return [];
      const result = item as Record<string, unknown>;
      if (typeof result.url !== 'string') return [];
      try {
        const url = new URL(result.url);
        if (!['http:', 'https:'].includes(url.protocol) || !url.hostname || url.username || url.password) return [];
        return [{
          title: typeof result.title === 'string' && result.title.trim() ? result.title.trim() : url.hostname,
          url: url.href,
          snippet: typeof result.snippet === 'string' ? result.snippet : undefined,
        }];
      } catch {
        return [];
      }
    });
  }

  function getOutcomeText(exec: ToolExecution, field: 'error' | 'warning' | 'message'): string {
    const value = exec.result?.[field];
    return typeof value === 'string' ? value : '';
  }

  function stepLabel(exec: ToolExecution): string {
    const args = parseArgs(exec);
    if (exec.name === 'web_search') return args.query ?? $t('search.searching');
    if (exec.name === 'read_url') {
      try {
        const url = new URL(args.url ?? '');
        return url.hostname + url.pathname.slice(0, 40);
      } catch {
        return args.url?.slice(0, 50) ?? $t('tools.fetchUrl', { values: { url: '…' } });
      }
    }
    return exec.name;
  }

  let totalResults = $derived(
    executions.reduce((sum, e) => sum + getResults(e).length, 0),
  );
</script>

<div class="quip-activity-quiet mb-2">
  <button
    type="button"
    class="quip-activity-quiet-trigger"
    aria-expanded={expanded}
    onclick={() => (manualExpanded = !expanded)}
  >
    <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
      {#if !allDone}
        <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px"></span>
      {:else if hasError}
        <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
      {:else if hasPartial}
        <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-warning)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 9v4m0 4h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z"/></svg>
      {:else}
        <svg class="w-3.5 h-3.5 opacity-70" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
      {/if}
    </span>

    <span class="min-w-0 truncate text-[12.5px]">
      {#if !allDone}
        {$t('search.searching')}
      {:else}
        {$t('search.searched')}{totalResults ? ` · ${totalResults} ${$t('search.results')}` : ''}
      {/if}
    </span>

    {#if executions.length > 1}
      <span class="text-[11px] text-subtle shrink-0">({executions.length})</span>
    {/if}

    <svg
      class="w-[13px] h-[13px] flex-shrink-0 opacity-60"
      viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"
      style="transition: transform var(--quip-d-2) var(--quip-ease-out); transform: rotate({expanded ? 90 : 0}deg)"
    >
      <path d="M9 5l7 7-7 7" />
    </svg>
  </button>

  <div
    class="quip-disclosure {bodyOpen ? 'is-open' : ''}"
    use:untilFound={{ open: bodyOpen, onReveal: () => (manualExpanded = true) }}
  >
    <div class="quip-disclosure-inner">
      <div class="quip-activity-quiet-body space-y-2 pb-1">
        <div class="space-y-1">
          {#each executions as exec (exec.id)}
            <div
              class="flex items-center gap-1.5 text-[11.5px]"
              in:fly={{ y: 6, duration: D2, easing: easeOut }}
              style="color: var(--quip-text-muted)"
            >
              {#if exec.status === 'running'}
                <span class="spinner-ring flex-shrink-0" style="width: 9px; height: 9px; border-width: 1.5px"></span>
              {:else if exec.status === 'error'}
                <svg class="w-3 h-3 flex-shrink-0" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
              {:else}
                <svg class="w-3 h-3 flex-shrink-0 opacity-70" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.35-4.35"/></svg>
              {/if}

              <span class="truncate text-muted">{stepLabel(exec)}</span>

              {#if exec.status !== 'running' && getResults(exec).length > 0}
                <span class="text-[11px] text-subtle ml-auto shrink-0">{getResults(exec).length}</span>
              {/if}
            </div>
          {/each}
        </div>

        {#if expanded && allDone}
          <div class="space-y-2 pt-1" transition:fade={{ duration: D2 }}>
            {#each executions as exec (exec.id)}
              {#if showSourceLinks && getResults(exec).length > 0}
                <div class="space-y-1.5">
                  {#each getResults(exec) as r}
                    <div class="text-[11px] flex items-start gap-2 rounded-lg px-2 py-1.5" style="background: var(--quip-hover)">
                      <img
                        src={`https://www.google.com/s2/favicons?domain=${new URL(r.url).hostname}&sz=16`}
                        alt=""
                        class="w-3.5 h-3.5 mt-0.5 rounded-sm flex-shrink-0 opacity-75"
                        loading="lazy"
                        onerror={(e) => { (e.currentTarget as HTMLImageElement).style.display = 'none'; }}
                      />
                      <div class="min-w-0 flex-1">
                        <a href={r.url} target="_blank" rel="noopener" class="hover:underline font-medium block truncate" style="color: var(--quip-link)">{r.title}</a>
                        {#if r.snippet}
                          <p class="text-subtle mt-0.5 line-clamp-2">{r.snippet}</p>
                        {/if}
                      </div>
                    </div>
                  {/each}
                </div>
              {/if}
              {#if getOutcomeText(exec, 'error')}
                <p class="text-[11px] break-words" style="color: var(--quip-error)">{getOutcomeText(exec, 'error')}</p>
              {/if}
              {#if getOutcomeText(exec, 'warning')}
                <p class="text-[11px] break-words" style="color: var(--quip-warning)">{getOutcomeText(exec, 'warning')}</p>
              {/if}
              {#if getOutcomeText(exec, 'message')}
                <p class="text-[11px] break-words text-subtle">{getOutcomeText(exec, 'message')}</p>
              {/if}
            {/each}
          </div>
        {/if}
      </div>
    </div>
  </div>
</div>
