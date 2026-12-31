import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  CollectionEntry,
  ConnectionState,
  PerformanceMetrics,
  SarvamStatusState,
  SessionSummary,
  StoreInfo,
  UnknownEntry,
} from '../types';

const SESSION_STORAGE_KEY = 'sivalingam_voice_session_id';

function getOrCreateSessionId(): string {
  const existing = sessionStorage.getItem(SESSION_STORAGE_KEY);
  if (existing) return existing;
  const created = `sess_${Math.random().toString(36).slice(2, 12)}`;
  sessionStorage.setItem(SESSION_STORAGE_KEY, created);
  return created;
}

function buildWsUrl(sessionId: string): string {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/ws/voice?session_id=${encodeURIComponent(sessionId)}`;
}

export interface UseVoiceEngineResult {
  sessionId: string;
  connectionState: ConnectionState;
  sarvamConfigured: boolean;
  sarvamModel: string;
  sarvamStatus: SarvamStatusState;
  sarvamMessage: string;
  isRecording: boolean;
  recordingSeconds: number;
  errorMessage: string | null;
  stores: StoreInfo[];
  entries: CollectionEntry[];
  unknowns: UnknownEntry[];
  summary: SessionSummary;
  metrics: PerformanceMetrics;
  finalTranscript: string;
  partialTranscript: string;
  pendingText: string;
  waveformBars: number[];
  startRecording: () => Promise<void>;
  stopRecording: () => void;
  updateEntry: (entryId: string, patch: { store_id?: number; amount?: number }) => Promise<void>;
  deleteEntry: (entryId: string) => Promise<void>;
  resolveUnknown: (unknownId: string, storeId: number, amount: number) => Promise<void>;
  dismissUnknown: (unknownId: string) => Promise<void>;
  clearSession: () => Promise<void>;
  confirmSession: () => Promise<void>;
  simulateTranscript: (text: string, isFinal: boolean, utteranceIdx?: number) => void;
  clearError: () => void;
}

const DEFAULT_BAR_COUNT = 28;
const EMPTY_BARS = new Array(DEFAULT_BAR_COUNT).fill(0.06);

const DEFAULT_SUMMARY: SessionSummary = {
  session_id: '',
  confirmed: false,
  confirmed_at: null,
  total_amount: 0,
  transaction_count: 0,
  provisional_count: 0,
  unknown_count: 0,
  persisted: false,
  note: 'In-memory session storage only. Confirmed sessions are not yet permanently saved.',
};

const DEFAULT_METRICS: PerformanceMetrics = {
  chunks_received: 0,
  bytes_received: 0,
  transcript_events: 0,
  final_transcript_events: 0,
  avg_parse_latency_ms: 0,
  max_parse_latency_ms: 0,
  avg_transcript_latency_ms: null,
  last_transcript_latency_ms: null,
  avg_detection_latency_ms: null,
  entries_detected: 0,
  unknowns_detected: 0,
};

export function useVoiceEngine(): UseVoiceEngineResult {
  const [sessionId] = useState<string>(() => getOrCreateSessionId());
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting');
  const [sarvamConfigured, setSarvamConfigured] = useState(false);
  const [sarvamModel, setSarvamModel] = useState('saaras:v4');
  const [sarvamStatus, setSarvamStatus] = useState<SarvamStatusState>('idle');
  const [sarvamMessage, setSarvamMessage] = useState('');
  const [isRecording, setIsRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const [stores, setStores] = useState<StoreInfo[]>([]);
  const [entries, setEntries] = useState<CollectionEntry[]>([]);
  const [unknowns, setUnknowns] = useState<UnknownEntry[]>([]);
  const [summary, setSummary] = useState<SessionSummary>({
    ...DEFAULT_SUMMARY,
    session_id: sessionId,
  });
  const [metrics, setMetrics] = useState<PerformanceMetrics>(DEFAULT_METRICS);

  const [finalTranscript, setFinalTranscript] = useState('');
  const [partialTranscript, setPartialTranscript] = useState('');
  const [pendingText, setPendingText] = useState('');
  const [waveformBars, setWaveformBars] = useState<number[]>(EMPTY_BARS);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);
  const shouldReconnectRef = useRef(true);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const workletNodeRef = useRef<AudioWorkletNode | null>(null);
  const analyserRef = useRef<AnalyserNode | null>(null);
  const rafRef = useRef<number | null>(null);
  const timerRef = useRef<number | null>(null);
  const simUtteranceRef = useRef(0);

  const cleanupAudio = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (workletNodeRef.current) {
      workletNodeRef.current.port.onmessage = null;
      workletNodeRef.current.disconnect();
      workletNodeRef.current = null;
    }
    if (analyserRef.current) {
      analyserRef.current.disconnect();
      analyserRef.current = null;
    }
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach((t) => t.stop());
      mediaStreamRef.current = null;
    }
    if (audioCtxRef.current) {
      audioCtxRef.current.close().catch(() => {});
      audioCtxRef.current = null;
    }
    setWaveformBars(EMPTY_BARS);
  }, []);

  const connectWebSocket = useCallback(() => {
    if (!shouldReconnectRef.current) return;
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) return;

    const ws = new WebSocket(buildWsUrl(sessionId));
    ws.binaryType = 'arraybuffer';
    wsRef.current = ws;

    ws.onopen = () => {
      setConnectionState('connected');
      setErrorMessage(null);
    };

    ws.onmessage = (event) => {
      if (typeof event.data !== 'string') return;
      let msg: any;
      try {
        msg = JSON.parse(event.data);
      } catch {
        return;
      }

      switch (msg.type) {
        case 'session_state':
          setSarvamConfigured(Boolean(msg.sarvam_configured));
          if (msg.sarvam_model) setSarvamModel(msg.sarvam_model);
          setStores(msg.stores ?? []);
          setEntries(msg.entries ?? []);
          setUnknowns(msg.unknowns ?? []);
          if (msg.summary) setSummary(msg.summary);
          if (msg.metrics) setMetrics(msg.metrics);
          setFinalTranscript(msg.final_transcript ?? '');
          setPartialTranscript(msg.partial_transcript ?? '');
          break;

        case 'transcript':
          setFinalTranscript(msg.full_final_text ?? '');
          setPartialTranscript(msg.partial_text ?? '');
          setPendingText(msg.pending_text ?? '');
          break;

        case 'collection_update':
          if (msg.summary) setSummary(msg.summary);
          if (msg.metrics) setMetrics(msg.metrics);

          if (Array.isArray(msg.upserted_entries) || Array.isArray(msg.removed_entry_ids)) {
            setEntries((prev) => {
              const removed = new Set<string>(msg.removed_entry_ids ?? []);
              let next = prev.filter((item) => !removed.has(item.id));
              for (const up of (msg.upserted_entries ?? []) as CollectionEntry[]) {
                const idx = next.findIndex((item) => item.id === up.id);
                if (idx >= 0) {
                  next = [...next.slice(0, idx), up, ...next.slice(idx + 1)];
                } else {
                  next = [...next, up];
                }
              }
              return next;
            });
          }

          if (Array.isArray(msg.upserted_unknowns) || Array.isArray(msg.removed_unknown_ids)) {
            setUnknowns((prev) => {
              const removed = new Set<string>(msg.removed_unknown_ids ?? []);
              let next = prev.filter((item) => !removed.has(item.id));
              for (const up of (msg.upserted_unknowns ?? []) as UnknownEntry[]) {
                const idx = next.findIndex((item) => item.id === up.id);
                if (idx >= 0) {
                  next = [...next.slice(0, idx), up, ...next.slice(idx + 1)];
                } else {
                  next = [...next, up];
                }
              }
              return next;
            });
          }
          break;

        case 'sarvam_status':
          setSarvamStatus((msg.status as SarvamStatusState) ?? 'idle');
          setSarvamMessage(msg.message ?? '');
          break;

        case 'recording_state':
          setIsRecording(Boolean(msg.recording));
          break;

        case 'error':
          setErrorMessage(msg.message ?? 'Unexpected error');
          break;
      }
    };

    ws.onclose = () => {
      wsRef.current = null;
      if (!shouldReconnectRef.current) {
        setConnectionState('disconnected');
        return;
      }
      setConnectionState('reconnecting');
      reconnectTimerRef.current = window.setTimeout(() => {
        connectWebSocket();
      }, 1500);
    };

    ws.onerror = () => {
      // onclose handles reconnection gracefully
    };
  }, [sessionId]);

  useEffect(() => {
    shouldReconnectRef.current = true;
    connectWebSocket();
    return () => {
      shouldReconnectRef.current = false;
      if (reconnectTimerRef.current !== null) {
        clearTimeout(reconnectTimerRef.current);
      }
      if (timerRef.current !== null) {
        clearInterval(timerRef.current);
      }
      cleanupAudio();
      wsRef.current?.close();
    };
  }, [connectWebSocket, cleanupAudio]);

  // Recording duration timer
  useEffect(() => {
    if (!isRecording) {
      if (timerRef.current !== null) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
      return;
    }
    setRecordingSeconds(0);
    timerRef.current = window.setInterval(() => {
      setRecordingSeconds((s) => s + 1);
    }, 1000);
    return () => {
      if (timerRef.current !== null) {
        clearInterval(timerRef.current);
        timerRef.current = null;
      }
    };
  }, [isRecording]);

  const startWaveformLoop = useCallback((analyser: AnalyserNode) => {
    const freqData = new Uint8Array(analyser.frequencyBinCount);
    const step = Math.max(1, Math.floor(freqData.length / 2 / DEFAULT_BAR_COUNT));

    const tick = () => {
      analyser.getByteFrequencyData(freqData);
      const bars: number[] = [];
      for (let i = 0; i < DEFAULT_BAR_COUNT; i++) {
        // Mirror around center for a balanced Apple Voice Memos look
        const distFromCenter = Math.abs(i - (DEFAULT_BAR_COUNT - 1) / 2);
        const binIndex = Math.min(freqData.length - 1, Math.floor(distFromCenter * step) + 2);
        const raw = freqData[binIndex] / 255;
        bars.push(Math.max(0.08, Math.min(1, raw * 1.15)));
      }
      setWaveformBars(bars);
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  }, []);

  const startRecording = useCallback(async () => {
    setErrorMessage(null);
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setErrorMessage('Not connected to backend server. Waiting to reconnect...');
      return;
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
      });
      mediaStreamRef.current = stream;

      const audioCtx = new AudioContext();
      audioCtxRef.current = audioCtx;
      if (audioCtx.state === 'suspended') {
        await audioCtx.resume();
      }

      const source = audioCtx.createMediaStreamSource(stream);
      const analyser = audioCtx.createAnalyser();
      analyser.fftSize = 128;
      analyser.smoothingTimeConstant = 0.78;
      analyserRef.current = analyser;
      source.connect(analyser);

      // Start AudioWorklet for low-latency 16kHz PCM16 streaming
      if (audioCtx.audioWorklet) {
        await audioCtx.audioWorklet.addModule('/pcm-processor.js');
        const workletNode = new AudioWorkletNode(audioCtx, 'pcm16-processor');
        workletNode.port.onmessage = (event) => {
          const pcmBuffer = event.data?.pcm as ArrayBuffer | undefined;
          if (pcmBuffer && wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
            wsRef.current.send(pcmBuffer);
          }
        };
        source.connect(workletNode);
        workletNode.connect(audioCtx.destination);
        workletNodeRef.current = workletNode;
      }

      startWaveformLoop(analyser);
      ws.send(JSON.stringify({ type: 'start' }));
      setIsRecording(true);
    } catch (err) {
      cleanupAudio();
      const msg = err instanceof Error ? err.message : 'Microphone access denied';
      setErrorMessage(`Could not access microphone: ${msg}`);
    }
  }, [cleanupAudio, startWaveformLoop]);

  const stopRecording = useCallback(() => {
    cleanupAudio();
    if (wsRef.current && wsRef.current.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ type: 'stop' }));
    }
    setIsRecording(false);
  }, [cleanupAudio]);

  const updateEntry = useCallback(
    async (entryId: string, patch: { store_id?: number; amount?: number }) => {
      const res = await fetch(`/api/sessions/${sessionId}/entries/${entryId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(patch),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setErrorMessage(data.detail ?? 'Failed to update entry');
        return;
      }
      const data = await res.json();
      setEntries((prev) => prev.map((e) => (e.id === entryId ? data.entry : e)));
      if (data.summary) setSummary(data.summary);
    },
    [sessionId],
  );

  const deleteEntry = useCallback(
    async (entryId: string) => {
      const res = await fetch(`/api/sessions/${sessionId}/entries/${entryId}`, {
        method: 'DELETE',
      });
      if (!res.ok) return;
      const data = await res.json();
      setEntries((prev) => prev.filter((e) => e.id !== entryId));
      if (data.summary) setSummary(data.summary);
    },
    [sessionId],
  );

  const resolveUnknown = useCallback(
    async (unknownId: string, storeId: number, amount: number) => {
      const res = await fetch(`/api/sessions/${sessionId}/unknowns/${unknownId}/resolve`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ store_id: storeId, amount }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        setErrorMessage(data.detail ?? 'Failed to resolve unknown entry');
        return;
      }
      const data = await res.json();
      setUnknowns((prev) => prev.filter((u) => u.id !== unknownId));
      setEntries((prev) => [...prev, data.entry]);
      if (data.summary) setSummary(data.summary);
    },
    [sessionId],
  );

  const dismissUnknown = useCallback(
    async (unknownId: string) => {
      const res = await fetch(`/api/sessions/${sessionId}/unknowns/${unknownId}`, {
        method: 'DELETE',
      });
      if (!res.ok) return;
      const data = await res.json();
      setUnknowns((prev) => prev.filter((u) => u.id !== unknownId));
      if (data.summary) setSummary(data.summary);
    },
    [sessionId],
  );

  const clearSession = useCallback(async () => {
    const res = await fetch(`/api/sessions/${sessionId}/clear`, { method: 'POST' });
    if (!res.ok) return;
    const data = await res.json();
    setEntries([]);
    setUnknowns([]);
    setFinalTranscript('');
    setPartialTranscript('');
    setPendingText('');
    if (data.summary) setSummary(data.summary);
    if (data.metrics) setMetrics(data.metrics);
    simUtteranceRef.current = 0;
  }, [sessionId]);

  const confirmSession = useCallback(async () => {
    if (isRecording) stopRecording();
    const res = await fetch(`/api/sessions/${sessionId}/confirm`, { method: 'POST' });
    if (!res.ok) return;
    const data = await res.json();
    if (data.summary) setSummary(data.summary);
    if (data.entries) setEntries(data.entries);
    if (data.unknowns) setUnknowns(data.unknowns);
  }, [isRecording, sessionId, stopRecording]);

  const simulateTranscript = useCallback((text: string, isFinal: boolean, utteranceIdx?: number) => {
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setErrorMessage('WebSocket not connected yet.');
      return;
    }
    const idx = utteranceIdx ?? simUtteranceRef.current;
    ws.send(
      JSON.stringify({
        type: 'simulated_transcript',
        utterance_idx: idx,
        text,
        is_final: isFinal,
      }),
    );
    if (isFinal && utteranceIdx === undefined) {
      simUtteranceRef.current += 1;
    }
  }, []);

  return {
    sessionId,
    connectionState,
    sarvamConfigured,
    sarvamModel,
    sarvamStatus,
    sarvamMessage,
    isRecording,
    recordingSeconds,
    errorMessage,
    stores,
    entries,
    unknowns,
    summary,
    metrics,
    finalTranscript,
    partialTranscript,
    pendingText,
    waveformBars,
    startRecording,
    stopRecording,
    updateEntry,
    deleteEntry,
    resolveUnknown,
    dismissUnknown,
    clearSession,
    confirmSession,
    simulateTranscript,
    clearError: () => setErrorMessage(null),
  };
}
