import React, { useState, useRef, useEffect, useId } from 'react';
import { ArrowUp, Check, ChevronDown, FileText, Globe, Library, Loader2, Paperclip, SlidersHorizontal, Square, Telescope, X } from 'lucide-react';
import { Button } from './ui';

const modes = [
  { id: 'general', label: 'General Chat', detail: 'Ask and explore any topic', Icon: Globe },
  { id: 'all', label: 'Document Research', detail: 'Search your indexed documents', Icon: Library },
  { id: 'deep', label: 'Deep Research', detail: 'Investigate and write a cited report', Icon: Telescope },
];

export default function ChatInput({ onSendMessage, inputRef, text = '', onTextChange, sendDisabled = false, isLoading,
  onStopGeneration, documents = [], selectedScope = 'general', onScopeChange, deepAvailable = false,
  onAttachFile, attachedFiles = [], onRemoveAttachment, isUploadingAttachment = false }) {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [showFilters, setShowFilters] = useState(false);
  const [filename, setFilename] = useState('');
  const [section, setSection] = useState('');
  const [fileType, setFileType] = useState('');
  const [includeWeb, setIncludeWeb] = useState(false);
  const ownInput = useRef(null);
  const textareaRef = inputRef || ownInput;
  const menu = useRef(null);
  const modeButton = useRef(null);
  const fileInput = useRef(null);
  const scopeId = useId();
  const filtersId = useId();
  const ready = documents.filter(item => item.status === 'READY');
  const mode = modes.find(item => item.id === selectedScope);
  const label = mode?.label || ready.find(item => item.id === selectedScope)?.filename || 'Selected document';
  const ModeIcon = mode?.Icon || FileText;
  const filtered = Boolean(filename.trim() || section.trim() || fileType);
  const inResearch = selectedScope !== 'general';
  const deep = selectedScope === 'deep';
  const objectiveTooLong = deep && text.trim().length > 3500;
  const disabled = isLoading || isUploadingAttachment || sendDisabled;

  useEffect(() => {
    if (!deep) setIncludeWeb(false);
  }, [deep]);

  useEffect(() => {
    if (!dropdownOpen) return;
    const dismiss = event => { if (!menu.current?.contains(event.target)) setDropdownOpen(false); };
    document.addEventListener('pointerdown', dismiss);
    return () => document.removeEventListener('pointerdown', dismiss);
  }, [dropdownOpen]);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    const resize = () => {
      textarea.style.height = 'auto';
      const height = textarea.scrollHeight;
      textarea.style.height = `${Math.min(height, 176)}px`;
      textarea.style.overflowY = height > 176 ? 'auto' : 'hidden';
    };
    resize();
    let width = textarea.clientWidth;
    const observer = new ResizeObserver(() => {
      if (width !== textarea.clientWidth) { width = textarea.clientWidth; resize(); }
    });
    observer.observe(textarea);
    return () => observer.disconnect();
  }, [text, textareaRef]);

  const select = id => {
    onScopeChange(id);
    if (id !== 'deep') setIncludeWeb(false);
    setDropdownOpen(false);
    modeButton.current?.focus();
  };
  const submit = event => {
    event.preventDefault();
    if (!text.trim() || objectiveTooLong || disabled) return;
    const filters = inResearch && filtered ? {
      ...(filename.trim() ? { filename: filename.trim() } : {}),
      ...(section.trim() ? { section: section.trim() } : {}),
      ...(fileType ? { file_types: [fileType] } : {}),
    } : null;
    onSendMessage(text.trim(), filters, deep && includeWeb);
    setIncludeWeb(false);
  };

  let placeholder = 'Ask Alex anything…';
  if (deep) placeholder = 'Describe your research objective…';
  else if (selectedScope === 'all') placeholder = 'Ask about your documents…';
  else if (!mode) placeholder = `Ask about ${label}…`;

  return <form className="composer-wrap" onSubmit={submit}>
    <input ref={fileInput} type="file" accept=".pdf,.docx,.txt" tabIndex={-1} className="hidden"
      disabled={disabled} onChange={event => {
        if (event.target.files?.[0]) onAttachFile?.(event.target.files[0]);
        event.target.value = '';
      }} />
    <div className="composer">
      {(attachedFiles.length > 0 || isUploadingAttachment) && <ul className="composer-files" aria-label="Attachments">
        {attachedFiles.map(file => <li key={file.id}>
          <FileText size={15} aria-hidden="true" /><span title={file.filename}>{file.filename}</span>
          {file.status && file.status !== 'READY' && <small>{
            file.status === 'PROCESSING' && Number.isFinite(file.processing_progress)
              ? `Indexing ${file.processing_progress}%`
              : file.status.toLowerCase()
          }</small>}
          <Button size="icon-sm" variant="ghost" aria-label={`Remove attachment ${file.filename}`} onClick={() => onRemoveAttachment(file.id)}><X size={14} /></Button>
        </li>)}
        {isUploadingAttachment && <li role="status"><Loader2 size={14} className="animate-spin" />Uploading…</li>}
      </ul>}
      <textarea ref={textareaRef} rows={1} value={text} onChange={event => onTextChange(event.target.value)} placeholder={placeholder}
        aria-label="Message Alex" aria-invalid={objectiveTooLong || undefined} maxLength={12000}
        onKeyDown={event => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing && !event.isComposing) submit(event);
        }} />
      {objectiveTooLong && <p className="composer-warning" role="alert">Use 3,500 characters or fewer for a research objective.</p>}
      {inResearch && showFilters && <fieldset className="composer-filters" id={filtersId} disabled={disabled}
        onKeyDown={event => {
          if (event.key === 'Enter' && event.target instanceof HTMLInputElement && !event.nativeEvent.isComposing) {
            event.preventDefault();
          }
        }}>
        <legend className="sr-only">Retrieval filters</legend>
        <label>Filename<input className="ui-input" maxLength={255} value={filename} onChange={event => setFilename(event.target.value)} /></label>
        <label>Section<input className="ui-input" maxLength={120} value={section} onChange={event => setSection(event.target.value)} /></label>
        <label>File type<select className="ui-input" value={fileType} onChange={event => setFileType(event.target.value)}>
          <option value="">Any type</option><option value="pdf">PDF</option><option value="docx">DOCX</option><option value="txt">TXT</option>
        </select></label>
      </fieldset>}
      <div className="composer-toolbar">
        <div className="composer-controls">
          <Button variant="outline" size="icon-sm" disabled={disabled} aria-label="Attach a document (PDF, DOCX, TXT)" title="Attach a document"
            onClick={() => fileInput.current?.click()}><Paperclip size={17} /></Button>
          <div ref={menu} className="mode-menu" onKeyDown={event => {
            if (event.key === 'Escape' && dropdownOpen) { event.preventDefault(); setDropdownOpen(false); modeButton.current?.focus(); }
          }}>
            <Button ref={modeButton} variant="ghost" size="sm" disabled={disabled} aria-label={`Answer scope: ${label}`}
              className="mode-button" aria-expanded={dropdownOpen} aria-controls={dropdownOpen ? scopeId : undefined}
              onClick={() => setDropdownOpen(value => !value)}>
              <ModeIcon size={16} /><span>{label}</span><ChevronDown size={14} />
            </Button>
            {dropdownOpen && <div className="mode-popover" role="group" id={scopeId} aria-label="Answer scope">
              {modes.map(({ id, label: name, detail, Icon }) => <button type="button" key={id} disabled={id === 'deep' && !deepAvailable}
                aria-pressed={selectedScope === id} onClick={() => select(id)}>
                <Icon size={17} aria-hidden="true" /> <span><strong>{name}</strong>
                  <small>{id === 'deep' && !deepAvailable ? 'Choose a workspace first' : detail}</small></span>
                {selectedScope === id && <Check size={15} />}
              </button>)}
              {ready.length > 0 && <div className="mode-documents">
                {ready.map(item => <button key={item.id} type="button" aria-pressed={selectedScope === item.id} onClick={() => select(item.id)}>
                  <FileText size={16} /> <span className="truncate">{item.filename}</span>{selectedScope === item.id && <Check size={15} />}
                </button>)}
              </div>}
            </div>}
          </div>
          {inResearch && <Button variant={filtered || showFilters ? 'soft' : 'ghost'} size="icon-sm" aria-controls={showFilters ? filtersId : undefined}
            aria-expanded={showFilters} aria-label="Retrieval filters" title="Retrieval filters" onClick={() => setShowFilters(value => !value)}><SlidersHorizontal size={16} /></Button>}
        </div>
        {onStopGeneration ? <Button variant="outline" size="sm" onClick={onStopGeneration}><Square size={14} aria-hidden="true" />Stop generation</Button> :
          <Button type="submit" size="icon" disabled={disabled || !text.trim() || objectiveTooLong}
            title="Send message" aria-label="Send message"><ArrowUp size={20} aria-hidden="true" /></Button>}
      </div>
    </div>
    {deep && <label className="web-preference">
      <input type="checkbox" checked={includeWeb} disabled={disabled} onChange={event => setIncludeWeb(event.target.checked)} />
      <span>Include public web sources<small>Search queries derived from your objective may be sent to the search provider.</small></span>
    </label>}
  </form>;
}
