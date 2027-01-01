import { writable, derived, get } from 'svelte/store';
import { messages } from './chat';
import type { Artifact } from './chat';
import { activeDrawer, closeDrawer, openDrawer } from './drawer';

export const selectedArtifactId = writable<string | null>(null);
export const artifactPanelOpen = derived(activeDrawer, ($drawer) => $drawer === 'artifacts');

export const allArtifacts = derived(messages, ($msgs) => {
  const all: Artifact[] = [];
  for (const msg of $msgs) {
    if (msg.artifacts) all.push(...msg.artifacts);
  }
  return all;
});

export const artifactVersions = derived(allArtifacts, ($all) => {
  const chains = new Map<string, Array<{ artifact: Artifact; order: number }>>();
  $all.forEach((artifact, order) => {
    const entry = { artifact, order };
    const chain = chains.get(artifact.identifier);
    if (chain) chain.push(entry);
    else chains.set(artifact.identifier, [entry]);
  });
  const sorted = new Map<string, Artifact[]>();
  for (const [identifier, entries] of chains.entries()) {
    entries.sort((a, b) => a.artifact.version - b.artifact.version || a.order - b.order);
    sorted.set(identifier, entries.map((e) => e.artifact));
  }
  return sorted;
});

export function selectArtifact(id: string) {
  selectedArtifactId.set(id);
  openDrawer('artifacts');
}

export function closeArtifactPanel() {
  if (get(activeDrawer) === 'artifacts') closeDrawer();
}
