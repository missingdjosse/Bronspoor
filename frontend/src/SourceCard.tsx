import { useState } from 'react';
import type { Source } from './types';
import { api } from './api';
import { Icon } from './Icon';

type SourceFields = Pick<Source, 'title' | 'url' | 'excerpt' | 'notes'>;
const sourceTypes: Record<string, string> = {
  'journal-article': 'Tijdschriftartikel',
  'book-chapter': 'Boekhoofdstuk',
  book: 'Boek',
  'proceedings-article': 'Conferentiebijdrage',
  report: 'Rapport',
  'posted-content': 'Online publicatie',
  dataset: 'Dataset',
};

export function SourceReference({ source, recent }: { source: Source; recent: boolean }) {
  const publication = source.provider === 'Handmatig' ? null : source.metadata?.publication;
  const year = source.provider === 'Handmatig' ? null : source.metadata?.year;
  return (
    <>
      <a href={source.url} target="_blank" rel="noopener noreferrer">
        {source.title} <Icon name="arrow" size={13} />
      </a>
      <small>
        {[
          source.provider,
          publication || new URL(source.url).hostname,
          year,
          source.query ? (recent ? 'Nieuw opgeslagen' : 'Eerder opgeslagen') : null,
        ]
          .filter(Boolean)
          .join(' · ')}
      </small>
    </>
  );
}

export function SourceForm({
  initial,
  onSave,
  onCancel,
}: {
  initial: SourceFields;
  onSave: (fields: SourceFields) => Promise<void>;
  onCancel: () => void;
}) {
  const [fields, setFields] = useState<SourceFields>(() => ({
    title: initial.title,
    url: initial.url,
    excerpt: initial.excerpt,
    notes: initial.notes,
  }));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  return (
    <form
      className="edit-form"
      onSubmit={async (event) => {
        event.preventDefault();
        setBusy(true);
        setError('');
        try {
          await onSave(fields);
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Opslaan mislukt.');
        } finally {
          setBusy(false);
        }
      }}
    >
      <label>
        Titel
        <input
          required
          maxLength={1000}
          value={fields.title}
          onChange={(e) => setFields({ ...fields, title: e.target.value })}
        />
      </label>
      <label>
        Bronlink
        <input
          required
          type="url"
          pattern="https?://.*"
          value={fields.url}
          onChange={(e) => setFields({ ...fields, url: e.target.value })}
          placeholder="https://…"
        />
      </label>
      <label>
        Beschrijving
        <textarea
          maxLength={10000}
          value={fields.excerpt}
          onChange={(e) => setFields({ ...fields, excerpt: e.target.value })}
        />
      </label>
      <label>
        Notities
        <textarea
          maxLength={10000}
          value={fields.notes}
          onChange={(e) => setFields({ ...fields, notes: e.target.value })}
        />
      </label>
      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}
      <div className="button-row">
        <button className="button small" disabled={busy}>
          Opslaan
        </button>
        <button type="button" className="text-button" disabled={busy} onClick={onCancel}>
          Annuleren
        </button>
      </div>
    </form>
  );
}

export function SourceCard({
  source,
  previouslySaved,
  refresh,
  onError,
}: {
  source: Source;
  previouslySaved: boolean;
  refresh: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const metadata = source.metadata;
  const publicationDetails = [
    metadata?.authors?.join(', '),
    metadata?.publication,
    metadata?.organization,
    metadata?.year,
  ].filter(Boolean);
  const sourceType =
    source.provider === 'Wikipedia'
      ? 'Encyclopedie · achtergrondcontext'
      : source.provider === 'Crossref'
        ? (sourceTypes[metadata?.source_type ?? ''] ?? metadata?.source_type) ||
          'Publicatiemetadata'
        : 'Eigen bron';
  const matches = [
    metadata?.title_terms?.length ? `Titel: ${metadata.title_terms.join(', ')}` : '',
    metadata?.abstract_terms?.length ? `Abstract: ${metadata.abstract_terms.join(', ')}` : '',
  ].filter(Boolean);
  const relevance = metadata?.relevance;
  const signalLabels = { subject: 'Onderwerp', term: 'Vakterm', relation: 'Relatie' };
  return (
    <div className="source-card" id={`source-${source.id}`}>
      <div className="source-meta">
        <span>
          {source.provider === 'Handmatig'
            ? 'Handmatig · link niet gecontroleerd'
            : source.provider}
          {source.query && previouslySaved ? ' · Eerder opgeslagen' : ''}
        </span>
        <span>Opgehaald: {new Date(source.retrieved_at).toLocaleDateString('nl-BE')}</span>
      </div>
      {editing ? (
        <SourceForm
          initial={source}
          onCancel={() => setEditing(false)}
          onSave={async (fields) => {
            await api(`/sources/${source.id}`, { method: 'PATCH', body: JSON.stringify(fields) });
            setEditing(false);
            await refresh();
          }}
        />
      ) : (
        <>
          <a className="source-title" href={source.url} target="_blank" rel="noopener noreferrer">
            <span>{source.title}</span>
            <span className="open-source">
              Open bron <Icon name="arrow" size={15} />
            </span>
          </a>
          <span className="source-domain">{new URL(source.url).hostname}</span>
          <p>{sourceType}</p>
          {source.provider !== 'Handmatig' && publicationDetails.length > 0 && (
            <p className="publication-details">{publicationDetails.join(' · ')}</p>
          )}
          {source.excerpt && <p>{source.excerpt}</p>}
          {source.notes && <p className="source-note">Jouw notitie: {source.notes}</p>}
          {source.query && (
            <details>
              <summary>Waarom gevonden?</summary>
              <p>
                {source.provider === 'Handmatig'
                  ? 'Zoekterm van de oorspronkelijke koppeling'
                  : 'Providerquery'}
                : {source.query}
              </p>
              {relevance ? (
                <>
                  <p>Zoekscore van het oorspronkelijke resultaat: {relevance.score}</p>
                  <ul className="source-signals">
                    {relevance.signals.map((signal, index) => (
                      <li key={index}>
                        {signalLabels[signal.kind]} ·{' '}
                        {signal.field === 'title' ? 'Titel' : 'Beschrijving of abstract'}:{' '}
                        {signal.match}
                      </li>
                    ))}
                  </ul>
                </>
              ) : (
                <p>Bij deze eerdere zoekactie is geen gedeelde relevantiescore bewaard.</p>
              )}
              {metadata?.search_url && metadata.search_url !== source.url && (
                <a href={metadata.search_url} target="_blank" rel="noopener noreferrer">
                  Oorspronkelijk zoekresultaat
                </a>
              )}
              {!relevance && source.provider === 'Wikipedia' && (
                <p>Wikipedia vond deze pagina in zijn zoekindex.</p>
              )}
              {!relevance && source.provider === 'Crossref' && (
                <p>{matches.join(' · ') || 'Gevonden in de bibliografische index van Crossref.'}</p>
              )}
              {source.provider === 'Crossref' && metadata?.doi && <p>DOI: {metadata.doi}</p>}
              {source.provider === 'Crossref' &&
                metadata?.original_url &&
                metadata.original_url !== source.url && (
                  <a href={metadata.original_url} target="_blank" rel="noopener noreferrer">
                    Oorspronkelijke publicatielink
                  </a>
                )}
              <p>Opgehaald: {new Date(source.retrieved_at).toLocaleString('nl-BE')}</p>
              <p>Oorspronkelijke metadata blijven bewaard in de JSON-export, ook na bewerking.</p>
            </details>
          )}
          <div className="source-actions">
            <button className="text-button" onClick={() => setEditing(true)}>
              Bewerken
            </button>
            <button
              disabled={deleting}
              className="text-button muted"
              onClick={async () => {
                setDeleting(true);
                try {
                  await api(`/sources/${source.id}`, { method: 'DELETE' });
                  await refresh();
                } catch (err) {
                  onError(err instanceof Error ? err.message : 'Verwijderen mislukt.');
                } finally {
                  setDeleting(false);
                }
              }}
            >
              Verwijderen
            </button>
          </div>
        </>
      )}
    </div>
  );
}
