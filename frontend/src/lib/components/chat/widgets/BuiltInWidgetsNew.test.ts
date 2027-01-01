import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { afterEach, describe, expect, it } from 'vitest';
import WidgetCard from '../WidgetCard.svelte';

afterEach(() => {
  cleanup();
});

function assertNoNaNCoords(svg: SVGSVGElement | null) {
  expect(svg).toBeTruthy();
  const shape = svg?.querySelector('polyline, path');
  expect(shape).toBeTruthy();
  const coords =
    shape?.tagName.toLowerCase() === 'polyline'
      ? shape.getAttribute('points')
      : shape?.getAttribute('d');
  expect(coords).toBeTruthy();
  expect(coords).not.toContain('NaN');
  expect(coords).not.toContain('Infinity');
}

describe('Built-in new native widgets', () => {
  it('renders entity natively with hero image, facts, safe external links, and drops javascript: links', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'entity',
        data: {
          title: 'Python',
          subtitle: 'Programming language',
          category: 'Technology',
          image: 'https://example.org/python.png',
          description: 'General-purpose language focused on readability.',
          facts: [
            { label: 'Creator', value: 'Guido van Rossum' },
            { label: 'First appeared', value: '1991' },
          ],
          links: [
            { label: 'Official Site', url: 'https://www.python.org/' },
            { label: 'Bad Link', url: 'javascript:alert(1)' },
          ],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Python')).toBeTruthy();
    expect(getByText('Programming language')).toBeTruthy();
    expect(getByText('Technology')).toBeTruthy();
    expect(getByText('General-purpose language focused on readability.')).toBeTruthy();
    expect(getByText('Creator')).toBeTruthy();
    expect(getByText('Guido van Rossum')).toBeTruthy();
    expect(getByText('1991')).toBeTruthy();

    const img = container.querySelector('img');
    expect(img).toBeTruthy();
    expect(img?.getAttribute('src')).toBe('https://example.org/python.png');

    const links = Array.from(container.querySelectorAll('a'));
    expect(links).toHaveLength(1);
    expect(links[0].getAttribute('href')).toBe('https://www.python.org/');
    expect(links[0].getAttribute('target')).toBe('_blank');
    expect(links[0].getAttribute('rel')).toBe('noopener noreferrer');
    expect(container.innerHTML).not.toContain('javascript:');
  });

  it('allows /api/images/ hero paths in entity and rejects unsafe image URLs', () => {
    const { container } = render(WidgetCard, {
      props: {
        templateName: 'entity',
        data: {
          title: 'Generated Card',
          image: '/api/images/hero-123.png',
        },
      },
    });
    expect(container.querySelector('img')?.getAttribute('src')).toBe('/api/images/hero-123.png');

    cleanup();

    const unsafe = render(WidgetCard, {
      props: {
        templateName: 'entity',
        data: {
          title: 'Unsafe Image',
          image: 'javascript:alert(1)',
        },
      },
    });
    expect(unsafe.container.querySelector('img')).toBeNull();
    expect(unsafe.container.innerHTML).not.toContain('javascript:');
  });

  it('renders comparison natively with 3 items, prices/scores, pros, cons, specs, and verdict banner', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'comparison',
        data: {
          title: 'Laptop Comparison',
          subtitle: 'Top 3 ultrabooks',
          items: [
            {
              name: 'Air 13',
              badge: 'Best Value',
              price: '$999',
              score: '9.2/10',
              pros: ['Silent fanless design', 'Great battery'],
              cons: ['Only two ports'],
              specs: [{ label: 'Weight', value: '1.24 kg' }],
            },
            {
              name: 'Pro 14',
              badge: 'Most Powerful',
              price: '$1,599',
              score: '9.6/10',
              pros: ['Bright XDR display'],
              cons: ['Higher price'],
              specs: [{ label: 'Weight', value: '1.55 kg' }],
            },
            {
              name: 'Think X1',
              price: '$1,399',
              score: '8.9/10',
              pros: ['Best keyboard'],
              cons: ['Average speakers'],
              specs: [{ label: 'Weight', value: '1.12 kg' }],
            },
          ],
          verdict: 'Choose Air 13 for everyday portability.',
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Laptop Comparison')).toBeTruthy();
    expect(getByText('Top 3 ultrabooks')).toBeTruthy();
    expect(getByText('Air 13')).toBeTruthy();
    expect(getByText('Pro 14')).toBeTruthy();
    expect(getByText('Think X1')).toBeTruthy();
    expect(getByText('Best Value')).toBeTruthy();
    expect(getByText('$999')).toBeTruthy();
    expect(getByText('9.6/10')).toBeTruthy();
    expect(getByText('Silent fanless design')).toBeTruthy();
    expect(getByText('Only two ports')).toBeTruthy();
    expect(getByText('1.24 kg')).toBeTruthy();
    expect(getByText('Choose Air 13 for everyday portability.')).toBeTruthy();
  });

  it('renders finance natively with sparkline for multi-point, flat-line, and single-point series without NaN', () => {
    const up = render(WidgetCard, {
      props: {
        templateName: 'finance',
        data: {
          symbol: 'AAPL',
          name: 'Apple Inc.',
          price: 215.4,
          currency: 'USD',
          change: '+3.20',
          change_percent: '+1.51%',
          direction: 'up',
          period: '1D',
          series: [210.1, 211.2, 213.5, 215.4],
          metrics: [
            { label: 'Market Cap', value: '3.2T' },
            { label: 'P/E', value: '31.4' },
          ],
          updated_at: '2027-01-01 12:00 UTC',
        },
      },
    });

    expect(up.container.querySelector('iframe')).toBeNull();
    expect(up.getByText('AAPL')).toBeTruthy();
    expect(up.getByText('Apple Inc.')).toBeTruthy();
    expect(up.container.textContent).toContain('215.4');
    expect(up.container.textContent).toContain('USD');
    expect(up.container.textContent).toContain('+3.20');
    expect(up.container.textContent).toContain('+1.51%');
    expect(up.getByText('Market Cap')).toBeTruthy();
    expect(up.getByText('3.2T')).toBeTruthy();
    expect(up.container.querySelector('[data-direction="up"]')).toBeTruthy();
    const upSvg = up.container.querySelector('svg');
    expect(upSvg?.getAttribute('role')).toBe('img');
    expect(upSvg?.getAttribute('aria-label')).toBe('Price trend sparkline');
    expect(upSvg?.getAttribute('aria-hidden')).toBeNull();
    expect(up.container.querySelector('.wf-chart')?.getAttribute('aria-label')).toBeNull();
    assertNoNaNCoords(upSvg);
    cleanup();

    const down = render(WidgetCard, {
      props: {
        templateName: 'finance',
        data: {
          symbol: 'TSLA',
          price: 180.0,
          currency: 'USD',
          change: '-4.50',
          change_percent: '-2.44%',
          direction: 'down',
          series: [100, 100, 100],
        },
      },
    });
    expect(down.container.querySelector('[data-direction="down"]')).toBeTruthy();
    assertNoNaNCoords(down.container.querySelector('svg'));
    cleanup();

    const single = render(WidgetCard, {
      props: {
        templateName: 'finance',
        data: {
          symbol: 'BTC',
          price: 95000,
          currency: 'USD',
          direction: 'flat',
          series: [100],
        },
      },
    });
    expect(single.container.querySelector('[data-direction="flat"]')).toBeTruthy();
    assertNoNaNCoords(single.container.querySelector('svg'));
    cleanup();

    const bad = render(WidgetCard, {
      props: {
        templateName: 'finance',
        data: {
          symbol: 'EMPTY',
          price: 10,
          series: ['bad', null, Number.NaN],
        },
      },
    });
    expect(bad.container.querySelector('svg polyline, svg path')).toBeNull();
  });

  it('renders timeline natively with done, active, and upcoming status markers and dates', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'timeline',
        data: {
          title: 'Launch Roadmap',
          subtitle: 'Key 2027 milestones',
          events: [
            { date: 'Q1 2027', title: 'Spec', description: 'Finalize design', status: 'done' },
            { date: 'Q2 2027', title: 'Build', description: 'Core widgets', status: 'active' },
            { date: 'Q3 2027', title: 'Ship', description: 'Public launch', status: 'upcoming' },
          ],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Launch Roadmap')).toBeTruthy();
    expect(getByText('Key 2027 milestones')).toBeTruthy();
    expect(getByText('Q1 2027')).toBeTruthy();
    expect(getByText('Spec')).toBeTruthy();
    expect(getByText('Finalize design')).toBeTruthy();
    expect(getByText('Q2 2027')).toBeTruthy();
    expect(getByText('Build')).toBeTruthy();
    expect(getByText('Q3 2027')).toBeTruthy();
    expect(getByText('Ship')).toBeTruthy();

    expect(container.querySelector('[data-status="done"]')).toBeTruthy();
    expect(container.querySelector('[data-status="active"]')).toBeTruthy();
    expect(container.querySelector('[data-status="upcoming"]')).toBeTruthy();
  });

  it('renders checklist natively with progress 1/3, priority badges, and interactive toggle to 2/3', async () => {
    const { container, getByText, getByRole } = render(WidgetCard, {
      props: {
        templateName: 'checklist',
        data: {
          title: 'Release Checklist',
          description: 'Final steps before release',
          items: [
            { id: 'tests', label: 'Run tests', detail: 'All suites green', checked: true, priority: 'high' },
            { id: 'docs', label: 'Update docs', detail: 'Changelog notes', checked: false, priority: 'medium' },
            { id: 'tag', label: 'Tag release', checked: false, priority: 'low' },
          ],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Release Checklist')).toBeTruthy();
    expect(getByText('Final steps before release')).toBeTruthy();
    expect(container.textContent).toContain('1/3');
    expect(getByText('high')).toBeTruthy();
    expect(getByText('medium')).toBeTruthy();
    expect(getByText('low')).toBeTruthy();

    const docsItem = getByRole('checkbox', { name: /Update docs/i });
    expect(docsItem.getAttribute('aria-checked')).toBe('false');

    await fireEvent.click(docsItem);

    expect(docsItem.getAttribute('aria-checked')).toBe('true');
    expect(container.textContent).toContain('2/3');

    await fireEvent.click(docsItem);
    expect(docsItem.getAttribute('aria-checked')).toBe('false');
    expect(container.textContent).toContain('1/3');
  });

  it('renders and toggles checklist cleanly when LLM emits duplicate item ids', async () => {
    const { container, getByRole } = render(WidgetCard, {
      props: {
        templateName: 'checklist',
        data: {
          title: 'Duplicate IDs',
          items: [
            { id: '1', label: 'First item', checked: false },
            { id: '1', label: 'Second item', checked: false },
          ],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(container.textContent).toContain('0/2');

    const second = getByRole('checkbox', { name: /Second item/i });
    await fireEvent.click(second);
    expect(second.getAttribute('aria-checked')).toBe('true');
    expect(container.textContent).toContain('1/2');
    expect(getByRole('checkbox', { name: /First item/i }).getAttribute('aria-checked')).toBe('false');
  });
});
