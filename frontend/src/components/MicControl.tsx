import { useTranslation } from '../language';
import { memo } from 'react';
import { Mic, Square } from 'lucide-react';
import type { SarvamStatusState } from '../types';

interface MicControlProps {
  ready: boolean;
  isRecording: boolean;
  recordingSeconds: number;
  waveformBars: number[];
  sarvamStatus: SarvamStatusState;
  sarvamMessage: string;
  sarvamConfigured: boolean;
  onToggle: () => void;
}

function formatDuration(totalSeconds: number): string {
  const mins = Math.floor(totalSeconds / 60);
  const secs = totalSeconds % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export const MicControl = memo(function MicControl({
  ready,
  isRecording,
  recordingSeconds,
  waveformBars,
  sarvamStatus,
  sarvamMessage,
  sarvamConfigured,
  onToggle,
}: MicControlProps) {
  const t = useTranslation();
  return (
    <section className="glass-surface rounded-[28px] px-5 py-6 sm:px-8 sm:py-7">
      <div className="flex flex-col items-center">
        {/* Live status badge */}
        <div className="mb-5 flex h-7 items-center gap-2">
          {isRecording ? (
            <span className="inline-flex items-center gap-2 rounded-full bg-rose-50 px-3 py-1 text-[12px] font-semibold tracking-wide text-rose-600 uppercase">
              <span className="h-2 w-2 rounded-full bg-rose-500 animate-pulse" />
              {t('Listening continuously')}
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100/90 px-3 py-1 text-[12px] font-medium text-slate-600">
              {t(ready ? 'Tap once to start continuous capture' : 'Connecting to voice service…')}
            </span>
          )}
        </div>

        {/* Large Apple-style Mic Button */}
        <div className="relative flex items-center justify-center">
          {isRecording && (
            <>
              <span className="recording-ring absolute h-28 w-28 rounded-full bg-rose-500/20" />
              <span
                className="recording-ring absolute h-28 w-28 rounded-full bg-rose-500/15"
                style={{ animationDelay: '0.6s' }}
              />
            </>
          )}
          <button
            type="button"
            onClick={onToggle}
            disabled={!ready}
            aria-label={isRecording ? t('Stop recording') : t('Start recording')}
            className={`pressable relative z-10 flex h-24 w-24 items-center justify-center rounded-full shadow-lg disabled:opacity-50 focus:outline-none focus-visible:ring-4 focus-visible:ring-slate-900/20 ${
              isRecording
                ? 'bg-gradient-to-b from-rose-500 to-rose-600 text-white shadow-rose-500/30'
                : 'bg-gradient-to-b from-slate-800 to-slate-950 text-white shadow-slate-900/25'
            }`}
          >
            {isRecording ? (
              <Square className="h-8 w-8 fill-current" />
            ) : (
              <Mic className="h-9 w-9" />
            )}
          </button>
        </div>

        {/* Recording duration */}
        <div className="mt-4 text-[28px] font-semibold tracking-[-0.03em] text-slate-900 tabular-nums">
          {formatDuration(recordingSeconds)}
        </div>

        {/* Actual audio waveform */}
        <div
          className="mt-4 flex h-12 w-full max-w-sm items-center justify-center gap-[3px]"
          aria-hidden="true"
        >
          {waveformBars.map((level, idx) => (
            <span
              key={idx}
              className={`w-[3px] rounded-full transition-[height,background-color] duration-75 ${
                isRecording ? 'bg-slate-900/80' : 'bg-slate-300/80'
              }`}
              style={{
                height: `${Math.max(4, Math.round(level * 44))}px`,
              }}
            />
          ))}
        </div>

        {/* Subtle status helper */}
        <p className="mt-3 max-w-md text-center text-[12px] text-slate-500">
          {sarvamMessage
            ? t(sarvamMessage)
            : sarvamConfigured
              ? t('Speak naturally: "AK 500, Muthu 200, Arun 400" or in Tamil "ஏ கே ஐநூறு"')
              : t('Sarvam API key not configured on backend yet — you can test parsing below using Simulate Voice.')}
        </p>

        {sarvamStatus === 'error' && (
          <div className="mt-2 rounded-full bg-rose-50 px-3 py-1 text-[11px] font-medium text-rose-700">
            {t('Streaming interrupted — collected entries are safely kept in memory.')}
          </div>
        )}
      </div>
    </section>
  );
});
