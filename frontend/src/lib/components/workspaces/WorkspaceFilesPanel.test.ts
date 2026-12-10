import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import WorkspaceFilesPanel from './WorkspaceFilesPanel.svelte';
import { activeDrawer } from '$lib/stores/drawer';

const { fetchWorkspaceOverview, listSandboxFiles, downloadSandboxFile } = vi.hoisted(() => ({
  fetchWorkspaceOverview: vi.fn(),
  listSandboxFiles: vi.fn(),
  downloadSandboxFile: vi.fn(),
}));
vi.mock('$lib/api/workspaces', () => ({ fetchWorkspaceOverview }));
vi.mock('$lib/api/files', () => ({ getFileUrl: (id: string) => `/api/files/${id}` }));
vi.mock('$lib/api/sandbox', () => ({
  listFiles: listSandboxFiles,
  downloadSandboxFile,
  getFileUrl: (chatId: string, path: string) => `/api/sandbox/${chatId}/file/${encodeURIComponent(path)}`,
}));

describe('WorkspaceFilesPanel', () => {
  beforeEach(() => {
    fetchWorkspaceOverview.mockReset().mockResolvedValue({
      files: [{ id: 'file-1', filename: 'analysis.pdf', size: 1_024, embedding_status: 'completed' }],
    });
    listSandboxFiles.mockReset().mockResolvedValue([]);
    downloadSandboxFile.mockReset().mockResolvedValue(true);
    activeDrawer.set('files');
  });

  afterEach(() => {
    cleanup();
    activeDrawer.set(null);
  });

  it('shows saved workspace files and closes through its visible control', async () => {
    render(WorkspaceFilesPanel, { workspaceId: 'workspace-1' });
    const file = await screen.findByRole('link', { name: /analysis\.pdf/i });

    expect(fetchWorkspaceOverview).toHaveBeenCalledWith('workspace-1');
    expect(file.getAttribute('href')).toBe('/api/files/file-1');
    expect(file.className).toContain('quip-theme-hover');
    expect(screen.getByText(/workspace.embeddingCompleted/)).toBeTruthy();
    await fireEvent.click(screen.getByRole('button', { name: 'common.close' }));
    expect(get(activeDrawer)).toBeNull();
  });

  it('shows an error state when workspace files cannot be loaded', async () => {
    fetchWorkspaceOverview.mockRejectedValueOnce(new Error('offline'));
    render(WorkspaceFilesPanel, { workspaceId: 'workspace-1' });

    await waitFor(() => expect(screen.getByText('workspace.filesLoadError')).toBeTruthy());
    expect(screen.queryByText('workspace.noFiles')).toBeNull();
  });

  it('lists chat sandbox deliverables and hides temporary files when chatId is passed', async () => {
    listSandboxFiles.mockResolvedValueOnce([
      { name: 'notes.docx', path: 'notes.docx', size: 2048, is_dir: false },
      { name: '_temp.txt', path: '_temp.txt', size: 64, is_dir: false },
      { name: 'uploads', path: 'uploads', size: 0, is_dir: true },
    ]);

    render(WorkspaceFilesPanel, { workspaceId: 'workspace-1', chatId: 'chat-1' });

    const sandboxLink = await screen.findByRole('link', { name: /notes\.docx/i });
    expect(sandboxLink.getAttribute('href')).toBe('/api/sandbox/chat-1/file/notes.docx');
    expect(screen.queryByText('_temp.txt')).toBeNull();
    expect(screen.getByText('chat.sandboxFiles')).toBeTruthy();
    expect(screen.getByText('workspace.savedFiles')).toBeTruthy();
  });
});
