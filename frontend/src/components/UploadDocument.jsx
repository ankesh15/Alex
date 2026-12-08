import React, { useState, useRef } from 'react';
import { UploadCloud } from 'lucide-react';
import { uploadDocument } from '../services/api';
import { Loading } from './ui';

export default function UploadDocument({ onUploadSettled, chatId, maxUploadSizeMb }) {
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState(null);
  const [dragActive, setDragActive] = useState(false);
  const input = useRef(null);
  const inFlight = useRef(false);

  const upload = async file => {
    if (!file || inFlight.current) return;
    if (!/\.(pdf|docx|txt)$/i.test(file.name)) {
      setResult({ error: true, message: 'Choose a PDF, DOCX, or TXT file.' });
      return;
    }
    if (maxUploadSizeMb && file.size > maxUploadSizeMb * 1024 * 1024) {
      setResult({ error: true, message: `The file exceeds the ${maxUploadSizeMb} MB size limit.` });
      return;
    }
    inFlight.current = true;
    setUploading(true);
    setResult(null);
    try {
      const item = await uploadDocument(file, chatId);
      if (item.status === 'FAILED') throw new Error('This file could not be indexed. Choose Retry processing in the library.');
      setResult({ message: item.duplicate ? 'This file is already in the conversation.' :
        item.status === 'READY' ? 'Document is ready to use.' : 'Document queued for indexing.' });
    } catch (error) {
      setResult({ error: true, message: error.message });
    } finally {
      inFlight.current = false;
      setUploading(false);
      onUploadSettled?.();
    }
  };

  return <div className="upload-section">
    <div className={`drop-zone ${dragActive ? 'is-dragging' : ''}`}
      onDragOver={event => { event.preventDefault(); if (event.dataTransfer.types.includes('Files')) setDragActive(true); }}
      onDragLeave={event => { if (!(event.relatedTarget instanceof Node) || !event.currentTarget.contains(event.relatedTarget)) setDragActive(false); }}
      onDrop={event => { event.preventDefault(); setDragActive(false); upload(event.dataTransfer.files[0]); }}>
      <button type="button" disabled={uploading} onClick={() => input.current?.click()} aria-label="Choose a document to upload">
        <span className="drop-icon"><UploadCloud size={22} aria-hidden="true" /></span>
        {uploading ? <span>Uploading document…</span> : <span><strong>Choose a file</strong> or drag it here</span>}
        <small>PDF, DOCX, TXT{maxUploadSizeMb ? ` · Up to ${maxUploadSizeMb} MB` : ''}</small>
      </button>
      <input ref={input} type="file" accept=".pdf,.docx,.txt" className="hidden" disabled={uploading} onChange={event => {
        upload(event.target.files?.[0]); event.target.value = '';
      }} />
    </div>
    {uploading && <Loading>Saving the upload…</Loading>}
    {result && <p role={result.error ? 'alert' : 'status'} className={result.error ? 'form-error' : 'upload-result'}>{result.message}</p>}
  </div>;
}
