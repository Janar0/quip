<script module lang="ts">
  export type TranslateFn = (key: string, opts?: { values?: Record<string, string | number> }) => string;

  export function parseToolArgs(raw?: string): Record<string, unknown> {
    try {
      const parsed = JSON.parse(raw ?? '{}');
      return parsed && typeof parsed === 'object' ? (parsed as Record<string, unknown>) : {};
    } catch {
      return {};
    }
  }

  function shortUrlLabel(raw?: string): string {
    if (!raw) return '';
    try {
      const url = new URL(raw);
      return url.hostname.replace(/^www\./, '') + (url.pathname && url.pathname !== '/' ? url.pathname.slice(0, 28) : '');
    } catch {
      return raw.slice(0, 42);
    }
  }

  export function formatToolLabel(name: string, args: Record<string, unknown>, translate: TranslateFn): string {
    switch (name) {
      case 'load_skill':
        return translate('tools.loadSkill', { values: { name: String(args.name ?? '') } });
      case 'generate_music':
        return translate('tools.generatingMusic');
      case 'generate_image':
        return translate('tools.generatingImage');
      case 'sandbox_execute': {
        const language = String(args.language ?? '').trim();
        return language
          ? translate('tools.runCode', { values: { language } })
          : translate('tools.runSandbox');
      }
      case 'sandbox_install': {
        const packages = Array.isArray(args.packages) ? args.packages.join(', ') : '';
        return translate('tools.installPackages', { values: { packages } });
      }
      case 'sandbox_write_file':
        return translate('tools.writeFile', { values: { path: String(args.path ?? '') } });
      case 'sandbox_read_file':
        return translate('tools.readFile', { values: { path: String(args.path ?? '') } });
      case 'sandbox_list_files':
        return translate('tools.listFiles');
      case 'read_url':
        return translate('tools.fetchUrl', { values: { url: shortUrlLabel(String(args.url ?? '')) } });
      case 'get_document_image':
        return translate('tools.documentImage');
      case 'use_widget':
        return translate('tools.widget', { values: { name: String(args.name ?? '') } });
      default:
        return name;
    }
  }
</script>

<script lang="ts">
  import { downloadSandboxFile, getFileUrl } from '$lib/api/sandbox';
  import { untilFound } from '$lib/actions/until-found';
  import type { ToolExecution } from '$lib/stores/sandbox';
  import { getHljs, hljsLoaded } from '$lib/utils/markdown';
  import { t } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';

  let {
    execution,
    chatId,
    embedded = false,
  }: { execution: ToolExecution; chatId: string; embedded?: boolean } = $props();

  let expanded = $state(false);
  let isRunning = $derived(execution.status === 'running');
  let r = $derived(execution.result as Record<string, unknown> | undefined);
  let isError = $derived(execution.status === 'error' || !!r?.error || ((r?.exit_code as number) ?? 0) !== 0);
  let isSuccess = $derived(execution.status === 'completed' && !r?.error && ((r?.exit_code as number) ?? 0) === 0);

  let parsedArgs = $derived(parseToolArgs(execution.arguments));
  let codeContent = $derived(typeof parsedArgs.code === 'string' ? parsedArgs.code : '');
  let language = $derived(typeof parsedArgs.language === 'string' ? parsedArgs.language : '');
  let createdFiles = $derived((r?.files_created as string[] | undefined) ?? []);
  let hasDetails = $derived(!!(codeContent || r?.stdout || r?.stderr || r?.error || createdFiles.length));

  let highlightedCode = $derived.by(() => {
    $hljsLoaded;
    if (!codeContent) return '';
    const hljs = getHljs();
    if (!hljs) return codeContent.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    try {
      if (language && hljs.getLanguage(language)) {
        return hljs.highlight(codeContent, { language }).value;
      }
      return hljs.highlightAuto(codeContent).value;
    } catch {
      return codeContent.replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }
  });

  let toolLabel = $derived(formatToolLabel(execution.name, parsedArgs, $t));
  let exitCode = $derived(r?.exit_code as number | undefined);
  let errorText = $derived(typeof r?.error === 'string' ? r.error : '');

  function fileHref(path: string): string {
    return getFileUrl(chatId, path);
  }

  async function handleFileDownload(e: MouseEvent, path: string): Promise<void> {
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    const ok = await downloadSandboxFile(chatId, path);
    if (!ok) toast.error($t('common.error'));
  }
</script>

{#snippet statusIcon()}
  <span class="flex-shrink-0 w-3.5 h-3.5 flex items-center justify-center">
    {#if isRunning}
      <span class="spinner-ring" style="width: 10px; height: 10px; border-width: 1.5px; border-top-color: var(--quip-text-muted)"></span>
    {:else if isError}
      <svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="var(--quip-error)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 6L6 18M6 6l12 12"/></svg>
    {:else if isSuccess}
      <svg class="w-3.5 h-3.5 opacity-70" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z"/></svg>
    {:else}
      <span class="block w-1.5 h-1.5 rounded-full opacity-60" style="background: var(--quip-text-muted)"></span>
    {/if}
  </span>
{/snippet}

{#snippet detailsBody()}
  {#if codeContent}
    <div class="rounded-lg overflow-x-auto" style="background: var(--quip-code-bg); border: 1px solid var(--quip-border)">
      <pre class="px-3 py-2 text-[11px] leading-relaxed font-mono m-0"><code>{@html highlightedCode}</code></pre>
    </div>
  {/if}

  {#if r?.stdout}
    <div class="mt-1.5 px-3 py-2 rounded-lg" style="background: var(--quip-code-bg); border: 1px solid var(--quip-border)">
      <span class="text-[9px] font-mono uppercase tracking-widest" style="color: var(--quip-text-muted)">stdout</span>
      <pre class="mt-1 text-[11px] whitespace-pre-wrap font-mono leading-relaxed" style="color: var(--quip-text-dim)">{r.stdout as string}</pre>
    </div>
  {/if}

  {#if r?.stderr || errorText}
    <div class="mt-1.5 px-3 py-2 rounded-lg" style="background: var(--quip-error-bg); border: 1px solid var(--quip-border)">
      <span class="text-[9px] font-mono uppercase tracking-widest" style="color: var(--quip-error)">{r?.stderr ? 'stderr' : $t('common.error')}</span>
      <pre class="mt-1 text-[11px] whitespace-pre-wrap font-mono leading-relaxed" style="color: var(--quip-error)">{(r?.stderr as string) || errorText}</pre>
    </div>
  {/if}

  {#if createdFiles.length}
    <div class="mt-1.5 flex flex-wrap gap-1.5">
      {#each createdFiles as file}
        <a
          href={fileHref(file)}
          target="_blank"
          rel="noopener"
          onclick={(e) => handleFileDownload(e, file)}
          class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono transition-colors hover:bg-elevated"
          style="background: var(--quip-bg-raised); color: var(--quip-text-dim); border: 1px solid var(--quip-border)"
        >
          <svg class="w-3 h-3 opacity-60" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M4 16v1a3 3 0 003 3h10a3 3 0 003-3v-1m-4-4l-4 4m0 0l-4-4m4 4V4" />
          </svg>
          {file}
        </a>
      {/each}
    </div>
  {/if}
{/snippet}

<div class="{embedded ? 'group/tool' : 'quip-activity-quiet group/tool'}">
  {#if hasDetails}
    <button
      type="button"
      class="{embedded ? 'flex items-center gap-2 w-full py-1 px-1.5 rounded-md transition-colors text-left cursor-pointer quip-theme-hover text-xs text-muted' : 'quip-activity-quiet-trigger'}"
      aria-expanded={expanded}
      onclick={() => (expanded = !expanded)}
    >
      {@render statusIcon()}
      <span class="min-w-0 truncate {embedded ? 'flex-1 text-[11.5px]' : 'text-[12.5px]'}">{toolLabel}</span>
      {#if !isRunning && exitCode !== undefined && exitCode !== 0}
        <span class="text-[9px] font-mono px-1.5 py-0.5 rounded-full flex-shrink-0" style="background: var(--quip-error-bg); color: var(--quip-error)">exit {exitCode}</span>
      {/if}
      <svg
        class="w-[13px] h-[13px] flex-shrink-0 opacity-60"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="1.75"
        stroke-linecap="round"
        stroke-linejoin="round"
        style="transition: transform var(--quip-d-2) var(--quip-ease-out); transform: rotate({expanded ? 90 : 0}deg)"
      >
        <path d="M9 5l7 7-7 7" />
      </svg>
    </button>

    <div
      class="quip-disclosure {expanded ? 'is-open' : ''}"
      use:untilFound={{ open: expanded, onReveal: () => (expanded = true) }}
    >
      <div class="quip-disclosure-inner">
        <div class="{embedded ? 'pt-1 pb-1.5 pl-5' : 'quip-activity-quiet-body pb-1'}">
          {@render detailsBody()}
        </div>
      </div>
    </div>
  {:else}
    <div class="{embedded ? 'flex items-center gap-2 w-full py-1 px-1.5 text-left text-xs text-muted' : 'inline-flex items-center gap-1.5 max-w-full py-1 text-[12.5px] text-muted'}">
      {@render statusIcon()}
      <span class="min-w-0 truncate {embedded ? 'flex-1 text-[11.5px]' : 'text-[12.5px]'}">{toolLabel}</span>
      {#if !isRunning && exitCode !== undefined && exitCode !== 0}
        <span class="text-[9px] font-mono px-1.5 py-0.5 rounded-full flex-shrink-0" style="background: var(--quip-error-bg); color: var(--quip-error)">exit {exitCode}</span>
      {/if}
    </div>
  {/if}
</div>
