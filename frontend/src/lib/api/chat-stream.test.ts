import { beforeEach, expect, it, vi } from 'vitest';
import { get } from 'svelte/store';
import { messages } from '$lib/stores/chat';
import { processSSEStream } from './chat-stream';

beforeEach(() => messages.set([{
  id: 'streaming', chat_id: '', role: 'assistant', content: '', created_at: '',
}]));

function events(items: [string, unknown][]) {
  return new Response(items.map(([event, data]) => `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`).join(''));
}

it('keeps partial output and exposes errors even with content blocks and real IDs', async () => {
  const ids = await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'real-id' }],
    ['content', { text: 'Useful partial answer' }],
    ['error', { message: 'DNS failed' }],
  ]));
  expect(ids.messageId).toBe('real-id');
  expect(get(messages)[0]).toMatchObject({
    content: 'Useful partial answer', error: 'DNS failed',
    contentBlocks: [{ type: 'text', content: 'Useful partial answer' }],
  });
});

it('supports backend error payloads using the error field', async () => {
  await processSSEStream(events([['error', { error: 'Generation failed' }]]));
  expect(get(messages)[0].error).toBe('Generation failed');
});

it('makes malformed events visible instead of silently discarding them', async () => {
  await processSSEStream(new Response('event: content\ndata: {invalid}\n\n'));
  expect(get(messages)[0].error).toBeTruthy();
});

it('keeps research progress, sources, terminal status, and early chat identity', async () => {
  const onChatReady = vi.fn();
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', user_message_id: 'user', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['status', { phase: 'searching', detail: 'Mock retrieval', sub_queries: ['topic'] }],
    ['sources', { sources: [{ title: 'Example', url: 'https://example.org/source' }] }],
    ['content', { text: 'Report text with [1] citation.' }],
    ['run_status', { status: 'partial', error: 'One agent failed' }],
  ]), onChatReady);

  expect(onChatReady).toHaveBeenCalledWith({
    chatId: 'research-chat', userMessageId: 'user', messageId: 'answer', runId: 'run-1', taskKind: 'research',
  });
  expect(get(messages).find((message) => message.id === 'answer')).toMatchObject({
    content: 'Report text with [1] citation.',
    research: {
      runId: 'run-1', status: 'partial', error: 'One agent failed',
      streamedContent: 'Report text with [1] citation.',
      snapshot: {
        progress: [{ phase: 'searching', detail: 'Mock retrieval', sub_queries: ['topic'] }],
        sources: [{ title: 'Example', url: 'https://example.org/source' }],
      },
    },
  });
});

it('replaces optimistic research progress with the authoritative persisted snapshot', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'research-chat', message_id: 'answer', run_id: 'run-1', task_kind: 'research' }],
    ['status', { phase: 'searching', detail: 'Live status' }],
    ['research_snapshot', {
      snapshot: {
        progress: [{ phase: 'synthesizing', detail: 'Saved status' }],
        sources: [{ title: 'Kept URL', url: 'https://example.org/full-path' }],
        truncated: true,
      },
    }],
  ]));

  expect(get(messages).find((message) => message.id === 'answer')?.research?.snapshot).toEqual({
    progress: [{ phase: 'synthesizing', detail: 'Saved status' }],
    sources: [{ title: 'Kept URL', url: 'https://example.org/full-path' }],
    truncated: true,
  });
});

it('does not treat ordinary run IDs as durable Research ownership', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'answer', run_id: 'ordinary-run', task_kind: 'chat' }],
    ['content', { text: 'Ordinary answer' }],
  ]));
  expect(get(messages)[0]).toMatchObject({ id: 'answer', content: 'Ordinary answer' });
  expect(get(messages)[0].research).toBeUndefined();
});

it('records truncated tool calls and skipped siblings when tool_executing precedes tool_result', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'answer' }],
    ['tool_executing', { id: 'call-valid-1', name: 'read_url', arguments: '{"url":"https://example.com"}' }],
    ['tool_result', { id: 'call-valid-1', name: 'read_url', result: '{"error":"Tool call skipped"}', status: 'error' }],
    ['tool_executing', { id: 'call-trunc-2', name: 'sandbox_write_file', arguments: '{"_truncated":true}' }],
    ['tool_result', { id: 'call-trunc-2', name: 'sandbox_write_file', result: '{"error":"Tool call truncated"}', status: 'error' }],
  ]));

  expect(get(messages)[0].toolExecutions).toEqual([
    {
      id: 'call-valid-1',
      name: 'read_url',
      arguments: '{"url":"https://example.com"}',
      status: 'error',
      result: { error: 'Tool call skipped' },
    },
    {
      id: 'call-trunc-2',
      name: 'sandbox_write_file',
      arguments: '{"_truncated":true}',
      status: 'error',
      result: { error: 'Tool call truncated' },
    },
  ]);
  expect(get(messages)[0].contentBlocks).toEqual([
    { type: 'tool', executionId: 'call-valid-1' },
    { type: 'tool', executionId: 'call-trunc-2' },
  ]);
});

it('populates message.sources on non-research messages from sources SSE events', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'search-msg' }],
    ['sources', {
      sources: [
        { num: 1, title: 'Docs', url: 'https://docs.example.org/guide', domain: 'docs.example.org' },
        { num: 2, title: 'Blog', url: 'https://blog.example.org/post', domain: 'blog.example.org' },
      ],
    }],
    ['content', { text: 'Grounded answer [1][2].' }],
  ]));

  const msg = get(messages).find((m) => m.id === 'search-msg');
  expect(msg?.sources).toEqual([
    { num: 1, title: 'Docs', url: 'https://docs.example.org/guide', domain: 'docs.example.org' },
    { num: 2, title: 'Blog', url: 'https://blog.example.org/post', domain: 'blog.example.org' },
  ]);
  expect(msg?.research).toBeUndefined();
});

it('replaces content and trailing text blocks on content_replace while preserving tool blocks', async () => {
  await processSSEStream(events([
    ['chat', { chat_id: 'chat', message_id: 'search-msg' }],
    ['content', { text: 'Checking ' }],
    ['tool_executing', { id: 'search-1', name: 'web_search', arguments: '{"query":"q"}' }],
    ['tool_result', { id: 'search-1', name: 'web_search', result: '{"status":"success","results":[]}', status: 'completed' }],
    ['content', { text: 'Answer [1].\n\n## Sources\n[1] Fake - https://evil.example' }],
    ['content_replace', { text: 'Checking Answer [1].' }],
  ]));

  const msg = get(messages).find((m) => m.id === 'search-msg');
  expect(msg?.content).toBe('Checking Answer [1].');
  expect(msg?.contentBlocks).toEqual([
    { type: 'text', content: 'Checking ' },
    { type: 'tool', executionId: 'search-1' },
    { type: 'text', content: 'Answer [1].' },
  ]);
});
