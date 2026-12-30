import { DemoApiError, demoApi, readApiErrorDetail } from '@/features/demo/api-client'

import type {
  AiProbeStatus,
  AiStatus,
  IntakeAnalyzeResponse,
  SymptomIntakeRequestPayload,
  VoiceTranscription,
} from './models'

export function getAiStatus() {
  return demoApi<AiStatus>('/ai/status')
}

export function probeAiStatus() {
  return demoApi<AiProbeStatus>('/ai/probe')
}

export async function transcribeVoiceAudio(
  audio: Blob,
  filename: string,
  language?: 'auto' | 'en' | 'bn',
): Promise<VoiceTranscription> {
  const form = new FormData()
  form.append('file', audio, filename)
  if (language) form.append('language', language)

  const response = await fetch('/api/voice/transcribe', {
    method: 'POST',
    headers: { 'X-Aurore-Demo': 'local' },
    body: form,
    cache: 'no-store',
  })
  if (!response.ok) throw new DemoApiError(response.status, await readApiErrorDetail(response))
  return response.json() as Promise<VoiceTranscription>
}

export function analyzeSymptomIntake(payload: SymptomIntakeRequestPayload) {
  return demoApi<IntakeAnalyzeResponse>('/intake/analyze', payload)
}
