import { useState } from 'react';
import { api } from './api';
import { Icon } from './Icon';
import { SourceCard, SourceForm } from './SourceCard';
import type { Claim, ClaimStatus, ClaimType, Source } from './types';

const claimTypes: Record<ClaimType, string> = {
  statistical: 'Statistisch',
  historical: 'Historisch',
  scientific: 'Wetenschappelijk',
  other: 'Overig feitelijk',
};

const statuses: Record<ClaimStatus, string> = {
  open: 'Te onderzoeken',
  investigating: 'In onderzoek',
  reviewed: 'Nagekeken',
  dismissed: 'Terzijde gelegd',
};
export function ClaimCard({
  claim,
  index,
  active,
  onSelect,
  refresh,
  onError,
}: {
  claim: Claim;
  index: number;
  active: boolean;
  onSelect: () => void;
  refresh: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [fields, setFields] = useState({
    text: claim.text,
    reason: claim.reason,
    query: claim.query,
    notes: claim.notes,
    status: claim.status,
  });
  const [query, setQuery] = useState(claim.query);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [adding, setAdding] = useState(false);
  async function act(action: () => Promise<void>) {
    setBusy(true);
    try {
      await action();
    } catch (error) {
      onError(error instanceof Error ? error.message : 'Aanvraag mislukt.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <article className={`claim-card ${active ? 'active' : ''}`} id={`claim-${claim.id}`}>
      <div className="claim-top">
        <button
          className="claim-number"
          onClick={onSelect}
          aria-label={`Toon passage bij claim ${index + 1}`}
        >
          {String(index + 1).padStart(2, '0')}
        </button>
        <span className={`status status-${claim.status}`}>{statuses[claim.status]}</span>
        <span className="origin">
          {claim.origin === 'manual'
            ? 'Eigen selectie'
            : claim.origin === 'ollama'
              ? 'AI-suggestie · te verifiëren'
              : 'Herkenningsregel'}
        </span>
      </div>
      {claim.claim_type && <p className="small-notice">Type: {claimTypes[claim.claim_type]}</p>}
      {claim.anchor_stale && (
        <p className="warning small-notice">
          Transcript gewijzigd: de oorspronkelijke passage is bewaard. Controleer de koppeling.
        </p>
      )}
      {editing ? (
        <form
          className="edit-form"
          onSubmit={(event) => {
            event.preventDefault();
            void act(async () => {
              await api(`/claims/${claim.id}`, { method: 'PATCH', body: JSON.stringify(fields) });
              setQuery(fields.query);
              setEditing(false);
              await refresh();
            });
          }}
        >
          <label>
            Claim
            <textarea
              required
              maxLength={10000}
              value={fields.text}
              onChange={(e) => setFields({ ...fields, text: e.target.value })}
            />
          </label>
          <label>
            Waarom verifiëren?
            <textarea
              required
              maxLength={3000}
              value={fields.reason}
              onChange={(e) => setFields({ ...fields, reason: e.target.value })}
            />
          </label>
          <label>
            Zoekterm
            <input
              required
              minLength={2}
              maxLength={300}
              value={fields.query}
              onChange={(e) => setFields({ ...fields, query: e.target.value })}
            />
          </label>
          <label>
            Jouw notities
            <textarea
              maxLength={10000}
              value={fields.notes}
              onChange={(e) => setFields({ ...fields, notes: e.target.value })}
            />
          </label>
          <label>
            Status
            <select
              aria-label="Status"
              value={fields.status}
              onChange={(e) => setFields({ ...fields, status: e.target.value as ClaimStatus })}
            >
              {Object.entries(statuses).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div className="button-row">
            <button disabled={busy} className="button small">
              Opslaan
            </button>
            <button
              disabled={busy}
              type="button"
              className="text-button"
              onClick={() => setEditing(false)}
            >
              Annuleren
            </button>
          </div>
        </form>
      ) : (
        <>
          <button className="claim-text" onClick={onSelect}>
            {claim.text}
          </button>
          <p className="claim-reason">{claim.reason}</p>
          {claim.notes && <p className="journalist-note">{claim.notes}</p>}
          <details className="quote-details">
            <summary>Oorspronkelijke passage</summary>
            <blockquote>{claim.quote}</blockquote>
          </details>
          <div className="source-actions">
            <button
              className="text-button"
              onClick={() => {
                setFields({
                  text: claim.text,
                  reason: claim.reason,
                  query: claim.query,
                  notes: claim.notes,
                  status: claim.status,
                });
                setEditing(true);
              }}
            >
              Bewerken & beoordelen
            </button>
            <button
              className="text-button muted"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await api(`/claims/${claim.id}`, { method: 'DELETE' });
                  await refresh();
                })
              }
            >
              Verwijderen
            </button>
          </div>
        </>
      )}
      <div className="source-section">
        <div className="source-heading">
          <span>
            BRONNEN <span className="count">{claim.sources.length}</span>
          </span>
          <button className="text-button" onClick={() => setAdding(!adding)}>
            <Icon name="plus" size={14} />
            Zelf toevoegen
          </button>
        </div>
        <form
          className="search-form"
          onSubmit={(event) => {
            event.preventDefault();
            void act(async () => {
              setMessage('');
              const result = await api<{ sources: Source[]; warnings: string[]; found: number }>(
                `/claims/${claim.id}/search`,
                { method: 'POST', body: JSON.stringify({ query }) },
              );
              setMessage(
                [
                  result.found
                    ? `${result.found} zoekresultaten gevonden. Beoordeel zelf de relevantie.`
                    : 'Geen nieuwe zoekresultaten gevonden. Probeer een kortere of Engelse zoekterm.',
                  ...result.warnings,
                ].join(' '),
              );
              await refresh();
            });
          }}
        >
          <input
            aria-label={`Zoekterm voor claim ${index + 1}`}
            required
            minLength={2}
            maxLength={300}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button
            className="search-button"
            disabled={busy}
            aria-label={`Zoek bronnen voor claim ${index + 1}`}
          >
            <Icon name="search" />
          </button>
        </form>
        {busy && (
          <p role="status" className="small-notice">
            Bezig met verwerken…
          </p>
        )}
        {message && (
          <p role="status" className="search-notice">
            {message}
          </p>
        )}
        {adding && (
          <SourceForm
            initial={{ title: '', url: '', excerpt: '', notes: '' }}
            onCancel={() => setAdding(false)}
            onSave={async (fields) => {
              await api(`/claims/${claim.id}/sources`, {
                method: 'POST',
                body: JSON.stringify(fields),
              });
              setAdding(false);
              await refresh();
            }}
          />
        )}
        {claim.sources.length === 0 && !adding && (
          <p className="no-sources">
            Zoek in Wikipedia en wetenschappelijke metadata van Crossref, of voeg een eigen bron
            toe.
          </p>
        )}
        {claim.sources.map((source) => (
          <SourceCard key={source.id} source={source} refresh={refresh} onError={onError} />
        ))}
      </div>
    </article>
  );
}
