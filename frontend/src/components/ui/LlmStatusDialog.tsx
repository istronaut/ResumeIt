import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { LlmStatus } from '../../api/types';
import { Dialog } from '../ui/Dialog';

interface LlmStatusDialogProps {
  open: boolean;
  onClose: () => void;
  status: LlmStatus | null;
  onUpdated: (next: LlmStatus) => void;
}

export function LlmStatusDialog({ open, onClose, status, onUpdated }: LlmStatusDialogProps) {
  const [provider, setProvider] = useState(status?.active_provider || 'auto');
  const [model, setModel] = useState(status?.active_model || '');
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (status) {
      setProvider(status.active_provider);
      setModel(status.active_model || '');
    }
  }, [status, open]);

  async function save() {
    setSaving(true);
    try {
      const next = await api.setLlmConfig(provider, model);
      onUpdated(next);
      onClose();
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="LLM & Web Search Providers"
      subtitle="Keys are loaded locally from .env — never exposed to repositories or browser storage."
      maxWidth="540px"
      footer={
        <>
          <span className="mono text-muted">Active: {status?.resolved_provider || 'offline'}</span>
          <div className="row-wrap">
            <button type="button" className="folio-btn folio-btn--secondary folio-btn--sm" onClick={onClose}>
              Cancel
            </button>
            <button type="button" className="folio-btn folio-btn--primary folio-btn--sm" disabled={saving} onClick={save}>
              {saving ? 'Saving...' : 'Save'}
            </button>
          </div>
        </>
      }
    >
      <div className="stack-sm">
        <div className="folio-subcard row-between" style={{ flexDirection: 'row' }}>
          <span>Google Gemini ({status?.gemini_model})</span>
          <span className="folio-badge">{status?.gemini ? 'Key configured' : 'Not set'}</span>
        </div>
        <div className="folio-subcard row-between" style={{ flexDirection: 'row' }}>
          <span>NVIDIA NIM ({status?.nvidia_model})</span>
          <span className="folio-badge">{status?.nvidia_nim ? 'Key configured' : 'Not set'}</span>
        </div>
        <div className="folio-subcard row-between" style={{ flexDirection: 'row' }}>
          <span>Local Ollama ({status?.ollama_host})</span>
          <span className="folio-badge">{status?.ollama ? `Online (${status.ollama_models.length} models)` : 'Offline'}</span>
        </div>
      </div>

      <div className="folio-subcard">
        <strong style={{ fontSize: 'var(--text-label-md)' }}>Web Search Grounding (Module 1)</strong>
        <p className="text-muted" style={{ fontSize: 'var(--text-body-sm)' }}>
          Gemini Grounding: {status?.search_providers.gemini_grounding ? 'ready' : 'off'} · Tavily:{' '}
          {status?.search_providers.tavily ? 'ready' : 'off'} · Brave:{' '}
          {status?.search_providers.brave_search ? 'ready' : 'off'}
        </p>
      </div>

      <label className="field">
        <span className="field__label">Preferred Provider</span>
        <select className="folio-select" value={provider} onChange={(e) => setProvider(e.target.value)}>
          <option value="auto">Auto (Gemini → NVIDIA NIM → Ollama)</option>
          <option value="gemini">Google Gemini</option>
          <option value="nvidia_nim">NVIDIA NIM</option>
          <option value="ollama">Local Ollama</option>
        </select>
      </label>

      <label className="field">
        <span className="field__label">Model Override (optional)</span>
        <input
          type="text"
          className="folio-input mono"
          placeholder="e.g. gemini-2.5-flash or qwen2.5-coder:7b"
          value={model}
          onChange={(e) => setModel(e.target.value)}
        />
      </label>
    </Dialog>
  );
}
