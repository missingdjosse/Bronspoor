import { useCallback, useEffect, useRef, useState } from 'react';
import { api, codePointOffset, time } from './api';
import { Icon } from './Icon';
import { claimOrigins, claimSpans } from './types';
import type { Claim, Segment, Selection } from './types';

export function Transcript({
  segments,
  claims,
  activeSegments,
  extending,
  onCancelExtension,
  onSelectionChange,
  onSelect,
  onSeek,
  onMark,
  refresh,
  onError,
}: {
  segments: Segment[];
  claims: Claim[];
  activeSegments: string[];
  extending?: boolean;
  onCancelExtension?: () => void;
  onSelectionChange?: () => void;
  onSelect: (id: string) => void;
  onSeek: (seconds: number) => void;
  onMark: (selection: Selection) => Promise<boolean | void>;
  refresh: () => Promise<void>;
  onError: (message: string) => void;
}) {
  const [selection, setSelection] = useState<Selection | null>(null);
  const transcript = useRef<HTMLDivElement>(null);
  const selectionRevision = useRef(0);
  const [editing, setEditing] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const acknowledgeSelection = useCallback(() => {
    ++selectionRevision.current;
    onSelectionChange?.();
  }, [onSelectionChange]);
  useEffect(() => {
    function selectionChanged() {
      const range = window.getSelection();
      if (
        range?.anchorNode &&
        !range.isCollapsed &&
        transcript.current?.contains(range.anchorNode)
      ) {
        acknowledgeSelection();
      }
    }
    document.addEventListener('selectionchange', selectionChanged);
    return () => document.removeEventListener('selectionchange', selectionChanged);
  }, [acknowledgeSelection]);
  useEffect(() => {
    if (!globalThis.CSS?.highlights || typeof Highlight === 'undefined') return;
    // Paint saved ranges without replacing the text nodes of an in-progress selection.
    const highlights = new Highlight();
    for (const claim of claims) {
      if (claim.anchor_stale) continue;
      for (const span of claimSpans(claim)) {
        const node = document
          .getElementById(`segment-${span.segment_id}`)
          ?.querySelector('.segment-text')?.firstChild;
        if (!(node instanceof Text)) continue;
        const characters = Array.from(node.data);
        if (characters.slice(span.start_char, span.end_char).join('') !== span.quote) continue;
        const start = characters.slice(0, span.start_char).join('').length;
        const range = document.createRange();
        range.setStart(node, start);
        range.setEnd(node, start + span.quote.length);
        highlights.add(range);
      }
    }
    CSS.highlights.set('transcript-claims', highlights);
    return () => {
      CSS.highlights.delete('transcript-claims');
    };
  }, [claims, segments, editing]);
  function capture(element: HTMLElement, target: EventTarget) {
    if (target instanceof Element && target.closest('button, input, textarea, select, a')) return;
    const selected = window.getSelection();
    if (!selected || selected.rangeCount === 0 || selected.isCollapsed) {
      setSelection(null);
      return;
    }
    const range = selected.getRangeAt(0);
    const paragraphs = Array.from(element.querySelectorAll<HTMLElement>('.segment-text'));
    const first = paragraphs.findIndex((paragraph) => paragraph.contains(range.startContainer));
    const last = paragraphs.findIndex((paragraph) => paragraph.contains(range.endContainer));
    if (first < 0 || last < first) {
      setSelection(null);
      return;
    }
    function offsetWithin(paragraph: HTMLElement, node: Node, offset: number) {
      const prefix = document.createRange();
      prefix.selectNodeContents(paragraph);
      prefix.setEnd(node, offset);
      return codePointOffset(paragraph.textContent ?? '', prefix.toString().length);
    }
    const selectedParagraphs = paragraphs.slice(first, last + 1);
    const spans = selectedParagraphs.flatMap((paragraph, index) => {
      const characters = Array.from(paragraph.textContent ?? '');
      const start =
        index === 0 ? offsetWithin(paragraph, range.startContainer, range.startOffset) : 0;
      const end =
        index === selectedParagraphs.length - 1
          ? offsetWithin(paragraph, range.endContainer, range.endOffset)
          : characters.length;
      return end > start && paragraph.dataset.segmentId
        ? [
            {
              segment_id: paragraph.dataset.segmentId,
              start_char: start,
              end_char: end,
              quote: characters.slice(start, end).join(''),
            },
          ]
        : [];
    });
    acknowledgeSelection();
    setSelection(spans.some((span) => span.quote.trim()) ? { spans } : null);
  }
  const selectedQuote = selection?.spans.map((span) => span.quote).join('\n') ?? '';
  return (
    <div
      className="transcript-body"
      ref={transcript}
      onPointerDownCapture={(event) => {
        if (event.target instanceof Element && event.target.closest('.segment-text'))
          acknowledgeSelection();
      }}
      onMouseUp={(event) => capture(event.currentTarget, event.target)}
      onTouchEnd={(event) => capture(event.currentTarget, event.target)}
      onKeyUp={(event) => capture(event.currentTarget, event.target)}
    >
      <p className="panel-hint">
        <Icon name="bookmark" size={15} />
        {extending
          ? 'Selecteer het ruimere bereik, inclusief de bestaande claim.'
          : 'Selecteer tekst in één of meer passages om een claim te markeren.'}
        {extending && (
          <button type="button" className="text-button" onClick={onCancelExtension}>
            Annuleren
          </button>
        )}
      </p>
      {segments.map((segment) => {
        const linked = claims.filter((c) =>
          claimSpans(c).some((span) => span.segment_id === segment.id),
        );
        const active = activeSegments.includes(segment.id);
        return (
          <article
            id={`segment-${segment.id}`}
            key={segment.id}
            tabIndex={-1}
            className={`segment${linked.some((claim) => !claim.anchor_stale) ? ' has-claims' : ''}${active ? ' selected' : ''}`}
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
                  <p className="segment-text" data-segment-id={segment.id} tabIndex={0}>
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
                    {linked.map((claim) => {
                      const label = `Claim ${claims.indexOf(claim) + 1}`;
                      return (
                        <button
                          className="segment-claim"
                          key={claim.id}
                          onClick={() => onSelect(claim.id)}
                          aria-label={`${label} · ${claimOrigins[claim.origin]}${claim.anchor_stale ? ' · Transcript gewijzigd' : ''}`}
                        >
                          <Icon name="bookmark" size={12} />
                          {label}
                          {claim.anchor_stale && (
                            <span className="warning">· Transcript gewijzigd</span>
                          )}
                        </button>
                      );
                    })}
                    <button
                      className="text-button muted mark-all"
                      aria-label="Hele passage markeren"
                      disabled={busy || extending}
                      onClick={() =>
                        void onMark({
                          spans: [
                            {
                              segment_id: segment.id,
                              start_char: 0,
                              end_char: Array.from(segment.text).length,
                              quote: segment.text,
                            },
                          ],
                        })
                      }
                    >
                      Markeer passage
                    </button>
                  </div>
                </>
              )}
              {selection?.spans.at(-1)?.segment_id === segment.id && (
                <div className="selection-bar">
                  <span>
                    “{selectedQuote.slice(0, 75)}
                    {selectedQuote.length > 75 ? '…' : ''}”
                  </span>
                  <button
                    className="button small"
                    disabled={busy}
                    onClick={async () => {
                      const revision = selectionRevision.current;
                      setBusy(true);
                      try {
                        if (
                          (await onMark(selection)) !== false &&
                          revision === selectionRevision.current
                        ) {
                          setSelection(null);
                          window.getSelection()?.removeAllRanges();
                        }
                      } finally {
                        setBusy(false);
                      }
                    }}
                  >
                    <Icon name="plus" size={15} />
                    {extending ? 'Context uitbreiden' : 'Markeer claim'}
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
