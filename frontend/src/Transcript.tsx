import { useEffect, useState } from 'react';
import { api, codePointOffset, time } from './api';
import { Icon } from './Icon';
import { claimOrigins } from './types';
import type { Claim, Segment, Selection } from './types';

export function Transcript({
  segments,
  claims,
  activeSegment,
  onSelect,
  onSeek,
  onMark,
  refresh,
  onError,
}: {
  segments: Segment[];
  claims: Claim[];
  activeSegment: string | null;
  onSelect: (id: string) => void;
  onSeek: (seconds: number) => void;
  onMark: (selection: Selection) => Promise<void>;
  refresh: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!globalThis.CSS?.highlights || typeof Highlight === 'undefined') return;
    // Paint saved ranges without replacing the text nodes of an in-progress selection.
    const highlights = new Highlight();
    for (const claim of claims) {
      if (claim.anchor_stale) continue;
      const node = document
        .getElementById(`segment-${claim.segment_id}`)
        ?.querySelector('.segment-text')?.firstChild;
      if (!(node instanceof Text)) continue;
      const characters = Array.from(node.data);
      if (characters.slice(claim.start_char, claim.end_char).join('') !== claim.quote) continue;
      const start = characters.slice(0, claim.start_char).join('').length;
      const range = document.createRange();
      range.setStart(node, start);
      range.setEnd(node, start + claim.quote.length);
      highlights.add(range);
    }
    CSS.highlights.set('transcript-claims', highlights);
    return () => {
      CSS.highlights.delete('transcript-claims');
    };
  }, [claims, segments, editing]);
  function capture(segment: Segment, element: HTMLElement) {
    const selected = window.getSelection();
    if (!selected || selected.rangeCount === 0 || selected.isCollapsed) {
      setSelection(null);
      return;
    }
    const range = selected.getRangeAt(0);
    if (!element.contains(range.startContainer) || !element.contains(range.endContainer)) {
      setSelection(null);
      return;
    }
    const before = range.cloneRange();
    before.selectNodeContents(element);
    before.setEnd(range.startContainer, range.startOffset);
    const raw = range.toString();
    const quote = raw.trim();
    if (!quote) {
      setSelection(null);
      return;
    }
    const offset = before.toString().length + raw.indexOf(quote);
    const start = codePointOffset(segment.text, offset);
    setSelection({
      segment_id: segment.id,
      start_char: start,
      end_char: start + Array.from(quote).length,
      quote,
    });
  }
  return (
    <div className="transcript-body">
      <p className="panel-hint">
        <Icon name="bookmark" size={15} />
        Selecteer tekst in één passage om een claim te markeren.
      </p>
      {segments.map((segment) => {
        const linked = claims.filter((c) => c.segment_id === segment.id);
        return (
          <article
            id={`segment-${segment.id}`}
            key={segment.id}
            tabIndex={-1}
            className={`segment${linked.some((claim) => !claim.anchor_stale) ? ' has-claims' : ''}${activeSegment === segment.id ? ' selected' : ''}`}
          >
            <button
              className="timestamp"
              aria-label={`Speel audio vanaf ${time(segment.start)}`}
              onClick={() => onSeek(segment.start)}
            >
              {time(segment.start)}
            </button>
            <div className="segment-content">
              {editing === segment.id ? (
                <form
                  className="edit-form"
                  onSubmit={async (event) => {
                    event.preventDefault();
                    setBusy(true);
                    try {
                      await api(`/segments/${segment.id}`, {
                        method: 'PATCH',
                        body: JSON.stringify({ text }),
                      });
                      setEditing(null);
                      setSelection(null);
                      await refresh();
                    } catch (err) {
                      onError(err instanceof Error ? err.message : 'Opslaan mislukt.');
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  <label>
                    Passage bewerken
                    <textarea
                      autoFocus
                      required
                      maxLength={10000}
                      value={text}
                      onChange={(event) => setText(event.target.value)}
                    />
                  </label>
                  <p className="small-notice">
                    Tijdstempels blijven bij de oorspronkelijke audio. Bestaande claims bewaren hun
                    originele citaat.
                  </p>
                  <div className="button-row">
                    <button className="button small" disabled={busy}>
                      Opslaan
                    </button>
                    <button
                      type="button"
                      className="text-button"
                      disabled={busy}
                      onClick={() => setEditing(null)}
                    >
                      Annuleren
                    </button>
                  </div>
                </form>
              ) : (
                <>
                  <p
                    className="segment-text"
                    onMouseUp={(event) => capture(segment, event.currentTarget)}
                    onTouchEnd={(event) => capture(segment, event.currentTarget)}
                    onKeyUp={(event) => capture(segment, event.currentTarget)}
                    tabIndex={0}
                  >
                    {segment.text}
                  </p>
                  <div className="segment-actions">
                    <button
                      className="text-button muted"
                      onClick={() => {
                        setEditing(segment.id);
                        setText(segment.text);
                        setSelection(null);
                      }}
                    >
                      Bewerken
                    </button>
                    {linked.map((claim) => (
                      <button
                        className={`segment-claim ${claim.origin === 'manual' ? '' : 'suggested'}`}
                        key={claim.id}
                        onClick={() => onSelect(claim.id)}
                      >
                        <Icon name="bookmark" size={12} />
                        Claim {claims.indexOf(claim) + 1}
                        {' · '}
                        {claimOrigins[claim.origin]}
                      </button>
                    ))}
                    <button
                      className="text-button muted mark-all"
                      disabled={busy}
                      onClick={() =>
                        void onMark({
                          segment_id: segment.id,
                          start_char: 0,
                          end_char: Array.from(segment.text).length,
                          quote: segment.text,
                        })
                      }
                    >
                      Hele passage markeren
                    </button>
                  </div>
                </>
              )}
              {selection?.segment_id === segment.id && (
                <div className="selection-bar">
                  <span>
                    “{selection.quote.slice(0, 75)}
                    {selection.quote.length > 75 ? '…' : ''}”
                  </span>
                  <button
                    className="button small"
                    disabled={busy}
                    onClick={async () => {
                      setBusy(true);
                      try {
                        await onMark(selection);
                        setSelection(null);
                        window.getSelection()?.removeAllRanges();
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <Icon name="plus" size={15} />
                    Markeer claim
                  </button>
                </div>
              )}
            </div>
          </article>
        );
      })}
    </div>
  );
}
