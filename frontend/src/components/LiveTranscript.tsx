import { useTranslation } from '../language';
import { memo } from 'react';
import { AudioLines } from 'lucide-react';

interface LiveTranscriptProps {
  finalTranscript: string;
  partialTranscript: string;
  pendingText: string;
  isRecording: boolean;
}

export const LiveTranscript = memo(function LiveTranscript({
  finalTranscript,
  partialTranscript,
  pendingText,
  isRecording,
}: LiveTranscriptProps) {
  const t = useTranslation();
  const hasContent = Boolean(finalTranscript || partialTranscript || pendingText);

  return (
    <section className="glass-surface-subtle rounded-2xl px-4 py-3.5 sm:px-5">
      <div className="mb-1.5 flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 text-[11px] font-semibold tracking-[0.04em] text-slate-500 uppercase">
          <AudioLines className="h-3.5 w-3.5" />
          {t('Live Transcript')}
        </div>
        {pendingText && (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-medium text-amber-700">
            {t('Waiting: “')}{pendingText}”
          </span>
        )}
      </div>

      <div className="min-h-[2.25rem] text-[15px] leading-relaxed text-slate-800" aria-live="polite">
        {hasContent ? (
          <>
            {finalTranscript && <span className="text-slate-900">{finalTranscript} </span>}
            {partialTranscript && (
              <span className="text-slate-500 italic">{partialTranscript}</span>
            )}
          </>
        ) : (
          <span className="text-slate-400">
            {isRecording
              ? t('Listening for store names and amounts...')
              : t('Transcript will appear here live while you speak.')}
          </span>
        )}
      </div>
    </section>
  );
});
