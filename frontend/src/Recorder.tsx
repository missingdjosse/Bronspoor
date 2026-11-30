import { useEffect, useRef, useState } from 'react';
import { Icon } from './Icon';
import { time } from './api';

export function Recorder({
  onFile,
  disabled,
  onError,
}: {
  onFile: (file: File) => void;
  disabled: boolean;
  onError: (message: string) => void;
}) {
  const [recording, setRecording] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [starting, setStarting] = useState(false);
  const recorder = useRef<MediaRecorder | null>(null);
  const stream = useRef<MediaStream | null>(null);
  const mounted = useRef(true);
  const onFileRef = useRef(onFile);
  onFileRef.current = onFile;
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      if (recorder.current?.state === 'recording') recorder.current.stop();
      stream.current?.getTracks().forEach((track) => track.stop());
    };
  }, []);
  useEffect(() => {
    if (!recording) return;
    const timer = window.setInterval(() => setElapsed((value) => value + 1), 1000);
    return () => window.clearInterval(timer);
  }, [recording]);
  useEffect(() => {
    if (elapsed >= 1800 && recorder.current?.state === 'recording') recorder.current.stop();
  }, [elapsed]);

  async function start() {
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      onError(
        'Opnemen is niet beschikbaar in deze browser. Gebruik localhost of HTTPS, of upload audio.',
      );
      return;
    }
    setStarting(true);
    try {
      const media = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) {
        media.getTracks().forEach((track) => track.stop());
        return;
      }
      stream.current = media;
      const mime = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4'].find((type) =>
        MediaRecorder.isTypeSupported(type),
      );
      if (!mime)
        throw new Error(
          'Deze browser ondersteunt geen geschikt opnameformaat. Upload een bestand.',
        );
      const instance = new MediaRecorder(media, { mimeType: mime });
      const chunks: Blob[] = [];
      instance.ondataavailable = (event) => {
        if (event.data.size) chunks.push(event.data);
      };
      instance.onstop = () => {
        media.getTracks().forEach((track) => track.stop());
        if (!mounted.current) return;
        setRecording(false);
        const extension = mime.includes('ogg') ? 'ogg' : mime.includes('mp4') ? 'm4a' : 'webm';
        const blob = new Blob(chunks, { type: mime });
        if (blob.size)
          onFileRef.current(
            new File(
              [blob],
              `Opname ${new Date().toLocaleString('nl-BE').replace(/[/:]/g, '-')}.${extension}`,
              { type: mime },
            ),
          );
      };
      instance.onerror = () => {
        onError('De microfoonopname is onderbroken.');
        media.getTracks().forEach((track) => track.stop());
        setRecording(false);
      };
      recorder.current = instance;
      instance.start(1000);
      setElapsed(0);
      setRecording(true);
    } catch (error) {
      stream.current?.getTracks().forEach((track) => track.stop());
      onError(
        error instanceof DOMException
          ? 'Geen toegang tot de microfoon. Controleer je browserinstellingen of upload audio.'
          : error instanceof Error
            ? error.message
            : 'Opnemen mislukt.',
      );
    } finally {
      if (mounted.current) setStarting(false);
    }
  }
  return (
    <button
      type="button"
      className={recording ? 'button recording' : 'button secondary'}
      disabled={(disabled && !recording) || starting}
      onClick={() => (recording ? recorder.current?.stop() : void start())}
    >
      <Icon name="mic" />
      {recording
        ? `Stop en transcribeer · ${time(elapsed)}`
        : starting
          ? 'Microfoon openen…'
          : 'Audio opnemen'}
    </button>
  );
}
