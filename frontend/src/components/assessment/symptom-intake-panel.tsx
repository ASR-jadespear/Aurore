import {
  AlertTriangle,
  ArrowLeft,
  CalendarDays,
  Check,
  CheckCircle2,
  Copy,
  Cpu,
  Languages,
  Mic,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  Sparkles,
  Square,
  Stethoscope,
  Upload,
} from 'lucide-react'
import { useRef, useState } from 'react'
import { Link } from 'react-router-dom'

import { Feedback } from '@/components/shared/feedback'
import { IconTile, Panel } from '@/components/shared/panel'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import type { CompletedAssessment, IntakeReasoningDetails, IntakeUrgency } from '@/features/assessment/models'
import { dataMode } from '@/features/demo/api-client'
import { useDemoSession } from '@/features/demo/session-context'
import { formatSlot } from '@/features/doctor-discovery/slot-format'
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
    label: 'Banglish · Negated chest',
    text: 'buke betha nei kintu 2 din dhore fever ar matha betha lagche',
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

function buildVisitBriefText(assessment: CompletedAssessment): string {
  const trace = assessment.intakeTrace
  if (!trace) return ''
  const lines = [
    `Project Aurore — Non-Diagnostic Care Navigation Brief`,
    `Category: ${assessment.result.category.label} (${assessment.result.category.specialty || 'General'})`,
    `Urgency: ${trace.urgencyFlag}`,
    `Verified description (${trace.detectedLanguage ?? 'en'}): "${trace.userVerifiedTranscript}"`,
    `Extracted signals: ${trace.extractedSymptoms.join(', ')}`,
  ]
  if (trace.reasoning?.modifiers.negatedSymptoms.length) {
    lines.push(`Verified negatives: denies ${trace.reasoning.modifiers.negatedSymptoms.join(', ')}`)
  }
  if (trace.reasoning?.modifiers.duration) {
    lines.push(`Duration: ${trace.reasoning.modifiers.duration}`)
  }
  if (trace.reasoning?.modifiers.progression) {
    lines.push(`Course: ${trace.reasoning.modifiers.progression}`)
  }
  if (trace.clarifyingAnswers.length) {
    lines.push('Clarifying Q&A:')
    for (const ans of trace.clarifyingAnswers) {
      lines.push(`- ${ans.questionLabel}: ${ans.answerLabel}`)
    }
  }
  if (trace.reasoning?.visitPrepQuestionsEn.length) {
    lines.push('Questions for clinician:')
    for (const q of trace.reasoning.visitPrepQuestionsEn) {
      lines.push(`- ${q}`)
    }
  }
  lines.push('Note: Synthetic navigation summary only — not a medical diagnosis.')
  return lines.join('\n')
}

function UrgencyPill({ urgency, isBn }: { urgency: IntakeUrgency; isBn: boolean }) {
  if (urgency === 'urgent_escalation') {
    return <Badge variant="destructive">{isBn ? 'জরুরি সতর্কতা' : 'Urgent emergency'}</Badge>
  }
  if (urgency === 'prompt') {
    return (
      <Badge variant="outline" className="border-amber-600/40 bg-amber-500/10 text-amber-800 dark:text-amber-300">
        {isBn ? 'দ্রুত পরামর্শ (২৪–৪৮ ঘণ্টা)' : 'Prompt care (24–48h)'}
      </Badge>
    )
  }
  return <Badge variant="secondary">{isBn ? 'নিয়মিত ভিজিট' : 'Routine care'}</Badge>
}

function ClinicalReasoningCard({ reasoning, isBn }: { reasoning: IntakeReasoningDetails; isBn: boolean }) {
  const maxScore = Math.max(1, ...reasoning.categoryScores.map((c) => c.score))
  const prepList = isBn ? reasoning.visitPrepQuestionsBn : reasoning.visitPrepQuestionsEn
  const watchList = isBn ? reasoning.watchOutSignsBn : reasoning.watchOutSignsEn

  return (
    <div className="space-y-4 rounded-2xl border bg-background/70 p-4">
      <div className="space-y-1">
        <p className="text-xs font-semibold tracking-wider text-primary uppercase">
          {isBn ? 'মেডিকেল রিজনিং ও ক্লিনিক্যাল কনটেক্সট' : 'Clinical reasoning breakdown'}
        </p>
        <p className="text-sm leading-6 text-foreground">
          {isBn ? reasoning.clinicalSummaryBn : reasoning.clinicalSummaryEn}
        </p>
        <p className="text-xs leading-5 text-muted-foreground">
          {isBn ? reasoning.urgencyRationaleBn : reasoning.urgencyRationaleEn}
        </p>
      </div>

      {(reasoning.modifiers.duration ||
        reasoning.modifiers.progression ||
        reasoning.modifiers.contextTags.length > 0 ||
        reasoning.modifiers.negatedSymptoms.length > 0) && (
        <div className="flex flex-wrap gap-1.5">
          {reasoning.modifiers.duration && (
            <Badge variant="outline" className="bg-card text-xs">
              {isBn ? 'সময়কাল:' : 'Duration:'} {reasoning.modifiers.duration}
            </Badge>
          )}
          {reasoning.modifiers.progression && (
            <Badge variant="outline" className="bg-card text-xs">
              {isBn ? 'ধরন:' : 'Course:'} {reasoning.modifiers.progression}
            </Badge>
          )}
          {reasoning.modifiers.contextTags.map((tag) => (
            <Badge key={tag} variant="secondary" className="text-xs">{tag}</Badge>
          ))}
          {reasoning.modifiers.negatedSymptoms.map((neg) => (
            <Badge key={neg} variant="outline" className="border-primary/30 bg-card text-xs text-primary">
              {isBn ? 'অনুপস্থিত:' : 'Denies:'} {neg}
            </Badge>
          ))}
        </div>
      )}

      {reasoning.categoryScores.length > 0 && (
        <div className="space-y-2 border-t pt-3">
          <p className="text-xs font-semibold text-muted-foreground uppercase">
            {isBn ? 'বিভাগভিত্তিক সামঞ্জস্য বিশ্লেষণ' : 'Category fit comparison'}
          </p>
          <div className="space-y-2">
            {reasoning.categoryScores.map((item) => {
              const pct = item.score > 0 ? Math.max(12, Math.round((item.score / maxScore) * 100)) : 6
              return (
                <div key={item.categoryId} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-semibold text-foreground">{item.label}</span>
                    <span className="text-muted-foreground">{item.score} pts</span>
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                    <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${pct}%` }} />
                  </div>
                  <p className="text-xs text-muted-foreground">{isBn ? item.rationaleBn : item.rationaleEn}</p>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {(prepList.length > 0 || watchList.length > 0) && (
        <div className="grid gap-3 border-t pt-3 sm:grid-cols-2">
          {prepList.length > 0 && (
            <div className="rounded-xl border bg-card p-3">
              <p className="text-xs font-semibold text-foreground">
                {isBn ? 'ডাক্তারকে জিজ্ঞাসা করার প্রশ্ন' : 'Questions to ask your doctor'}
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-muted-foreground">
                {prepList.map((q) => <li key={q}>{q}</li>)}
              </ul>
            </div>
          )}
          {watchList.length > 0 && (
            <div className="rounded-xl border border-destructive/20 bg-destructive/5 p-3">
              <p className="text-xs font-semibold text-destructive">
                {isBn ? 'জরুরি সতর্কতা (এসব দেখলে দ্রুত যান)' : 'Seek urgent care if you develop'}
              </p>
              <ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-5 text-muted-foreground">
                {watchList.map((w) => <li key={w}>{w}</li>)}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  )
}

export function SymptomIntakePanel() {
  const { addAssessment } = useDemoSession()
  const controller = useSymptomIntake(addAssessment)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const [copiedBrief, setCopiedBrief] = useState(false)
  const isBn = controller.language === 'bn'

  const {
    aiStatus,
    probeResult,
    probing,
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
    clarifyingRound,
    selectedClarifying,
    completed,
    topDoctors,
    loadingDoctors,
  } = controller

  const busy = transcribing || analyzing
  const activeStep = stage === 'completed' ? 3 : stage === 'clarify' ? 2 : 1

  async function copyBrief() {
    if (!completed) return
    try {
      await navigator.clipboard.writeText(buildVisitBriefText(completed))
      setCopiedBrief(true)
      window.setTimeout(() => setCopiedBrief(false), 2200)
    } catch {
      // Clipboard may be restricted in non-HTTPS contexts; ignore silently.
    }
  }

  return (
    <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(17rem,1fr)]">
      <Panel className="space-y-6 sm:p-7">
        {/* Top bar: Live adapter status, reachability probe, and EN/বাংলা toggle */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-b pb-4">
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={aiStatus.medgemmaConfigured && !aiStatus.medgemmaCircuitOpen ? 'default' : 'secondary'} className="h-7 gap-1.5 px-2.5">
              <Cpu className="size-3.5" aria-hidden="true" />
              {aiStatus.medgemmaConfigured && !aiStatus.medgemmaCircuitOpen
                ? `MedGemma · ${aiStatus.medgemmaModel}`
                : isBn ? 'নির্ধারিত ফলব্যাক চালু' : 'Deterministic reasoning ready'}
            </Badge>
            <Badge variant="outline" className="h-7 gap-1.5 px-2.5 text-muted-foreground">
              <Mic className="size-3.5" aria-hidden="true" />
              {aiStatus.asrConfigured && !aiStatus.asrCircuitOpen
                ? isBn ? 'ভয়েস ASR প্রস্তুত' : 'Voice ASR ready'
                : isBn ? 'ভয়েস অফলাইন (টাইপ সক্রিয়)' : 'Voice ASR offline (typing active)'}
            </Badge>
            {dataMode !== 'mock' && (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 gap-1 px-2 text-xs text-muted-foreground"
                disabled={probing}
                onClick={() => void controller.runProbe()}
              >
                <RefreshCw className={cn('size-3', probing && 'animate-spin')} aria-hidden="true" />
                {probing ? 'Probing…' : 'Probe endpoints'}
              </Button>
            )}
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

        {probeResult && (
          <div role="status" className="flex flex-wrap gap-3 rounded-xl border bg-background px-3.5 py-2 text-xs text-muted-foreground">
            <span><strong>MedGemma:</strong> {probeResult.medgemmaDetail}</span>
            <span>·</span>
            <span><strong>ASR:</strong> {probeResult.asrDetail}</span>
          </div>
        )}

        {/* 3-Step Visual Progress Bar */}
        <ol aria-label="Intake steps" className="grid grid-cols-3 gap-2 text-xs">
          {[
            { num: 1, labelEn: '1. Symptom & voice', labelBn: '১. লক্ষণ ও ভয়েস' },
            { num: 2, labelEn: '2. Clarify context', labelBn: '২. প্রাসঙ্গিক প্রশ্ন' },
            { num: 3, labelEn: '3. Reasoning & match', labelBn: '৩. বিশ্লেষণ ও ডাক্তার' },
          ].map((step) => {
            const done = activeStep > step.num
            const current = activeStep === step.num
            return (
              <li
                key={step.num}
                className={cn(
                  'rounded-lg border px-2.5 py-1.5 font-medium transition-colors',
                  current ? 'border-primary bg-secondary text-secondary-foreground'
                    : done ? 'border-primary/30 bg-background text-primary' : 'bg-background text-muted-foreground',
                )}
              >
                {isBn ? step.labelBn : step.labelEn}
              </li>
            )
          })}
        </ol>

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
                  ? 'ইংরেজি, বাংলা বা বাংলিশে কাল্পনিক লক্ষণ বলুন বা লিখুন। কোনো লক্ষণ না থাকলে তাও উল্লেখ করতে পারেন (যেমন: "বুকে ব্যথা নেই")।'
                  : 'Use English, বাংলা, or Banglish with fictional demo symptoms. Negative details (e.g. "no chest pain") are recognized safely.'}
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
                  : 'Example: My eyes feel dry and blurry after using screens, or buke betha nei kintu 2 din dhore fever…'}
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
                {isBn ? 'সুরক্ষা যাচাই ও কেয়ার ক্যাটাগরি নির্ণয় চলছে…' : 'Running red-flag safety gate and clinical navigation reasoning…'}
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

        {/* STAGE 2: Adaptive Multi-Round Clarifying Taps */}
        {stage === 'clarify' && clarifying && (
          <div className="demo-step space-y-6">
            <div>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="text-xs font-semibold tracking-wider text-primary uppercase">
                  {isBn ? `ধাপ ${clarifyingRound} · দ্রুত অতিরিক্ত প্রশ্ন` : `Round ${clarifyingRound} · Adaptive follow-up`}
                </p>
                <div className="flex flex-wrap items-center gap-1.5">
                  <UrgencyPill urgency={clarifying.urgencyFlag} isBn={isBn} />
                  {clarifying.preliminaryCategory && (
                    <Badge variant="outline" className="text-xs">
                      {isBn ? 'প্রাথমিক:' : 'Leaning:'} {clarifying.preliminaryCategory.label}
                    </Badge>
                  )}
                </div>
              </div>
              <h2 className="mt-1 text-xl font-semibold tracking-tight sm:text-2xl">
                {isBn ? 'আরেকটু তথ্য দিন' : 'Refine your symptom context'}
              </h2>
              <p className="mt-1 text-sm text-muted-foreground">
                {isBn ? clarifying.explanationBn : clarifying.explanationEn}
              </p>
            </div>

            {(clarifying.extractedSymptoms.length > 0 || (clarifying.reasoning?.modifiers.negatedSymptoms.length ?? 0) > 0) && (
              <div className="flex flex-wrap items-center gap-2 rounded-xl border bg-background/70 p-3">
                <span className="text-xs font-semibold text-muted-foreground">{isBn ? 'শনাক্তকৃত তথ্য:' : 'Signals:'}</span>
                {clarifying.extractedSymptoms.map((symptom) => (
                  <Badge key={symptom} variant="secondary" className="h-7 px-2.5">{symptom}</Badge>
                ))}
                {clarifying.reasoning?.modifiers.negatedSymptoms.map((neg) => (
                  <Badge key={neg} variant="outline" className="h-7 border-primary/30 bg-card px-2.5 text-primary">
                    {isBn ? 'অনুপস্থিত:' : 'Denies:'} {neg}
                  </Badge>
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
            {analyzing && <Feedback>{isBn ? 'ফলাফল যাচাই ও সংরক্ষণ হচ্ছে…' : 'Updating clinical navigation reasoning…'}</Feedback>}

            <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-5">
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" className="h-11 gap-1.5 px-3.5" disabled={analyzing} onClick={controller.editTranscript}>
                  <ArrowLeft className="size-4" aria-hidden="true" /> {isBn ? 'সম্পাদনা' : 'Edit text'}
                </Button>
                <Button type="button" variant="outline" className="h-11 px-4" disabled={analyzing} onClick={() => void controller.submitClarifying(true)}>
                  {isBn ? 'এড়িয়ে যান' : 'Skip & finish'}
                </Button>
              </div>
              <Button type="button" className="h-12 px-6" disabled={analyzing} onClick={() => void controller.submitClarifying(false)}>
                {analyzing ? (isBn ? 'অপেক্ষা করুন…' : 'Analyzing…') : (isBn ? 'পরবর্তী ধাপ' : 'Continue')}
              </Button>
            </div>
          </div>
        )}

        {/* STAGE 3: Grounded Non-Diagnostic Result, Reasoning Breakdown & Doctor Matches */}
        {stage === 'completed' && completed && (
          <div className="demo-step space-y-5">
            {completed.intakeTrace?.redFlagsTriggered ? (
              <div role="alert" className="space-y-4 rounded-2xl border-2 border-destructive/40 bg-destructive/5 p-5">
                <div className="flex items-start gap-3">
                  <ShieldAlert className="mt-0.5 size-6 shrink-0 text-destructive" aria-hidden="true" />
                  <div className="space-y-2">
                    <Badge variant="destructive" className="h-6">
                      {completed.intakeTrace.redFlags.includes('self_harm_crisis')
                        ? (isBn ? 'তাৎক্ষণিক সংকট সহায়তা (নন-ডায়াগনস্টিক)' : 'Immediate crisis support (Non-diagnostic)')
                        : (isBn ? 'জরুরি সতর্কতা (নন-ডায়াগনস্টিক)' : 'Urgent safety escalation (Non-diagnostic)')}
                    </Badge>
                    <h2 className="text-xl font-semibold tracking-tight text-destructive">
                      {completed.intakeTrace.redFlags.includes('self_harm_crisis')
                        ? (isBn ? 'এখনই মানবিক ও জরুরি সহায়তা নিন' : 'Immediate crisis support is available right now')
                        : (isBn ? 'অবিলম্বে জরুরি চিকিৎসা সহায়তা নিন' : 'Seek immediate emergency medical care')}
                    </h2>
                    <p className="text-sm leading-6 text-foreground">
                      {isBn ? completed.intakeTrace.explanationBn : completed.intakeTrace.explanationEn}
                    </p>
                    <p className="text-xs leading-5 text-muted-foreground">
                      {isBn ? completed.intakeTrace.explanationEn : completed.intakeTrace.explanationBn}
                    </p>
                    {completed.intakeTrace.redFlags.includes('self_harm_crisis') ? (
                      <div className="flex flex-wrap gap-2 pt-1">
                        <Badge variant="destructive">999 Emergency (Bangladesh)</Badge>
                        <Badge variant="outline" className="border-destructive/40 bg-card text-foreground">
                          Kaan Pete Roi: 09612-119911
                        </Badge>
                      </div>
                    ) : completed.intakeTrace.extractedSymptoms.length > 0 && (
                      <div className="flex flex-wrap gap-1.5 pt-1">
                        {completed.intakeTrace.extractedSymptoms.map((flag) => (
                          <Badge key={flag} variant="outline" className="border-destructive/30 bg-card text-destructive">{flag}</Badge>
                        ))}
                      </div>
                    )}
                  </div>
                </div>
                <div className="flex flex-wrap gap-2 border-t border-destructive/20 pt-3">
                  <Button type="button" variant="outline" size="sm" className="h-10 gap-1.5 bg-card" onClick={() => void copyBrief()}>
                    {copiedBrief ? <Check className="size-4 text-primary" aria-hidden="true" /> : <Copy className="size-4" aria-hidden="true" />}
                    {copiedBrief ? (isBn ? 'কপি হয়েছে' : 'Copied handoff summary') : (isBn ? 'ইমার্জেন্সি নোট কপি করুন' : 'Copy emergency handoff note')}
                  </Button>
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
                      {completed.intakeTrace && (
                        <UrgencyPill urgency={completed.intakeTrace.urgencyFlag} isBn={isBn} />
                      )}
                      {completed.intakeTrace?.inputChannel === 'voice_verified' && (
                        <Badge variant="outline" className="bg-card">Voice verified</Badge>
                      )}
                      <Badge variant="outline" className="bg-card">
                        {completed.intakeMode === 'medgemma_assisted' ? 'MedGemma assisted' : 'Deterministic engine'}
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

                {completed.intakeTrace?.reasoning && (
                  <ClinicalReasoningCard reasoning={completed.intakeTrace.reasoning} isBn={isBn} />
                )}

                {/* Inline Database-Grounded Top Matching Doctors Preview */}
                <div className="space-y-3 rounded-2xl border bg-background/60 p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <Stethoscope className="size-4 text-primary" aria-hidden="true" />
                      <h3 className="text-sm font-semibold">
                        {isBn ? 'ডাটাবেস-ভিত্তিক সম্ভাব্য ডাক্তার' : 'Top matching synthetic doctors'}
                      </h3>
                    </div>
                    <Link to="/recommendations" className="text-xs font-semibold text-primary hover:underline">
                      {isBn ? 'সব ডাক্তার ও ফিল্টার দেখুন →' : 'Filter & book all slots →'}
                    </Link>
                  </div>
                  {loadingDoctors && <p className="text-xs text-muted-foreground">Loading verified schedule matches…</p>}
                  {!loadingDoctors && topDoctors.length === 0 && (
                    <p className="text-xs text-muted-foreground">Open doctor recommendations to browse all available clinics.</p>
                  )}
                  {!loadingDoctors && topDoctors.length > 0 && (
                    <div className="grid gap-2.5 sm:grid-cols-3">
                      {topDoctors.map((match) => (
                        <div key={match.doctor.id} className="flex flex-col justify-between rounded-xl border bg-card p-3">
                          <div>
                            <p className="text-sm font-semibold text-foreground">{match.doctor.name}</p>
                            <p className="text-xs text-muted-foreground">{match.specialties[0]?.name ?? 'Specialist'} · {match.facility.district}</p>
                          </div>
                          {match.slots[0] && (
                            <p className="mt-2 flex items-center gap-1.5 text-xs font-medium text-primary">
                              <CalendarDays className="size-3.5 shrink-0" aria-hidden="true" />
                              {formatSlot(match.slots[0].startsAt)}
                            </p>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </>
            )}

            <div className="flex flex-wrap gap-3 border-t pt-5">
              {!completed.intakeTrace?.redFlags.includes('self_harm_crisis') && (
                <Button asChild className="h-12 px-5" variant={completed.intakeTrace?.redFlagsTriggered ? 'outline' : 'default'}>
                  <Link to="/recommendations">
                    {completed.intakeTrace?.redFlagsTriggered
                      ? (isBn ? 'তবুও রুটিন ডাক্তার দেখুন' : 'Browse routine clinics anyway')
                      : (isBn ? 'ডাক্তার দেখুন ও বুক করুন' : 'Book matching doctor')}
                  </Link>
                </Button>
              )}
              {!completed.intakeTrace?.redFlagsTriggered && (
                <Button type="button" variant="outline" className="h-12 gap-1.5 px-4" onClick={() => void copyBrief()}>
                  {copiedBrief ? <Check className="size-4 text-primary" aria-hidden="true" /> : <Copy className="size-4" aria-hidden="true" />}
                  {copiedBrief ? (isBn ? 'কপি হয়েছে' : 'Copied brief') : (isBn ? 'ভিজিট নোট কপি' : 'Copy visit brief')}
                </Button>
              )}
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
            <p className="font-semibold text-foreground">1. {isBn ? 'যাচাইকৃত ট্রান্সক্রিপ্ট ও নেগেশন' : 'Verified transcript & negations'}</p>
            <p className="mt-0.5">{isBn ? 'ভয়েস রেকর্ডিং আগে টেক্সটে রূপান্তর হয় এবং "ব্যথা নেই" ধরনের অনুপস্থিত লক্ষণ আলাদা করে বিবেচনা করা হয়।' : 'Voice clips transcribe for editing first, and negated symptoms ("no chest pain") never false-escalate.'}</p>
          </li>
          <li className="rounded-xl bg-background p-3">
            <p className="font-semibold text-foreground">2. {isBn ? 'রেড-ফ্ল্যাগ প্রি-স্ক্রিন' : 'Deterministic red-flag gate'}</p>
            <p className="mt-0.5">{isBn ? 'বুকে ব্যথা বা শ্বাসকষ্টের মতো জরুরি লক্ষণ সাথে সাথে জরুরি নির্দেশনায় পাঠানো হয়।' : 'Urgent warning signs immediately escalate without waiting on AI.'}</p>
          </li>
          <li className="rounded-xl bg-background p-3">
            <p className="font-semibold text-foreground">3. {isBn ? 'স্বচ্ছ রিজনিং ও ডাটাবেস ডাক্তার' : 'Transparent reasoning & DB doctors'}</p>
            <p className="mt-0.5">{isBn ? 'প্রতিটি ফলাফলে বিভাগ তুলনা, প্রশ্ন প্রস্তুতি ও কেবল PostgreSQL-এর যাচাইকৃত ডাক্তার তালিকা দেখানো হয়।' : 'Every result includes category-fit rationale, visit-prep questions, and PostgreSQL-only doctors.'}</p>
          </li>
        </ol>
      </Panel>
    </div>
  )
}
