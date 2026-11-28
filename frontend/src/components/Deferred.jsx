import React, { Suspense } from 'react';
import { Button, Loading } from './ui';

class ViewBoundary extends React.Component {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    if (this.state.failed) return <div className="route-state" role="alert">
      <p>This view could not load.</p>
      <Button variant="outline" onClick={() => window.location.reload()}>Reload ALEX</Button>
    </div>;
    return this.props.children;
  }
}

export default function Deferred({ children, label }) {
  return <ViewBoundary><Suspense fallback={<Loading>{label}</Loading>}>{children}</Suspense></ViewBoundary>;
}
