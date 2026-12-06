import { useEffect, useRef, useState } from 'react'

import type { CompletedAssessment, IntakeClarifyingAnswer } from '@/features/assessment/models'
import { DemoApiError, dataMode, demoPatientId } from '@/features/demo/api-client'

import {
  isVoiceRecordingSupported,
  startVoiceRecorder,
  type ActiveVoiceRecorder,
  type RecordedClip,
} from './audio-recorder'
import { runMockSymptomIntake } from './fallback-engine'
import { analyzeSymptomIntake, getAiStatus, transcribeVoiceAudio } from './intake-api'
import type {
  AiStatus,
  ClarifyingIntakeResponse,
  UiLanguage,
  VoiceTranscription,
} from './models'

export type IntakeStage = 'compose' | 'verify-transcript' | 'clarify' | 'completed'

const DEFAULT_OFFLINE_STATUS: AiStatus = {
  medgemmaConfigured: false,
  medgemmaModel: null,
  medgemmaCircuitOpen: false,
  asrConfigured: false,
  asrCircuitOpen: false,
  deterministicFallbackReady: true,
}

export function useSymptomIntake(recordCompletion: (session: CompletedAssessment) => Promise<void>) {
  const [language, setLanguage] = useState<UiLanguage>('en')
  const [aiStatus, setAiStatus] = useState<AiStatus>(DEFAULT_OFFLINE_STATUS)
  const [stage, setStage] = useState<IntakeStage>('compose')
  const [transcript, setTranscript] = useState('')
  const [inputChannel, setInputChannel] = useState<'text' | 'voice_verified'>('text')
  const [transcription, setTranscription] = useState<VoiceTranscription | null>(null)

  const [recording, setRecording] = useState(false)
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [audioLevel, setAudioLevel] = useState(0)
  const [speechActive, setSpeechActive] = useState(false)
  const [transcribing, setTranscribing] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const [clarifying, setClarifying] = useState<ClarifyingIntakeResponse | null>(null)
  const [selectedClarifying, setSelectedClarifying] = useState<Record<string, string>>({})
  const [completed, setCompleted] = useState<CompletedAssessment | null>(null)

  const recorderRef = useRef<ActiveVoiceRecorder | null>(null)
  const voiceSupported = isVoiceRecordingSupported()

  useEffect(() => {
    if (dataMode === 'mock') return
    let active = true
    getAiStatus()
      .then((status) => { if (active) setAiStatus(status) })
      .catch(() => { if (active) setAiStatus(DEFAULT_OFFLINE_STATUS) })
    return () => { active = false }
  }, [])

  useEffect(() => () => {
    recorderRef.current?.cancel()
    recorderRef.current = null
  }, [])

  async function processAudioClip(clip: { blob: Blob; filename: string }) {
    setError(null)
    setNotice(null)
    setTranscribing(true)
    try {
      if (dataMode === 'mock') {
        setNotice(
          language === 'bn'
            ? 'মক মোডে ভয়েস সার্ভার সংযুক্ত নেই। নিচে লক্ষণ লিখে বা নমুনা চিপ বেছে নিয়ে যাচাই করুন।'
            : 'Mock mode does not connect to the PC 2 voice worker. Review or type symptoms below to test the intake flow.',
        )
        setStage('verify-transcript')
        return
      }
      const result = await transcribeVoiceAudio(clip.blob, clip.filename, 'auto')
      setTranscription(result)
      setTranscript(result.transcript)
      setInputChannel('voice_verified')
      setStage('verify-transcript')
    } catch (err) {
      if (err instanceof DemoApiError) {
        setError(err.detail ?? err.message)
      } else {
        setError('Could not transcribe the audio clip. You can type your symptoms directly below.')
      }
    } finally {
      setTranscribing(false)
    }
  }

  async function startRecording() {
    if (recording || transcribing || analyzing) return
    setError(null)
    setNotice(null)
    try {
      const active = await startVoiceRecorder({
        onLevel: (level, hasSpeech) => {
          setAudioLevel(level)
          setSpeechActive(hasSpeech)
        },
        onElapsed: (seconds) => setElapsedSeconds(seconds),
        onAutoStop: (clip: RecordedClip) => {
          recorderRef.current = null
          setRecording(false)
          setAudioLevel(0)
          setSpeechActive(false)
          void processAudioClip(clip)
        },
      })
      recorderRef.current = active
      setElapsedSeconds(0)
      setRecording(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Microphone permission was blocked. Please type your symptoms below.')
    }
  }

  async function stopRecording() {
    const active = recorderRef.current
    if (!active) return
    recorderRef.current = null
    setRecording(false)
    setAudioLevel(0)
    setSpeechActive(false)
    try {
      const clip = await active.stop()
      await processAudioClip(clip)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not finalize the recording.')
    }
  }

  function cancelRecording() {
    recorderRef.current?.cancel()
    recorderRef.current = null
    setRecording(false)
    setElapsedSeconds(0)
    setAudioLevel(0)
    setSpeechActive(false)
  }

  async function uploadAudioFile(file: File) {
    if (recording || transcribing || analyzing) return
    await processAudioClip({ blob: file, filename: file.name || 'upload.webm' })
  }

  function updateTranscript(value: string) {
    setTranscript(value)
    setError(null)
    if (!transcription) setInputChannel('text')
  }

  function applySampleText(sample: string) {
    setTranscript(sample)
    setTranscription(null)
    setInputChannel('text')
    setError(null)
    setNotice(null)
    if (stage !== 'compose') setStage('compose')
  }

  function selectClarifyingOption(questionId: string, optionValue: string) {
    setSelectedClarifying((current) => ({ ...current, [questionId]: optionValue }))
    setError(null)
  }

  async function runAnalysis(options: { finalize: boolean; clarifyingAnswers: IntakeClarifyingAnswer[] }) {
    const cleaned = transcript.trim()
    if (cleaned.length < 2) {
      setError(
        language === 'bn'
          ? 'বিশ্লেষণ করার আগে অনুগ্রহ করে কমপক্ষে কয়েকটি শব্দে আপনার লক্ষণ লিখুন।'
          : 'Please describe your symptoms in a few words before analyzing.',
      )
      return
    }

    setAnalyzing(true)
    setError(null)
    setNotice(null)
    const payload = {
      patientId: demoPatientId,
      transcript: cleaned,
      inputChannel,
      asrModel: transcription?.asrModel ?? null,
      detectedLanguage: transcription?.detectedLanguage ?? null,
      clarifyingAnswers: options.clarifyingAnswers,
      finalize: options.finalize,
    }

    try {
      const response = dataMode === 'mock'
        ? runMockSymptomIntake(payload)
        : await analyzeSymptomIntake(payload)

      if (response.status === 'needs-clarification') {
        setClarifying(response)
        setSelectedClarifying({})
        setStage('clarify')
      } else {
        await recordCompletion(response.assessment)
        setCompleted(response.assessment)
        setClarifying(null)
        setStage('completed')
      }
    } catch (err) {
      if (err instanceof DemoApiError) {
        setError(err.detail ?? err.message)
      } else {
        setError('Could not reach the local Aurore API. Check that FastAPI is running and try again.')
      }
    } finally {
      setAnalyzing(false)
    }
  }

  async function submitTranscript() {
    await runAnalysis({ finalize: false, clarifyingAnswers: [] })
  }

  async function submitClarifying(skip = false) {
    const answers: IntakeClarifyingAnswer[] = []
    if (!skip && clarifying) {
      for (const question of clarifying.clarifyingQuestions) {
        const chosen = selectedClarifying[question.id]
        const option = question.options.find((item) => item.value === chosen)
        if (option) {
          answers.push({
            questionId: question.id,
            questionLabel: question.promptEn,
            answerValue: option.value,
            answerLabel: option.labelEn,
          })
        }
      }
    }
    await runAnalysis({ finalize: true, clarifyingAnswers: answers })
  }

  function startOver() {
    cancelRecording()
    setStage('compose')
    setTranscript('')
    setInputChannel('text')
    setTranscription(null)
    setClarifying(null)
    setSelectedClarifying({})
    setCompleted(null)
    setError(null)
    setNotice(null)
  }

  return {
    language,
    setLanguage,
    aiStatus,
    stage,
    transcript,
    inputChannel,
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
    startRecording,
    stopRecording,
    cancelRecording,
    uploadAudioFile,
    updateTranscript,
    applySampleText,
    selectClarifyingOption,
    submitTranscript,
    submitClarifying,
    startOver,
  }
}
