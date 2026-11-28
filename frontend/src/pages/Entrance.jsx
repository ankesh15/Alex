import React from 'react';
import { ArrowLeft, ArrowRight, BookOpen, FileStack, Search, Telescope } from 'lucide-react';
import { Brand, Button } from '../components/ui';
import { follow } from '../state/routes';

export function RouteLink({ to, navigate, ...props }) {
  return <a href={to} onClick={follow(navigate, to)} {...props} />;
}

export function EntranceHeader({ navigate, action }) {
  return <header className="entrance-header">
    <RouteLink to="/" navigate={navigate} aria-label="ALEX home"><Brand /></RouteLink>
    {action}
  </header>;
}

export function ResearchArtwork() {
  return <div className="research-art" aria-hidden="true">
    <div className="art-orbit art-orbit--outer" /><div className="art-orbit art-orbit--middle" />
    <div className="art-orbit art-orbit--inner" /><div className="art-vertical" /><div className="art-horizontal" />
    <span className="art-node art-node--one"><FileStack /></span>
    <span className="art-node art-node--two"><Search /></span>
    <span className="art-node art-node--three"><BookOpen /></span>
    <span className="art-center"><Brand name={false} size="hero" /></span>
  </div>;
}

export function Landing({ navigate, signedIn }) {
  const destination = signedIn ? '/app' : '/register';
  return <div className="entrance">
    <EntranceHeader navigate={navigate} action={<nav className="flex items-center gap-2" aria-label="Account">
      {!signedIn && <Button asChild variant="ghost"><RouteLink to="/login" navigate={navigate}>Sign in</RouteLink></Button>}
      <Button asChild><RouteLink to={destination} navigate={navigate}>{signedIn ? 'Open workspace' : 'Get started'}<ArrowRight size={15} /></RouteLink></Button>
    </nav>} />
    <main id="main-content" className="landing-main">
      <section className="landing-hero">
        <div className="landing-copy">
          <h1>Good questions.<br /><em>Better research.</em></h1>
          <p>Bring your documents, questions, and evidence together. ALEX helps you explore a topic, trace an answer to its source, and turn your findings into a report.</p>
          <Button asChild size="lg"><RouteLink to={destination} navigate={navigate}>{signedIn ? 'Open workspace' : 'Create an account'}<ArrowRight size={18} /></RouteLink></Button>
        </div>
        <ResearchArtwork />
      </section>
      <section className="landing-features" aria-label="What you can do with ALEX">
        {[
          [BookOpen, 'Read with context', 'Ask questions across your documents and open citations beside the answer.'],
          [Telescope, 'Investigate a question', 'Follow the stages of Deep Research, from planning to checking evidence.'],
          [FileStack, 'Keep findings together', 'Group chats, documents, and notes in workspaces. Export research as Markdown or PDF.'],
        ].map(([Icon, title, description]) => <article key={title}>
          <span className="page-mark"><Icon size={19} aria-hidden="true" /></span>
          <h2>{title}</h2><p>{description}</p>
        </article>)}
      </section>
    </main>
    <footer className="entrance-footer"><Brand /><span>AI research workspace</span></footer>
  </div>;
}

export function NotFound({ navigate, signedIn }) {
  const destination = signedIn ? '/app' : '/';
  return <div className="entrance">
    <EntranceHeader navigate={navigate} />
    <main className="route-state" id="main-content">
      <h1>Page not found</h1>
      <p>Check the address or return to {signedIn ? 'your workspace' : 'the home page'}.</p>
      <Button asChild><RouteLink to={destination} navigate={navigate}><ArrowLeft size={16} />{signedIn ? 'Back to workspace' : 'Back to home'}</RouteLink></Button>
    </main>
  </div>;
}
