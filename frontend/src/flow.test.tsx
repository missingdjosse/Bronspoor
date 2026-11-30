import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import App from './App';
import { codePointOffset } from './api';
import { Recorder } from './Recorder';
import { Transcript } from './Transcript';
import type { RecordingDetail } from './types';

function fixture(): RecordingDetail {
  return {
    id: 'r1',
    name: 'Interview.wav',
    status: 'ready',
    error: null,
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
  it('uploads audio, renders the transcript and manually marks a claim through the API', async () => {
    const user = userEvent.setup();
    const recording = fixture();
    const calls: string[] = [];
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string, init?: RequestInit) => {
        calls.push(`${init?.method ?? 'GET'} ${input}`);
        let data: unknown = {};
        if (input === '/api/health') data = { status: 'ok', suggestion_provider: 'heuristic' };
        if (input === '/api/recordings') data = init?.method === 'POST' ? recording : [];
        if (input === '/api/recordings/r1/claims') {
          const body = JSON.parse(String(init?.body));
          expect(body.quote).toBe(recording.segments[0].text);
          expect(body.end_char).toBe(Array.from(body.quote).length);
          data = {
            ...recording,
            claims: [
              {
                ...body,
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
            ],
          };
        }
        return new Response(JSON.stringify(data), { status: init?.method === 'POST' ? 201 : 200 });
      }),
    );
    render(<App />);
    await screen.findByText('Van uitspraak naar onderzoek.');
    await user.upload(
      screen.getByLabelText('Audiobestand kiezen'),
      new File(['audio'], 'Interview.wav', { type: 'audio/wav' }),
    );
    await screen.findByText('De bevolking is met 20 procent gestegen.');
    await user.click(screen.getByRole('button', { name: 'Hele passage markeren' }));
    await screen.findByText('Eigen selectie');
    expect(screen.getByText('Handmatig geselecteerd.')).toBeVisible();
    expect(screen.getByRole('button', { name: 'Zoek bronnen voor claim 1' })).toBeEnabled();
    expect(calls).toContain('POST /api/recordings');
    expect(calls).toContain('POST /api/recordings/r1/claims');
  });

  it('keeps failures visible and never renders invented content', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Connection refused')));
    render(<App />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Backend niet bereikbaar');
    expect(screen.queryByText('Eigen selectie')).not.toBeInTheDocument();
  });

  it('anchors partial selections correctly, including Unicode before a selection', async () => {
    const segment = { ...fixture().segments[0], text: '🎙️ Er wonen 20 mensen.' };
    const onMark = vi.fn().mockResolvedValue(undefined);
    render(
      <Transcript
        segments={[segment]}
        claims={[]}
        activeSegment={null}
        onSelect={vi.fn()}
        onSeek={vi.fn()}
        onMark={onMark}
        refresh={vi.fn()}
        onError={vi.fn()}
      />,
    );
    const element = screen.getByText(segment.text);
    const start = segment.text.indexOf('20');
    const range = document.createRange();
    range.setStart(element.firstChild!, start);
    range.setEnd(element.firstChild!, start + 9);
    window.getSelection()!.removeAllRanges();
    window.getSelection()!.addRange(range);
    fireEvent.mouseUp(element);
    await userEvent.click(screen.getByRole('button', { name: 'Markeer claim' }));
    expect(onMark).toHaveBeenCalledWith({
      segment_id: 's1',
      start_char: 12,
      end_char: 21,
      quote: '20 mensen',
    });
    expect(codePointOffset('🎙️ ab', 4)).toBe(3);
  });

  it('shows the original quote warning after transcript corrections', () => {
    const recording = fixture();
    render(
      <Transcript
        segments={recording.segments}
        claims={[]}
        activeSegment={null}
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
