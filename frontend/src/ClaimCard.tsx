import { useState } from 'react';
import { api } from './api';
import { SourceCard, SourceForm, SourceReference } from './SourceCard';
import { claimOrigins, claimStatuses } from './types';
import type { Claim, ClaimStatus, ClaimType } from './types';

const claimTypes: Record<ClaimType, string> = {
  statistical: 'Statistisch',
  historical: 'Historisch',
  scientific: 'Wetenschappelijk',
  other: 'Overig feitelijk',
};

type SearchState =
  | { kind: 'idle' | 'loading' }
  | { kind: 'result'; found: number; warnings: string[] }
  | { kind: 'error'; message: string };

function claimFields(claim: Claim) {
  return { text: claim.text, reason: claim.reason, query: claim.query, notes: claim.notes };
}

export function ClaimCard({
  claim,
  index,
  timestamp,
  hidden,
  newInView,
  pendingStatus,
  onShowPassage,
  onExtendContext,
  onChangeStatus,
  refresh,
  onError,
}: {
  claim: Claim;
  index: number;
  timestamp: string;
  hidden: boolean;
  newInView: boolean;
  pendingStatus?: ClaimStatus;
  onShowPassage: () => void;
  onExtendContext: () => void;
  onChangeStatus: (id: string, status: ClaimStatus) => Promise<void>;
  refresh: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [fields, setFields] = useState(() => claimFields(claim));
  const [query, setQuery] = useState(claim.query);
  const [busy, setBusy] = useState(false);
  const [statusError, setStatusError] = useState('');
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [search, setSearch] = useState<SearchState>({ kind: 'idle' });
  const [adding, setAdding] = useState(false);
  const sourcePanelId = `sources-${claim.id}`;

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

  async function saveStatus(status: ClaimStatus) {
    if (pendingStatus || status === claim.status) return;
    setStatusError('');
    try {
      await onChangeStatus(claim.id, status);
    } catch {
      setStatusError('Status opslaan mislukt.');
    }
  }

  async function searchSources() {
    if (search.kind === 'loading') return;
    setSearch({ kind: 'loading' });
    try {
      const result = await api<{ warnings: string[]; found: number }>(
        `/claims/${claim.id}/search`,
        {
          method: 'POST',
          body: JSON.stringify({ query }),
        },
      );
      setSearch({ kind: 'result', found: result.found, warnings: result.warnings });
      await refresh();
    } catch (error) {
      setSearch({
        kind: 'error',
        message: error instanceof Error ? error.message : 'Probeer opnieuw.',
      });
    }
  }

  return (
    <article
      className="claim-card"
      id={`claim-${claim.id}`}
      aria-labelledby={`claim-title-${claim.id}`}
      hidden={hidden}
      tabIndex={-1}
    >
      <div className="claim-top">
        <span className={`claim-origin origin-${claim.origin}`}>{claimOrigins[claim.origin]}</span>
        <button type="button" className="text-button passage-link" onClick={onShowPassage}>
          {claim.spans && claim.spans.length > 1 ? 'Toon passages' : 'Toon passage'} · {timestamp}
        </button>
      </div>
      <h3 className="claim-text" id={`claim-title-${claim.id}`}>
        {claim.quote}
      </h3>
      <p className="claim-reason">
        <strong>{claim.origin === 'ollama' ? 'Controlevoorstel' : 'Onderzoeksaanwijzing'}</strong>
        {claim.reason.trim() || 'Er is geen toelichting opgeslagen.'}
      </p>
      {claim.anchor_stale && (
        <p className="warning small-notice">
          Transcript gewijzigd: de oorspronkelijke passage is bewaard. Controleer de koppeling.
        </p>
      )}
      <div className="claim-controls">
        <label className="claim-status-control">
          Onderzoeksstatus
          <select
            aria-label={`Onderzoeksstatus voor claim ${index + 1}`}
            aria-describedby={`research-status-help-${claim.id}`}
            disabled={pendingStatus !== undefined}
            value={pendingStatus ?? claim.status}
            onChange={(event) => {
              const value = event.target.value;
              if (Object.hasOwn(claimStatuses, value)) void saveStatus(value as ClaimStatus);
            }}
          >
            {Object.entries(claimStatuses).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <p id={`research-status-help-${claim.id}`} className="visually-hidden">
        Afgerond betekent dat het onderzoek is afgesloten.
      </p>
      {pendingStatus && (
        <p className="small-notice" role="status">
          Status opslaan…
        </p>
      )}
      {statusError && (
        <p className="small-notice warning" role="alert">
          {statusError}
        </p>
      )}
      <details className="quote-details">
        <summary>Details en bewerken</summary>
        {!claim.anchor_stale && (
          <button type="button" className="text-button" onClick={onExtendContext}>
            Context uitbreiden
          </button>
        )}
        {claim.text.trim() !== claim.quote.trim() && (
          <div className="working-statement">
            <strong>
              {claim.origin === 'ollama' ? 'Werkformulering · AI-interpretatie' : 'Werkformulering'}
            </strong>
            <p>{claim.text}</p>
            {claim.origin === 'ollama' && (
              <small>Bewerkbare interpretatie bij de AI-selectie. Vergelijk met het citaat.</small>
            )}
          </div>
        )}
        {claim.claim_type && <p>Type: {claimTypes[claim.claim_type]}</p>}
        {claim.notes && <p className="journalist-note">{claim.notes}</p>}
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
              Werkformulering
              <textarea
                required
                maxLength={10000}
                value={fields.text}
                onChange={(event) => setFields({ ...fields, text: event.target.value })}
              />
            </label>
            <label>
              {claim.origin === 'ollama' ? 'Controlevoorstel' : 'Onderzoeksaanwijzing'}
              <textarea
                required
                maxLength={3000}
                value={fields.reason}
                onChange={(event) => setFields({ ...fields, reason: event.target.value })}
              />
            </label>
            <label>
              Zoekterm
              <input
                required
                minLength={2}
                maxLength={300}
                value={fields.query}
                onChange={(event) => setFields({ ...fields, query: event.target.value })}
              />
            </label>
            <label>
              Jouw notities
              <textarea
                maxLength={10000}
                value={fields.notes}
                onChange={(event) => setFields({ ...fields, notes: event.target.value })}
              />
            </label>
            <div className="button-row">
              <button disabled={busy} className="button small">
                Opslaan
              </button>
              <button
                type="button"
                disabled={busy}
                className="text-button"
                onClick={() => setEditing(false)}
              >
                Annuleren
              </button>
            </div>
          </form>
        ) : (
          <div className="source-actions">
            <button
              type="button"
              className="text-button"
              onClick={() => {
                setFields(claimFields(claim));
                setEditing(true);
              }}
            >
              Claim bewerken
            </button>
            <button
              type="button"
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
        )}
      </details>
      <div className="source-overview">
        <div className="source-heading">
          <h4>
            Bronnen <span>{claim.sources.length}</span>
          </h4>
          <button
            type="button"
            className="button secondary small"
            aria-expanded={sourcesOpen}
            aria-controls={sourcePanelId}
            onClick={() => setSourcesOpen(!sourcesOpen)}
          >
            {sourcesOpen
              ? 'Bronpaneel sluiten'
              : claim.sources.length
                ? 'Alle bronnen'
                : 'Zoek bronnen'}
          </button>
        </div>
        {!sourcesOpen &&
          (claim.sources.length ? (
            <ul className="source-references" aria-label="Opgeslagen bronnen">
              {claim.sources.slice(0, 2).map((source) => (
                <li key={source.id}>
                  <SourceReference source={source} />
                </li>
              ))}
            </ul>
          ) : (
            <p className="no-sources">
              {newInView ? 'Nog niet gezocht' : 'Geen bronnen opgeslagen'}
            </p>
          ))}
      </div>
      <section
        className="source-section"
        id={sourcePanelId}
        hidden={!sourcesOpen}
        aria-label="Bronnen bij deze claim"
      >
        <div className="source-heading">
          <h4>Bronnen bij deze claim</h4>
          <button type="button" className="text-button" onClick={() => setAdding(!adding)}>
            Zelf toevoegen
          </button>
        </div>
        <p className="small-notice" id={`source-search-help-${claim.id}`}>
          Bij het zoeken wordt je zoekterm gedeeld met Wikipedia en Crossref.
        </p>
        <form
          className="search-form"
          aria-describedby={`source-search-help-${claim.id}`}
          onSubmit={(event) => {
            event.preventDefault();
            void searchSources();
          }}
        >
          <input
            aria-label={`Zoekterm voor claim ${index + 1}`}
            required
            minLength={2}
            maxLength={300}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          <button
            className="button small"
            disabled={search.kind === 'loading'}
            aria-label={`Zoek bronnen voor claim ${index + 1}`}
          >
            Zoek bronnen
          </button>
        </form>
        {search.kind === 'idle' && claim.sources.length === 0 && (
          <p className="no-sources">{newInView ? 'Nog niet gezocht' : 'Geen bronnen opgeslagen'}</p>
        )}
        {search.kind === 'loading' && (
          <p role="status" className="search-notice">
            Bronnen zoeken…
          </p>
        )}
        {search.kind === 'error' && (
          <p role="alert" className="search-notice">
            Bronnen zoeken mislukt. {search.message}
          </p>
        )}
        {search.kind === 'result' && search.warnings.length > 0 && (
          <p role="alert" className="search-notice">
            Bronprovider kon niet antwoorden. {search.warnings.join(' ')}
          </p>
        )}
        {search.kind === 'result' && search.found === 0 && search.warnings.length < 2 && (
          <p role="status" className="search-notice">
            {search.warnings.length
              ? 'Geen resultaten bij de beschikbare provider'
              : 'Geen resultaten voor deze zoekterm'}
          </p>
        )}
        {adding && (
          <SourceForm
            initial={{ title: '', url: '', excerpt: '', notes: '' }}
            onCancel={() => setAdding(false)}
            onSave={async (source) => {
              await api(`/claims/${claim.id}/sources`, {
                method: 'POST',
                body: JSON.stringify(source),
              });
              setAdding(false);
              await refresh();
            }}
          />
        )}
        {claim.sources.length > 0 && (
          <p className="small-notice">Gevonden bronnen en eigen toevoegingen</p>
        )}
        {claim.sources.map((source) => (
          <SourceCard key={source.id} source={source} refresh={refresh} onError={onError} />
        ))}
      </section>
    </article>
  );
}
