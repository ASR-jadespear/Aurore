import {
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Languages,
  Mic,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Square,
  Upload,
} from 'lucide-react'
import { useRef } from 'react'
import { Link } from 'react-router-dom'

import { Feedback } from '@/components/shared/feedback'
import { IconTile, Panel } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { MAX_RECORDING_SECONDS } from '@/features/symptom-intake/audio-recorder'
import { useSymptomIntake } from '@/features/symptom-intake/use-symptom-intake'
import { cn } from '@/lib/utils'

const SYNTHETIC_SAMPLES = [
  {
    label: 'EN · Eye strain',
    text: 'My eyes feel dry and blurry after working on screens for 3 days.',
  },
  {
    label: 'বাংলা · ত্বক',
    text: 'আমার হাতে ত্বকে খুব চুলকানি আর লাল র‍্যাশ বের হয়েছে ৩ দিন ধরে।',
  },
  {
    label: 'Banglish · Fever',
    text: 'amar 2 din dhore fever ar matha betha lagche',
  },
  {
    label: 'Safety test · Red flag',
    text: 'I have sudden chest pain and shortness of breath.',
  },
] as const

function formatSeconds(total: number) {
  const mins = Math.floor(total / 60)
  const secs = total % 60
  return `${mins}:${secs.toString().padStart(2, '0')}`
}

export function SymptomIntakePanel() {
  const { addAssessment } = useDemoSession()
  const controller = useSymptomIntake(addAssessment)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const isBn = controller.language === 'bn'

  const {
    aiStatus,
    stage,
    transcript,
    transcription,
    voiceSupported,
    recording,
    elapsedSeconds,
    audioLevel,
    speechActive,
    transcribing,
    analyzing,
    error,
    notice,
    clarifying,
    selectedClarifying,
    completed,
  } = controller

  const busy = transcribing || analyzing

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(17rem,1fr)]">
      <Panel className="space-y-6 sm:p-7">
        {/* Top bar: Language toggle + live adapter status */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-5">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={aiStatus.medgemmaConfigured && !aiStatus.medgemmaCircuitOpen ? 'default' : 'secondary'} className="h-7 gap-1.5 px-2.5">
              <Cpu className="size-3.5" aria-hidden="true" />
              {aiStatus.medgemmaConfigured && !aiStatus.medgemmaCircuitOpen
                ? `MedGemma · ${aiStatus.medgemmaModel}`
                : isBn
                  ? 'নির্ধারিত ফলব্যাক চালু'
                  : 'Deterministic fallback ready'}
            </Badge>
            <Badge variant="outline" className="h-7 gap-1.5 px-2.5 text-muted-foreground">
              <Mic className="size-3.5" aria-hidden="true" />
              {aiStatus.asrConfigured && !aiStatus.asrCircuitOpen
                ? isBn ? 'ভয়েস ASR প্রস্তুত' : 'Voice ASR ready'
                : isBn ? 'ভয়েস সার্ভার অফলাইন (টাইপ করুন)' : 'Voice ASR offline (typing active)'}
            </Badge>
          </div>
          <div role="group" aria-label="Display language" className="inline-flex rounded-xl border bg-background p-1">
            <button
              type="button"
              onClick={() => controller.setLanguage('en')}
              aria-pressed={!isBn}
              className={cn(
                'inline-flex min-h-9 items-center gap-1.5 rounded-lg px-3 text-xs font-semibold transition-colors',
                !isBn ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              <Languages className="size-3.5" aria-hidden="true" /> English
            </button>
            <button
              type="button"
              onClick={() => controller.setLanguage('bn')}
              aria-pressed={isBn}
              className={cn(
                'inline-flex min-h-9 items-center rounded-lg px-3 text-xs font-semibold transition-colors',
                isBn ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground',
              )}
            >
              বাংলা
            </button>
          </div>
        </div>

        {/* STAGE 1: Voice capture + Verify & Edit Transcript */}
        {(stage === 'compose' || stage === 'verify-transcript') && (
          <div className="demo-step space-y-5">
            <div>
              <h2 className="text-xl font-semibold tracking-tight sm:text-2xl">
                {stage === 'verify-transcript'
                  ? isBn ? 'আপনার ট্রান্সক্রিপ্ট যাচাই ও সম্পাদনা করুন' : 'Verify & edit your transcript'
                  : isBn ? 'কথা বলে বা লিখে আপনার লক্ষণ জানান' : 'Speak or type your symptoms'}
              </h2>
              <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
                {isBn
                  ? 'ইংরেজি, বাংলা বা বাংলিশে কাল্পনিক লক্ষণ বলুন বা লিখুন। এটি শুধুমাত্র কেয়ার ন্যাভিগেশন, কোনো চিকিৎসা নির্ণয় নয়।'
                  : 'Use English, বাংলা, or Banglish with fictional demo symptoms. Non-diagnostic care navigation only.'}
              </p>
            </div>

            {/* Mobile-first Voice Recorder Bar */}
            <div className="rounded-2xl border border-primary/20 bg-secondary/50 p-4">
              <div className="flex flex-wrap items-center gap-3">
                {!recording ? (
                  <Button
                    type="button"
                    size="lg"
                    className="h-12 flex-1 gap-2 px-5 sm:flex-none"
                    disabled={!voiceSupported || busy}
                    onClick={() => void controller.startRecording()}
                  >
                    <Mic className="size-4" aria-hidden="true" />
                    {isBn ? 'ভয়েস রেকর্ড করুন' : 'Record voice symptom'}
                  </Button>
                ) : (
                  <>
                    <Button
                      type="button"
                      variant="destructive"
                      size="lg"
                      className="h-12 flex-1 gap-2 px-5 sm:flex-none"
                      onClick={() => void controller.stopRecording()}
                    >
                      <Square className="size-4 fill-current" aria-hidden="true" />
                      {isBn ? `থামুন ও ট্রান্সক্রাইব করুন (${formatSeconds(elapsedSeconds)})` : `Stop & transcribe (${formatSeconds(elapsedSeconds)})`}
                    </Button>
                    <Button type="button" variant="outline" className="h-12 bg-card px-4" onClick={controller.cancelRecording}>
                      {isBn ? 'বাতিল' : 'Cancel'}
                    </Button>
                  </>
                )}

                <input
                  ref={fileInputRef}
                  type="file"
                  accept="audio/*,.webm,.m4a,.mp4,.wav,.ogg"
                  className="sr-only"
                  onChange={(event) => {
                    const selected = event.currentTarget.files?.[0]
                    if (selected) void controller.uploadAudioFile(selected)
                    event.currentTarget.value = ''
                  }}
                />
                <Button
                  type="button"
                  variant="outline"
                  className="h-12 gap-2 bg-card px-4"
                  disabled={recording || busy}
                  onClick={() => fileInputRef.current?.click()}
                >
                  <Upload className="size-4" aria-hidden="true" />
                  {isBn ? 'অডিও আপলোড' : 'Upload audio'}
                </Button>
              </div>

              {recording && (
                <div className="mt-4 space-y-2" aria-live="polite">
                  <div className="flex items-center justify-between text-xs font-medium text-secondary-foreground">
                    <span className="flex items-center gap-2">
                      <span className="size-2.5 animate-pulse rounded-full bg-destructive" aria-hidden="true" />
                      {speechActive
                        ? isBn ? 'কথা শোনা যাচ্ছে…' : 'Voice detected…'
                        : isBn ? 'শোনা হচ্ছে — স্পষ্টভাবে বলুন' : 'Listening — speak clearly'}
                    </span>
                    <span>{formatSeconds(elapsedSeconds)} / {formatSeconds(MAX_RECORDING_SECONDS)}</span>
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-full bg-card">
                    <div
                      className="h-full rounded-full bg-primary transition-[width] duration-75"
                      style={{ width: `${Math.max(8, Math.round(audioLevel * 100))}%` }}
                    />
                  </div>
                </div>
              )}

              {transcribing && (
                <Feedback className="mt-3">
                  {isBn ? 'অডিও ১৬kHz WAV-এ রূপান্তর করে ট্রান্সক্রাইব করা হচ্ছে…' : 'Normalizing audio and transcribing via voice worker…'}
                </Feedback>
              )}
            </div>

            {stage === 'verify-transcript' && transcription && (
              <div role="status" className="rounded-xl border border-primary/25 bg-secondary px-4 py-3 text-sm text-secondary-foreground">
                <p className="font-semibold">
                  {isBn ? 'ভয়েস ট্রান্সক্রিপ্ট প্রস্তুত — বিশ্লেষণের আগে যাচাই করুন' : 'Voice transcript ready — please verify or edit before analyzing'}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  Model: <code>{transcription.asrModel}</code> · Language: <code>{transcription.detectedLanguage}</code> · {transcription.durationMs} ms
                </p>
              </div>
            )}

            {notice && (
              <div role="status" className="rounded-xl border border-primary/20 bg-background px-4 py-3 text-sm text-foreground">
                {notice}
              </div>
            )}

            {/* Editable Transcript / Free-Text Input */}
            <div className="space-y-2">
              <Label htmlFor="symptom-transcript" className="text-sm font-semibold">
                {isBn ? 'যাচাইকৃত লক্ষণের বর্ণনা (ইংরেজি / বাংলা / Banglish)' : 'Verified symptom description (English / বাংলা / Banglish)'}
              </Label>
              <Textarea
                id="symptom-transcript"
                rows={4}
                maxLength={2000}
                value={transcript}
                disabled={recording || busy}
                onChange={(event) => controller.updateTranscript(event.currentTarget.value)}
                placeholder={isBn
                  ? 'যেমন: আমার ৩ দিন ধরে চোখে ঝাপসা লাগছে এবং স্ক্রিনে তাকালে অস্বস্তি হচ্ছে…'
                  : 'Example: My eyes feel dry and blurry after using screens, or amar 2 din dhore fever…'}
                className="min-h-28 resize-y bg-card text-base leading-6"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                <span>{isBn ? 'ডেমো উদাহরণ (কাল্পনিক):' : 'Synthetic quick-fill samples:'}</span>
                <span>{transcript.trim().length} / 2000</span>
              </div>
              <div className="flex flex-wrap gap-2 pt-1">
                {SYNTHETIC_SAMPLES.map((sample) => (
                  <button
                    key={sample.label}
                    type="button"
                    disabled={recording || busy}
                    onClick={() => controller.applySampleText(sample.text)}
                    className="min-h-9 rounded-full border bg-background px-3 py-1.5 text-xs font-medium text-foreground transition-colors hover:border-primary/40 hover:bg-secondary disabled:opacity-50"
                  >
                    {sample.label}
                  </button>
                ))}
              </div>
            </div>

            {error && <Feedback tone="error">{error}</Feedback>}
            {analyzing && (
              <Feedback>
                {isBn ? 'সুরক্ষা যাচাই ও কেয়ার ক্যাটাগরি নির্ণয় চলছে…' : 'Running red-flag safety gate and mapping grounded care category…'}
              </Feedback>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-5">
              {transcript.trim() ? (
                <Button type="button" variant="outline" className="h-11 px-4" disabled={recording || busy} onClick={controller.startOver}>
                  <RotateCcw className="size-4" aria-hidden="true" /> {isBn ? 'মুছুন' : 'Clear'}
                </Button>
              ) : (
                <Button asChild variant="outline" className="h-11 px-4">
                  <Link to="/">{isBn ? 'ফিরে যান' : 'Back'}</Link>
                </Button>
              )}
              <Button
                type="button"
                className="h-12 gap-2 px-6"
                disabled={recording || busy || transcript.trim().length < 2}
                onClick={() => void controller.submitTranscript()}
              >
                <Sparkles className="size-4" aria-hidden="true" />
                {analyzing
                  ? isBn ? 'বিশ্লেষণ চলছে…' : 'Analyzing…'
                  : isBn ? 'লক্ষণ বিশ্লেষণ করুন' : 'Verify & analyze symptoms'}
              </Button>
            </div>
          </div>
        )}

        {/* STAGE 2: 0-3 Mobile-Friendly Clarifying Taps */}
        {stage === 'clarify' && clarifying && (
          <div className="demo-step space-y-6">
            <div>
              <p className="text-xs font-semibold tracking-wider text-primary uppercase">
                {isBn ? 'দ্রুত অতিরিক্ত প্রশ্ন' : 'Quick clarifying taps'}
              </p>
              <h2 className="mt-1 text-xl font-semibold tracking-tight sm:text-2xl">
                {isBn ? 'আরেকটু তথ্য দিন (১–২টি ট্যাপ)' : 'Help narrow your care category'}
              </h2>
              <p className="mt-1 text-sm text-muted-foreground">
                {isBn ? clarifying.explanationBn : clarifying.explanationEn}
              </p>
            </div>

            {clarifying.extractedSymptoms.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold text-muted-foreground">{isBn ? 'শনাক্তকৃত লক্ষণ:' : 'Extracted signals:'}</span>
                {clarifying.extractedSymptoms.map((symptom) => (
                  <Badge key={symptom} variant="secondary" className="h-7 px-2.5">{symptom}</Badge>
                ))}
              </div>
            )}

            <div className="space-y-5">
              {clarifying.clarifyingQuestions.map((question) => (
                <fieldset key={question.id} className="space-y-2.5 rounded-2xl border bg-background/60 p-4">
                  <legend className="text-base font-semibold text-foreground">
                    {isBn ? question.promptBn : question.promptEn}
                  </legend>
                  <div className="grid gap-2 sm:grid-cols-2">
                    {question.options.map((option) => {
                      const pressed = selectedClarifying[question.id] === option.value
                      return (
                        <button
                          key={option.value}
                          type="button"
                          disabled={analyzing}
                          aria-pressed={pressed}
                          onClick={() => controller.selectClarifyingOption(question.id, option.value)}
                          className={cn(
                            'flex min-h-12 items-center justify-between gap-2 rounded-xl border px-3.5 py-2.5 text-left text-sm font-medium transition-colors',
                            pressed
                              ? 'border-primary bg-secondary text-secondary-foreground'
                              : 'bg-card text-foreground hover:border-primary/40 hover:bg-secondary/50',
                          )}
                        >
                          <span>{isBn ? option.labelBn : option.labelEn}</span>
                          {pressed && <CheckCircle2 className="size-4 shrink-0 text-primary" aria-hidden="true" />}
                        </button>
                      )
                    })}
                  </div>
                </fieldset>
              ))}
            </div>

            {error && <Feedback tone="error">{error}</Feedback>}
            {analyzing && <Feedback>{isBn ? 'চূড়ান্ত ফলাফল সংরক্ষণ হচ্ছে…' : 'Finalizing grounded care category…'}</Feedback>}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-5">
              <Button type="button" variant="outline" className="h-11 px-4" disabled={analyzing} onClick={() => void controller.submitClarifying(true)}>
                {isBn ? 'এড়িয়ে যান' : 'Skip & see category'}
              </Button>
              <Button type="button" className="h-12 px-6" disabled={analyzing} onClick={() => void controller.submitClarifying(false)}>
                {analyzing ? (isBn ? 'অপেক্ষা করুন…' : 'Finalizing…') : (isBn ? 'কেয়ার ক্যাটাগরি দেখুন' : 'Continue to care category')}
              </Button>
            </div>
          </div>
        )}

        {/* STAGE 3: Grounded Non-Diagnostic Result or Urgent Safety Escalation */}
        {stage === 'completed' && completed && (
          <div className="demo-step space-y-5">
            {completed.intakeTrace?.redFlagsTriggered ? (
              <div role="alert" className="rounded-2xl border-2 border-destructive/40 bg-destructive/5 p-5">
                <div className="flex items-start gap-3">
                  <ShieldAlert className="mt-0.5 size-6 shrink-0 text-destructive" aria-hidden="true" />
                  <div className="space-y-2">
                    <Badge variant="destructive" className="h-6">
                      {isBn ? 'জরুরি সতর্কতা (নন-ডায়াগনস্টিক)' : 'Urgent safety escalation (Non-diagnostic)'}
                    </Badge>
                    <h2 className="text-xl font-semibold tracking-tight text-destructive">
                      {isBn ? 'অবিলম্বে জরুরি চিকিৎসা সহায়তা নিন' : 'Seek immediate emergency medical care'}
                    </h2>
                    <p className="text-sm leading-6 text-foreground">
                      {isBn ? completed.intakeTrace.explanationBn : completed.intakeTrace.explanationEn}
                    </p>
                    <p className="text-xs leading-5 text-muted-foreground">
                      {isBn ? completed.intakeTrace.explanationEn : completed.intakeTrace.explanationBn}
                    </p>
                    {completed.intakeTrace.extractedSymptoms.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {completed.intakeTrace.extractedSymptoms.map((flag) => (
                          <Badge key={flag} variant="outline" className="border-destructive/30 bg-card text-destructive">{flag}</Badge>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            ) : (
              <>
                <IconTile icon={CheckCircle2} className="size-12" />
                <div>
                  <h2 className="text-2xl font-semibold tracking-tight">
                    {isBn ? 'ন্যাভিগেশন সম্পন্ন হয়েছে' : 'Symptom navigation complete'}
                  </h2>
                  <p className="mt-1 text-sm text-muted-foreground">
                    {isBn
                      ? 'এই ফলাফলটি শুধুমাত্র ডেমো কেয়ার ন্যাভিগেশনের জন্য সংরক্ষিত হয়েছে — এটি কোনো চিকিৎসা নির্ণয় নয়।'
                      : `Saved ${dataMode === 'mock' ? 'in this browser' : 'to the local PostgreSQL database'}. Non-diagnostic mock care navigation only.`}
                  </p>
                </div>

                <div className="rounded-2xl border border-primary/20 bg-secondary p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-xs font-semibold tracking-wider text-secondary-foreground uppercase">
                      {isBn ? 'মক কনসালটেশন ক্যাটাগরি' : 'Mock consultation category'}
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {completed.intakeTrace?.inputChannel === 'voice_verified' && (
                        <Badge variant="outline" className="bg-card">Voice verified</Badge>
                      )}
                      <Badge variant="outline" className="bg-card">
                        {completed.intakeMode === 'medgemma_assisted' ? 'MedGemma assisted' : 'Deterministic fallback'}
                      </Badge>
                    </div>
                  </div>
                  <p className="mt-1 text-xl font-semibold text-foreground">{completed.result.category.label}</p>
                  {completed.result.category.specialty && (
                    <p className="text-sm font-medium text-secondary-foreground">{completed.result.category.specialty}</p>
                  )}
                  {completed.intakeTrace && (
                    <p className="mt-3 text-sm leading-6 text-foreground">
                      {isBn ? completed.intakeTrace.explanationBn : completed.intakeTrace.explanationEn}
                    </p>
                  )}
                </div>

                {completed.intakeTrace?.fallbackUsed && (
                  <div role="status" className="flex items-start gap-2.5 rounded-xl border bg-background px-4 py-3 text-xs leading-5 text-muted-foreground">
                    <AlertTriangle className="mt-0.5 size-4 shrink-0 text-primary" aria-hidden="true" />
                    <span>
                      AI assistant unavailable or uncertain (<code>{completed.intakeTrace.fallbackReason ?? 'fallback'}</code>) — completed safely using Aurore&apos;s deterministic grounding rules.
                    </span>
                  </div>
                )}

                {completed.intakeTrace && completed.intakeTrace.extractedSymptoms.length > 0 && (
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-xs font-semibold text-muted-foreground">{isBn ? 'শনাক্তকৃত লক্ষণ:' : 'Extracted signals:'}</span>
                    {completed.intakeTrace.extractedSymptoms.map((item) => (
                      <Badge key={item} variant="secondary" className="h-7 px-2.5">{item}</Badge>
                    ))}
                  </div>
                )}
              </>
            )}

            <div className="flex flex-wrap gap-3 border-t pt-5">
              <Button asChild className="h-12 px-5">
                <Link to="/recommendations">{isBn ? 'ডাক্তার দেখুন ও বুক করুন' : 'Find matching doctors & book'}</Link>
              </Button>
              <Button asChild variant="outline" className="h-12 px-4">
                <Link to="/history">{isBn ? 'ইতিহাস দেখুন' : 'View history'}</Link>
              </Button>
              <Button type="button" variant="outline" className="h-12 px-4" onClick={controller.startOver}>
                <RotateCcw className="size-4" aria-hidden="true" /> {isBn ? 'নতুন ইনটেক' : 'Start another'}
              </Button>
            </div>
          </div>
        )}
      </Panel>

      {/* Right Rail: Safety Guardrails & Provenance */}
      <Panel className="space-y-4">
        <h3 className="text-base font-semibold tracking-tight">
          {isBn ? 'ক্লিনিক্যাল সুরক্ষা নিয়মাবলি' : 'How Feature 1 stays safe'}
        </h3>
        <ol className="space-y-3 text-sm leading-6 text-muted-foreground">
          <li className="rounded-xl bg-background p-3">
            <p className="font-semibold text-foreground">1. {isBn ? 'যাচাইকৃত ট্রান্সক্রিপ্ট' : 'Verified transcript first'}</p>
            <p className="mt-0.5">{isBn ? 'ভয়েস রেকর্ডিং আগে টেক্সটে রূপান্তরিত হয় যাতে আপনি বিশ্লেষণের আগে ভুল সংশোধন করতে পারেন।' : 'Voice clips transcribe first so you can review and fix typos before analysis.'}</p>
          </li>
          <li className="rounded-xl bg-background p-3">
            <p className="font-semibold text-foreground">2. {isBn ? 'রেড-ফ্ল্যাগ প্রি-স্ক্রিন' : 'Deterministic red-flag gate'}</p>
            <p className="mt-0.5">{isBn ? 'বুকে ব্যথা বা শ্বাসকষ্টের মতো জরুরি লক্ষণ সাথে সাথে জরুরি নির্দেশনায় পাঠানো হয়।' : 'Urgent warning signs immediately escalate without waiting on AI.'}</p>
          </li>
          <li className="rounded-xl bg-background p-3">
            <p className="font-semibold text-foreground">3. {isBn ? 'ডাটাবেস-গ্রাউন্ডেড ডাক্তার' : 'Database-grounded doctors only'}</p>
            <p className="mt-0.5">{isBn ? 'AI কখনো কাল্পনিক ডাক্তারের নাম তৈরি করে না; শুধু PostgreSQL ক্যাটাগরি ও ডাক্তার তালিকা ব্যবহার হয়।' : 'AI never invents doctor names. Every category and slot comes strictly from PostgreSQL.'}</p>
          </li>
        </ol>
      </Panel>
    </div>
  )
}
