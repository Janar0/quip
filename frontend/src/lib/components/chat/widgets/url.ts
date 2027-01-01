const GENERATED_IMAGE_PATH = /^\/api\/images\/[a-zA-Z0-9._-]+$/;

/** Validate URLs rendered inside native Svelte widgets. */
export function safeWidgetUrl(value: unknown, allowGeneratedImages = false): string | null {
  if (typeof value !== 'string') return null;
  const trimmed = value.trim();
  if (!trimmed) return null;

  if (
    allowGeneratedImages &&
    GENERATED_IMAGE_PATH.test(trimmed) &&
    !trimmed.includes('..')
  ) {
    return trimmed;
  }

  try {
    const parsed = new URL(trimmed);
    if (parsed.protocol === 'http:' || parsed.protocol === 'https:') {
      return trimmed;
    }
    return null;
  } catch {
    return null;
  }
}
