import { useTranslation } from '../language';
import { useCallback, useEffect, useRef, useState } from 'react';
import { CheckCircle2, Play, Trash2, X } from 'lucide-react';
import { apiFetch, getToken } from '../api';
import { LiveTranscript } from '../components/LiveTranscript';
import { MicControl } from '../components/MicControl';
import { TransactionList } from '../components/TransactionList';
import { UnknownReview } from '../components/UnknownReview';
import type {
  CollectionEntry,
  ConnectionState,
  ErpStoreVoiceMeta,
  SarvamStatusState,
  StoreInfo,
  UnknownEntry,
} from '../types';

const DEFAULT_BAR_COUNT = 28;
const EMPTY_BARS = new Array(DEFAULT_BAR_COUNT).fill(0.06);

const formatINR = (amount: number) =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(amount);

export function VoiceCollectPage({
  agentName,
  onBatchConfirmed,
}: {
  agentName: string;
  onBatchConfirmed?: () => void;
}) {
  const t = useTranslation();
  const [connectionState, setConnectionState] = useState<ConnectionState>('connecting');
  const [sarvamConfigured, setSarvamConfigured] = useState(false);
  const [sarvamStatus, setSarvamStatus] = useState<SarvamStatusState>('idle');
  const [sarvamMessage, setSarvamMessage] = useState('');
  const [isRecording, setIsRecording] = useState(false);
  const [recordingSeconds, setRecordingSeconds] = useState(0);
  const [waveformBars, setWaveformBars] = useState<number[]>(EMPTY_BARS);

  const [stores, setStores] = useState<StoreInfo[]>([]);
  const [storeMetaMap, setStoreMetaMap] = useState<Record<number, ErpStoreVoiceMeta>>({});
  const [entries, setEntries] = useState<CollectionEntry[]>([]);
  const [unknowns, setUnknowns] = useState<UnknownEntry[]>([]);
  const [membershipChoice, setMembershipChoice] = useState<Record<string, string>>({});

  const [finalTranscript, setFinalTranscript] = useState('');
  const [partialTranscript, setPartialTranscript] = useState('');
  const [pendingText, setPendingText] = useState('');

  const [saving, setSaving] = useState(false);
  const [banner, setBanner] = useState<{
    kind: 'success' | 'error';
    text: string;
    details?: string[];
    addedBy?: string;
  } | null>(null);
  const [idempKey, setIdempKey] = useState(() => `voice_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`);

  const wsRef = useRef<WebSocket | null>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  const workletRef = useRef<AudioWorkletNode | null>(null);
  const rafRef = useRef<number | null>(null);
  const simUttRef = useRef(0);

  const cleanupAudio = useCallback(() => {
    if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    workletRef.current?.disconnect();
    mediaStreamRef.current?.getTracks().forEach((t) => t.stop());
    audioCtxRef.current?.close().catch(() => {});
    workletRef.current = null;
    mediaStreamRef.current = null;
    audioCtxRef.current = null;
    rafRef.current = null;
    setWaveformBars(EMPTY_BARS);
  }, []);

  useEffect(() => {
    const token = getToken();
    if (!token) return;
    const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const sid = `erp_${Math.random().toString(36).slice(2, 10)}`;
    let cancelled = false;
    let reconnectTimer: number | null = null;

    const connect = () => {
      if (cancelled) return;
      const ws = new WebSocket(
        `${proto}//${window.location.host}/ws/voice/erp?token=${encodeURIComponent(token)}&session_id=${sid}`,
      );
      ws.binaryType = 'arraybuffer';
      wsRef.current = ws;

      ws.onclose = () => {
        if (cancelled || wsRef.current !== ws) return;
        wsRef.current = null;
        cleanupAudio();
        setIsRecording(false);
        setConnectionState('reconnecting');
        reconnectTimer = window.setTimeout(connect, 1500);
      };
      ws.onmessage = (event) => {
        if (cancelled || wsRef.current !== ws) return;
        if (typeof event.data !== 'string') return;
        let msg: any;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }

        if (msg.type === 'session_state') {
          setConnectionState('connected');
          setBanner((current) =>
            current?.text === 'Voice WebSocket is not connected yet.' ? null : current,
          );
          setSarvamConfigured(Boolean(msg.sarvam_configured));
          setStores(msg.stores ?? []);
        } else if (msg.type === 'erp_stores_meta') {
          const map: Record<number, ErpStoreVoiceMeta> = {};
          for (const s of (msg.stores ?? []) as ErpStoreVoiceMeta[]) {
            map[s.id] = s;
          }
          setStoreMetaMap(map);
        } else if (msg.type === 'transcript') {
          setFinalTranscript(msg.full_final_text ?? '');
          setPartialTranscript(msg.partial_text ?? '');
          setPendingText(msg.pending_text ?? '');
        } else if (msg.type === 'collection_update') {
          setEntries((prev) => {
            const removed = new Set<string>(msg.removed_entry_ids ?? []);
            let next = prev.filter((item) => !removed.has(item.id));
            for (const up of (msg.upserted_entries ?? []) as CollectionEntry[]) {
              const idx = next.findIndex((item) => item.id === up.id);
              if (idx >= 0) next = [...next.slice(0, idx), up, ...next.slice(idx + 1)];
              else next = [...next, up];
            }
            return next;
          });
          setUnknowns((prev) => {
            const removed = new Set<string>(msg.removed_unknown_ids ?? []);
            let next = prev.filter((item) => !removed.has(item.id));
            for (const up of (msg.upserted_unknowns ?? []) as UnknownEntry[]) {
              const idx = next.findIndex((item) => item.id === up.id);
              if (idx >= 0) next = [...next.slice(0, idx), up, ...next.slice(idx + 1)];
              else next = [...next, up];
            }
            return next;
          });
        } else if (msg.type === 'sarvam_status') {
          setSarvamStatus(msg.status ?? 'idle');
          setSarvamMessage(msg.message ?? '');
        } else if (msg.type === 'recording_state') {
          setIsRecording(Boolean(msg.recording));
        } else if (msg.type === 'error') {
          setBanner({ kind: 'error', text: msg.message ?? 'Voice engine error' });
        }
      };
    };

    connect();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) clearTimeout(reconnectTimer);
      cleanupAudio();
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [cleanupAudio]);

  useEffect(() => {
    if (!isRecording) return;
    setRecordingSeconds(0);
    const id = window.setInterval(() => setRecordingSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [isRecording]);

  const startRecording = async () => {
    setBanner(null);
    const ws = wsRef.current;
    if (!ws || ws.readyState !== WebSocket.OPEN) {
      setBanner({ kind: 'error', text: 'Voice WebSocket is not connected yet.' });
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
      if (wsRef.current !== ws || ws.readyState !== WebSocket.OPEN) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }
      mediaStreamRef.current = stream;
      const ctx = new AudioContext();
      audioCtxRef.current = ctx;
      if (ctx.state === 'suspended') await ctx.resume();
      if (wsRef.current !== ws || ws.readyState !== WebSocket.OPEN) return;

      const source = ctx.createMediaStreamSource(stream);
      const analyser = ctx.createAnalyser();
      analyser.fftSize = 128;
      source.connect(analyser);

      if (ctx.audioWorklet) {
        await ctx.audioWorklet.addModule('/pcm-processor.js');
        const node = new AudioWorkletNode(ctx, 'pcm16-processor');
        node.port.onmessage = (e) => {
          const buf = e.data?.pcm as ArrayBuffer | undefined;
          if (buf && wsRef.current?.readyState === WebSocket.OPEN) wsRef.current.send(buf);
        };
        source.connect(node);
        node.connect(ctx.destination);
        workletRef.current = node;
      }

      const freq = new Uint8Array(analyser.frequencyBinCount);
      const tick = () => {
        analyser.getByteFrequencyData(freq);
        const bars = Array.from({ length: DEFAULT_BAR_COUNT }, (_, i) => {
          const dist = Math.abs(i - (DEFAULT_BAR_COUNT - 1) / 2);
          const raw = freq[Math.min(freq.length - 1, Math.floor(dist * 2) + 2)] / 255;
          return Math.max(0.08, Math.min(1, raw * 1.15));
        });
        setWaveformBars(bars);
        rafRef.current = requestAnimationFrame(tick);
      };
      rafRef.current = requestAnimationFrame(tick);

      ws.send(JSON.stringify({ type: 'start' }));
      setIsRecording(true);
    } catch (err) {
      cleanupAudio();
      setBanner({ kind: 'error', text: err instanceof Error ? err.message : 'Microphone denied' });
    }
  };

  const stopRecording = () => {
    cleanupAudio();
    wsRef.current?.send(JSON.stringify({ type: 'stop' }));
    setIsRecording(false);
  };

  const handleConfirmBatch = async () => {
    if (entries.length === 0) return;
    if (isRecording) stopRecording();
    setSaving(true);
    setBanner(null);

    try {
      const payloadEntries = entries.map((e) => {
        const meta = storeMetaMap[e.store_id];
        if (!meta) throw new Error(`Store '${e.store_name}' is not mapped to an authorized DB store.`);
        const chosenMem = membershipChoice[e.id];
        return {
          store_id: meta.store_uuid,
          membership_id: chosenMem || null,
          amount: e.amount,
          payment_method: 'cash',
          remarks: `${e.section ? `Group ${e.section} · ` : ''}Voice: "${e.raw_text}"`,
          client_transaction_id: `${idempKey}_${e.id}`,
        };
      });

      const res = await apiFetch<{ entry_count: number; total_amount: string }>(
        '/api/collections/voice/confirm',
        {
          method: 'POST',
          body: JSON.stringify({
            idempotency_key: idempKey,
            transcript_text: [finalTranscript, partialTranscript].filter(Boolean).join(' ').trim(),
            source: 'sarvam',
            entries: payloadEntries,
          }),
        },
      );

      setBanner({
        kind: 'success',
        addedBy: agentName,
        text: `Saved ${res.entry_count} collections totaling ${formatINR(Number(res.total_amount))} to PostgreSQL ledger.`,
      });
      setEntries([]);
      setUnknowns([]);
      setFinalTranscript('');
      setPartialTranscript('');
      setPendingText('');
      setMembershipChoice({});
      setIdempKey(`voice_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`);
      onBatchConfirmed?.();
    } catch (err: any) {
      setBanner({
        kind: 'error',
        text: err.message ?? 'Could not save voice batch.',
        details: err.details,
      });
    } finally {
      setSaving(false);
    }
  };

  const simulatePhrase = (text: string) => {
    wsRef.current?.send(
      JSON.stringify({
        type: 'simulated_transcript',
        utterance_idx: simUttRef.current++,
        text,
        is_final: true,
      }),
    );
  };

  const totalAmount = entries.reduce((sum, e) => sum + e.amount, 0);

  return (
    <div className="mx-auto max-w-3xl space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-[22px] font-semibold tracking-[-0.02em] text-slate-900 dark:text-white">
            {t('Continuous Voice Collection')}
          </h2>
          <p className="text-[13px] text-slate-500 dark:text-slate-400">
            {t('DB-backed stores (')}{stores.length} {t('authorized) · Status:')} {t(connectionState)}
          </p>
        </div>
        <button
          type="button"
          onClick={() => simulatePhrase('AK 500 Muthu 200 Arun 400 Raja 1000')}
        disabled={connectionState !== 'connected'}
          className="pressable inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white/80 px-3.5 py-2 text-[12px] font-medium text-slate-700 dark:border-white/10 dark:bg-white/10 dark:text-slate-200"
        >
          <Play className="h-3 w-3 fill-current" />
          {t('Simulate')}
        </button>
      </div>

      {banner && (
        <div
          className={`rounded-2xl border px-4 py-3 text-[13px] ${
            banner.kind === 'success'
              ? 'border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/15 dark:text-emerald-300'
              : 'border-rose-200 bg-rose-50 text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/15 dark:text-rose-300'
          }`}
        >
          <div className="flex items-start justify-between gap-2">
            <div>
              <p className="font-medium">{t(banner.text)}</p>
              {banner.addedBy && (
                <p className="mt-1">{t('Added by')} {banner.addedBy}</p>
              )}
              {banner.details && (
                <ul className="mt-1 list-disc pl-5 text-[12px]">
                  {banner.details.map((d, i) => (
                    <li key={i}>{t(d)}</li>
                  ))}
                </ul>
              )}
            </div>
            <button type="button" aria-label={t('Close')} onClick={() => setBanner(null)} className="p-0.5">
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
      )}

      <MicControl
        ready={connectionState === 'connected'}
        isRecording={isRecording}
        recordingSeconds={recordingSeconds}
        waveformBars={waveformBars}
        sarvamStatus={sarvamStatus}
        sarvamMessage={sarvamMessage}
        sarvamConfigured={sarvamConfigured}
        onToggle={() => (isRecording ? stopRecording() : startRecording())}
      />

      <LiveTranscript
        finalTranscript={finalTranscript}
        partialTranscript={partialTranscript}
        pendingText={pendingText}
        isRecording={isRecording}
      />

      {/* Running total + Atomic Save to PostgreSQL */}
      <section className="glass-surface rounded-3xl p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-[11px] font-semibold tracking-wider text-slate-500 uppercase dark:text-slate-400">
              {t('Session Draft Total')}
            </p>
            <div className="mt-0.5 flex items-baseline gap-2.5">
              <span className="text-[30px] font-semibold tracking-[-0.03em] text-slate-950 dark:text-white tabular-nums">
                {formatINR(totalAmount)}
              </span>
              <span className="text-[13px] text-slate-500 dark:text-slate-400 tabular-nums">
                {entries.length} {t('entries')}
              </span>
            </div>
          </div>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={entries.length === 0 && unknowns.length === 0}
              onClick={() => {
                setEntries([]);
                setUnknowns([]);
                setFinalTranscript('');
                setPartialTranscript('');
                setPendingText('');
              }}
              className="pressable inline-flex items-center gap-1.5 rounded-full border border-slate-200 bg-white px-4 py-2.5 text-[13px] font-medium text-slate-700 disabled:opacity-40 dark:border-white/15 dark:bg-white/10 dark:text-slate-200"
            >
              <Trash2 className="h-3.5 w-3.5" />
              {t('Clear')}
            </button>
            <button
              type="button"
              disabled={entries.length === 0 || saving}
              onClick={handleConfirmBatch}
              className="pressable inline-flex items-center gap-1.5 rounded-full bg-emerald-600 px-5 py-2.5 text-[13px] font-semibold text-white shadow-sm hover:bg-emerald-500 disabled:opacity-45"
            >
              <CheckCircle2 className="h-4 w-4" />
              {saving ? t('Saving...') : t('Confirm & Save Batch')}
            </button>
          </div>
        </div>
      </section>

      {/* Membership allocation selector if any detected store requires manual selection */}
      {entries.some((e) => storeMetaMap[e.store_id]?.requires_allocation) && (
        <section className="glass-surface rounded-2xl border-amber-200/70 p-4 space-y-2">
          <p className="text-[12px] font-semibold text-amber-800 dark:text-amber-300">
            {t('Select Chit Membership Allocation')}
          </p>
          {entries
            .filter((e) => storeMetaMap[e.store_id]?.requires_allocation)
            .map((e) => (
              <div key={e.id} className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
                <span className="font-medium text-slate-800 dark:text-slate-200">
                  {e.store_name} · {formatINR(e.amount)}
                </span>
                <select
                  value={membershipChoice[e.id] ?? ''}
                  onChange={(ev) =>
                    setMembershipChoice((prev) => ({ ...prev, [e.id]: ev.target.value }))
                  }
                  className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-[13px] dark:border-white/15 dark:bg-slate-900 dark:text-white"
                >
                  <option value="">{t('Choose membership...')}</option>
                  {storeMetaMap[e.store_id].memberships.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.plan_name} ({m.member_label})
                    </option>
                  ))}
                </select>
              </div>
            ))}
        </section>
      )}

      <TransactionList
        agentName={agentName}
        entries={entries}
        stores={stores}
        defaultSections={Object.fromEntries(
          Object.entries(storeMetaMap).map(([id, meta]) => [Number(id), meta.section]),
        )}
        onUpdate={async (id, patch) => {
          setEntries((prev) =>
            prev.map((e) => {
              if (e.id !== id) return e;
              const nextStore = patch.store_id ? stores.find((s) => s.id === patch.store_id) : undefined;
              return {
                ...e,
                store_id: patch.store_id ?? e.store_id,
                store_name: nextStore?.name ?? e.store_name,
                amount: patch.amount ?? e.amount,
                status: 'edited',
              };
            }),
          );
        }}
        onDelete={async (id) => {
          setEntries((prev) => prev.filter((e) => e.id !== id));
        }}
      />

      <UnknownReview
        unknowns={unknowns}
        stores={stores}
        storeSections={Object.fromEntries(
          Object.entries(storeMetaMap).map(([id, meta]) => [Number(id), meta.section]),
        )}
        onResolve={async (unknownId, storeId, amount, learnAlias) => {
          const unk = unknowns.find((u) => u.id === unknownId);
          const st = stores.find((s) => s.id === storeId);
          if (!unk || !st) return;

          setUnknowns((prev) => prev.filter((u) => u.id !== unknownId));
          setEntries((prev) => [
            ...prev,
            {
              id: `manual_${Date.now()}`,
              store_id: st.id,
              store_name: st.name,
              matched_alias: unk.spoken_name,
              amount,
              raw_text: unk.raw_text,
              utterance_idx: unk.utterance_idx,
              token_start: unk.token_start,
              token_end: unk.token_end,
              status: 'edited',
              confidence: 'manual',
              created_at: new Date().toISOString(),
              updated_at: new Date().toISOString(),
            },
          ]);

          // Learn this reviewed pattern permanently in DB + immediately inside the live WS session
          const meta = storeMetaMap[storeId];
          if (learnAlias && meta && unk.spoken_name) {
            try {
              const res = await apiFetch<{ learned: boolean; message: string }>(
                `/api/stores/${meta.store_uuid}/learn-alias`,
                {
                  method: 'POST',
                  body: JSON.stringify({ alias: unk.spoken_name }),
                },
              );
              wsRef.current?.send(
                JSON.stringify({
                  type: 'learn_alias',
                  store_id: storeId,
                  alias: unk.spoken_name,
                }),
              );
              setBanner({ kind: 'success', text: res.message });
            } catch (err: any) {
              setBanner({
                kind: 'error',
                text: err.message ?? 'Assigned entry, but could not save alias pattern.',
              });
            }
          }
        }}
        onDismiss={async (unknownId) => {
          setUnknowns((prev) => prev.filter((u) => u.id !== unknownId));
        }}
      />
    </div>
  );
}
