import type { Component } from 'svelte';
import ChecklistWidget from './ChecklistWidget.svelte';
import ComparisonWidget from './ComparisonWidget.svelte';
import ConverterWidget from './ConverterWidget.svelte';
import EntityWidget from './EntityWidget.svelte';
import FinanceWidget from './FinanceWidget.svelte';
import PlacesWidget from './PlacesWidget.svelte';
import PollWidget from './PollWidget.svelte';
import RecipeWidget from './RecipeWidget.svelte';
import SportsWidget from './SportsWidget.svelte';
import TimelineWidget from './TimelineWidget.svelte';
import WeatherWidget from './WeatherWidget.svelte';

export type NativeWidgetComponent = Component<{ data: Record<string, unknown> }>;

/** Native Svelte built-in widgets, keyed by widget template id. */
export const NATIVE_WIDGETS: Record<string, NativeWidgetComponent> = {
  weather: WeatherWidget,
  sports: SportsWidget,
  converter: ConverterWidget,
  places: PlacesWidget,
  poll: PollWidget,
  recipe: RecipeWidget,
  entity: EntityWidget,
  comparison: ComparisonWidget,
  finance: FinanceWidget,
  timeline: TimelineWidget,
  checklist: ChecklistWidget,
};
