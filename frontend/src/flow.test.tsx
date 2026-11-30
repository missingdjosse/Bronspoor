import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from './App';
import { ClaimCard } from './ClaimCard';
import { codePointOffset } from './api';
import { Recorder } from './Recorder';
import { Transcript } from './Transcript';
import type { Claim, RecordingDetail, SearchResult, Source } from './types';

function fixture(): RecordingDetail {
  return {
    id: 'r1',
    name: 'Interview.wav',
    status: 'ready',
    error: null,
    analysis_status: 'idle',
    analysis_provider: null,
    analysis_error: null,
    duration: 8,
    language: 'nl',
    created_at: '2026-11-29T12:00:00Z',
    segments: [
      {
        id: 's1',
        recording_id: 'r1',
        start: 0,
        end: 8,
        text: 'De bevolking is met 20 procent gestegen.',
      },
    ],
    claims: [],
  };
}

describe('Journalistieke werkruimte', () => {
  it.each(['same claim', 'different claim'] as const)(
    'keeps the newer search active when an older one finishes last on the %s',
    async (target) => {
      const user = userEvent.setup();
      const recording = fixture();
      const scope = recording.segments[0];
      const first: Claim = {
        id: 'a',
        recording_id: recording.id,
        segment_id: scope.id,
        start_char: 0,
        end_char: scope.text.length,
        quote: scope.text,
        text: scope.text,
        reason: 'Controleer de meting.',
        query: scope.text,
        origin: 'manual',
        status: 'open',
        notes: '',
        anchor_stale: false,
        sources: [],
      };
      const second = {
        ...first,
        id: 'b',
        quote: 'Een tweede controlepunt',
        query: 'materiaal treksterkte',
        sources: [],
      };
      const stored: Source = {
        id: 'old',
        claim_id: first.id,
        title: 'Eerder bekeken bron',
        url: 'https://example.org/old',
        excerpt: '',
        provider: 'Wikipedia',
        query: 'vroegere zoekterm',
        retrieved_at: '2026-11-29T12:00:00Z',
        notes: 'Mijn bewaarde notitie',
        provenance: '{}',
      };
      first.sources = [stored];
      recording.claims = [first, second];
      const active = target === 'same claim' ? first : second;
      let failRefresh = false;
      let holdRefresh = false;
      let viewToken!: () => void;
      let resumeRefresh!: () => void;
      const refreshStarted = new Promise<void>((resolve) => {
        viewToken = resolve;
      });
      const refreshGate = new Promise<void>((resolve) => {
        resumeRefresh = resolve;
      });
      let release!: () => void;
      let started!: () => void;
      const gate = new Promise<void>((resolve) => {
        release = resolve;
      });
      const inFlight = new Promise<void>((resolve) => {
        started = resolve;
      });
      const response = (data: unknown) => new Response(JSON.stringify(data));
      vi.stubGlobal(
        'fetch',
        vi.fn(async (url: string, init?: RequestInit) => {
          if (url === '/api/recordings') return response([recording]);
          if (url === '/api/recordings/r1') {
            if (failRefresh) {
              failRefresh = false;
              return new Response(null, { status: 503 });
            }
            if (holdRefresh) {
              holdRefresh = false;
              viewToken();
              await refreshGate;
            }
            return response(recording);
          }
          if (url === '/api/claims/a' && init?.method === 'PATCH') {
            const payload = JSON.parse(String(init.body));
            expect(payload).not.toHaveProperty('query');
            Object.assign(first, payload);
            return response(first);
          }
          if (url.endsWith('/search')) {
            const claim = url.includes('/claims/a/') ? first : second;
            const { query, subject } = JSON.parse(String(init?.body));
            claim.query = query;
            const late = query === 'staal vorige zoekterm';
            if (late) {
              started();
              await gate;
            } else {
              expect(claim).toBe(active);
              expect(subject).toBe('staal');
            }
            const hit = {
              ...stored,
              id: late ? 'late' : 'new',
              claim_id: claim.id,
              query,
              url: late ? 'https://example.org/late' : 'https://example.org/new',
              title: late ? 'Vertraagde zoektreffer' : 'Nieuwe technische bron',
              notes: '',
            };
            const duplicate = claim.sources.some((source) => source.id === hit.id);
            if (!duplicate) claim.sources.push(hit);
            const result: SearchResult = {
              found: 1,
              new_source_ids: duplicate ? [] : [hit.id],
              providers: [
                {
                  provider: 'Wikipedia',
                  query,
                  requested: 12,
                  received: late ? 9 : 4,
                  relevant: 1,
                  filtered: late ? 8 : 3,
                  error: null,
                },
              ],
            };
            return response(result);
          }
          return response({ status: 'ok', suggestion_provider: 'heuristic' });
        }),
      );
      render(<App />);
      const firstCard = await screen.findByRole('article', { name: first.quote });
      if (active === first) {
        await user.click(within(firstCard).getByText('Details en bewerken'));
        await user.click(within(firstCard).getByRole('button', { name: 'Claim bewerken' }));
        await user.type(
          within(firstCard).getByLabelText('Jouw notities'),
          'Mijn nieuwe claimnotitie',
        );
      }
      await user.click(within(firstCard).getByRole('button', { name: 'Alle bronnen' }));
      const firstTerm = within(firstCard).getByRole('textbox', { name: 'Zoekterm voor claim 1' });
      expect(firstTerm).toHaveValue(first.quote);
      await user.clear(firstTerm);
      await user.type(firstTerm, 'staal vorige zoekterm');
      await user.click(
        within(firstCard).getByRole('button', { name: 'Zoek bronnen voor claim 1' }),
      );
      await inFlight;
      if (active === second)
        await user.click(screen.getByRole('button', { name: /Een tweede controlepunt/ }));
      const activeCard = screen.getByRole('article', { name: active.quote });
      if (active === second)
        await user.click(within(activeCard).getByRole('button', { name: 'Zoek bronnen' }));
      const nextTerm = within(activeCard).getByRole('textbox', { name: /Zoekterm voor claim/ });
      await user.clear(nextTerm);
      await user.type(nextTerm, 'staal technische zoekterm');
      await user.type(within(activeCard).getByRole('textbox', { name: /Onderwerp/ }), 'staal');
      await user.click(within(activeCard).getByRole('button', { name: /Zoek bronnen voor claim/ }));
      expect(
        await within(activeCard).findByRole('link', { name: /Nieuwe technische bron/ }),
      ).toBeVisible();
      if (active === first) {
        await user.click(within(firstCard).getByRole('button', { name: 'Opslaan' }));
        expect(await within(firstCard).findByText('Mijn nieuwe claimnotitie')).toBeVisible();
        expect(first.query).toBe('staal technische zoekterm');
      }
      failRefresh = active === first;
      holdRefresh = active === second;
      await act(async () => release());
      expect(nextTerm).toHaveValue('staal technische zoekterm');
      expect(
        within(activeCard).getByText(/4 ontvangen kandidaten.*1 voldoende relevant.*3 gefilterd/),
      ).toBeVisible();
      if (active === first) {
        expect(await within(activeCard).findByRole('alert')).toHaveTextContent(
          'Opgeslagen bronnen konden niet worden opgehaald.',
        );
        await user.click(
          within(activeCard).getByRole('button', { name: 'Bronnenlijst verversen' }),
        );
        const late = await within(activeCard).findByRole('link', {
          name: /Vertraagde zoektreffer/,
        });
        expect(
          within(late.closest('.source-card') as HTMLElement).getByText(/Eerder opgeslagen/),
        ).toBeVisible();
        expect(within(activeCard).getByText(/Mijn bewaarde notitie/)).toBeVisible();
      } else {
        await refreshStarted;
        failRefresh = true;
        await user.click(
          within(activeCard).getByRole('button', { name: /Zoek bronnen voor claim/ }),
        );
        expect(await within(activeCard).findByRole('alert')).toHaveTextContent(
          'Opgeslagen bronnen konden niet worden opgehaald.',
        );
        expect(
          within(activeCard).queryByRole('link', { name: /Vertraagde zoektreffer/ }),
        ).not.toBeInTheDocument();
        await act(async () => resumeRefresh());
        await user.click(screen.getByRole('button', { name: new RegExp(first.quote) }));
        expect(
          await within(firstCard).findByRole('link', { name: /Vertraagde zoektreffer/ }),
        ).toBeVisible();
        expect(within(firstCard).queryByText(/9 ontvangen kandidaten/)).not.toBeInTheDocument();
      }
    },
  );

  it('keeps the retry option when an older refresh succeeds after a newer refresh fails', async () => {
    const user = userEvent.setup();
    const segment = fixture().segments[0];
    const claim: Claim = {
      id: 'a',
      recording_id: 'r1',
      segment_id: segment.id,
      start_char: 0,
      end_char: segment.text.length,
      quote: segment.text,
      text: segment.text,
      reason: 'Controleer de meting.',
      query: 'staal treksterkte',
      origin: 'manual',
      status: 'open',
      notes: '',
      anchor_stale: false,
      sources: [],
    };
    let finishFirst!: () => void;
    const firstRefresh = new Promise<void>((resolve) => {
      finishFirst = resolve;
    });
    const refresh = vi
      .fn<() => Promise<void>>()
      .mockReturnValueOnce(firstRefresh)
      .mockRejectedValueOnce(new Error('refresh failed'));
    const search = vi.fn(async (_url: string, init: RequestInit) => {
      const { query } = JSON.parse(String(init.body));
      return new Response(JSON.stringify({ found: 1, new_source_ids: [query], providers: [] }));
    });
    vi.stubGlobal('fetch', search);
    render(
      <ClaimCard
        claim={claim}
        index={0}
        timestamp="0:00"
        hidden={false}
        newInView={false}
        onShowPassage={vi.fn()}
        onExtendContext={vi.fn()}
        onChangeStatus={vi.fn()}
        onError={vi.fn()}
        refresh={refresh}
      />,
    );
    await user.click(screen.getByRole('button', { name: 'Zoek bronnen' }));
    const searchButton = screen.getByRole('button', { name: /Zoek bronnen voor claim/ });
    await user.click(searchButton);
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    await user.type(screen.getByRole('textbox', { name: /Zoekterm voor claim/ }), ' drukbelasting');
    await user.click(searchButton);
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Opgeslagen bronnen konden niet worden opgehaald.',
    );
    await act(async () => finishFirst());
    expect(screen.getByRole('button', { name: 'Bronnenlijst verversen' })).toBeVisible();

    search.mockResolvedValueOnce(new Response(null, { status: 503 }));
    await user.click(searchButton);
    expect(await screen.findByText(/Bronnen zoeken mislukt/)).toBeVisible();
    const failedAttempt = search.mock.lastCall;
    await user.click(searchButton);
    await screen.findByRole('status', { name: 'Zoeksamenvatting' });
    expect(search.mock.lastCall?.[1].body).toBe(failedAttempt?.[1].body);
    expect(screen.queryByText(/Bronnen zoeken mislukt/)).not.toBeInTheDocument();
  });

  it('preserves a newer transcript selection when an earlier marking finishes', async () => {
    const segment = fixture().segments[0];
    let finish!: (saved: boolean) => void;
    const onMark = vi.fn(
      () =>
        new Promise<boolean>((resolve) => {
          finish = resolve;
        }),
    );
    render(
      <Transcript
        segments={[segment]}
        claims={[]}
        activeSegments={[]}
        onSelect={vi.fn()}
        onSeek={vi.fn()}
        onMark={onMark}
        refresh={vi.fn()}
        onError={vi.fn()}
      />,
    );
    const paragraph = screen.getByText(segment.text);
    function select(quote: string, release = true) {
      const start = segment.text.indexOf(quote);
      const range = document.createRange();
      range.setStart(paragraph.firstChild!, start);
      range.setEnd(paragraph.firstChild!, start + quote.length);
      window.getSelection()!.removeAllRanges();
      window.getSelection()!.addRange(range);
      if (release) fireEvent.mouseUp(paragraph);
      else fireEvent(document, new Event('selectionchange'));
    }
    select('De bevolking');
    await userEvent.click(screen.getByRole('button', { name: 'Markeer claim' }));
    select('20 procent', false);
    await act(async () => finish(true));
    expect(window.getSelection()!.toString()).toBe('20 procent');
    fireEvent.mouseUp(paragraph);
    expect(screen.getByText('“20 procent”')).toBeVisible();
  });

  it('allows manual marking while analysis runs and polls for suggestions without restarting it', async () => {
    const user = userEvent.setup();
    const recording = fixture();
    recording.analysis_status = 'running';
    recording.analysis_provider = 'heuristic';
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${input}`);
        let data: unknown = {};
        if (input === '/api/health') data = { status: 'ok', suggestion_provider: 'heuristic' };
        if (input === '/api/recordings') data = init?.method === 'POST' ? recording : [];
        if (input === '/api/recordings/r1') data = recording;
        if (input === '/api/recordings/r1/claims') {
          const { spans } = JSON.parse(String(init?.body));
          const [body] = spans;
          expect(body.quote).toBe(recording.segments[0].text);
          expect(body.end_char).toBe(Array.from(body.quote).length);
          recording.claims = [
            {
              ...body,
              spans,
              id: 'c1',
              recording_id: 'r1',
              text: body.quote,
              reason: 'Handmatig geselecteerd.',
              query: body.quote,
              origin: 'manual',
              status: 'open',
              notes: '',
              anchor_stale: false,
              sources: [],
            },
          ];
          data = recording;
        }
        return new Response(JSON.stringify(data), { status: init?.method === 'POST' ? 201 : 200 });
      }),
    );
    render(<App />);
    await screen.findByRole('heading', { name: 'Intelligence' });
    await user.upload(
      screen.getByLabelText('Audiobestand kiezen'),
      new File(['audio'], 'Interview.wav', { type: 'audio/wav' }),
    );
    await screen.findByText('De bevolking is met 20 procent gestegen.');
    await user.click(screen.getByRole('button', { name: 'Hele passage markeren' }));
    const card = await screen.findByRole('article', { name: recording.segments[0].text });
    expect(within(card).getByText('Handmatig gemarkeerd')).toBeVisible();
    expect(screen.getByText('Handmatig geselecteerd.')).toBeVisible();
    await user.click(within(card).getByRole('button', { name: 'Zoek bronnen' }));
    expect(within(card).getByRole('button', { name: 'Zoek bronnen voor claim 1' })).toBeEnabled();
    recording.claims.push({
      ...recording.claims[0],
      id: 'c2',
      spans: undefined,
      origin: 'heuristic',
      quote: '20 procent',
      start_char: 20,
      end_char: 30,
      text: '20 procent',
    });
    recording.analysis_status = 'completed';
    const list = screen.getByRole('list', { name: 'Controlepunten' });
    expect(
      await within(list).findByRole(
        'button',
        { name: /20 procent Herkenningsregel/ },
        { timeout: 4000 },
      ),
    ).toBeVisible();
    expect(within(card).getByRole('button', { name: 'Zoek bronnen voor claim 1' })).toBeVisible();
    expect(calls).toContain('POST /api/recordings');
    expect(calls).toContain('POST /api/recordings/r1/claims');
    expect(calls).not.toContain('POST /api/recordings/r1/suggest');
  });

  it('saves only the research status and restores the last status on a failed update', async () => {
    const user = userEvent.setup();
    const recording = fixture();
    const claim: Claim = {
      id: 'c1',
      recording_id: 'r1',
      segment_id: 's1',
      start_char: 0,
      end_char: 3,
      quote: 'De ',
      text: 'Een bewering',
      reason: 'Een reden',
      query: 'Een zoekterm',
      origin: 'manual',
      status: 'open',
      notes: 'Een bewaarde notitie',
      anchor_stale: false,
      sources: [],
    };
    recording.claims = [claim];
    const bodies: unknown[] = [];
    let finishStatus!: () => void;
    const pendingStatus = new Promise<void>((resolve) => {
      finishStatus = resolve;
    });
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init?: RequestInit) => {
        if (input === '/api/claims/c1') {
          const body = JSON.parse(String(init?.body));
          bodies.push(body);
          if (body.status === 'dismissed') return new Response('{}', { status: 503 });
          if (body.status === 'investigating') await pendingStatus;
          claim.status = body.status;
          return new Response(JSON.stringify({ ...claim, notes: 'Oude notitie uit PATCH' }));
        }
        return new Response(JSON.stringify(input === '/api/recordings' ? [recording] : recording));
      }),
    );
    render(<App />);
    const card = await screen.findByRole('article', { name: 'De' });
    const status = within(card).getByRole('combobox', { name: /Onderzoeksstatus/ });
    await user.selectOptions(status, 'reviewed');
    await waitFor(() => expect(status).toBeEnabled());
    expect(status).toHaveValue('reviewed');
    await user.selectOptions(status, 'dismissed');
    expect(await within(card).findByRole('alert')).toHaveTextContent('Status opslaan mislukt');
    expect(status).toHaveValue('reviewed');
    await user.click(within(card).getByText('Details en bewerken'));
    expect(within(card).getByText('Een bewaarde notitie')).toBeVisible();
    const filter = screen.getByRole('combobox', { name: 'Claims filteren' });
    await user.selectOptions(filter, 'reviewed');
    status.focus();
    await user.selectOptions(status, 'investigating');
    const details = within(card).getByText('Details en bewerken');
    details.focus();
    expect(details).toHaveFocus();
    await act(async () => finishStatus());
    await waitFor(() => expect(card).not.toBeVisible());
    expect(filter).toHaveFocus();
    expect(bodies).toEqual([
      { status: 'reviewed' },
      { status: 'dismissed' },
      { status: 'investigating' },
    ]);
  });

  it('preserves a saved status and newer search draft when a source refresh arrives late', async () => {
    const user = userEvent.setup();
    const recording = fixture();
    const segment = recording.segments[0];
    const source: Source = {
      id: 'source-1',
      claim_id: 'c1',
      title: 'Eerder bewaarde bron',
      url: 'https://example.org/source',
      excerpt: '',
      provider: 'Handmatig',
      query: '',
      retrieved_at: recording.created_at,
      notes: '',
      provenance: '{}',
    };
    const claim: Claim = {
      id: 'c1',
      recording_id: recording.id,
      segment_id: segment.id,
      start_char: 0,
      end_char: segment.text.length,
      quote: segment.text,
      text: segment.text,
      reason: 'Controleer de telling.',
      query: 'bevolking groeicijfers',
      origin: 'manual',
      status: 'open',
      notes: '',
      anchor_stale: false,
      sources: [source],
    };
    recording.claims = [claim];
    const heldReads: Array<() => void> = [];
    const json = (data: unknown) => new Response(JSON.stringify(data));
    let holdReads = false;
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: string, init?: RequestInit) => {
        if (url === '/api/recordings') return json([recording]);
        if (url === '/api/recordings/r1') {
          const snapshot = json(recording);
          if (holdReads) await new Promise<void>((resolve) => heldReads.push(resolve));
          return snapshot;
        }
        if (url === '/api/sources/source-1' && init?.method === 'PATCH') {
          Object.assign(source, JSON.parse(String(init.body)));
          return json(source);
        }
        if (url === '/api/claims/c1' && init?.method === 'PATCH') {
          const body = JSON.parse(String(init.body));
          expect(body).toEqual({ status: 'reviewed' });
          claim.status = body.status;
          return json(claim);
        }
        return json({ status: 'ok', suggestion_provider: 'heuristic' });
      }),
    );

    const workspace = render(<App />);
    const card = await screen.findByRole('article', { name: claim.quote });
    await user.click(within(card).getByRole('button', { name: 'Alle bronnen' }));
    await user.click(within(card).getByRole('button', { name: 'Bewerken' }));
    await user.type(within(card).getByLabelText('Notities'), 'Bronnotitie acceptatie');
    holdReads = true;
    await user.click(within(card).getByRole('button', { name: 'Opslaan' }));
    await waitFor(() => expect(heldReads).toHaveLength(1));

    const query = within(card).getByRole('textbox', { name: /Zoekterm voor claim/ });
    await user.clear(query);
    await user.type(query, 'nieuw zoekconcept');
    const status = within(card).getByRole('combobox', { name: /Onderzoeksstatus/ });
    await user.selectOptions(status, 'reviewed');
    await waitFor(() => expect(heldReads).toHaveLength(2));
    await act(async () => heldReads[0]());
    expect(status).toHaveValue('reviewed');
    expect(query).toHaveValue('nieuw zoekconcept');
    await act(async () => heldReads[1]());
    expect(status).toHaveValue('reviewed');
    expect(await within(card).findByText(/Bronnotitie acceptatie/)).toBeVisible();
    expect(query).toHaveValue('nieuw zoekconcept');

    holdReads = false;
    workspace.unmount();
    render(<App />);
    const reopened = await screen.findByRole('article', { name: claim.quote });
    expect(within(reopened).getByRole('combobox', { name: /Onderzoeksstatus/ })).toHaveValue(
      'reviewed',
    );
    await user.click(within(reopened).getByRole('button', { name: 'Alle bronnen' }));
    expect(within(reopened).getByText(/Bronnotitie acceptatie/)).toBeVisible();
    expect(within(reopened).getByRole('link', { name: /Eerder bewaarde bron/ })).toHaveAttribute(
      'href',
      source.url,
    );
  });

  it('keeps failures visible and never renders invented content', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Connection refused')));
    render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Backend niet bereikbaar');
    expect(screen.queryByText('Eigen selectie')).not.toBeInTheDocument();
  });

  it('keeps a Unicode selection anchored when a new claim arrives mid-selection', async () => {
    const segment = { ...fixture().segments[0], text: '🎙️ Er wonen 20 mensen.' };
    const onMark = vi.fn().mockResolvedValue(undefined);
    const props = {
      segments: [segment],
      activeSegments: [],
      onSelect: vi.fn(),
      onSeek: vi.fn(),
      onMark,
      refresh: vi.fn(),
      onError: vi.fn(),
    };
    const { rerender } = render(<Transcript {...props} claims={[]} />);
    const element = screen.getByText(segment.text);
    const start = segment.text.indexOf('20');
    const range = document.createRange();
    range.setStart(element.firstChild!, start);
    range.setEnd(element.firstChild!, start + 9);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    const arrived: Claim = {
      id: 'during-selection',
      recording_id: segment.recording_id,
      segment_id: segment.id,
      start_char: 0,
      end_char: Array.from(segment.text).length,
      quote: segment.text,
      text: segment.text,
      origin: 'ollama',
      status: 'open',
      query: 'bevolking telling',
      reason: 'Controleer de telling.',
      notes: '',
      anchor_stale: false,
      sources: [],
    };
    rerender(<Transcript {...props} claims={[arrived]} />);
    expect(window.getSelection()!.toString()).toBe('20 mensen');
    fireEvent.mouseUp(element);
    await userEvent.click(screen.getByRole('button', { name: 'Markeer claim' }));
    expect(onMark).toHaveBeenCalledWith({
      spans: [{ segment_id: 's1', start_char: 12, end_char: 21, quote: '20 mensen' }],
    });
    expect(codePointOffset('🎙️ ab', 4)).toBe(3);
  });

  it('shows the original quote warning after transcript corrections', () => {
    const recording = fixture();
    render(
      <Transcript
        segments={recording.segments}
        claims={[]}
        activeSegments={[]}
        onSelect={vi.fn()}
        onSeek={vi.fn()}
        onMark={vi.fn()}
        refresh={vi.fn()}
        onError={vi.fn()}
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Bewerken' }));
    expect(screen.getByText(/Bestaande claims bewaren hun originele citaat/)).toBeVisible();
    expect(screen.getByLabelText('Passage bewerken')).toHaveValue(recording.segments[0].text);
  });

  it('sends partial cross-passage context with code-point offsets and excludes interface text', async () => {
    const segments = [
      { ...fixture().segments[0], id: 'q', text: '🎙️ Intro. Steeg het bezoek?' },
      { ...fixture().segments[0], id: 'a', text: 'Nee, met twaalf procent.' },
      { ...fixture().segments[0], id: 'l', text: 'Alleen in juli. Volgende vraag.' },
    ];
    const onMark = vi.fn().mockResolvedValue(true);
    render(
      <Transcript
        segments={segments}
        claims={[]}
        activeSegments={[]}
        onSelect={vi.fn()}
        onSeek={vi.fn()}
        onMark={onMark}
        refresh={vi.fn()}
        onError={vi.fn()}
      />,
    );
    const first = screen.getByText(segments[0].text);
    const last = screen.getByText(segments[2].text);
    const range = document.createRange();
    range.setStart(first.firstChild!, segments[0].text.indexOf('Steeg'));
    range.setEnd(last.firstChild!, segments[2].text.indexOf(' Volgende'));
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.mouseUp(last);
    await userEvent.click(screen.getByRole('button', { name: 'Markeer claim' }));
    expect(onMark).toHaveBeenCalledWith({
      spans: [
        { segment_id: 'q', start_char: 10, end_char: 27, quote: 'Steeg het bezoek?' },
        { segment_id: 'a', start_char: 0, end_char: 24, quote: 'Nee, met twaalf procent.' },
        { segment_id: 'l', start_char: 0, end_char: 15, quote: 'Alleen in juli.' },
      ],
    });
  });

  it.each(['claim', 'filter'] as const)(
    'respects a newer %s selection after a late marking',
    async (selection) => {
      const user = userEvent.setup();
      const recording = fixture();
      const first: Claim = {
        id: 'c1',
        recording_id: 'r1',
        segment_id: 's1',
        start_char: 0,
        end_char: 2,
        quote: 'De',
        text: 'Eerdere bewering',
        reason: 'Een reden',
        query: 'Een zoekterm',
        origin: 'manual',
        status: 'open',
        notes: '',
        anchor_stale: false,
        sources: [],
      };
      recording.claims = [first];
      let finishMark!: () => void;
      const pending = new Promise<void>((resolve) => {
        finishMark = resolve;
      });
      vi.stubGlobal(
        'fetch',
        vi.fn(async (input: string) => {
          if (input === '/api/recordings/r1/claims') {
            await pending;
            const quote = recording.segments[0].text;
            recording.claims.push({
              ...first,
              id: 'c2',
              quote,
              end_char: quote.length,
              text: 'Nieuwe bewering',
            });
          }
          return new Response(
            JSON.stringify(input === '/api/recordings' ? [recording] : recording),
          );
        }),
      );
      render(<App />);
      const selected = await within(
        screen.getByRole('region', { name: 'Intelligence' }),
      ).findByRole('button', { name: /^De Handmatig gemarkeerd/ });
      await user.click(screen.getByRole('button', { name: 'Hele passage markeren' }));
      const filter = screen.getByRole('combobox', { name: 'Claims filteren' });
      if (selection === 'claim') {
        await user.click(screen.getByRole('button', { name: /Claim 1 · Handmatig/ }));
        await waitFor(() => expect(selected).toHaveFocus());
      } else {
        await user.selectOptions(filter, 'reviewed');
      }
      finishMark();
      await screen.findByRole('button', { name: /Claim 2 · Handmatig gemarkeerd/ });
      if (selection === 'claim') {
        expect(selected).toHaveAttribute('aria-expanded', 'true');
        expect(selected).toHaveFocus();
      } else {
        expect(filter).toHaveValue('reviewed');
        expect(filter).toHaveFocus();
      }
    },
  );

  it('keeps a literal negation prominent and presents the conflicting AI wording only in details', async () => {
    const recording = fixture();
    const quote = 'De bevolking groeide in 2024 niet met 20 procent.';
    const interpretation = 'De bevolking groeide in 2024 met 20 procent.';
    recording.segments[0].text = quote;
    recording.claims = [
      {
        id: 'c1',
        recording_id: 'r1',
        segment_id: 's1',
        start_char: 0,
        end_char: quote.length,
        quote,
        text: interpretation,
        origin: 'ollama',
        status: 'open',
        notes: '',
        query: 'bevolking cijfers',
        reason: 'Controleer begin- en eindcijfers voor hetzelfde gebied.',
        anchor_stale: false,
        sources: [],
      },
    ];
    vi.stubGlobal(
      'fetch',
      vi.fn(
        async (url: string) =>
          new Response(JSON.stringify(url === '/api/recordings' ? [recording] : recording)),
      ),
    );
    render(<App />);
    const card = await screen.findByRole('article', { name: quote });
    expect(within(card).getByRole('heading', { level: 3 })).toHaveTextContent(quote);
    expect(
      within(screen.getByRole('list', { name: 'Controlepunten' })).getByRole('button', {
        name: /groeide in 2024 niet/,
      }),
    ).toBeVisible();
    expect(within(card).queryByText(interpretation)?.closest('details')).not.toHaveAttribute(
      'open',
    );
    await userEvent.click(within(card).getByText('Details en bewerken'));
    expect(within(card).getByText('Werkformulering · AI-interpretatie')).toBeVisible();
    expect(within(card).getByText(interpretation)).toBeVisible();
  });
});

describe('Browseropname', () => {
  it('handles denied microphone permission without losing the upload alternative', async () => {
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: {
        getUserMedia: vi.fn().mockRejectedValue(new DOMException('Denied', 'NotAllowedError')),
      },
    });
    vi.stubGlobal('MediaRecorder', class {});
    const onError = vi.fn();
    render(<Recorder onFile={vi.fn()} disabled={false} onError={onError} />);
    await userEvent.click(screen.getByRole('button', { name: 'Audio opnemen' }));
    await waitFor(() =>
      expect(onError).toHaveBeenCalledWith(expect.stringContaining('Geen toegang')),
    );
    expect(screen.getByRole('button', { name: 'Audio opnemen' })).toBeEnabled();
  });

  it('stops tracks and emits an actual file after recording stops', async () => {
    const stop = vi.fn();
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue({ getTracks: () => [{ stop }] }) },
    });
    class FakeMediaRecorder {
      static isTypeSupported() {
        return true;
      }
      state = 'inactive';
      ondataavailable: ((event: { data: Blob }) => void) | null = null;
      onstop: (() => void) | null = null;
      start() {
        this.state = 'recording';
      }
      stop() {
        this.state = 'inactive';
        this.ondataavailable?.({ data: new Blob(['recorded-audio']) });
        this.onstop?.();
      }
    }
    vi.stubGlobal('MediaRecorder', FakeMediaRecorder);
    const onFile = vi.fn();
    render(<Recorder onFile={onFile} disabled={false} onError={vi.fn()} />);
    await userEvent.click(screen.getByRole('button', { name: 'Audio opnemen' }));
    await userEvent.click(screen.getByRole('button', { name: /Stop en transcribeer/ }));
    expect(stop).toHaveBeenCalled();
    expect(onFile).toHaveBeenCalledWith(expect.any(File));
    expect(onFile.mock.calls[0][0].name).toMatch(/\.webm$/);
    expect(onFile.mock.calls[0][0].size).toBeGreaterThan(0);
  });
});
