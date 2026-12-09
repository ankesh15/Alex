import React from 'react';
import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, BookOpen, FileStack, FileText, Search, Telescope } from 'lucide-react';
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

function ResearchPreview() {
  return <figure className="landing-preview" aria-labelledby="sample-label">
    <figcaption className="landing-preview-bar">
      <span className="landing-preview-mode"><BookOpen size={16} aria-hidden="true" />Document Research</span>
      <span id="sample-label">Sample research</span>
    </figcaption>
    <div className="landing-preview-body">
      <div className="landing-preview-exchange">
        <p className="landing-label">Question</p>
        <p className="landing-preview-question">What changed after the wetland restoration?</p>
        <div className="landing-preview-answer">
          <p className="landing-label">Answer</p>
          <p>Median nitrate fell from <strong>4.8 to 2.9 mg/L</strong> at the restored site over two years. The upstream site showed little change. <sup><a className="landing-citation" href="#sample-source" aria-label="Read sample source 1">1</a></sup></p>
        </div>
      </div>
      <aside className="landing-preview-source" id="sample-source" aria-label="Sample source 1" tabIndex={-1}>
        <p className="landing-label">Source</p>
        <div className="landing-preview-file">
          <span className="landing-source-number" aria-hidden="true">1</span>
          <div><p>Willow Creek Monitoring Report.pdf</p><p>Page 12</p></div>
        </div>
        <blockquote>“At the restored reach, median nitrate fell from <mark>4.8 to 2.9 mg/L</mark> between spring 2022 and spring 2024. The upstream comparison site showed little change.”</blockquote>
      </aside>
    </div>
  </figure>;
}

const workflowSteps = [
  [FileText, 'Upload your sources', 'Add PDFs, Word documents (.docx), or text files to your workspace.'],
  [Search, 'Ask and verify', 'Ask a question across your documents, then open a citation to read the passage behind the answer.'],
  [Telescope, 'Investigate and report', 'Use Deep Research to investigate further, then export a cited report as Markdown or PDF.'],
];

export function Landing({ navigate, signedIn }) {
  const destination = signedIn ? '/app' : '/register';
  const action = signedIn ? 'Open workspace' : 'Create an account';
  return <div className="entrance landing" id="top">
    <a href="#main-content" className="skip-link">Skip to content</a>
    <EntranceHeader navigate={navigate} action={<nav className="landing-account" aria-label="Account">
      {!signedIn && <Button asChild variant="ghost"><RouteLink to="/login" navigate={navigate}>Sign in</RouteLink></Button>}
      <Button asChild><RouteLink to={destination} navigate={navigate}>{action}<ArrowRight size={15} aria-hidden="true" /></RouteLink></Button>
    </nav>} />
    <main id="main-content" className="landing-main" tabIndex={-1}>
      <section className="landing-hero" aria-labelledby="landing-title">
        <div className="landing-copy">
          <p className="landing-kicker landing-label">AI research workspace</p>
          <h1 id="landing-title">Research you <em>can trace.</em></h1>
          <p className="landing-intro">Ask questions across your documents, see the evidence behind each answer, and turn your findings into a cited report.</p>
          <div className="landing-actions">
            <Button asChild size="lg"><RouteLink to={destination} navigate={navigate}>{action}<ArrowRight size={17} aria-hidden="true" /></RouteLink></Button>
            <a href="#how-it-works" className="landing-workflow-link">See how it works <ArrowDown size={15} aria-hidden="true" /></a>
          </div>
        </div>
        <ResearchPreview />
      </section>
      <section className="landing-workflow" id="how-it-works" aria-labelledby="workflow-title" tabIndex={-1}>
        <h2 id="workflow-title">How it works</h2>
        <ol className="landing-steps" role="list">
          {workflowSteps.map(([Icon, title, description], index) => <li key={title}>
            <div className="landing-step-marker" aria-hidden="true">
              <Icon size={21} strokeWidth={1.6} />
              <span>0{index + 1}</span>
            </div>
            <h3>{title}</h3>
            <p>{description}</p>
          </li>)}
        </ol>
      </section>
      <section className="landing-closing" aria-labelledby="closing-title">
        <h2 id="closing-title">Start with a question</h2>
        <Button asChild size="lg"><RouteLink to={destination} navigate={navigate}>{action}<ArrowRight size={17} aria-hidden="true" /></RouteLink></Button>
      </section>
    </main>
    <footer className="entrance-footer"><Brand size="sm" /><a href="#top">Back to top <ArrowUp size={14} aria-hidden="true" /></a></footer>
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
