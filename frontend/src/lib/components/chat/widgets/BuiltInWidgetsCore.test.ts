import { cleanup, fireEvent, render } from '@testing-library/svelte';
import { locale } from 'svelte-i18n';
import { afterEach, describe, expect, it } from 'vitest';
import WidgetCard from '../WidgetCard.svelte';

afterEach(() => {
  locale.set('en');
  cleanup();
});

describe('Built-in core native widgets', () => {
  it('renders weather natively with no iframe, current stats, and 5 forecast days', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'weather',
        data: {
          city: 'Moscow',
          temp: 18,
          feels_like: 16,
          humidity: 62,
          wind_speed: 4.5,
          wind_dir: 'NW',
          pressure: 752,
          condition: 'Partly cloudy',
          icon_emoji: '⛅',
          forecast: [
            { day: 'Mon', temp_max: 20, temp_min: 11, condition: 'Clear sky', icon_emoji: '☀️' },
            { day: 'Tue', temp_max: 19, temp_min: 10, condition: 'Mainly clear', icon_emoji: '🌤️' },
            { day: 'Wed', temp_max: 17, temp_min: 9, condition: 'Overcast', icon_emoji: '☁️' },
            { day: 'Thu', temp_max: 16, temp_min: 8, condition: 'Slight rain', icon_emoji: '🌦️' },
            { day: 'Fri', temp_max: 21, temp_min: 12, condition: 'Clear sky', icon_emoji: '☀️' },
          ],
          has_forecast: true,
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Moscow')).toBeTruthy();
    expect(container.textContent).toContain('18°C');
    expect(container.textContent).toContain('16°');
    expect(container.textContent).toContain('62%');
    expect(container.textContent).toContain('4.5 m/s NW');
    expect(container.textContent).toContain('752 mmHg');
    expect(container.textContent).toContain('Partly cloudy');
    expect(container.querySelectorAll('.ww-day')).toHaveLength(5);
    for (const day of ['Mon', 'Tue', 'Wed', 'Thu', 'Fri']) {
      expect(getByText(day)).toBeTruthy();
    }
  });

  it('localizes weather widget labels, units, weekdays, and WMO conditions in Russian', () => {
    locale.set('ru');
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'weather',
        data: {
          city: 'Москва',
          temp: 0,
          feels_like: -5,
          humidity: 85,
          wind_speed: 4.2,
          wind_dir: 'NW',
          pressure: 748,
          condition: 'Partly cloudy',
          icon_emoji: '⛅',
          forecast: [
            { day: 'Mon', temp_max: 2, temp_min: -3, condition: 'Overcast', icon_emoji: '☁️' },
            { day: 'Tue', temp_max: 1, temp_min: -4, condition: 'Slight snow', icon_emoji: '🌨️' },
          ],
          has_forecast: true,
        },
      },
    });

    expect(getByText('Москва')).toBeTruthy();
    expect(getByText('Переменная облачность')).toBeTruthy();
    expect(getByText('Ощущается')).toBeTruthy();
    expect(getByText('Влажность')).toBeTruthy();
    expect(getByText('Ветер')).toBeTruthy();
    expect(getByText('Давление')).toBeTruthy();
    expect(container.textContent).toContain('4.2 м/с СЗ');
    expect(container.textContent).toContain('748 мм рт. ст.');
    expect(getByText('Пн')).toBeTruthy();
    expect(getByText('Вт')).toBeTruthy();
  });

  it('renders sports natively with a single events section (2 events) and single standings table (3 teams)', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'sports',
        data: {
          type: 'match',
          league: 'Premier League',
          status: 'FT',
          home: { name: 'Arsenal', score: 2, logo_letter: 'A' },
          away: { name: 'Chelsea', score: 1, logo_letter: 'C' },
          events: ["⚽ 23' Saka", "⚽ 81' Palmer"],
          teams: [
            { pos: 1, name: 'Arsenal', played: 30, won: 22, drawn: 5, lost: 3, gd: '+42', points: 71 },
            { pos: 2, name: 'Liverpool', played: 30, won: 21, drawn: 6, lost: 3, gd: '+38', points: 69 },
            { pos: 3, name: 'Chelsea', played: 30, won: 17, drawn: 7, lost: 6, gd: '+20', points: 58 },
          ],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Premier League')).toBeTruthy();
    expect(getByText('FT')).toBeTruthy();

    const eventSections = container.querySelectorAll('.ws-events');
    expect(eventSections).toHaveLength(1);
    const eventItems = eventSections[0].querySelectorAll('.ws-event');
    expect(eventItems).toHaveLength(2);
    expect(eventItems[0].textContent).toContain("Saka");
    expect(eventItems[1].textContent).toContain("Palmer");

    const tables = container.querySelectorAll('table');
    expect(tables).toHaveLength(1);
    const rows = tables[0].querySelectorAll('tbody tr');
    expect(rows).toHaveLength(3);
    expect(rows[0].textContent).toContain('Arsenal');
    expect(rows[1].textContent).toContain('Liverpool');
    expect(rows[2].textContent).toContain('Chelsea');
  });

  it('renders converter natively with 100 km → 62.14 mi and formula', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'converter',
        data: {
          from_value: 100,
          from_unit: 'km',
          from_label: 'Kilometers',
          to_value: 62.14,
          to_unit: 'mi',
          to_label: 'Miles',
          formula: '1 km = 0.6214 mi',
          category: 'distance',
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('100')).toBeTruthy();
    expect(getByText('km')).toBeTruthy();
    expect(getByText('Kilometers')).toBeTruthy();
    expect(getByText('62.14')).toBeTruthy();
    expect(getByText('mi')).toBeTruthy();
    expect(getByText('Miles')).toBeTruthy();
    expect(getByText('1 km = 0.6214 mi')).toBeTruthy();
    expect(getByText('distance')).toBeTruthy();
  });

  it('renders places natively with safe Website & OpenStreetMap links including lat=0, lon=0', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'places',
        data: {
          name: 'Null Island Buoy',
          address: 'Gulf of Guinea',
          lat: 0,
          lon: 0,
          category: 'landmark',
          rating: 4.5,
          description: 'Where the equator meets the prime meridian.',
          hours: '24/7',
          phone: '+0 000 000-00-00',
          website: 'https://example.org/null-island',
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Null Island Buoy')).toBeTruthy();
    expect(container.textContent).toContain('Gulf of Guinea');
    expect(container.textContent).toContain('4.5');

    const links = Array.from(container.querySelectorAll('a'));
    expect(links).toHaveLength(2);
    const websiteLink = links.find((a) => a.getAttribute('href') === 'https://example.org/null-island');
    expect(websiteLink).toBeTruthy();
    expect(websiteLink?.getAttribute('target')).toBe('_blank');
    expect(websiteLink?.getAttribute('rel')).toBe('noopener noreferrer');

    const mapLink = links.find((a) => a.getAttribute('href')?.includes('openstreetmap.org'));
    expect(mapLink).toBeTruthy();
    expect(mapLink?.getAttribute('href')).toContain('mlat=0');
    expect(mapLink?.getAttribute('href')).toContain('mlon=0');
    expect(mapLink?.getAttribute('href')).toContain('#map=16/0/0');
    expect(mapLink?.getAttribute('target')).toBe('_blank');
    expect(mapLink?.getAttribute('rel')).toBe('noopener noreferrer');
  });

  it('drops javascript: website URLs in places via safeWidgetUrl', () => {
    const { container, getByText } = render(WidgetCard, {
      props: {
        templateName: 'places',
        data: {
          name: 'Unsafe Place',
          address: '123 Main St',
          website: 'javascript:alert(1)',
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Unsafe Place')).toBeTruthy();
    expect(container.querySelectorAll('a')).toHaveLength(0);
    expect(container.innerHTML).not.toContain('javascript:');
  });

  it('renders poll natively and updates local vote counts and percentages interactively', async () => {
    const { container, getByText, getAllByRole } = render(WidgetCard, {
      props: {
        templateName: 'poll',
        data: {
          question: 'Which framework do you prefer?',
          options: [
            { label: 'Svelte', description: 'Compiled reactivity', votes: 3, percent: 75 },
            { label: 'React', description: 'UI library', votes: 1, percent: 25 },
          ],
          total_votes: 4,
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Which framework do you prefer?')).toBeTruthy();
    expect(container.textContent).toContain('75%');
    expect(container.textContent).toContain('25%');
    expect(container.textContent).toContain('4 total votes');

    const buttons = getAllByRole('button');
    expect(buttons).toHaveLength(2);

    await fireEvent.click(buttons[1]); // Vote for React: 1 -> 2, total 4 -> 5 (60% / 40%)
    expect(buttons[1].getAttribute('aria-pressed')).toBe('true');
    expect(buttons[0].textContent).toContain('60%');
    expect(buttons[0].textContent).toContain('3 votes');
    expect(buttons[1].textContent).toContain('40%');
    expect(buttons[1].textContent).toContain('2 votes');
    expect(container.textContent).toContain('5 total votes');

    await fireEvent.click(buttons[0]); // Switch vote to Svelte: 4 / 1 of 5 (80% / 20%)
    expect(buttons[0].getAttribute('aria-pressed')).toBe('true');
    expect(buttons[1].getAttribute('aria-pressed')).toBe('false');
    expect(buttons[0].textContent).toContain('80%');
    expect(buttons[1].textContent).toContain('20%');
    expect(container.textContent).toContain('5 total votes');
  });

  it('renders recipe natively, filters unsafe hero URLs, scales numeric ingredients, and toggles steps', async () => {
    const { container, getByText, getByRole } = render(WidgetCard, {
      props: {
        templateName: 'recipe',
        data: {
          title: 'Lemon Chicken',
          description: 'Bright weeknight skillet.',
          servings: 4,
          prep_time: '15 min',
          cook_time: '30 min',
          images: ['/api/images/dish.png', 'javascript:alert(1)'],
          ingredients: [
            { amount: '400', unit: 'g', name: 'chicken breast' },
            { amount: 'pinch', unit: '', name: 'salt' },
          ],
          steps: ['Season the chicken.', 'Sear until golden.'],
          notes: 'Serve with steamed rice.',
          tags: ['dinner', 'healthy'],
        },
      },
    });

    expect(container.querySelector('iframe')).toBeNull();
    expect(getByText('Lemon Chicken')).toBeTruthy();

    const imgs = container.querySelectorAll('img');
    expect(imgs).toHaveLength(1);
    expect(imgs[0].getAttribute('src')).toBe('/api/images/dish.png');
    expect(container.innerHTML).not.toContain('javascript:');

    expect(container.textContent).toContain('400 g');
    expect(container.textContent).toContain('pinch');

    const incBtn = getByRole('button', { name: /increase/i });
    await fireEvent.click(incBtn);

    expect(container.textContent).toContain('5');
    expect(container.textContent).toContain('500 g');
    expect(container.textContent).toContain('pinch');

    const firstStep = getByRole('button', { name: /Season the chicken/i });
    expect(firstStep.getAttribute('aria-pressed')).toBe('false');
    await fireEvent.click(firstStep);
    expect(firstStep.getAttribute('aria-pressed')).toBe('true');
    expect(firstStep.classList.contains('wr-step-done')).toBe(true);

    await fireEvent.click(firstStep);
    expect(firstStep.getAttribute('aria-pressed')).toBe('false');
    expect(firstStep.classList.contains('wr-step-done')).toBe(false);
  });
});
