import React from 'react';
import { BookOpen, Check, ClipboardList, FileText, Globe, Loader2, ScanSearch, ShieldCheck } from 'lucide-react';

const stageIcons = {
  planning: ClipboardList, documents: BookOpen, web: Globe, verification: ShieldCheck, follow_up: ScanSearch, report: FileText,
};

export default function ResearchTimeline({ steps, running }) {
  if (!steps.length) return null;
  const latest = steps.at(-1);
  return <section className="research-timeline" aria-label="Research timeline">
    <div className="timeline-heading"><span>Research progress</span>
      <span className="timeline-count">{latest.sources} {latest.sources === 1 ? 'passage' : 'passages'}</span></div>
    <ol>
      {steps.map((step, index) => {
        const current = running && index === steps.length - 1;
        const Icon = stageIcons[step.stage] || Check;
        return <li key={`${step.stage}-${index}`} aria-current={current ? 'step' : undefined}>
          <span className="timeline-node">{current ? <Loader2 size={13} className="animate-spin" aria-hidden="true" /> : <Icon size={13} aria-hidden="true" />}</span>
          <span>{step.message}</span>
        </li>;
      })}
    </ol>
    <span className="sr-only" role="status">{running ? latest.message : ''}</span>
    {latest.warnings?.length > 0 && <ul className="timeline-warnings">{latest.warnings.map(warning => <li key={warning}>{warning}</li>)}</ul>}
  </section>;
}
