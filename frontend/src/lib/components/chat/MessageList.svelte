<script lang="ts">
  import { messages, hasMoreMessages, isStreaming, branchSelections, activeChat, persistBranchSelections } from '$lib/stores/chat';
  import { loadEarlierMessages } from '$lib/api/chats';
  import { t } from 'svelte-i18n';
  import { buildThread, type ThreadMessage } from '$lib/utils/thread';
  import MessageBubble from './MessageBubble.svelte';
  import { fly } from 'svelte/transition';
  import { D2 } from '$lib/motion';
  import { tick, untrack, onMount } from 'svelte';
  import { hasSelectionWithin } from '$lib/actions/selectable-html';

  let {
    onRegenerate,
    onEdit,
  }: {
    onRegenerate?: (messageId: string) => void;
    onEdit?: (messageId: string, content: string) => void;
  } = $props();

  let container: HTMLDivElement;
  let bottomSentinel: HTMLDivElement;
  let scrollBtn = $state<HTMLButtonElement>();
  let isAtBottom = $state(true);
  let loadingEarlier = $state(false);
  let pointerSelecting = false;
  onMount(() => {
    const startSelection = (event: PointerEvent) => {
      pointerSelecting = !!container?.contains(event.target as Node);
    };
    const endSelection = () => { pointerSelecting = false; };
    document.addEventListener('pointerdown', startSelection);
    window.addEventListener('pointerup', endSelection);
    window.addEventListener('pointercancel', endSelection);

    let observer: IntersectionObserver | undefined;
    let listeningScroll = false;
    if (typeof IntersectionObserver !== 'undefined' && container && bottomSentinel) {
      observer = new IntersectionObserver(
        (entries) => {
          const entry = entries[entries.length - 1];
          if (entry) isAtBottom = entry.isIntersecting;
        },
        { root: container, rootMargin: '0px 0px 80px 0px', threshold: 0 },
      );
      observer.observe(bottomSentinel);
    } else if (container) {
      container.addEventListener('scroll', checkScroll, { passive: true });
      listeningScroll = true;
    }

    return () => {
      document.removeEventListener('pointerdown', startSelection);
      window.removeEventListener('pointerup', endSelection);
      window.removeEventListener('pointercancel', endSelection);
      observer?.disconnect();
      if (listeningScroll) container?.removeEventListener('scroll', checkScroll);
    };
  });

  $effect(() => {
    if (isAtBottom && scrollBtn && typeof document !== 'undefined' && document.activeElement === scrollBtn) {
      container?.focus({ preventScroll: true });
    }
  });

  // Build thread from messages + selections (selections in store, shared with streamChat)
  let thread = $derived(buildThread($messages, $branchSelections));
  let visibleThread = $derived(thread.filter((m) => m.role !== 'tool'));

  async function handleLoadEarlier() {
    const cid = $activeChat?.id;
    if (!cid || loadingEarlier) return;
    const prevScrollHeight = container?.scrollHeight ?? 0;
    const prevScrollTop = container?.scrollTop ?? 0;
    loadingEarlier = true;
    try {
      await loadEarlierMessages(cid);
      await tick();
      if (container) {
        const delta = container.scrollHeight - prevScrollHeight;
        if (delta > 0) container.scrollTop = prevScrollTop + delta;
      }
    } finally {
      loadingEarlier = false;
    }
  }

  function selectSibling(parentId: string | null | undefined, siblingId: string) {
    const key = parentId ?? '__root__';
    branchSelections.update((s) => ({ ...s, [key]: siblingId }));
    // Persist to localStorage so chosen branches survive page refresh
    const cid = $activeChat?.id;
    if (cid) persistBranchSelections(cid);
  }

  function checkScroll() {
    if (!container) return;
    isAtBottom = container.scrollTop + container.clientHeight >= container.scrollHeight - 80;
  }

  function scrollToBottom() {
    if (container) {
      container.scrollTo({ top: container.scrollHeight, behavior: 'smooth' });
    }
  }

  // Follow new content only if the reader stayed at the bottom. A drag or
  // keyboard selection must never be interrupted by streaming updates.
  $effect(() => {
    const current = $messages;
    const justSent = current.some((m) => m.id === 'temp-user');
    if (!current.length || !(untrack(() => isAtBottom) || justSent)) return;
    let cancelled = false;
    tick().then(() => {
      if (!cancelled && container && !pointerSelecting && !hasSelectionWithin(container)) {
        container.scrollTop = container.scrollHeight;
      }
    });
    return () => { cancelled = true; };
  });
</script>

<div bind:this={container} class="quip-message-scroller flex-1 min-h-0 overflow-y-auto pt-20 pb-6 relative" tabindex="-1">
  <div class="max-w-4xl mx-auto w-full space-y-8">
    {#if $hasMoreMessages && $activeChat?.id}
      <div class="flex justify-center">
        <button
          type="button"
          class="px-3 py-1.5 text-xs font-medium rounded-lg border border-outline/60 bg-elevated/60 hover:bg-elevated text-muted hover:text-foreground disabled:opacity-50 transition-colors"
          disabled={loadingEarlier}
          onclick={handleLoadEarlier}
        >
          {loadingEarlier ? $t('common.loading') : $t('chat.loadEarlier')}
        </button>
      </div>
    {/if}
    {#each visibleThread as message, i (message.id)}
      <!--suppress svelte-garden/derived-var-used-in-key: branchDepth is stable per message id -->
      {@const depthHue = message.branchDepth > 0 ? [30, 345, 260, 150][(message.branchDepth - 1) % 4] : 0}
      <div
        class={i < visibleThread.length - 6 ? 'quip-message-deferred' : undefined}
        in:fly={{ y: 10, duration: D2, delay: Math.min(i, 4) * 40 }}
      >
        <div
          class="{message.branchDepth > 0 ? 'border-l-2' : ''}"
          style={message.branchDepth > 0
            ? `border-left-color: hsl(${depthHue}, 40%, 35%); padding-left: ${Math.min(8 + message.branchDepth * 4, 24)}px`
            : ''}
        >
          <MessageBubble {message} {onRegenerate} {onEdit} />
        </div>
        {#if message.siblingCount > 1}
          <div
            class="flex items-center justify-center gap-3 mt-2 group select-none"
            title={$t('chat.branchAlt', { values: { count: message.siblingCount } })}
          >
            <!-- Prev button -->
            <button
              class="p-1 rounded-lg hover:bg-elevated disabled:opacity-20 disabled:cursor-default transition-all active:scale-[0.90]"
              disabled={message.siblingIndex <= 1}
              onclick={() => selectSibling(message.selectionKey ?? message.parent_id, message.siblingIds[message.siblingIndex - 2])}
              aria-label={$t('chat.prevBranch')}
            >
              <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M15 18l-6-6 6-6"/></svg>
            </button>

            <!-- Branch indicator -->
            <div class="flex items-center gap-1.5 text-xs text-muted">
              <svg class="w-3.5 h-3.5 text-subtle" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                <line x1="6" y1="3" x2="6" y2="15"/>
                <circle cx="6" cy="18" r="3"/>
                <path d="M18 9a9 9 0 01-9 9"/>
                <circle cx="18" cy="6" r="3"/>
              </svg>
              <span class="tabular-nums">{$t('chat.branchOf', { values: { current: message.siblingIndex, total: message.siblingCount } })}</span>
            </div>

            <!-- Next button -->
            <button
              class="p-1 rounded-lg hover:bg-elevated disabled:opacity-20 disabled:cursor-default transition-all active:scale-[0.90]"
              disabled={message.siblingIndex >= message.siblingCount}
              onclick={() => selectSibling(message.selectionKey ?? message.parent_id, message.siblingIds[message.siblingIndex])}
              aria-label={$t('chat.nextBranch')}
            >
              <svg class="w-4 h-4 text-muted" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18l6-6-6-6"/></svg>
            </button>
          </div>
        {/if}
      </div>
    {/each}
  </div>

  <div bind:this={bottomSentinel} class="h-px w-full pointer-events-none" aria-hidden="true"></div>

  <button
    type="button"
    bind:this={scrollBtn}
    class="quip-scroll-bottom-btn text-muted hover:text-foreground {isAtBottom ? '' : 'is-visible'}"
    tabindex={isAtBottom ? -1 : 0}
    aria-hidden={isAtBottom}
    onclick={scrollToBottom}
    title={$t('chat.scrollToBottom')}
    aria-label={$t('chat.scrollToBottom')}
  >
    <svg class="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M7 13l5 5 5-5M7 6l5 5 5-5"/></svg>
  </button>
</div>
