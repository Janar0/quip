<script lang="ts">
  import type { Artifact } from '$lib/stores/chat';
  import { artifactPanelOpen, selectArtifact, selectedArtifactId } from '$lib/stores/artifacts';
  import { downloadFile, getExtension, sanitizeFilename } from '$lib/utils/download';
  import { downloadHtmlArtifact, openHtmlArtifactInNewTab } from '$lib/utils/html-artifact';
  import { toast } from 'svelte-sonner';
  import { t } from 'svelte-i18n';
  import ArtifactRenderer from './ArtifactRenderer.svelte';

  let { artifact }: { artifact: Artifact } = $props();

  let isHtmlSite = $derived(artifact.type === 'html');
  let isActiveInPanel = $derived($artifactPanelOpen && $selectedArtifactId === artifact.id);

  function copy() {
    navigator.clipboard.writeText(artifact.content);
    toast.success($t('toast.copied'));
  }

  async function download() {
    if (artifact.type === 'html') {
      await downloadHtmlArtifact(artifact.title, artifact.content);
      return;
    }
    const ext = artifact.type === 'svg' ? '.svg'
      : artifact.type === 'mermaid' ? '.mmd'
      : artifact.type === 'code' ? getExtension(artifact.language)
      : '.json';
    const filename = sanitizeFilename(artifact.title) + ext;
    downloadFile(filename, artifact.content);
  }

  async function openNewTab() {
    await openHtmlArtifactInNewTab(artifact.content);
  }
</script>

{#if isHtmlSite}
  <!-- Interactive website artifact link card — click to open full preview in the right panel -->
  <div
    class="quip-artifact-link-card my-3 rounded-2xl border transition-colors"
    style="background: var(--quip-bg-raised); border-color: {isActiveInPanel ? 'color-mix(in srgb, var(--quip-stream-accent) 48%, var(--quip-border-strong))' : 'var(--quip-border-strong)'}; box-shadow: inset 0 1px 0 var(--quip-surface-highlight);"
  >
    <div class="flex items-center gap-3 p-3">
      <button
        type="button"
        class="flex items-center gap-3 min-w-0 flex-1 text-left cursor-pointer group"
        onclick={() => selectArtifact(artifact.id)}
      >
        <span
          class="w-10 h-10 rounded-xl flex items-center justify-center shrink-0 transition-colors"
          style="background: color-mix(in srgb, var(--quip-stream-accent) 16%, var(--quip-bg-elevated)); border: 1px solid color-mix(in srgb, var(--quip-stream-accent) 26%, var(--quip-border)); color: var(--quip-text);"
          aria-hidden="true"
        >
          <svg class="w-4.5 h-4.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="12" r="10" />
            <line x1="2" y1="12" x2="22" y2="12" />
            <path d="M12 2a15.3 15.3 0 0 1 4 10 15.3 15.3 0 0 1-4 10 15.3 15.3 0 0 1-4-10 15.3 15.3 0 0 1 4-10z" />
          </svg>
        </span>
        <span class="min-w-0 flex-1">
          <span class="flex items-center gap-2 min-w-0">
            <span class="text-sm font-semibold truncate group-hover:underline" style="color: var(--quip-text)">
              {artifact.title}
            </span>
            {#if artifact.version > 1}
              <span
                class="text-[10px] font-mono px-1.5 py-0.5 rounded-full shrink-0"
                style="background: var(--quip-hover); color: var(--quip-text-muted); border: 1px solid var(--quip-border)"
              >v{artifact.version}</span>
            {/if}
          </span>
          <span class="block text-xs mt-0.5 truncate" style="color: var(--quip-text-muted)">
            {$t('artifacts.webPage')}
          </span>
        </span>
      </button>

      <div class="flex items-center gap-1 shrink-0">
        <button
          type="button"
          class="px-2.5 py-1.5 rounded-xl text-xs font-medium transition-colors cursor-pointer"
          style={isActiveInPanel
            ? 'background: var(--quip-hover-strong); color: var(--quip-text); border: 1px solid var(--quip-border-strong);'
            : 'background: var(--quip-bg-elevated); color: var(--quip-text); border: 1px solid var(--quip-border);'}
          onclick={() => selectArtifact(artifact.id)}
        >
          {isActiveInPanel ? $t('artifacts.opened') : $t('artifacts.openPanel')}
        </button>
        <button
          type="button"
          class="w-8 h-8 inline-flex items-center justify-center rounded-xl transition-colors quip-theme-hover cursor-pointer"
          style="color: var(--quip-text-dim)"
          title={$t('artifacts.openNewTab')}
          aria-label={$t('artifacts.openNewTab')}
          onclick={openNewTab}
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">
            <path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6" />
            <polyline points="15 3 21 3 21 9" />
            <line x1="10" y1="14" x2="21" y2="3" />
          </svg>
        </button>
        <button
          type="button"
          class="w-8 h-8 inline-flex items-center justify-center rounded-xl transition-colors quip-theme-hover cursor-pointer"
          style="color: var(--quip-text-dim)"
          title={$t('artifacts.download')}
          aria-label={$t('artifacts.download')}
          onclick={download}
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">
            <path d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
          </svg>
        </button>
        <button
          type="button"
          class="w-8 h-8 inline-flex items-center justify-center rounded-xl transition-colors quip-theme-hover cursor-pointer"
          style="color: var(--quip-text-dim)"
          title={$t('artifacts.copy')}
          aria-label={$t('artifacts.copy')}
          onclick={copy}
        >
          <svg class="w-4 h-4" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" viewBox="0 0 24 24">
            <path d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
          </svg>
        </button>
      </div>
    </div>
  </div>
{:else}
  <div class="rounded-xl border border-outline overflow-hidden my-3">
    <div class="flex items-center justify-between px-3 py-1.5 bg-panel/50 text-xs">
      <button
        type="button"
        class="font-medium opacity-80 hover:opacity-100 hover:underline truncate text-left cursor-pointer"
        onclick={() => selectArtifact(artifact.id)}
      >{artifact.title}</button>
      <div class="flex gap-1 shrink-0">
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:bg-elevated opacity-60 hover:opacity-100 transition-opacity cursor-pointer"
          title={$t('artifacts.expand')}
          aria-label={$t('artifacts.expand')}
          onclick={() => selectArtifact(artifact.id)}
        >
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 8V4m0 0h4M4 4l5 5m11-1V4m0 0h-4m4 0l-5 5M4 16v4m0 0h4m-4 0l5-5m11 5v-4m0 4h-4m4 0l-5-5" />
          </svg>
        </button>
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:bg-elevated opacity-60 hover:opacity-100 transition-opacity cursor-pointer"
          title={$t('artifacts.download')}
          aria-label={$t('artifacts.download')}
          onclick={download}
        >
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
          </svg>
        </button>
        <button
          type="button"
          class="px-1.5 py-0.5 rounded hover:bg-elevated opacity-60 hover:opacity-100 transition-opacity cursor-pointer"
          title={$t('artifacts.copy')}
          aria-label={$t('artifacts.copy')}
          onclick={copy}
        >
          <svg class="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
          </svg>
        </button>
      </div>
    </div>
    <div class="bg-canvas/50">
      <ArtifactRenderer {artifact} />
    </div>
  </div>
{/if}
