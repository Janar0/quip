import type { ChatInfo, MessageInfo } from '$lib/stores/chat';
import { sanitizeFilename } from '$lib/utils/download';

function download(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

function buildExportFilename(title: string | null | undefined, ext: 'json' | 'md'): string {
  const stem = sanitizeFilename(title, 'chat').slice(0, 80);
  return `${stem}.${ext}`;
}

export function exportAsJSON(chat: ChatInfo, messages: MessageInfo[]): void {
  const data = {
    id: chat.id,
    title: chat.title,
    model: chat.model,
    created_at: chat.created_at,
    updated_at: chat.updated_at,
    messages: messages.map((m) => ({
      role: m.role,
      content: m.content,
      model: m.model,
      created_at: m.created_at,
    })),
  };
  download(buildExportFilename(chat.title, 'json'), JSON.stringify(data, null, 2), 'application/json');
}

export function exportAsMarkdown(chat: ChatInfo, messages: MessageInfo[]): void {
  let md = `# ${chat.title}\n\n`;
  for (const m of messages) {
    const label = m.role === 'user' ? '**User**' : `**Assistant** (${m.model || 'unknown'})`;
    md += `### ${label}\n\n${m.content}\n\n---\n\n`;
  }
  download(buildExportFilename(chat.title, 'md'), md, 'text/markdown');
}
