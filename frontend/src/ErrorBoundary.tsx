import { Component } from 'react';
import type { ReactNode } from 'react';

interface Props {
  fallback: ReactNode;
  children: ReactNode;
}

/** Shows the fallback if anything inside crashes. Without one, React removes the whole page. */
export class ErrorBoundary extends Component<Props, { hasFailed: boolean }> {
  state = { hasFailed: false };

  static getDerivedStateFromError() {
    return { hasFailed: true };
  }

  render() {
    return this.state.hasFailed ? this.props.fallback : this.props.children;
  }
}

export function AppError() {
  return (
    <div className="app-error" role="alert">
      <h1>Something went wrong</h1>
      <p>The page could not show this trip. Reload it to start again.</p>
      <button type="button" className="secondary" onClick={() => window.location.reload()}>
        Reload the page
      </button>
    </div>
  );
}
