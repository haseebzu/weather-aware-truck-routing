import { useQuery } from '@tanstack/react-query';
import { useEffect, useId, useState } from 'react';
import { searchPlaces } from '../../api/client';
import type { Place } from '../../api/types';
import { WAKING_MESSAGE, useIsSlow } from '../../useIsSlow';

const MIN_QUERY_LENGTH = 2;
const TYPING_PAUSE_MS = 250;

interface Props {
  label: string;
  text: string;
  error?: string;
  /** Called while typing with no place, and with a place when a suggestion is chosen. */
  onChange: (text: string, place: Place | null) => void;
}

/** A text box with address suggestions, following the ARIA combobox pattern. */
export function PlaceInput({ label, text, error, onChange }: Props) {
  const id = useId();
  const [isOpen, setIsOpen] = useState(false);
  const [chosenIndex, setActiveIndex] = useState(0);

  const query = useDebounced(text.trim());
  const search = useQuery({
    queryKey: ['places', query.toLowerCase()],
    queryFn: ({ signal }) => searchPlaces(query, signal),
    enabled: isOpen && query.length >= MIN_QUERY_LENGTH,
    staleTime: Infinity,
    retry: false,
  });
  const isSlow = useIsSlow(search.isFetching);
  const places = search.data ?? [];
  // Fresh suggestions can be fewer than the ones just moved through.
  const activeIndex = Math.min(chosenIndex, places.length - 1);
  const isListVisible = isOpen && places.length > 0;

  function choose(place: Place) {
    onChange(place.label, place);
    setIsOpen(false);
  }

  function handleKeyDown(event: React.KeyboardEvent) {
    if (event.key === 'Escape') setIsOpen(false);
    if (!isListVisible) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const change = event.key === 'ArrowDown' ? 1 : -1;
      setActiveIndex((activeIndex + change + places.length) % places.length);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      choose(places[activeIndex]);
    }
  }

  let status = '';
  if (isOpen && query.length >= MIN_QUERY_LENGTH) {
    if (search.isError) status = search.error.message;
    else if (search.isFetching) status = isSlow ? WAKING_MESSAGE : 'Searching…';
    else if (search.isSuccess && places.length === 0) status = 'No US places match.';
  }

  return (
    <div className="field place">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        role="combobox"
        aria-expanded={isListVisible}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={isListVisible ? `${id}-${activeIndex}` : undefined}
        aria-invalid={Boolean(error)}
        aria-describedby={`${id}-status`}
        autoComplete="off"
        placeholder="City or address"
        value={text}
        onChange={(event) => {
          onChange(event.target.value, null);
          setActiveIndex(0);
          setIsOpen(true);
        }}
        onKeyDown={handleKeyDown}
        onBlur={() => setIsOpen(false)}
      />
      <ul
        id={`${id}-list`}
        role="listbox"
        aria-label={`${label} suggestions`}
        hidden={!isListVisible}
      >
        {places.map((place, index) => (
          <li
            key={place.label}
            id={`${id}-${index}`}
            role="option"
            aria-selected={index === activeIndex}
            // Keeps focus in the text box, so blur does not close the list before the click.
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => choose(place)}
          >
            {place.label}
          </li>
        ))}
      </ul>
      <p id={`${id}-status`} className={error ? 'field-error' : 'hint'} role="status">
        {error ?? status}
      </p>
    </div>
  );
}

/** Return the value once it has stopped changing. */
function useDebounced(value: string): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), TYPING_PAUSE_MS);
    return () => clearTimeout(timer);
  }, [value]);
  return settled;
}
