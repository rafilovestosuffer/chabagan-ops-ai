"use client";
// One card that cannot render (an unexpected or missing field in the incident) must not blank the whole console:
// this boundary shows which card failed and why, and the other cards keep working.

import { Component, type ReactNode } from "react";

type Props = { name: string; children: ReactNode };
type State = { error: string | null };

export class CardBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: unknown): State {
    return { error: error instanceof Error ? error.message : String(error) };
  }

  componentDidCatch(error: unknown) {
    console.error(`card "${this.props.name}" failed to render:`, error);
  }

  render() {
    if (this.state.error) {
      return (
        <section className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
          The {this.props.name} card could not be shown for this incident: {this.state.error}. The other cards are unaffected.
        </section>
      );
    }
    return this.props.children;
  }
}
