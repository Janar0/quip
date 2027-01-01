<script lang="ts">
  import {
    selectedArtifactId,
    artifactVersions,
    allArtifacts,
    closeArtifactPanel,
    selectArtifact,
  } from '$lib/stores/artifacts';
  import { downloadFile, getExtension, sanitizeFilename } from '$lib/utils/download';
  import { downloadHtmlArtifact, openHtmlArtifactInNewTab } from '$lib/utils/html-artifact';
  import { toast } from 'svelte-sonner';
  import { t } from 'svelte-i18n';
  import ArtifactRenderer from './ArtifactRenderer.svelte';
  import CodeRenderer from './CodeRenderer.svelte';
  import { fly } from 'svelte/transition';
  import { D3, easeOut } from '$lib/motion';

  let artifact = $derived.by(() => {
    const all = $allArtifacts;
    return all.find((a) => a.id === $selectedArtifactId) ?? null;
  });

  let versions = $derived.by(() => {
    if (!artifact) return [];
    return $artifactVersions.get(artifact.identifier) ?? [];
  });

  let isHtml = $derived(artifact?.type === 'html');
  let viewModeOverride = $state<{ forId: string; mode: 'preview' | 'code' } | null>(null);
  let viewMode = $derived<'preview' | 'code'>(
    artifact && viewModeOverride?.forId === artifact.id ? viewModeOverride.mode : 'preview',
  );

  function setViewMode(mode: 'preview' | 'code') {
    if (!artifact) return;
    viewModeOverride = { forId: artifact.id, mode };
  }

  function copy() {
    if (!artifact) return;
    navigator.clipboard.writeText(artifact.content);
    toast.success($t('toast.copied'));
  }

  async function download() {
    if (!artifact) return;
    if (artifact.type === 'html') {
      await downloadHtmlArtifact(artifact.title, artifact.content);
      return;
    }
    const ext =
      artifact.type === 'svg'
        ? '.svg'
        : artifact.type === 'mermaid'
          ? '.mmd'
          : artifact.type === 'code'
            ? getExtension(artifact.language)
            : '.json';
    const filename = sanitizeFilename(artifact.title) + ext;
    downloadFile(filename, artifact.content);
  }

  async function openNewTab() {
    if (!artifact || artifact.type !== 'html') return;
    await openHtmlArtifactInNewTab(artifact.content);
  }
</script>

{#if artifact}
  <div class="quip-artifact-panel flex flex-col h-full" transition:fly={{ x: 480, duration: D3, easing: easeOut }}>
    <!-- Header -->
    <div class="flex items-center justify-between gap-2 px-4 py-2.5 border-b border-outline shrink-0">
      <div class="flex items-center gap-2 min-w-0">
        <h3 class="font-medium text-sm truncate">{artifact.title}</h3>
        {#if versions.length > 1}
          <select
            class="text-xs bg-panel/50 border border-outline rounded px-1.5 py-0.5 shrink-0"
            value={artifact.id}
            onchange={(e) => selectArtifact((e.target as HTMLSelectElement).value)}
          >
            {#each versions as v}
              <option value={v.id}>v{v.version}</option>
            {/each}
          </select>
        {/if}
      </div>

      <div class="flex items-center gap-1.5 shrink-0">
        {#if isHtml}
          <div
            class="inline-flex items-center rounded-lg p-0.5 text-[11px]"
            style="background: var(--quip-bg-elevated); border: 1px solid var(--quip-border)"
            role="tablist"
          >
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'preview'}
              class="px-2 py-0.5 rounded-md transition-colors cursor-pointer"
              style={viewMode === 'preview'
                ? 'background: var(--quip-bg-raised); color: var(--quip-text); font-weight: 500;'
                : 'color: var(--quip-text-muted);'}
              onclick={() => setViewMode('preview')}
            >
              {$t('artifacts.preview')}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={viewMode === 'code'}
              class="px-2 py-0.5 rounded-md transition-colors cursor-pointer"
              style={viewMode === 'code'
                ? 'background: var(--quip-bg-raised); color: var(--quip-text); font-weight: 500;'
                : 'color: var(--quip-text-muted);'}
              onclick={() => setViewMode('code')}
            >
              {$t('artifacts.code')}
            </button>
          </div>
          <button
            type="button"
            class="quip-theme-hover p-1.5 rounded-lg transition-colors cursor-pointer"
            style="color: var(--quip-text-dim)"
            onclick={openNewTab}
            title={$t('artifacts.openNewTab')}
            aria-label={$t('artifacts.openNewTab')}
          >
            <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">
              <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
              <polyline points="15 3 21 3 21 9" />
              <line x1="10" y1="14" x2="21" y2="3" />
            </svg>
          </button>
        {/if}

        <button
          type="button"
          class="quip-theme-hover p-1 rounded transition-colors cursor-pointer"
          onclick={closeArtifactPanel}
          title={$t('artifacts.close')}
          aria-label={$t('artifacts.close')}
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12" />
          </svg>
        </button>
      </div>
    </div>

    <!-- Content -->
    {#if isHtml && viewMode === 'preview'}
      <div class="flex-1 min-h-0 overflow-hidden">
        <ArtifactRenderer {artifact} fillHeight={true} />
      </div>
    {:else if isHtml && viewMode === 'code'}
      <div class="flex-1 min-h-0 overflow-auto">
        <CodeRenderer content={artifact.content} language="html" />
      </div>
    {:else}
      <div class="flex-1 min-h-0 overflow-auto">
        <ArtifactRenderer {artifact} />
      </div>
    {/if}

    <!-- Footer actions -->
    <div class="flex items-center gap-2 px-4 py-2 border-t border-outline shrink-0">
      <button
        type="button"
        class="text-xs px-3 py-1.5 rounded-lg bg-panel/50 hover:bg-elevated transition-colors cursor-pointer"
        onclick={copy}
      >
        {$t('artifacts.copy')}
      </button>
      <button
        type="button"
        class="text-xs px-3 py-1.5 rounded-lg bg-panel/50 hover:bg-elevated transition-colors cursor-pointer"
        onclick={download}
      >
        {$t('artifacts.download')}
      </button>
      {#if isHtml}
        <button
          type="button"
          class="text-xs px-3 py-1.5 rounded-lg bg-panel/50 hover:bg-elevated transition-colors ml-auto cursor-pointer"
          onclick={openNewTab}
        >
          {$t('artifacts.openNewTab')}
        </button>
      {/if}
    </div>
  </div>
{/if}
