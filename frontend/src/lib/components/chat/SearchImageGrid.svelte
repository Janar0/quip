<script lang="ts">
  import { t } from 'svelte-i18n';
  import { fade, scale } from 'svelte/transition';
  import { D1, D2, easeOut } from '$lib/motion';
  import type { SearchImageInfo } from '$lib/stores/chat';
  import { buildProxyImageUrl } from '$lib/utils/markdown';

  let { images }: { images: SearchImageInfo[] } = $props();

  let lightboxIndex = $state<number | null>(null);
  let imageStages = $state<Record<string, 0 | 1 | 2>>({});

  function stageFor(img: SearchImageInfo): 0 | 1 | 2 {
    return imageStages[img.img_src] ?? 0;
  }

  function currentSrc(img: SearchImageInfo): string {
    return stageFor(img) === 0 ? img.img_src : buildProxyImageUrl(img.img_src, img.thumbnail_src);
  }

  let visibleImages = $derived(images.filter((i) => stageFor(i) < 2));
  let thumbs = $derived(visibleImages.slice(0, 4));
  let overflow = $derived(Math.max(visibleImages.length - 4, 0));

  function openLightbox(idx: number) {
    lightboxIndex = idx;
  }

  function closeLightbox() {
    lightboxIndex = null;
  }

  function prevImage() {
    if (lightboxIndex === null) return;
    lightboxIndex = (lightboxIndex - 1 + visibleImages.length) % visibleImages.length;
  }

  function nextImage() {
    if (lightboxIndex === null) return;
    lightboxIndex = (lightboxIndex + 1) % visibleImages.length;
  }

  function handleKey(e: KeyboardEvent) {
    if (lightboxIndex === null) return;
    if (e.key === 'Escape') closeLightbox();
    if (e.key === 'ArrowLeft') prevImage();
    if (e.key === 'ArrowRight') nextImage();
  }

  function handleImageError(img: SearchImageInfo) {
    const stage = stageFor(img);
    if (stage === 0) {
      imageStages = { ...imageStages, [img.img_src]: 1 };
      return;
    }
    if (stage === 1) {
      imageStages = { ...imageStages, [img.img_src]: 2 };
      if (lightboxIndex !== null && visibleImages.length <= 1) {
        closeLightbox();
      }
    }
  }
</script>

<svelte:window onkeydown={handleKey} />

{#if visibleImages.length >= 1}
  <div class="mb-3.5 flex flex-wrap gap-2 max-w-xl">
    {#each thumbs as img, i (img.img_src)}
      <button
        type="button"
        class="group relative flex-1 min-w-[110px] max-w-[172px] aspect-[4/3] rounded-xl overflow-hidden border transition-colors hover:border-outline"
        style="border-color: var(--quip-border); background: var(--quip-bg-raised); box-shadow: var(--quip-shadow-elevated)"
        onclick={() => openLightbox(i)}
        aria-label={$t('search.openImage')}
      >
        <img
          src={currentSrc(img)}
          alt={img.title || ''}
          loading="lazy"
          referrerpolicy="no-referrer"
          class="w-full h-full object-cover object-top transition-transform duration-200 group-hover:scale-[1.03]"
          onerror={() => handleImageError(img)}
        />
        {#if i === 3 && overflow > 0}
          <div class="absolute inset-0 bg-black/55 flex items-center justify-center text-white text-sm font-medium">
            +{overflow}
          </div>
        {/if}
      </button>
    {/each}
  </div>
{/if}

{#if lightboxIndex !== null && visibleImages[lightboxIndex]}
  {@const current = visibleImages[lightboxIndex]}
  <div
    class="fixed inset-0 z-[100] bg-black/90 backdrop-blur-sm flex items-center justify-center p-4"
    role="dialog"
    aria-modal="true"
    transition:fade={{ duration: D1 }}
  >
    <!-- Close catcher (backdrop) -->
    <button
      type="button"
      class="absolute inset-0 w-full h-full cursor-default"
      onclick={closeLightbox}
      aria-label="Close"
    ></button>

    <!-- Close button -->
    <button
      type="button"
      class="absolute top-4 right-4 z-10 p-2 rounded-lg bg-panel/80 hover:bg-elevated text-foreground border border-outline"
      onclick={closeLightbox}
      aria-label="Close"
    >
      <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <line x1="18" y1="6" x2="6" y2="18"/>
        <line x1="6" y1="6" x2="18" y2="18"/>
      </svg>
    </button>

    <!-- Prev button -->
    {#if visibleImages.length > 1}
      <button
        type="button"
        class="absolute left-4 top-1/2 -translate-y-1/2 z-10 p-3 rounded-full bg-panel/80 hover:bg-elevated text-foreground border border-outline"
        onclick={prevImage}
        aria-label="Previous"
      >
        <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <polyline points="15 18 9 12 15 6"/>
        </svg>
      </button>
      <button
        type="button"
        class="absolute right-4 top-1/2 -translate-y-1/2 z-10 p-3 rounded-full bg-panel/80 hover:bg-elevated text-foreground border border-outline"
        onclick={nextImage}
        aria-label="Next"
      >
        <svg class="w-5 h-5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <polyline points="9 18 15 12 9 6"/>
        </svg>
      </button>
    {/if}

    <!-- Image + caption -->
    <div
      class="relative z-[1] max-w-[90vw] max-h-[85vh] flex flex-col items-center gap-3"
      in:scale={{ start: 0.94, duration: D2, easing: easeOut }}
    >
      <img
        src={currentSrc(current)}
        alt={current.title || ''}
        loading="lazy"
        decoding="async"
        referrerpolicy="no-referrer"
        class="max-w-full max-h-[75vh] object-contain rounded-lg shadow-2xl"
        onerror={() => handleImageError(current)}
      />
      <div class="flex flex-col items-center gap-1 text-center max-w-lg">
        {#if current.title}
          <p class="text-sm text-foreground line-clamp-2">{current.title}</p>
        {/if}
        <a
          href={current.source_url}
          target="_blank"
          rel="noopener"
          class="text-xs text-muted hover:text-foreground underline underline-offset-2"
        >
          {$t('search.viewSource')}
        </a>
      </div>
    </div>
  </div>
{/if}
