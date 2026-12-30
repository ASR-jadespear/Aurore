import { useEffect, useRef, useState } from 'react'

import type { CompletedAssessment, IntakeClarifyingAnswer } from '@/features/assessment/models'
import { DemoApiError, dataMode, demoPatientId } from '@/features/demo/api-client'
import { apiDoctorProvider } from '@/features/doctor-discovery/api-provider'
import { defaultDiscoveryFilters, discoverDoctors } from '@/features/doctor-discovery/matching'
import { createMockDoctorProvider } from '@/features/doctor-discovery/mock-provider'
import type { DoctorMatch } from '@/features/doctor-discovery/models'

import {
  isVoiceRecordingSupported,
  startVoiceRecorder,
  type ActiveVoiceRecorder,
  type RecordedClip,
} from './audio-recorder'
import { runMockSymptomIntake } from './fallback-engine'
import { analyzeSymptomIntake, getAiStatus, probeAiStatus, transcribeVoiceAudio } from './intake-api'
import type {
  AiProbeStatus,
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

const discoveryProvider = dataMode === 'mock' ? createMockDoctorProvider(Date.now()) : apiDoctorProvider

export function useSymptomIntake(recordCompletion: (session: CompletedAssessment) => Promise<void>) {
  const [language, setLanguage] = useState<UiLanguage>('en')
  const [aiStatus, setAiStatus] = useState<AiStatus>(DEFAULT_OFFLINE_STATUS)
  const [probeResult, setProbeResult] = useState<AiProbeStatus | null>(null)
  const [probing, setProbing] = useState(false)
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
  const [clarifyingHistory, setClarifyingHistory] = useState<IntakeClarifyingAnswer[]>([])
  const [clarifyingRound, setClarifyingRound] = useState(1)
  const [selectedClarifying, setSelectedClarifying] = useState<Record<string, string>>({})
  const [completed, setCompleted] = useState<CompletedAssessment | null>(null)
  const [topDoctors, setTopDoctors] = useState<DoctorMatch[]>([])
  const [loadingDoctors, setLoadingDoctors] = useState(false)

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

  async function runProbe() {
    if (dataMode === 'mock' || probing) return
    setProbing(true)
    try {
      const [status, probe] = await Promise.all([getAiStatus(), probeAiStatus()])
      setAiStatus(status)
      setProbeResult(probe)
    } catch {
      setError('Could not probe local AI/ASR endpoints.')
    } finally {
      setProbing(false)
    }
  }

  async function loadTopDoctors(categoryId: string) {
    setLoadingDoctors(true)
    try {
      const catalog = discoveryProvider.findDirectory
        ? await discoveryProvider.findDirectory(categoryId, defaultDiscoveryFilters)
        : await discoveryProvider.loadDirectory()
      const matches = await discoverDoctors(discoveryProvider, catalog, categoryId, defaultDiscoveryFilters, Date.now())
      setTopDoctors(matches.slice(0, 3))
    } catch {
      setTopDoctors([])
    } finally {
      setLoadingDoctors(false)
    }
  }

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
    setClarifyingHistory([])
    setClarifyingRound(1)
    setError(null)
    setNotice(null)
    if (stage !== 'compose') setStage('compose')
  }

  function editTranscript() {
    setError(null)
    setStage(transcription ? 'verify-transcript' : 'compose')
  }

  function selectClarifyingOption(questionId: string, optionValue: string) {
    setSelectedClarifying((current) => ({ ...current, [questionId]: optionValue }))
    setError(null)
  }

  async function runAnalysis(options: { finalize: boolean; clarifyingAnswers: IntakeClarifyingAnswer[]; nextRound: number }) {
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
        setClarifyingHistory(options.clarifyingAnswers)
        setClarifyingRound(options.nextRound)
        setSelectedClarifying({})
        setStage('clarify')
      } else {
        await recordCompletion(response.assessment)
        setCompleted(response.assessment)
        setClarifying(null)
        setClarifyingHistory([])
        setClarifyingRound(1)
        setStage('completed')
        if (!response.assessment.intakeTrace?.redFlagsTriggered) {
          void loadTopDoctors(response.assessment.result.category.id)
        } else {
          setTopDoctors([])
        }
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
    await runAnalysis({ finalize: false, clarifyingAnswers: [], nextRound: 1 })
  }

  async function submitClarifying(skip = false) {
    const roundAnswers: IntakeClarifyingAnswer[] = []
    if (!skip && clarifying) {
      for (const question of clarifying.clarifyingQuestions) {
        const chosen = selectedClarifying[question.id]
        const option = question.options.find((item) => item.value === chosen)
        if (option) {
          roundAnswers.push({
            questionId: question.id,
            questionLabel: question.promptEn,
            answerValue: option.value,
            answerLabel: option.labelEn,
          })
        }
      }
    }
    const mergedById = new Map<string, IntakeClarifyingAnswer>()
    for (const prev of clarifyingHistory) mergedById.set(prev.questionId, prev)
    for (const curr of roundAnswers) mergedById.set(curr.questionId, curr)
    const accumulated = Array.from(mergedById.values())

    const shouldFinalize = skip || clarifyingRound >= 2 || roundAnswers.length === 0
    await runAnalysis({
      finalize: shouldFinalize,
      clarifyingAnswers: accumulated,
      nextRound: clarifyingRound + 1,
    })
  }

  function startOver() {
    cancelRecording()
    setStage('compose')
    setTranscript('')
    setInputChannel('text')
    setTranscription(null)
    setClarifying(null)
    setClarifyingHistory([])
    setClarifyingRound(1)
    setSelectedClarifying({})
    setCompleted(null)
    setTopDoctors([])
    setError(null)
    setNotice(null)
  }

  return {
    language,
    setLanguage,
    aiStatus,
    probeResult,
    probing,
    runProbe,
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
    clarifyingHistory,
    clarifyingRound,
    selectedClarifying,
    completed,
    topDoctors,
    loadingDoctors,
    startRecording,
    stopRecording,
    cancelRecording,
    uploadAudioFile,
    updateTranscript,
    applySampleText,
    editTranscript,
    selectClarifyingOption,
    submitTranscript,
    submitClarifying,
    startOver,
  }
}
