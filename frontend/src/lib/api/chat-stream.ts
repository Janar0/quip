/** Translate completion events into chat state; transport framing lives in sse.ts. */
import { messages, chatList, activeChat, type ContentBlock, type MessageInfo, type ResearchSubAgentInfo, type SearchImageInfo, type ResearchRunInfo } from '$lib/stores/chat';
import { selectArtifact } from '$lib/stores/artifacts';
import { extractStreamingArtifacts } from '$lib/utils/artifacts';
import { mergeResearchSnapshot } from './research-projection';
import { readSSE } from './sse';
import type { Writable } from 'svelte/store';

/** Parse SSE stream, update the streaming message, return real message IDs */
type ChatReadyIds = {
  chatId?: string;
  userMessageId?: string;
  messageId?: string;
  runId?: string;
  taskKind?: string;
};

export async function processSSEStream(
  response: Response,
  onChatReady?: (ids: ChatReadyIds) => void | Promise<void>,
  streamMessages: Writable<MessageInfo[]> = messages,
): Promise<{ chatId?: string; userMessageId?: string; messageId?: string }> {
  let fullContent = '';
  let fullReasoning = '';
  let contentBlocks: ContentBlock[] = [];
  let chatId: string | undefined;
  let userMessageId: string | undefined;
  let messageId: string | undefined;
  const autoOpenedHtmlArtifacts = new Set<string>();

  try {
    for await (const { event: currentEvent, data: raw } of readSSE(response)) {
      const data = JSON.parse(raw);
      if (currentEvent === 'chat') {
        chatId = data.chat_id;
        messageId = data.message_id;
        userMessageId = data.user_message_id;
        const userParentId: string | null = data.user_parent_id ?? null;
        // Set real IDs and parent_ids in one pass — prevents temp messages from
        // appearing as false roots in the branch tree builder.
        // For regenerate flow, userMessageId is undefined and the streaming
        // placeholder already has its parent_id set — preserve it.
        streamMessages.update((msgs) =>
          msgs.map((m) => {
            if (m.id === 'streaming') {
              return {
                ...m,
                id: messageId!,
                chat_id: chatId!,
                parent_id: userMessageId ?? m.parent_id,
                ...(data.task_kind === 'research' && data.run_id ? { research: {
                  runId: data.run_id,
                  status: 'running' as const,
                  revision: 0,
                  contextVersion: 1,
                  cancelRequested: false,
                  snapshot: {},
                } } : {}),
              };
            }
            if (m.id === 'temp-user') {
              return { ...m, id: userMessageId!, parent_id: userParentId };
            }
            return m;
          })
        );
        await onChatReady?.({
          chatId,
          userMessageId,
          messageId,
          runId: data.run_id,
          ...(data.task_kind ? { taskKind: data.task_kind } : {}),
        });
      } else if (currentEvent === 'reasoning') {
        fullReasoning += data.text;
        updateStreamingContent(messageId, fullContent, fullReasoning, undefined, streamMessages);
      } else if (currentEvent === 'content') {
        fullContent += data.text;
        // Track text in content blocks
        const lastBlock = contentBlocks[contentBlocks.length - 1];
        if (lastBlock?.type === 'text') {
          contentBlocks[contentBlocks.length - 1] = { type: 'text', content: lastBlock.content + data.text };
        } else {
          contentBlocks = [...contentBlocks, { type: 'text', content: data.text }];
        }
        updateStreamingContent(messageId, fullContent, fullReasoning, contentBlocks, streamMessages);
        // Detect completed artifact tags during streaming
        const streamArtifacts = extractStreamingArtifacts(fullContent);
        const completed = streamArtifacts.filter((a) => a.isComplete);
        if (completed.length > 0) {
          const targetId = messageId || 'streaming';
          streamMessages.update((msgs) => {
            const maxVersionByIdentifier = new Map<string, number>();
            for (const m of msgs) {
              if (m.id === targetId || !m.artifacts) continue;
              for (const art of m.artifacts) {
                const prev = maxVersionByIdentifier.get(art.identifier) ?? 0;
                if (Number.isFinite(art.version) && art.version > prev) {
                  maxVersionByIdentifier.set(art.identifier, art.version);
                }
              }
            }
            const artifacts = completed.map((a, i) => {
              const nextVer = (maxVersionByIdentifier.get(a.identifier) ?? 0) + 1;
              maxVersionByIdentifier.set(a.identifier, nextVer);
              return {
                id: `stream-${i}-${a.identifier}`,
                identifier: a.identifier,
                type: a.type,
                title: a.title,
                content: a.content,
                language: a.language,
                version: nextVer,
              };
            });
            return msgs.map((m) => (m.id === targetId ? { ...m, artifacts } : m));
          });
          // Auto-open newly finished HTML site artifacts in the right-side panel on desktop.
          if (streamMessages === messages && typeof window !== 'undefined' && window.innerWidth >= 900) {
            const latestHtml = completed.findLast((a) => a.type === 'html');
            if (latestHtml) {
              const idx = completed.indexOf(latestHtml);
              const artId = `stream-${idx}-${latestHtml.identifier}`;
              if (!autoOpenedHtmlArtifacts.has(artId)) {
                autoOpenedHtmlArtifacts.add(artId);
                selectArtifact(artId);
              }
            }
          }
        }
      } else if (currentEvent === 'content_replace') {
        fullContent = typeof data.text === 'string' ? data.text : '';
        let lastToolIdx = -1;
        for (let i = contentBlocks.length - 1; i >= 0; i--) {
          if (contentBlocks[i].type === 'tool') {
            lastToolIdx = i;
            break;
          }
        }
        if (lastToolIdx === -1) {
          contentBlocks = fullContent ? [{ type: 'text', content: fullContent }] : [];
        } else {
          const prefixBlocks = contentBlocks.slice(0, lastToolIdx + 1);
          const prefixText = prefixBlocks
            .filter((b): b is { type: 'text'; content: string } => b.type === 'text')
            .map((b) => b.content)
            .join('');
          if (fullContent.startsWith(prefixText)) {
            const remainder = fullContent.slice(prefixText.length);
            contentBlocks = remainder
              ? [...prefixBlocks, { type: 'text', content: remainder }]
              : [...prefixBlocks];
          } else {
            const toolBlocks = contentBlocks.filter((b) => b.type === 'tool');
            contentBlocks = fullContent
              ? [...toolBlocks, { type: 'text', content: fullContent }]
              : toolBlocks;
          }
        }
        updateStreamingContent(messageId, fullContent, fullReasoning, contentBlocks, streamMessages);
      } else if (currentEvent === 'tool_executing') {
        // Add tool block to content blocks (before any subsequent text)
        contentBlocks = [...contentBlocks, { type: 'tool', executionId: data.id }];
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) =>
          msgs.map((m) => {
            if (m.id !== targetId) return m;
            const execs = [...(m.toolExecutions ?? [])];
            execs.push({
              id: data.id,
              name: data.name,
              arguments: data.arguments,
              status: 'running' as const,
            });
            return { ...m, toolExecutions: execs, contentBlocks };
          }),
        );
      } else if (currentEvent === 'tool_result') {
        const targetId = messageId || 'streaming';
        let parsedResult;
        try {
          parsedResult = typeof data.result === 'string' ? JSON.parse(data.result) : data.result;
        } catch {
          parsedResult = { stdout: String(data.result), stderr: '', exit_code: 0, files_created: [] };
        }
        const toolStatus = data.status === 'error' ? 'error' as const : 'completed' as const;
        streamMessages.update((msgs) =>
          msgs.map((m) => {
            if (m.id !== targetId) return m;
            const execs = (m.toolExecutions ?? []).map((e) =>
              e.id === data.id ? { ...e, status: toolStatus, result: parsedResult } : e,
            );
            return { ...m, toolExecutions: execs };
          }),
        );
      } else if (currentEvent === 'search_images') {
        const targetId = messageId || 'streaming';
        const imgs = (data.images ?? []) as SearchImageInfo[];
        const append = data.append === true;
        streamMessages.update((msgs) =>
          msgs.map((m) => {
            if (m.id !== targetId) return m;
            if (append && m.searchImages?.length) {
              const seen = new Set(m.searchImages.map((i) => i.img_src));
              const merged = [
                ...m.searchImages,
                ...imgs.filter((i) => !seen.has(i.img_src)),
              ].slice(0, 10);
              return { ...m, searchImages: merged };
            }
            return { ...m, searchImages: imgs };
          }),
        );
      } else if (currentEvent === 'usage') {
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) =>
          msgs.map((m) =>
            m.id === targetId
              ? { ...m, cost: data.cost ?? m.cost, provider: data.provider ?? m.provider }
              : m,
          ),
        );
        updateResearchSnapshot(targetId, { usage: data }, streamMessages);
      } else if (currentEvent === 'status') {
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) => msgs.map((m) => {
          if (m.id !== targetId || !m.research) return m;
          const progress = [...(m.research.snapshot.progress ?? []), data].slice(-40);
          return { ...m, research: { ...m.research, snapshot: { ...m.research.snapshot, progress } } };
        }));
      } else if (currentEvent === 'subagent_spawned' || currentEvent === 'subagent_result' || currentEvent === 'subagent_error') {
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) => msgs.map((m) => {
          if (m.id !== targetId || !m.research) return m;
          const subagents = { ...(m.research.snapshot.subagents ?? {}) };
          const taskId = String(data.task_id ?? '');
          if (!taskId) return m;
          const previous = subagents[taskId];
          const nextAgent: ResearchSubAgentInfo = {
            ...previous,
            task_id: taskId,
            kind: String(data.kind ?? previous?.kind ?? 'agent'),
            goal: String(data.goal ?? previous?.goal ?? ''),
            status: currentEvent === 'subagent_spawned' ? 'running' : currentEvent === 'subagent_error' ? 'error' : 'done',
          };
          if (currentEvent === 'subagent_result') {
            const rawResult =
              typeof data.result === 'string'
                ? data.result
                : data.result && typeof data.result === 'object'
                  ? (data.result as Record<string, unknown>).summary ?? (data.result as Record<string, unknown>).artifact ?? ''
                  : '';
            if (rawResult) nextAgent.result = String(rawResult).slice(0, 2000);
          } else if (currentEvent === 'subagent_error') {
            const errMsg = String(data.message ?? '');
            if (errMsg) nextAgent.error = errMsg.slice(0, 1000);
          }
          subagents[taskId] = nextAgent;
          return { ...m, research: { ...m.research, snapshot: { ...m.research.snapshot, subagents } } };
        }));
      } else if (currentEvent === 'subagent_progress') {
        const targetId = messageId || 'streaming';
        const taskId = String(data.task_id ?? '');
        const chunk = String(data.detail ?? '');
        if (taskId && chunk) {
          streamMessages.update((msgs) => msgs.map((m) => {
            if (m.id !== targetId || !m.research) return m;
            const subagents = { ...(m.research.snapshot.subagents ?? {}) };
            const previous: ResearchSubAgentInfo = subagents[taskId] ?? {
              task_id: taskId,
              kind: String(data.kind ?? 'agent'),
              status: 'running',
              goal: String(data.goal ?? ''),
            };
            const detail = ((previous.detail ?? '') + chunk).slice(-2000);
            subagents[taskId] = { ...previous, detail };
            return { ...m, research: { ...m.research, snapshot: { ...m.research.snapshot, subagents } } };
          }));
        }
      } else if (currentEvent === 'steering_applied') {
        const targetId = messageId || 'streaming';
        const instruction = String(data.instruction ?? '').trim();
        const step = instruction ? { phase: 'steering', detail: instruction } : { phase: 'steering' };
        streamMessages.update((msgs) => msgs.map((m) => {
          if (m.id !== targetId || !m.research) return m;
          const progress = [...(m.research.snapshot.progress ?? []), step].slice(-40);
          return { ...m, research: { ...m.research, snapshot: { ...m.research.snapshot, progress } } };
        }));
      } else if (currentEvent === 'sources') {
        const targetId = messageId || 'streaming';
        const incoming = Array.isArray(data.sources) ? data.sources : [];
        streamMessages.update((msgs) =>
          msgs.map((m) => (m.id === targetId ? { ...m, sources: incoming } : m)),
        );
        updateResearchSnapshot(targetId, { sources: incoming }, streamMessages);
      } else if (currentEvent === 'research_snapshot') {
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) => msgs.map((m) => (
          m.id === targetId && m.research
            ? {
                ...m,
                research: {
                  ...m.research,
                  snapshot: mergeResearchSnapshot(m.research.snapshot, data.snapshot as ResearchRunInfo['snapshot']),
                },
              }
            : m
        )));
      } else if (currentEvent === 'run_status') {
        const targetId = messageId || 'streaming';
        streamMessages.update((msgs) => msgs.map((m) => m.id === targetId && m.research
          ? { ...m, research: { ...m.research, status: data.status ?? m.research.status, error: data.error ?? null } }
          : m));
      } else if (currentEvent === 'error') {
        setStreamError(messageId, data.message ?? data.error ?? 'Generation failed', streamMessages);
        updateResearchSnapshot(messageId || 'streaming', {
          errors: [{ message: String(data.message ?? data.error ?? 'Research encountered an error') }],
        }, streamMessages);
      } else if (currentEvent === 'title') {
        const realId = chatId;
        if (realId && data.title) {
          chatList.update((list) =>
            list.map((c) => (c.id === realId ? { ...c, title: data.title, emoji: data.emoji ?? c.emoji } : c)),
          );
          activeChat.update((c) => (c?.id === realId ? { ...c, title: data.title, emoji: data.emoji ?? c.emoji } : c));
        }
      }
    }
  } catch (e) {
    if (!(e instanceof DOMException && e.name === 'AbortError')) {
      setStreamError(messageId, e instanceof Error ? e.message : String(e), streamMessages);
    }
  }

  // If model sent only reasoning with no content, promote reasoning to content
  if (!fullContent && fullReasoning) {
    fullContent = fullReasoning;
    fullReasoning = '';
    updateStreamingContent(messageId, fullContent, undefined, undefined, streamMessages);
  }

  return { chatId, userMessageId, messageId };
}

const MAX_RESEARCH_SOURCES = 50;

function updateResearchSnapshot(
  messageId: string,
  patch: Partial<ResearchRunInfo['snapshot']>,
  streamMessages: Writable<MessageInfo[]> = messages,
) {
  streamMessages.update((msgs) => msgs.map((m) => {
    if (m.id !== messageId || !m.research) return m;
    const snapshot = { ...m.research.snapshot, ...patch };
    if (patch.errors) snapshot.errors = [...(m.research.snapshot.errors ?? []), ...patch.errors].slice(-20);
    if (patch.sources) {
      const existing = [...(m.research.snapshot.sources ?? [])];
      const idxByUrl = new Map<string, number>();
      existing.forEach((source, i) => {
        if (source.url) idxByUrl.set(source.url, i);
      });
      for (const source of patch.sources.slice(0, MAX_RESEARCH_SOURCES)) {
        if (!source?.url) continue;
        const idx = idxByUrl.get(source.url);
        if (idx !== undefined) {
          const prev = existing[idx];
          const merged = { ...prev, ...source };
          if (!source.title && prev.title) merged.title = prev.title;
          if (source.num === undefined && prev.num !== undefined) merged.num = prev.num;
          if (!source.domain && prev.domain) merged.domain = prev.domain;
          if (!source.snippet && prev.snippet) merged.snippet = prev.snippet;
          existing[idx] = merged;
        } else if (existing.length < MAX_RESEARCH_SOURCES) {
          idxByUrl.set(source.url, existing.length);
          existing.push({ ...source });
        }
      }
      snapshot.sources = existing.slice(0, MAX_RESEARCH_SOURCES);
    }
    return { ...m, research: { ...m.research, snapshot } };
  }));
}

export function updateStreamingContent(
  messageId: string | undefined,
  content: string,
  reasoning?: string,
  contentBlocks?: ContentBlock[],
  streamMessages: Writable<MessageInfo[]> = messages,
) {
  const targetId = messageId || 'streaming';
  streamMessages.update((msgs) =>
    msgs.map((m) => {
      if (m.id !== targetId) return m;
      const updated = contentBlocks !== undefined
        ? { ...m, content, reasoning, contentBlocks }
        : { ...m, content, reasoning };
      return m.research ? {
        ...updated,
        research: { ...m.research, streamedContent: content },
      } : updated;
    }),
  );
}


export function setStreamError(
  messageId: string | undefined,
  error: string,
  streamMessages: Writable<MessageInfo[]> = messages,
): void {
  const targetId = messageId || 'streaming';
  streamMessages.update((msgs) => msgs.map((m) => m.id === targetId ? { ...m, error } : m));
}
