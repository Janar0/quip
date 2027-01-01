import type { Component } from 'svelte';

export type NativeWidgetComponent = Component<{ data: Record<string, unknown> }>;

/** Native Svelte built-in widgets, keyed by widget template id (populated by Tasks 5 & 6). */
export const NATIVE_WIDGETS: Record<string, NativeWidgetComponent> = {};
