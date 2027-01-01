<script lang="ts">
  import { selectableHtml } from '$lib/actions/selectable-html';
  import type { MessageInfo } from '$lib/stores/chat';
  import { isStreaming, messages } from '$lib/stores/chat';
  import MusicPlayer from '$lib/components/chat/MusicPlayer.svelte';
  import {
    renderMarkdown,
    extractSources,
    extractPrimarySource,
    detectSearchImageMode,
    hljsLoaded,
    katexLoaded,
    type SourceInfo,
    type ImageMode,
  } from '$lib/utils/markdown';
  import { extractStreamingArtifacts, stripArtifactTags } from '$lib/utils/artifacts';
  import { formatRelativeTime, parseServerDate } from '$lib/utils/time';
  import { getGeneratedImageUrl, getGeneratedAudioUrl } from '$lib/api/files';
  import { t, locale } from 'svelte-i18n';
  import { toast } from 'svelte-sonner';
  import InlineArtifact from '$lib/components/artifacts/InlineArtifact.svelte';
  import ToolExecutionBlock from '$lib/components/chat/ToolExecutionBlock.svelte';
  import ToolExecutionGroup from '$lib/components/chat/ToolExecutionGroup.svelte';
  import WidgetCard from '$lib/components/chat/WidgetCard.svelte';
  import SearchProgress from '$lib/components/chat/SearchProgress.svelte';
  import SearchImageGrid from '$lib/components/chat/SearchImageGrid.svelte';
  import PrimarySourceBanner from '$lib/components/chat/PrimarySourceBanner.svelte';
  import FileAttachment from '$lib/components/chat/FileAttachment.svelte';
  import AttachmentGrid from '$lib/components/chat/AttachmentGrid.svelte';
  import ReasoningSection from '$lib/components/chat/ReasoningSection.svelte';
  import SourcesList from '$lib/components/chat/SourcesList.svelte';
  import DeepResearchProgress from '$lib/components/chat/DeepResearchProgress.svelte';
  import { stopResearchRun } from '$lib/api/chats';

  let {
    message,
    onRegenerate,
    onEdit,
  }: {
    message: MessageInfo;
    onRegenerate?: (messageId: string) => void;
    onEdit?: (messageId: string, content: string) => void;
  } = $props();

  let isUser = $derived(message.role === 'user');
  let isAssistant = $derived(message.role === 'assistant');
  let hasReasoning = $derived(!!message.reasoning);
  let hasContent = $derived(!!message.content);
  let editing = $state(false);
  let editText = $state('');
  const SEARCH_TOOLS = new Set(['web_search']);
  let hasArtifacts = $derived(!!(message.artifacts?.length));
  let hasToolExecs = $derived(!!(message.toolExecutions?.length));
  let searchExecs = $derived((message.toolExecutions ?? []).filter((e) => SEARCH_TOOLS.has(e.name)));
  let sandboxExecs = $derived((message.toolExecutions ?? []).filter((e) => !SEARCH_TOOLS.has(e.name)));
  // Widget executions render inline; regular execs go in the collapsible tools section
  let widgetExecs = $derived(sandboxExecs.filter((e) => !!((e.result as Record<string, unknown> | undefined)?.widget)));
  let imageGenExecs = $derived(sandboxExecs.filter((e) => e.name === 'generate_image'));
  let musicGenExecs = $derived(sandboxExecs.filter((e) => e.name === 'generate_music'));
  let regularExecs = $derived(sandboxExecs.filter((e) => {
    const r = e.result as Record<string, unknown> | undefined;
    return !r?.widget && e.name !== 'generate_image' && e.name !== 'generate_music';
  }));
  let hasSearchExecs = $derived(searchExecs.length > 0);
  let isCurrentStreamingMessage = $derived(
    $isStreaming && (message.id === 'streaming' || message.id === $messages.at(-1)?.id),
  );
  let isReasoningActive = $derived(
    isCurrentStreamingMessage && hasReasoning && !hasContent && !hasToolExecs && !message.error,
  );
  let streamingArtifact = $derived.by(() => {
    if (!isCurrentStreamingMessage || !message.content.includes('<artifact')) return null;
    return extractStreamingArtifacts(message.content).find((a) => !a.isComplete) ?? null;
  });
  let isStreamingEmpty = $derived(
    isCurrentStreamingMessage
    && !message.content
    && !message.error
    && !hasReasoning
    && !hasSearchExecs
    && !hasToolExecs
    && !hasArtifacts
    && !streamingArtifact
    && !message.research,
  );
  let showMessageActions = $derived(
    hasContent && !$isStreaming && message.id !== 'streaming' && message.id !== 'temp-user',
  );
  let hasSandboxExecs = $derived(regularExecs.length > 0);
  let hasWidgetExecs = $derived(widgetExecs.length > 0);
  let hasImageGenExecs = $derived(imageGenExecs.length > 0);
  let hasMusicGenExecs = $derived(musicGenExecs.length > 0);
  let execById = $derived(new Map((message.toolExecutions ?? []).map((e) => [e.id, e])));
  let hasContentBlocks = $derived(!!(message.contentBlocks?.length));

  const SPECIAL_TOOLS = new Set(['web_search', 'generate_music', 'generate_image', 'use_widget']);
  type DisplayBlock =
    | { kind: 'text'; index: number }
    | { kind: 'special'; executionId: string }
    | { kind: 'tool_group'; executions: NonNullable<MessageInfo['toolExecutions']> };

  let groupedBlocks = $derived.by(() => {
    const blocks = message.contentBlocks ?? [];
    const items: DisplayBlock[] = [];
    for (let i = 0; i < blocks.length; i++) {
      const b = blocks[i];
      if (b.type === 'text') {
        if (renderedTextBlocks[i]) items.push({ kind: 'text', index: i });
        continue;
      }
      const exec = execById.get(b.executionId);
      if (!exec) continue;
      if (SPECIAL_TOOLS.has(exec.name)) {
        if (!SEARCH_TOOLS.has(exec.name)) items.push({ kind: 'special', executionId: b.executionId });
        continue;
      }
      const prev = items[items.length - 1];
      if (prev?.kind === 'tool_group') {
        prev.executions.push(exec);
      } else {
        items.push({ kind: 'tool_group', executions: [exec] });
      }
    }
    return items;
  });

  function stripMusicWidgetRefs(text: string): string {
    return text
      // Any {...: /api/audio/...} or {...: "/api/audio/..."} — covers music_player, url, music, audio etc.
      .replace(/\{[^{}]*\/api\/audio\/[^{}]*\}/g, '')
      // Placeholder tags: {music_widget}, {music_preview}, {audio}, {music_player}, {music_widget: ...}
      .replace(/\{(?:music_widget|music_preview|music_player|audio)(?::\s*[^}]*)?\}/gi, '')
      // Raw audio URL alone on its own line
      .replace(/^\s*\/api\/audio\/[a-f0-9-]+\.\w+\s*$/gim, '')
      // [music player] bracketed placeholder
      .replace(/\[\s*(?:music|audio)[\s_-]*(?:player|widget|preview)?\s*\]/gi, '')
      .replace(/\n{3,}/g, '\n\n')
      .trim();
  }
  // `hasTopGrid` is set in the derive chain below after the image mode is resolved
  // from the model's `![](search-image:...)` markers.
  // Files starting with _ or temp/tmp prefix are AI-internal intermediates — hide from user
  const _TEMP_FILE_RE = /^(temp[_\-.~]|tmp[_\-.~]|_)/i;
  let createdFiles = $derived.by(() => {
    if (!regularExecs.length) return [];
    const files: string[] = [];
    for (const exec of regularExecs) {
      const created = (exec.result as Record<string, unknown> | undefined)?.files_created as string[] | undefined;
      if (created) {
        for (const f of created) {
          const basename = f.split('/').pop() ?? f;
          if (!files.includes(f) && !_TEMP_FILE_RE.test(basename)) files.push(f);
        }
      }
    }
    return files;
  });
  let attachmentsList = $derived(message.attachments ?? []);
  let hasAttachments = $derived(attachmentsList.length > 0);
  const _FENCE_OPEN_RE = /^ {0,3}(`{3,}|~{3,})/;
  const _RAW_SOURCE_LINE_RE = /^(?:\[\d{1,3}\]\s+)?quip-source-v1:[A-Za-z0-9_-]+(?:\s+-\s+\S+)?\s*$/;

  function stripSearchImageMarkers(text: string): string {
    return text.replace(/!\[[^\]]*\]\(search-image:(?:all|\d+)\)\n?/g, '');
  }

  function stripRawSourceTokens(text: string): string {
    if (!text.includes('quip-source-v1:')) return text;
    const lines = text.split('\n');
    const out: string[] = [];
    let inFence: { char: string; len: number } | null = null;
    for (const line of lines) {
      const fence = _FENCE_OPEN_RE.exec(line);
      if (inFence) {
        out.push(line);
        if (fence && fence[1][0] === inFence.char && fence[1].length >= inFence.len) inFence = null;
        continue;
      }
      if (fence) {
        inFence = { char: fence[1][0], len: fence[1].length };
        out.push(line);
        continue;
      }
      if (_RAW_SOURCE_LINE_RE.test(line.trim())) continue;
      out.push(line);
    }
    return out.join('\n').replace(/\n{3,}/g, '\n\n').trim();
  }

  function canonicalSourceUrl(rawUrl: string): string {
    try {
      const u = new URL(rawUrl.trim());
      u.hash = '';
      if (!u.pathname) u.pathname = '/';
      return u.href;
    } catch {
      return rawUrl.trim();
    }
  }

  function normalizeSource(source: Partial<SourceInfo> & { url: string }, fallbackNum: number): SourceInfo {
    let domain = source.domain ?? '';
    if (!domain) {
      try { domain = new URL(source.url).hostname.replace(/^www\./, ''); } catch { domain = source.url; }
    }
    const num = typeof source.num === 'number' && Number.isInteger(source.num) && source.num > 0
      ? source.num
      : fallbackNum;
    return {
      num,
      title: source.title || domain,
      url: source.url,
      domain,
    };
  }

  // Always strip artifact tags and music widget placeholders — even during streaming
  // (incomplete <artifact> tags contain raw HTML that would inject into the page via {@html}).
  let stripped = $derived(
    isUser ? message.content : stripMusicWidgetRefs(stripArtifactTags(message.content)).trim()
  );
  let primarySourceResult = $derived(
    isUser ? { primarySource: null, stripped } : extractPrimarySource(stripped),
  );
  let imageResolved = $derived(
    isUser
      ? { text: primarySourceResult.stripped, imageMode: 'none' as ImageMode }
      : detectSearchImageMode(primarySourceResult.stripped, message.searchImages),
  );
  let extracted = $derived(
    isUser
      ? { cleanContent: imageResolved.text, sources: [] as SourceInfo[] }
      : extractSources(imageResolved.text),
  );
  let primarySource = $derived(primarySourceResult.primarySource);
  let imageMode = $derived(imageResolved.imageMode);
  let sources = $derived(extracted.sources);
  let structuredSources = $derived.by(() => {
    const seen = new Set<string>();
    const out: SourceInfo[] = [];
    for (const s of message.sources ?? []) {
      if (!s?.url) continue;
      const key = canonicalSourceUrl(s.url);
      if (seen.has(key)) continue;
      seen.add(key);
      out.push(normalizeSource(s, out.length + 1));
    }
    return out;
  });
  let researchSources = $derived.by(() =>
    (message.research?.snapshot.sources ?? []).map((source, index) => normalizeSource(source, index + 1)),
  );
  let visibleSources = $derived.by(() => {
    const seen = new Set<string>();
    const usedNums = new Set<number>();
    const merged: SourceInfo[] = [];

    // Structured message.sources come first, preserving backend-assigned num.
    for (const source of structuredSources) {
      const key = canonicalSourceUrl(source.url);
      if (seen.has(key)) continue;
      seen.add(key);
      usedNums.add(source.num);
      merged.push(source);
    }

    let nextNum = 1;
    const takeNextNum = (): number => {
      while (usedNums.has(nextNum)) nextNum += 1;
      usedNums.add(nextNum);
      return nextNum;
    };
    // Treat model-extracted sources strictly as a legacy fallback when no
    // structured or research sources exist (avoiding unvalidated cards mid-stream).
    const secondarySources =
      structuredSources.length === 0 && researchSources.length === 0
        ? sources
        : researchSources;
    for (const source of secondarySources) {
      const key = canonicalSourceUrl(source.url);
      if (seen.has(key)) continue;
      seen.add(key);
      const num = source.num && !usedNums.has(source.num) ? source.num : takeNextNum();
      usedNums.add(num);
      merged.push({ ...source, num });
    }
    return merged;
  });
  let copyText = $derived.by(() => {
    if (isUser) return message.content;
    const withoutImages = stripSearchImageMarkers(primarySourceResult.stripped);
    const withoutSources = extractSources(withoutImages).cleanContent;
    return stripRawSourceTokens(withoutSources).trim();
  });
  let rendered = $derived.by(() => {
    $hljsLoaded; $katexLoaded; // re-run when lazy libs load
    if (isUser) return '';
    const clean = stripRawSourceTokens(extracted.cleanContent);
    const inlineImages = imageMode === 'inline' ? message.searchImages : undefined;
    return clean ? renderMarkdown(clean, visibleSources, message.chat_id, inlineImages) : '';
  });
  // Cache rendered reasoning HTML — re-runs only when reasoning text changes,
  // not on every parent re-render during streaming.
  let renderedReasoning = $derived.by(() => {
    $hljsLoaded; $katexLoaded;
    return message.reasoning ? renderMarkdown(message.reasoning) : '';
  });
  // Pre-render text blocks through the same strip/extract pipeline as `rendered`.
  let renderedTextBlocks = $derived.by(() => {
    $hljsLoaded; $katexLoaded;
    if (!message.contentBlocks) return [] as string[];
    const firstTextIndex = message.contentBlocks.findIndex((block) => block.type === 'text');
    const inlineImages = imageMode === 'inline' ? message.searchImages : undefined;
    return message.contentBlocks.map((b, index) => {
      if (b.type !== 'text') return '';
      const base = stripMusicWidgetRefs(stripArtifactTags(b.content)).trim();
      const primary = index === firstTextIndex ? extractPrimarySource(base).stripped : base;
      const resolved = detectSearchImageMode(primary, message.searchImages).text;
      const clean = stripRawSourceTokens(extractSources(resolved).cleanContent).trim();
      return clean ? renderMarkdown(clean, visibleSources, message.chat_id, inlineImages) : '';
    });
  });
  let hasTopGrid = $derived(
    (message.searchImages?.length ?? 0) >= 1 && imageMode === 'top',
  );
  let toolsCost = $derived.by(() => {
    let total = 0;
    for (const exec of [...imageGenExecs, ...musicGenExecs]) {
      const r = exec.result as Record<string, unknown> | undefined;
      if (r?.cost) total += Number(r.cost);
    }
    return total;
  });
  let totalCost = $derived((Number(message.cost ?? 0)) + toolsCost);
  let timestamp = $derived(message.created_at ? formatRelativeTime(message.created_at, $locale) : '');
  let fullDate = $derived(message.created_at ? parseServerDate(message.created_at).toLocaleString($locale || undefined) : '');

  function copyContent() {
    navigator.clipboard.writeText(copyText);
    toast.success($t('toast.copied'));
  }

  function startEdit() {
    editText = message.content;
    editing = true;
  }

  function cancelEdit() {
    editing = false;
    editText = '';
  }

  function submitEdit() {
    if (editText.trim() && editText !== message.content) {
      onEdit?.(message.id, editText.trim());
    }
    editing = false;
  }

  function editKeydown(e: KeyboardEvent) {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      submitEdit();
    }
    if (e.key === 'Escape') {
      cancelEdit();
    }
  }

  function shortModelLabel(model?: string): string {
    if (!model) return '';
    const slash = model.indexOf('/');
    return slash >= 0 ? model.slice(slash + 1) : model;
  }
</script>

<!-- AI messages: full-width editorial layout. User messages: right-aligned pill. -->
{#if isUser}
  <!-- ═══ USER MESSAGE ═══ -->
  <div class="group flex justify-end px-4">
    <div class="min-w-0 max-w-[90%] sm:max-w-[75%]">
      <div class="quip-user-bubble px-[14px] py-[11px]">
        {#if hasAttachments}
          <AttachmentGrid attachments={attachmentsList} mb="mb-2" />
        {/if}
        {#if editing}
          <textarea
            class="w-full min-h-20 bg-panel/50 border border-outline rounded-lg px-3 py-2 text-foreground focus:outline-none focus:border-outline resize-none"
            bind:value={editText}
            onkeydown={editKeydown}
          ></textarea>
          <p class="text-[11px] text-subtle mt-1.5 flex items-center gap-1">
            <svg class="w-3 h-3" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="5" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="12" cy="19" r="2"/></svg>
            {$t('chat.editBranchHint')}
          </p>
          <div class="flex gap-2 mt-1.5">
            <button class="px-3 py-1.5 text-sm rounded-lg bg-action text-on-action hover:opacity-90 transition-opacity" onclick={submitEdit}>{$t('common.save')}</button>
            <button class="px-3 py-1.5 text-sm rounded-lg border border-outline text-muted hover:text-foreground transition-colors" onclick={cancelEdit}>{$t('common.cancel')}</button>
          </div>
        {:else}
          <div class="whitespace-pre-wrap break-words" style="color: var(--quip-text)">{message.content}</div>
        {/if}
      </div>
      <!-- User action buttons -->
      {#if hasContent && !$isStreaming && !editing && message.id !== 'streaming' && message.id !== 'temp-user'}
        <div class="flex items-center gap-1 mt-1 justify-end mr-1">
          {#if timestamp}
            <span class="text-xs opacity-0 group-hover:opacity-30 transition-opacity mr-1 text-muted" title={fullDate}>{timestamp}</span>
          {/if}
          <div class="flex gap-1">
            <button class="p-1 rounded hover:bg-elevated transition-all active:scale-[0.88]" onclick={copyContent} title={$t('chat.copy')} aria-label={$t('chat.copy')}>
              <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
            </button>
            {#if onEdit && !message.id.startsWith('local-')}
              <button class="p-1 rounded hover:bg-elevated transition-all active:scale-[0.88]" onclick={startEdit} title={$t('chat.editBranch')} aria-label={$t('chat.editBranch')}>
                <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M11 4H4a2 2 0 00-2 2v14a2 2 0 002 2h14a2 2 0 002-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 013 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
              </button>
            {/if}
          </div>
        </div>
      {/if}
    </div>
  </div>
{:else}
  <!-- ═══ ASSISTANT MESSAGE ═══ -->
  <div class="group px-4">
    <div class="min-w-0 max-w-full">
      {#if message.error}
        <div role="alert" class="my-3 rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm break-words" style="color: var(--quip-text)">{message.error}</div>
      {/if}

      {#if message.research}
        {@const history = message.research.snapshot.progress ?? []}
        <DeepResearchProgress
          {history}
          current={history.at(-1) ?? { phase: message.research.status }}
          status={message.research.status}
          errors={message.research.snapshot.errors ?? []}
          truncated={message.research.snapshot.truncated ?? false}
          subagents={message.research.snapshot.subagents}
          chatId={message.chat_id}
          runId={message.research.runId}
          onStop={() => stopResearchRun(message.chat_id, message.research!.runId)}
        />
      {/if}

      {#if hasReasoning}
        <ReasoningSection reasoning={message.reasoning ?? ''} html={renderedReasoning} active={isReasoningActive} />
      {/if}

      {#if hasAttachments}
        <AttachmentGrid attachments={attachmentsList} mb="mb-3" />
      {/if}

      {#if hasSearchExecs}
        <SearchProgress executions={searchExecs} showSourceLinks={visibleSources.length === 0} />
      {/if}

      {#if primarySource}
        <PrimarySourceBanner {primarySource} />
      {/if}

      {#if hasTopGrid}
        <SearchImageGrid images={message.searchImages!} />
      {/if}

      {#snippet musicExecView(exec: NonNullable<MessageInfo['toolExecutions']>[number])}
        {@const res = exec.result as Record<string, unknown> | undefined}
        {#if res?.url}
          <div class="my-2">
            <MusicPlayer src={getGeneratedAudioUrl(res.url as string)} label={res.prompt as string ?? ''} />
          </div>
        {:else if exec.status === 'running'}
          <div class="quip-activity-quiet my-2">
            <div class="inline-flex items-center gap-2 py-1 text-[12.5px] text-muted">
              <span class="spinner-ring flex-shrink-0" style="width: 10px; height: 10px; border-width: 1.5px"></span>
              <span>{$t('tools.generatingMusic')}</span>
            </div>
          </div>
        {:else if exec.status === 'error' || res?.error}
          <div class="my-2">
            <ToolExecutionBlock execution={exec} chatId={message.chat_id} />
          </div>
        {/if}
      {/snippet}

      {#snippet imageExecView(exec: NonNullable<MessageInfo['toolExecutions']>[number])}
        {@const res = exec.result as Record<string, unknown> | undefined}
        {#if res?.hidden}
          <!-- suppressed: image embedded elsewhere (widget/inline markdown) -->
        {:else if res?.urls && Array.isArray(res.urls) && (res.urls as string[]).length > 0}
          <div class="flex flex-wrap gap-2 my-2">
            {#each res.urls as imgUrl (imgUrl)}
              <a href={getGeneratedImageUrl(imgUrl as string)} target="_blank" rel="noopener">
                <img src={getGeneratedImageUrl(imgUrl as string)} alt="AI generated" loading="lazy" class="rounded-xl max-w-full max-h-96 object-contain" style="border: 1px solid var(--quip-border)" />
              </a>
            {/each}
          </div>
        {:else if exec.status === 'running'}
          <div class="quip-activity-quiet my-2">
            <div class="inline-flex items-center gap-2 py-1 text-[12.5px] text-muted">
              <span class="spinner-ring flex-shrink-0" style="width: 10px; height: 10px; border-width: 1.5px"></span>
              <span>{$t('tools.generatingImage')}</span>
            </div>
          </div>
        {:else if exec.status === 'error' || res?.error}
          <div class="my-2">
            <ToolExecutionBlock execution={exec} chatId={message.chat_id} />
          </div>
        {/if}
      {/snippet}

      {#snippet widgetExecView(exec: NonNullable<MessageInfo['toolExecutions']>[number])}
        {@const res = exec.result as Record<string, unknown> | undefined}
        {#if res?.widget}
          <div class="my-2">
            <WidgetCard templateName={res.template as string ?? ''} data={res.data as Record<string, unknown> ?? {}} />
          </div>
        {:else if exec.status === 'running'}
          <div class="quip-activity-quiet my-2">
            <div class="inline-flex items-center gap-2 py-1 text-[12.5px] text-muted">
              <span class="spinner-ring flex-shrink-0" style="width: 10px; height: 10px; border-width: 1.5px"></span>
              <span>{$t('tools.loadingWidget')}</span>
            </div>
          </div>
        {:else}
          <div class="my-2">
            <ToolExecutionBlock execution={exec} chatId={message.chat_id} />
          </div>
        {/if}
      {/snippet}

      {#if isStreamingEmpty}
        <div class="quip-thinking-indicator py-1.5" role="status" aria-live="polite">
          <span class="quip-thinking-orb" aria-hidden="true"></span>
          <span class="quip-thinking-text">{$t('chat.thinking')}</span>
        </div>
      {:else if hasContentBlocks}
        <!-- ═══ INLINE CONTENT BLOCKS — tools/results appear in stream order ═══ -->
        {#each groupedBlocks as item, idx (item.kind === 'text' ? `text-${item.index}` : item.kind === 'special' ? `tool-${item.executionId}` : `group-${item.executions[0].id}-${idx}`)}
          {#if item.kind === 'text'}
            <div class="prose prose-sm max-w-none break-words" use:selectableHtml={renderedTextBlocks[item.index]}></div>
          {:else if item.kind === 'tool_group'}
            <div class="my-2">
              <ToolExecutionGroup executions={item.executions} chatId={message.chat_id} />
            </div>
          {:else}
            {@const exec = execById.get(item.executionId)}
            {#if exec}
              {#if exec.name === 'generate_music'}
                {@render musicExecView(exec)}
              {:else if exec.name === 'generate_image'}
                {@render imageExecView(exec)}
              {:else if exec.name === 'use_widget'}
                {@render widgetExecView(exec)}
              {/if}
            {/if}
          {/if}
        {/each}
        {#if createdFiles.length}
          <div class="flex flex-col gap-1 mt-2">
            {#each createdFiles as file (file)}
              <FileAttachment filename={file} chatId={message.chat_id} />
            {/each}
          </div>
        {/if}
      {:else}
        <!-- ═══ LEGACY RENDERING (messages loaded from DB without contentBlocks) ═══ -->
        {#if hasSandboxExecs}
          <div class="mb-2.5">
            <ToolExecutionGroup executions={regularExecs} chatId={message.chat_id} />
          </div>
        {/if}
        <div class="prose prose-sm max-w-none break-words" use:selectableHtml={rendered}></div>
        {#if createdFiles.length}
          <div class="flex flex-col gap-1 mt-2">
            {#each createdFiles as file (file)}
              <FileAttachment filename={file} chatId={message.chat_id} />
            {/each}
          </div>
        {/if}
        {#if hasWidgetExecs}
          <div class="flex flex-col gap-1 my-2">
            {#each widgetExecs as exec (exec.id)}{@render widgetExecView(exec)}{/each}
          </div>
        {/if}
        {#if hasImageGenExecs}
          <div class="my-2 space-y-2">
            {#each imageGenExecs as exec (exec.id)}{@render imageExecView(exec)}{/each}
          </div>
        {/if}
        {#if hasMusicGenExecs}
          <div class="my-2 space-y-2">
            {#each musicGenExecs as exec (exec.id)}{@render musicExecView(exec)}{/each}
          </div>
        {/if}
      {/if}

      {#if streamingArtifact}
        <div class="quip-activity-quiet my-2" role="status" aria-live="polite">
          <div class="inline-flex items-center gap-2 py-1 text-[12.5px] text-muted">
            <span class="spinner-ring flex-shrink-0" style="width: 10px; height: 10px; border-width: 1.5px"></span>
            <span>{$t('artifacts.creating', { values: { title: streamingArtifact.title } })}</span>
          </div>
        </div>
      {/if}

      {#if hasArtifacts}
        {#each message.artifacts! as artifact (artifact.id)}
          <InlineArtifact {artifact} />
        {/each}
      {/if}

      {#if visibleSources.length > 0}
        <SourcesList sources={visibleSources} />
      {/if}

      <!-- Action bar: always reserve height once content/stream is active so stream completion never jumps -->
      {#if hasContent || totalCost > 0 || isCurrentStreamingMessage}
        <div class="flex items-center justify-between gap-2 mt-1.5 min-h-[28px]">
          <div class="flex items-center gap-1 transition-opacity duration-200 {showMessageActions ? 'opacity-100' : 'opacity-0 pointer-events-none'}">
            {#if showMessageActions}
              <button class="p-1 rounded hover:bg-elevated transition-all active:scale-[0.88]" onclick={copyContent} title={$t('chat.copy')} aria-label={$t('chat.copy')}>
                <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="13" height="13" rx="2"/><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1"/></svg>
              </button>
              {#if onRegenerate && !message.id.startsWith('local-')}
                <button class="p-1 rounded hover:bg-elevated transition-all active:scale-[0.88]" onclick={() => onRegenerate(message.id)} title={$t('chat.regenerate')} aria-label={$t('chat.regenerate')}>
                  <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="M1 4v6h6"/><path d="M3.51 15a9 9 0 102.13-9.36L1 10"/></svg>
                </button>
              {/if}
              {#if timestamp}
                <span class="text-xs opacity-0 group-hover:opacity-100 transition-opacity ml-1 text-subtle" title={fullDate}>{timestamp}</span>
              {/if}
            {/if}
          </div>
          {#if totalCost > 0 || message.model}
            <div class="flex items-center gap-2 min-w-0">
              {#if totalCost > 0}
                <div class="text-xs text-subtle flex items-center gap-2 opacity-0 group-hover:opacity-100 transition-opacity">
                  {#if toolsCost > 0 && message.cost}
                    <span title={($locale ?? '').toLowerCase().startsWith('ru') ? 'Модель' : 'LLM'}>${Number(message.cost).toFixed(4)}</span>
                    {#if imageGenExecs.some((e) => (e.result as Record<string,unknown> | undefined)?.cost)}
                      <span title={($locale ?? '').toLowerCase().startsWith('ru') ? 'Генерация изображений' : 'Image generation'}>+${imageGenExecs.reduce((s,e) => s + Number((e.result as Record<string,unknown>|undefined)?.cost ?? 0), 0).toFixed(4)} {($locale ?? '').toLowerCase().startsWith('ru') ? 'изобр.' : 'img'}</span>
                    {/if}
                    {#if musicGenExecs.some((e) => (e.result as Record<string,unknown> | undefined)?.cost)}
                      <span title={($locale ?? '').toLowerCase().startsWith('ru') ? 'Генерация музыки' : 'Music generation'}>+${musicGenExecs.reduce((s,e) => s + Number((e.result as Record<string,unknown>|undefined)?.cost ?? 0), 0).toFixed(4)} ♪</span>
                    {/if}
                    <span class="opacity-60">=</span>
                  {/if}
                  <span class="tabular-nums">${totalCost.toFixed(4)}</span>
                </div>
              {/if}
              {#if message.model}
                <span class="text-[11px] text-subtle truncate max-w-[180px]" title={message.model}>{shortModelLabel(message.model)}</span>
              {/if}
            </div>
          {/if}
        </div>
      {/if}
    </div>
  </div>
{/if}
