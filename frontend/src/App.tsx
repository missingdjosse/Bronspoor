import { useCallback, useEffect, useRef, useState } from 'react';
import { api, time } from './api';
import { ClaimCard } from './ClaimCard';
import { Icon } from './Icon';
import { Recorder } from './Recorder';
import { Transcript } from './Transcript';
import type { Health, RecordingDetail, RecordingSummary, Selection } from './types';

const statusLabels = {
  queued: 'In de wachtrij',
  transcribing: 'Audio wordt getranscribeerd',
  ready: 'Transcript gereed',
  failed: 'Transcriptie mislukt',
};
const languageNames = new Intl.DisplayNames(['nl-BE'], { type: 'language' });
export default function App() {
  const [recordings, setRecordings] = useState<RecordingSummary[]>([]);
  const [current, setCurrent] = useState<RecordingDetail | null>(null);
  const [health, setHealth] = useState<Health | null>(null);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [uploading, setUploading] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [activeClaim, setActiveClaim] = useState<string | null>(null);
  const [filter, setFilter] = useState('all');
  const [deleteConfirm, setDeleteConfirm] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const player = useRef<HTMLAudioElement>(null);
  const currentId = useRef<string | null>(null);
  const loadSequence = useRef(0);
  currentId.current = current?.id ?? null;

  const fail = useCallback((message: string) => setError(message), []);
  const refresh = useCallback(async () => {
    const id = currentId.current;
    if (!id) return;
    const result = await api<RecordingDetail>(`/recordings/${id}`);
    if (currentId.current === id) setCurrent(result);
  }, []);
  const loadList = useCallback(async () => {
    setRecordings(await api<RecordingSummary[]>('/recordings'));
  }, []);
  const open = useCallback(
    async (id: string) => {
      const sequence = ++loadSequence.current;
      try {
        const result = await api<RecordingDetail>(`/recordings/${id}`);
        if (sequence !== loadSequence.current) return;
        setCurrent(result);
        setActiveClaim(null);
        setNotice('');
        setDeleteConfirm(false);
        setFilter('all');
      } catch (err) {
        fail(err instanceof Error ? err.message : 'Laden mislukt.');
      }
    },
    [fail],
  );
  useEffect(() => {
    let cancelled = false;
    void Promise.all([api<Health>('/health'), api<RecordingSummary[]>('/recordings')])
      .then(([config, list]) => {
        if (cancelled) return;
        setHealth(config);
        setRecordings(list);
        if (list.length) void open(list[0].id);
      })
      .catch((err) => {
        if (!cancelled)
          fail(
            `Backend niet bereikbaar. Start FastAPI op poort 8000. ${err instanceof Error ? err.message : ''}`,
          );
      });
    return () => {
      cancelled = true;
    };
  }, [open, fail]);
  const processing = current?.status === 'queued' || current?.status === 'transcribing';
  useEffect(() => {
    if (!processing) return;
    let cancelled = false;
    const timer = window.setInterval(() => {
      if (!cancelled)
        void refresh()
          .then(loadList)
          .catch((err) => {
            if (!cancelled) fail(err instanceof Error ? err.message : 'Status ophalen mislukt.');
          });
    }, 1800);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, [processing, refresh, loadList, fail]);

  async function upload(file: File) {
    if (file.size > 100 * 1024 * 1024) {
      fail('Het bestand is groter dan 100 MB.');
      return;
    }
    setUploading(true);
    setError('');
    setNotice('');
    try {
      const form = new FormData();
      form.append('file', file);
      const result = await api<RecordingDetail>('/recordings', { method: 'POST', body: form });
      ++loadSequence.current;
      setCurrent(result);
      setActiveClaim(null);
      setDeleteConfirm(false);
      setFilter('all');
      await loadList();
    } catch (err) {
      fail(err instanceof Error ? err.message : 'Upload mislukt.');
    } finally {
      setUploading(false);
    }
  }
  async function mark(selection: Selection) {
    if (!current) return;
    const id = current.id;
    try {
      const result = await api<RecordingDetail>(`/recordings/${id}/claims`, {
        method: 'POST',
        body: JSON.stringify(selection),
      });
      if (currentId.current === id) {
        setCurrent(result);
        setActiveClaim(
          result.claims.find(
            (c) =>
              c.segment_id === selection.segment_id &&
              c.start_char === selection.start_char &&
              c.quote === selection.quote,
          )?.id ?? null,
        );
        setFilter('all');
      }
    } catch (err) {
      fail(err instanceof Error ? err.message : 'Markeren mislukt.');
    }
  }
  const activeSegment = current?.claims.find((c) => c.id === activeClaim)?.segment_id ?? null;
  function selectClaim(id: string) {
    setActiveClaim(id);
    setFilter('all');
    const claim = current?.claims.find((c) => c.id === id);
    if (claim)
      document
        .getElementById(`segment-${claim.segment_id}`)
        ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    window.setTimeout(
      () =>
        document
          .getElementById(`claim-${id}`)
          ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }),
      0,
    );
  }
  const visibleClaims =
    current?.claims.filter(
      (c) =>
        filter === 'all' ||
        (filter === 'open'
          ? c.status === 'open' || c.status === 'investigating'
          : c.status === filter),
    ) ?? [];
  const sourcesCount =
    current?.claims.reduce((total, claim) => total + claim.sources.length, 0) ?? 0;
  return (
    <>
      <header className="site-header">
        <a href="/" className="brand" aria-label="Bronspoor startpagina">
          <span className="brand-symbol">
            <span />
            <span />
            <span />
          </span>
          bronspoor<span className="beta">PROTOTYPE</span>
        </a>
        <div className="header-right">
          <span className="local-indicator" />
          Lokale werkruimte
          <span className="header-divider" />
          <span>Voor de journalist. Door de journalist.</span>
        </div>
      </header>
      <main>
        <section className="intro">
          <div>
            <div className="eyebrow">
              <span />
              VAN AUDIO NAAR INZICHT
            </div>
            <h1>
              Elk verhaal begint
              <br />
              met een <em>goed spoor.</em>
            </h1>
            <p>
              Luister aandachtig. Markeer wat ertoe doet.
              <br />
              Onderzoek de feiten, met de regie in eigen handen.
            </p>
          </div>
        </section>
        <section className="import-bar" aria-label="Audio toevoegen">
          <div className="import-info">
            <span className="icon-box">
              <Icon name="upload" size={22} />
            </span>
            <div>
              <h2>Begin met je audio</h2>
              <p>WAV, MP3, M4A, MP4, OGG, WebM of FLAC · max. 100 MB / 30 min.</p>
            </div>
          </div>
          <div className="button-row">
            <Recorder onFile={(file) => void upload(file)} disabled={uploading} onError={fail} />
            <button className="button" disabled={uploading} onClick={() => input.current?.click()}>
              <Icon name="plus" />
              {uploading ? 'Audio uploaden…' : 'Audio uploaden'}
            </button>
          </div>
          <input
            ref={input}
            type="file"
            aria-label="Audiobestand kiezen"
            className="visually-hidden"
            accept=".wav,.mp3,.m4a,.mp4,.ogg,.webm,.flac"
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void upload(file);
              event.target.value = '';
            }}
          />
        </section>
        {error && (
          <div role="alert" className="notice error">
            <span>{error}</span>
            <button
              className="icon-button"
              aria-label="Foutmelding sluiten"
              onClick={() => setError('')}
            >
              <Icon name="close" />
            </button>
          </div>
        )}
        {notice && (
          <div role="status" className="notice info">
            <span>{notice}</span>
            <button
              className="icon-button"
              aria-label="Melding sluiten"
              onClick={() => setNotice('')}
            >
              <Icon name="close" />
            </button>
          </div>
        )}
        <section className="workspace" aria-label="Journalistieke werkruimte">
          <div className="workspace-top">
            <div className="workspace-label">
              <span className="live-dot" />
              WERKRUIMTE
            </div>
            <div className="workspace-tools">
              {recordings.length > 0 && (
                <select
                  aria-label="Kies opname"
                  value={current?.id ?? ''}
                  onChange={(event) => void open(event.target.value)}
                  disabled={uploading || suggesting}
                >
                  <option value="" disabled>
                    Kies een opname
                  </option>
                  {recordings.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
                </select>
              )}
              {current?.status === 'ready' && (
                <a className="text-button" href={`/api/recordings/${current.id}/export`} download>
                  <Icon name="download" size={16} />
                  Exporteer
                </a>
              )}
            </div>
          </div>
          {current && (
            <div className="audio-strip">
              <div className="audio-label">
                <Icon name="headphones" />
                <div>
                  <strong>{current.name}</strong>
                  <span>
                    {statusLabels[current.status]}
                    {current.duration != null ? ` · ${time(current.duration)}` : ''}
                    {current.language ? ` · Taal: ${languageNames.of(current.language)}` : ''}
                  </span>
                </div>
              </div>
              <audio
                key={current.id}
                ref={player}
                controls
                preload="metadata"
                src={`/api/recordings/${current.id}/audio`}
                aria-label="Audio afspelen"
              />
              {!processing && (
                <button
                  className="text-button muted"
                  onClick={() => setDeleteConfirm(!deleteConfirm)}
                >
                  Verwijderen
                </button>
              )}
            </div>
          )}
          {deleteConfirm && current && (
            <div className="notice warning">
              <span>
                Deze opname, het transcript en alle bijbehorende claims en bronnen definitief
                verwijderen?
              </span>
              <div className="button-row">
                <button
                  className="button small"
                  onClick={async () => {
                    try {
                      await api(`/recordings/${current.id}`, { method: 'DELETE' });
                      setCurrent(null);
                      setDeleteConfirm(false);
                      await loadList();
                    } catch (err) {
                      fail(err instanceof Error ? err.message : 'Verwijderen mislukt.');
                    }
                  }}
                >
                  Verwijderen
                </button>
                <button className="text-button" onClick={() => setDeleteConfirm(false)}>
                  Annuleren
                </button>
              </div>
            </div>
          )}
          {processing && (
            <div className="processing" role="status">
              <span className="spinner" />
              <div>
                <strong>{statusLabels[current.status]}…</strong>
                <p>
                  De eerste keer wordt het Whisper-model gedownload. Je kunt deze pagina later
                  opnieuw openen.
                </p>
              </div>
            </div>
          )}
          {current?.status === 'failed' && (
            <div className="notice error" role="alert">
              {current.error}
            </div>
          )}
          <div className="split-view">
            <section className="transcript-panel" aria-labelledby="transcript-heading">
              <div className="panel-header">
                <div>
                  <span className="step">01</span>
                  <h2 id="transcript-heading">Het transcript</h2>
                  {current?.segments.length ? (
                    <span className="count">{current.segments.length} passages</span>
                  ) : null}
                </div>
                <span className="panel-meta">
                  {current?.status === 'ready' ? 'Bewerkbaar' : 'Jouw startpunt'}
                </span>
              </div>
              {current?.segments.length ? (
                <Transcript
                  segments={current.segments}
                  claims={current.claims}
                  activeSegment={activeSegment}
                  onSelect={selectClaim}
                  onSeek={(seconds) => {
                    if (player.current) {
                      player.current.currentTime = seconds;
                      void player.current
                        .play()
                        .catch(() => fail('Afspelen mislukt. Gebruik de audiobediening.'));
                    }
                  }}
                  onMark={mark}
                  refresh={refresh}
                  onError={fail}
                />
              ) : (
                <div className="empty-state transcript-empty">
                  <div className="waveform" aria-hidden="true">
                    {[13, 27, 40, 23, 58, 74, 45, 91, 63, 36, 71, 51, 28, 43, 19, 30, 12].map(
                      (height, index) => (
                        <span key={index} style={{ height }} />
                      ),
                    )}
                  </div>
                  <span className="empty-kicker">EERST EVEN LUISTEREN</span>
                  <h3>Geef je verhaal een stem.</h3>
                  <p>
                    Upload een interview of neem een gesprek op.
                    <br />
                    Je transcript verschijnt hier, met tijdstempels.
                  </p>
                  <div className="privacy-note">
                    <Icon name="check" size={14} />
                    Transcriptie draait lokaal op je computer
                  </div>
                </div>
              )}
            </section>
            <section className="claims-panel" aria-labelledby="claims-heading">
              <div className="panel-header">
                <div>
                  <span className="step">02</span>
                  <h2 id="claims-heading">Claims & bronnen</h2>
                  <span className="count">{current?.claims.length ?? 0}</span>
                </div>
              </div>
              <div className="claims-toolbar">
                <div className="filters" role="group" aria-label="Claims filteren">
                  {[
                    ['all', 'Alles'],
                    ['open', 'Te onderzoeken'],
                    ['reviewed', 'Nagekeken'],
                  ].map(([key, label]) => (
                    <button
                      key={key}
                      className={filter === key ? 'filter active' : 'filter'}
                      onClick={() => setFilter(key)}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <button
                  className="suggest-button"
                  disabled={current?.status !== 'ready' || suggesting}
                  onClick={async () => {
                    if (!current) return;
                    const id = current.id;
                    setSuggesting(true);
                    setError('');
                    try {
                      const result = await api<{
                        recording: RecordingDetail;
                        scope: string;
                        added: number;
                      }>(`/recordings/${id}/suggest`, { method: 'POST' });
                      if (currentId.current === id) {
                        setCurrent(result.recording);
                        const summary =
                          result.added === 0
                            ? 'Geen nieuwe geschikte suggesties gevonden.'
                            : result.added === 1
                              ? '1 nieuwe suggestie toegevoegd.'
                              : `${result.added} nieuwe suggesties toegevoegd.`;
                        setNotice(`${summary} ${result.scope}`);
                      }
                    } catch (err) {
                      fail(err instanceof Error ? err.message : 'Suggesties mislukt.');
                    } finally {
                      setSuggesting(false);
                    }
                  }}
                >
                  <Icon name="spark" size={15} />
                  {suggesting
                    ? 'Analyseren…'
                    : health?.suggestion_provider === 'ollama'
                      ? 'AI-suggesties'
                      : 'Suggesties via regels'}
                </button>
              </div>
              <div className="claims-body">
                {visibleClaims.length ? (
                  visibleClaims.map((claim) => (
                    <ClaimCard
                      key={claim.id}
                      claim={claim}
                      index={current?.claims.indexOf(claim) ?? 0}
                      active={claim.id === activeClaim}
                      onSelect={() => selectClaim(claim.id)}
                      refresh={refresh}
                      onError={fail}
                    />
                  ))
                ) : (
                  <div className="empty-state claims-empty">
                    <span className="empty-icon">
                      <Icon name="search" size={28} />
                    </span>
                    <span className="empty-kicker">VOLG HET SPOOR</span>
                    <h3>
                      {current?.claims.length
                        ? 'Geen claims in dit filter.'
                        : 'Van uitspraak naar onderzoek.'}
                    </h3>
                    <p>
                      Markeer een passage in het transcript of vraag
                      <br />
                      suggesties op. Zoek daarna echte bronnen
                      <br />
                      en leg je eigen bevindingen vast.
                    </p>
                    <div className="empty-steps">
                      <span>Markeer</span>
                      <i>→</i>
                      <span>Onderzoek</span>
                      <i>→</i>
                      <span>Beoordeel</span>
                    </div>
                  </div>
                )}
              </div>
              <div className="editorial-note">
                <p>
                  Suggesties en bronnen helpen je bij het onderzoek. Jij beoordeelt de claim en de
                  relevantie van elke bron.
                </p>
              </div>
            </section>
          </div>
          <div className="workspace-footer">
            <span>
              <span className="local-indicator" />
              {current
                ? 'Wijzigingen worden na opslaan lokaal bewaard'
                : 'Audio en transcript blijven lokaal'}
            </span>
            <span>
              {current?.claims.length ?? 0} claims<span className="footer-dot">·</span>
              {sourcesCount} bronnen<span className="footer-dot">·</span>
              {health?.suggestion_provider === 'ollama'
                ? `Ollama · ${health.ollama_model}`
                : 'Suggesties via herkenningsregels'}
            </span>
          </div>
        </section>
        <footer className="page-footer">
          <span>
            BRONSPOOR <span>/</span> MEER CONTEXT. STERKERE VERHALEN.
          </span>
          <p>
            Bronzoeken deelt je zoekterm met Wikipedia en Crossref.{' '}
            <strong>Jij beslist wat je opzoekt.</strong>
          </p>
        </footer>
      </main>
    </>
  );
}
