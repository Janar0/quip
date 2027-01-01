import type { Component } from 'svelte';
import ConverterWidget from './ConverterWidget.svelte';
import PlacesWidget from './PlacesWidget.svelte';
import PollWidget from './PollWidget.svelte';
import RecipeWidget from './RecipeWidget.svelte';
import SportsWidget from './SportsWidget.svelte';
import WeatherWidget from './WeatherWidget.svelte';

export type NativeWidgetComponent = Component<{ data: Record<string, unknown> }>;

/** Native Svelte built-in widgets, keyed by widget template id (Task 6 adds 5 more). */
export const NATIVE_WIDGETS: Record<string, NativeWidgetComponent> = {
  weather: WeatherWidget,
  sports: SportsWidget,
  converter: ConverterWidget,
  places: PlacesWidget,
  poll: PollWidget,
  recipe: RecipeWidget,
};
