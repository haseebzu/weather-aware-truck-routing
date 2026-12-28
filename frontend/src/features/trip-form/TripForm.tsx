import { useId, useState } from 'react';
import { flushSync } from 'react-dom';
import type { Place, TripRequest } from '../../api/types';
import { PlaceInput } from './PlaceInput';
import { EXAMPLE_TRIP, INTERVALS, MAX_LOAD_LB, nextFullHour, validate } from './trip';
import type { FormErrors, FormValues } from './trip';

interface Props {
  ref: React.Ref<HTMLFormElement>;
  isHidden: boolean;
  isLoading: boolean;
  /** Messages from the server, by field. */
  serverErrors: Record<string, string>;
  onSubmit: (trip: TripRequest) => void;
}

export function TripForm({ ref, isHidden, isLoading, serverErrors, onSubmit }: Props) {
  const id = useId();
  const [values, setValues] = useState<FormValues>(() => ({
    originText: '',
    origin: null,
    destinationText: '',
    destination: null,
    departure: nextFullHour(),
    load: '',
    interval: 25,
  }));
  const [formErrors, setFormErrors] = useState<FormErrors>({});
  const errors: FormErrors = { ...toFormErrors(serverErrors), ...formErrors };

  function update(changes: Partial<FormValues>) {
    setValues((current) => ({ ...current, ...changes }));
    // A field's error, including one from the server, goes away once the field changes.
    const cleared = Object.fromEntries(Object.keys(changes).map((field) => [field, undefined]));
    setFormErrors((current) => ({ ...current, ...cleared }));
  }

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const { trip, errors: found } = validate(values);
    flushSync(() => setFormErrors(found)); // so the invalid fields are marked before the search
    if (trip) onSubmit(trip);
    else form.querySelector<HTMLElement>('[aria-invalid="true"]')?.focus();
  }

  return (
    <form ref={ref} className="trip-form" onSubmit={submit} hidden={isHidden} noValidate>
      <PlaceInput
        label="Origin"
        text={values.originText}
        error={errors.origin}
        onChange={(originText: string, origin: Place | null) => update({ originText, origin })}
      />
      <PlaceInput
        label="Destination"
        text={values.destinationText}
        error={errors.destination}
        onChange={(destinationText: string, destination: Place | null) =>
          update({ destinationText, destination })
        }
      />
      <div className="field">
        <label htmlFor={`${id}-departure`}>Departure</label>
        <input
          id={`${id}-departure`}
          type="datetime-local"
          value={values.departure}
          aria-invalid={Boolean(errors.departure)}
          aria-describedby={`${id}-departure-hint`}
          onChange={(event) => update({ departure: event.target.value })}
        />
        <p id={`${id}-departure-hint`} className={errors.departure ? 'field-error' : 'hint'}>
          {errors.departure ?? 'Local time at the origin'}
        </p>
      </div>
      <div className="field">
        <label htmlFor={`${id}-load`}>Load weight (lb)</label>
        <input
          id={`${id}-load`}
          type="number"
          inputMode="numeric"
          min={0}
          max={MAX_LOAD_LB}
          placeholder="42000"
          value={values.load}
          aria-invalid={Boolean(errors.load)}
          aria-describedby={`${id}-load-hint`}
          onChange={(event) => update({ load: event.target.value })}
        />
        <p id={`${id}-load-hint`} className={errors.load ? 'field-error' : 'hint'}>
          {errors.load ?? 'Cargo only'}
        </p>
      </div>
      <fieldset className="field interval">
        <legend>Check weather every</legend>
        <div>
          {INTERVALS.map((miles) => (
            <label key={miles}>
              <input
                type="radio"
                name={`${id}-interval`}
                checked={values.interval === miles}
                onChange={() => update({ interval: miles })}
              />
              <span>{miles} mi</span>
            </label>
          ))}
        </div>
      </fieldset>
      <button type="submit" className="primary" disabled={isLoading}>
        {isLoading ? 'Comparing routes…' : 'Compare routes'}
      </button>
      <button type="button" className="link" onClick={() => update(EXAMPLE_TRIP)}>
        Fill in an example: Denver to Chicago
      </button>
    </form>
  );
}

/** Server field names include nested ones, such as "origin.lat". */
function toFormErrors(fields: Record<string, string>): FormErrors {
  const find = (name: string) =>
    Object.entries(fields).find(([key]) => key.split('.')[0] === name)?.[1];
  return {
    origin: find('origin'),
    destination: find('destination'),
    departure: find('departure_local'),
    load: find('load_lb'),
  };
}
