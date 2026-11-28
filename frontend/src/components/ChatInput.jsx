import React, { useState, useRef, useEffect, useId } from 'react';
import { ArrowUp, Loader2, Globe, Library, FileText, ChevronDown, Plus, Square, Telescope, X } from 'lucide-react';

export default function ChatInput({
  onSendMessage,
  text = '',
  onTextChange,
  sendDisabled = false,
  isLoading,
  onStopGeneration,
  documents = [],
  selectedScope,
  onScopeChange,
  deepAvailable = false,
  onAttachFile,
  attachedFiles = [],
  onRemoveAttachment,
  isUploadingAttachment = false,
}) {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const textareaRef = useRef(null);
  const dropdownRef = useRef(null);
  const fileInputRef = useRef(null);
  const scopeButtonRef = useRef(null);
  const scopeId = useId();
  const [filename, setFilename] = useState('');
  const [section, setSection] = useState('');
  const [fileType, setFileType] = useState('');
  const [includeWeb, setIncludeWeb] = useState(false);
  const objectiveTooLong = selectedScope === 'deep' && text.trim().length > 3500;

  useEffect(() => {
    if (selectedScope !== 'deep') setIncludeWeb(false);
  }, [selectedScope]);

  const readyDocs = documents.filter((d) => d.status === 'READY');

  // Close dropdown on outside click
  useEffect(() => {
    const handleClickOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  // Auto-resize textarea height
  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    const resize = () => {
      textarea.style.height = 'auto';
      const height = textarea.scrollHeight;
      textarea.style.height = `${Math.min(height, 180)}px`;
      textarea.style.overflowY = height > 180 ? 'auto' : 'hidden';
    };
    resize();
    let previousWidth = textarea.clientWidth;
    const observer = new ResizeObserver(() => {
      if (textarea.clientWidth !== previousWidth) {
        previousWidth = textarea.clientWidth;
        resize();
      }
    });
    observer.observe(textarea);
    return () => observer.disconnect();
  }, [text, selectedScope, documents, attachedFiles]);

  const handleSubmit = (e) => {
    if (e) e.preventDefault();
    if (!text.trim() || objectiveTooLong || isLoading || isUploadingAttachment || sendDisabled) return;
    const filters = selectedScope === 'general' ? {} : {
      ...(filename.trim() ? { filename: filename.trim() } : {}),
      ...(section.trim() ? { section: section.trim() } : {}),
      ...(fileType ? { file_types: [fileType] } : {}),
    };
    onSendMessage(text.trim(), Object.keys(filters).length ? filters : null, selectedScope === 'deep' && includeWeb);
    setIncludeWeb(false);
  };

  const handleKeyDown = (e) => {
    if (e.nativeEvent.isComposing || e.isComposing) return;
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleFileSelected = (e) => {
    const file = e.target.files?.[0];
    if (file && onAttachFile) {
      onAttachFile(file);
    }
    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }
  };

  const formatFileSize = (bytes) => {
    if (!bytes) return '0 B';
    const k = 1024;
    const sizes = ['B', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
  };

  // Determine active scope label and icon
  const getActiveScopeLabel = () => {
    if (selectedScope === 'general') return { icon: Globe, label: 'General Chat' };
    if (selectedScope === 'all') return { icon: Library, label: 'Document Research' };
    if (selectedScope === 'deep') return { icon: Telescope, label: 'Deep Research' };
    const doc = readyDocs.find((d) => d.id === selectedScope);
    if (doc) return { icon: FileText, label: doc.filename };
    return { icon: FileText, label: 'Selected document' };
  };

  const activeScopeInfo = getActiveScopeLabel();
  const ScopeIcon = activeScopeInfo.icon;

  const getPlaceholder = () => {
    if (selectedScope === 'deep') return 'Describe your research objective…';
    if (attachedFiles.length > 0) {
      return `Ask a question about ${attachedFiles.map((f) => f.filename).join(', ')}...`;
    }
    if (selectedScope === 'general') {
      return 'Ask Alex anything...';
    }
    if (selectedScope === 'all') {
      return readyDocs.length === 0
        ? 'Attach a file or ask a general question...'
        : 'Ask a question across all documents...';
    }
    return `Ask about ${activeScopeInfo.label}...`;
  };

  return (
    <div className="w-full max-w-3xl mx-auto px-4 pt-3 pb-3 sm:pt-4 sm:pb-4">
      {/* Hidden File Input */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,.txt"
        className="hidden"
        disabled={isLoading || isUploadingAttachment}
        onChange={handleFileSelected}
      />

      {selectedScope === 'deep' && <label className="mb-2 flex items-start gap-2 text-xs text-slate-700">
        <input type="checkbox" checked={includeWeb} onChange={event => setIncludeWeb(event.target.checked)}
          disabled={isLoading} className="mt-0.5" />
        <span>Include public web sources<span className="block text-slate-500">Search queries derived from your objective may be sent to the configured search provider.</span></span>
      </label>}
      {objectiveTooLong && <p role="alert" className="mb-2 text-xs text-red-700">Use 3500 characters or fewer for a research objective.</p>}
      {selectedScope !== 'general' && selectedScope && <details className="mb-2 text-xs text-slate-600">
        <summary className="w-fit cursor-pointer font-medium">
          Retrieval filters{(filename || section || fileType) && ' · Active'}
        </summary>
        <div className="mt-2 grid grid-cols-1 gap-2 sm:grid-cols-3">
          <label className="min-w-0">Filename contains
            <input className="mt-1 w-full rounded border border-slate-300 bg-white p-1.5" maxLength={255}
              value={filename} onChange={event => setFilename(event.target.value)} />
          </label>
          <label className="min-w-0">Section contains
            <input className="mt-1 w-full rounded border border-slate-300 bg-white p-1.5" maxLength={160}
              value={section} onChange={event => setSection(event.target.value)} />
          </label>
          <label className="min-w-0">File type
            <select className="mt-1 w-full rounded border border-slate-300 bg-white p-1.5"
              value={fileType} onChange={event => setFileType(event.target.value)}>
              <option value="">Any type</option><option value="pdf">PDF</option>
              <option value="docx">DOCX</option><option value="txt">TXT</option>
            </select>
          </label>
        </div>
      </details>}

      {/* Compact Attachment Previews Above Input */}
      {(attachedFiles.length > 0 || isUploadingAttachment) && (
        <div className="mb-2 flex max-h-28 overflow-y-auto flex-wrap gap-2 items-center">
          {attachedFiles.map((file) => (
            <div
              key={file.id || file.filename}
              className="inline-flex max-w-full min-w-0 items-center space-x-2 bg-slate-100 hover:bg-slate-200/80 border border-slate-200 rounded-xl px-2.5 py-1.5 text-left text-xs transition-colors"
            >
              <FileText className="w-4 h-4 text-slate-600 shrink-0" />
              <div className="min-w-0 max-w-[180px]">
                <div className="font-medium text-slate-900 truncate" title={file.filename}>
                  {file.filename}
                </div>
                <div className="text-xs text-slate-500">
                  {file.status === 'PENDING' ? 'Queued' : file.status === 'PROCESSING' ? `Indexing ${file.processing_progress ?? 0}%`
                    : file.status === 'FAILED' ? 'Indexing failed' : `${file.file_type?.toUpperCase() || 'FILE'} • ${formatFileSize(file.file_size)}`}
                </div>
              </div>
              <button
                type="button"
                onClick={() => onRemoveAttachment(file.id)}
                className="text-slate-500 hover:text-slate-700 p-2 rounded transition-colors ml-1"
                title="Remove attachment"
                aria-label={`Remove attachment ${file.filename}`}
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          ))}

          {isUploadingAttachment && (
            <div role="status" className="inline-flex items-center space-x-1.5 bg-slate-50 border border-slate-200 rounded-xl px-3 py-1.5 text-xs text-slate-500">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-slate-600" />
              <span>Attaching file...</span>
            </div>
          )}
        </div>
      )}

      {/* Main Rounded Input Box */}
      <div className="relative bg-white border border-slate-300 hover:border-slate-400 focus-within:border-sky-500 focus-within:ring-2 focus-within:ring-sky-100 rounded-2xl shadow-sm transition-colors p-2.5">
        <div className="flex items-start space-x-2">
          {/* ChatGPT-style '+' Attachment Button */}
          <button
            type="button"
            disabled={isLoading || isUploadingAttachment}
            onClick={() => fileInputRef.current?.click()}
            className="p-2.5 text-slate-500 hover:text-slate-800 hover:bg-slate-100 rounded-full transition-colors mt-0.5 shrink-0"
            title="Attach a document (PDF, DOCX, TXT)"
            aria-label="Attach a document (PDF, DOCX, TXT)"
          >
            <Plus className="w-4 h-4" />
          </button>

          {/* Textarea */}
          <textarea
            ref={textareaRef}
            value={text}
            onChange={(e) => onTextChange(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={getPlaceholder()}
            aria-label="Message Alex"
            maxLength={selectedScope === 'deep' ? 3500 : 12000}
            rows={1}
            disabled={isLoading}
            className="w-full text-sm text-slate-900 placeholder:text-slate-500 bg-transparent resize-none focus:outline-none max-h-44 leading-relaxed pr-2 pl-1 py-2"
          />
        </div>

        {/* Bottom Bar: Scope Selector on Left, Send Button on Right */}
        <div className="flex items-center justify-between pt-2 mt-1 border-t border-slate-100 pl-1">
          {/* Scope Selector Control */}
          <div className="relative min-w-0" ref={dropdownRef} onKeyDown={event => {
            if (event.key === 'Escape' && dropdownOpen) {
              event.preventDefault(); setDropdownOpen(false); scopeButtonRef.current?.focus();
            }
          }}>
            <button
              ref={scopeButtonRef}
              type="button"
              aria-expanded={dropdownOpen}
              aria-controls={dropdownOpen ? scopeId : undefined}
              aria-label={`Answer scope: ${activeScopeInfo.label}`}
              disabled={isLoading}
              onClick={() => setDropdownOpen(!dropdownOpen)}
              className="inline-flex min-h-10 items-center space-x-1.5 text-xs font-medium text-slate-700 hover:text-slate-900 bg-slate-100 hover:bg-slate-200/80 px-3 py-2 rounded-lg transition-colors"
            >
              <ScopeIcon className="w-3.5 h-3.5 text-slate-500" />
              <span className="max-w-[150px] truncate">{activeScopeInfo.label}</span>
              <ChevronDown className="w-3 h-3 text-slate-500" />
            </button>

            {/* Scope Dropdown Menu */}
            {dropdownOpen && (
              <div id={scopeId} role="group" aria-label="Answer scope" className="absolute bottom-full mb-2 left-0 w-64 max-w-[calc(100vw-4rem)] max-h-72 overflow-y-auto bg-white border border-slate-200 rounded-xl shadow-lg py-1.5 z-50 text-sm">
                <div className="px-3 py-1 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                  Context Scope
                </div>

                {/* General Option */}
                <button
                  type="button"
                  aria-pressed={selectedScope === 'general'}
                  onClick={() => {
                    onScopeChange('general');
                    setDropdownOpen(false);
                  }}
                  className={`w-full text-left px-3 py-2 flex items-start space-x-2 hover:bg-slate-50 transition-colors ${
                    selectedScope === 'general' ? 'bg-slate-50 font-medium text-slate-900' : 'text-slate-700'
                  }`}
                >
                  <Globe className="w-4 h-4 text-slate-500 mt-0.5 shrink-0" />
                  <div>
                    <div className="font-medium">General Chat</div>
                    <div className="text-xs text-slate-500">Conversation without document retrieval</div>
                  </div>
                </button>

                {/* All Documents Option */}
                <button
                  type="button"
                  aria-pressed={selectedScope === 'all'}
                  onClick={() => {
                    onScopeChange('all');
                    setDropdownOpen(false);
                  }}
                  className={`w-full text-left px-3 py-2 flex items-start space-x-2 hover:bg-slate-50 transition-colors ${
                    selectedScope === 'all' ? 'bg-slate-50 font-medium text-slate-900' : 'text-slate-700'
                  }`}
                >
                  <Library className="w-4 h-4 text-slate-500 mt-0.5 shrink-0" />
                  <div>
                    <div className="font-medium">Document Research</div>
                    <div className="text-xs text-slate-500">{deepAvailable ? 'Search workspace documents' : `Search this chat’s ready documents (${readyDocs.length})`}</div>
                  </div>
                </button>

                <button type="button" aria-pressed={selectedScope === 'deep'} disabled={!deepAvailable}
                  className="w-full text-left px-3 py-2 flex items-start gap-2 hover:bg-slate-50 disabled:opacity-60"
                  onClick={() => { onScopeChange('deep'); setDropdownOpen(false); }}>
                  <Telescope className="w-4 h-4 text-slate-500 mt-0.5 shrink-0" />
                  <span><span className="block font-medium">Deep Research</span>
                    <span className="block text-xs text-slate-500">{deepAvailable ? 'Plan research and save a cited report' : 'Select a research workspace first'}</span></span>
                </button>

                {/* Specific Ready Documents */}
                {readyDocs.length > 0 && (
                  <>
                    <div className="my-1 border-t border-slate-100" />
                    <div className="px-3 py-1 text-xs font-semibold text-slate-500 uppercase tracking-wider">
                      Specific Document
                    </div>
                    {readyDocs.map((doc) => (
                      <button
                        key={doc.id}
                        type="button"
                        aria-pressed={selectedScope === doc.id}
                        onClick={() => {
                          onScopeChange(doc.id);
                          setDropdownOpen(false);
                        }}
                        className={`w-full min-h-10 text-left px-3 py-1.5 flex items-center space-x-2 hover:bg-slate-50 transition-colors ${
                          selectedScope === doc.id ? 'bg-slate-50 font-medium text-slate-900' : 'text-slate-700'
                        }`}
                      >
                        <FileText className="w-3.5 h-3.5 text-slate-500 shrink-0" />
                        <span className="truncate flex-1">{doc.filename}</span>
                      </button>
                    ))}
                  </>
                )}
              </div>
            )}
          </div>

          {/* Right Action: Loading or Send Button */}
          <div className="flex items-center space-x-2">
            {onStopGeneration ? <button type="button" onClick={onStopGeneration} className="secondary-button gap-2">
              <Square className="w-3.5 h-3.5" aria-hidden="true" />Stop generation
            </button> : <button
              type="button"
              onClick={handleSubmit}
              disabled={isLoading || !text.trim() || objectiveTooLong || isUploadingAttachment || sendDisabled}
              className="w-10 h-10 rounded-xl bg-slate-900 hover:bg-slate-800 disabled:bg-slate-200 text-white disabled:text-slate-500 flex items-center justify-center transition-colors shadow-sm disabled:cursor-not-allowed"
              title="Send message (Enter)"
              aria-label="Send message"
            >
              <ArrowUp className="w-4 h-4" />
            </button>}
          </div>
        </div>
      </div>

      {/* Subtle Disclaimer */}
      <div className="text-xs text-center text-slate-500 mt-3 leading-5">
        Files stay with this conversation. Alex can make mistakes; verify important answers.
      </div>
    </div>
  );
}
