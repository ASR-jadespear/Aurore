export const PREFERRED_AUDIO_MIME_TYPES = [
  'audio/webm;codecs=opus',
  'audio/webm',
  'audio/mp4',
  'audio/ogg;codecs=opus',
] as const

export const MAX_RECORDING_SECONDS = 60
const AUDIO_BITRATE_BPS = 48_000

export function pickSupportedAudioMimeType(
  isTypeSupported?: (mimeType: string) => boolean,
): string | undefined {
  const probe = isTypeSupported ?? (
    typeof MediaRecorder !== 'undefined' && typeof MediaRecorder.isTypeSupported === 'function'
      ? (mime: string) => MediaRecorder.isTypeSupported(mime)
      : undefined
  )
  if (!probe) return undefined
  return PREFERRED_AUDIO_MIME_TYPES.find((mime) => {
    try {
      return probe(mime)
    } catch {
      return false
    }
  })
}

export function extensionForMimeType(mimeType: string | undefined): string {
  const base = (mimeType ?? '').split(';', 1)[0].trim().toLowerCase()
  if (base === 'audio/mp4' || base === 'audio/m4a' || base === 'audio/x-m4a') return 'm4a'
  if (base === 'audio/ogg') return 'ogg'
  if (base === 'audio/wav' || base === 'audio/x-wav') return 'wav'
  return 'webm'
}

export function isVoiceRecordingSupported(): boolean {
  return (
    typeof window !== 'undefined' &&
    typeof navigator !== 'undefined' &&
    Boolean(navigator.mediaDevices?.getUserMedia) &&
    typeof MediaRecorder !== 'undefined'
  )
}

export type RecordedClip = {
  blob: Blob
  mimeType: string
  filename: string
  durationSeconds: number
}

export type ActiveVoiceRecorder = {
  mimeType: string
  stop: () => Promise<RecordedClip>
  cancel: () => void
}

type RecorderCallbacks = {
  onLevel?: (level: number, hasSpeech: boolean) => void
  onElapsed?: (seconds: number) => void
  onAutoStop?: (clip: RecordedClip) => void
}

export async function startVoiceRecorder(callbacks: RecorderCallbacks = {}): Promise<ActiveVoiceRecorder> {
  if (!isVoiceRecordingSupported()) {
    throw new Error('Voice recording is not supported in this browser. You can still type or upload an audio clip.')
  }

  const stream = await navigator.mediaDevices.getUserMedia({
    audio: {
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  })

  const mimeType = pickSupportedAudioMimeType()
  const options: MediaRecorderOptions = { audioBitsPerSecond: AUDIO_BITRATE_BPS }
  if (mimeType) options.mimeType = mimeType

  const recorder = new MediaRecorder(stream, options)
  const resolvedMime = recorder.mimeType || mimeType || 'audio/webm'
  const chunks: Blob[] = []
  const startedAt = Date.now()
  let stopped = false
  let cancelled = false

  // Lightweight Web Audio RMS level meter (no heavy WASM bundle required).
  let audioContext: AudioContext | null = null
  let rafId = 0
  if (typeof AudioContext !== 'undefined') {
    try {
      audioContext = new AudioContext()
      const source = audioContext.createMediaStreamSource(stream)
      const analyser = audioContext.createAnalyser()
      analyser.fftSize = 512
      source.connect(analyser)
      const samples = new Uint8Array(analyser.fftSize)
      const tick = () => {
        if (stopped || cancelled) return
        analyser.getByteTimeDomainData(samples)
        let sumSquares = 0
        for (const value of samples) {
          const normalized = (value - 128) / 128
          sumSquares += normalized * normalized
        }
        const rms = Math.sqrt(sumSquares / samples.length)
        const level = Math.min(1, rms * 4.2)
        callbacks.onLevel?.(level, rms > 0.025)
        rafId = window.requestAnimationFrame(tick)
      }
      rafId = window.requestAnimationFrame(tick)
    } catch {
      audioContext = null
    }
  }

  let resolveClip: (clip: RecordedClip) => void = () => {}
  let rejectClip: (reason?: unknown) => void = () => {}
  const clipPromise = new Promise<RecordedClip>((resolve, reject) => {
    resolveClip = resolve
    rejectClip = reject
  })

  function cleanup() {
    window.clearInterval(timerId)
    if (rafId) window.cancelAnimationFrame(rafId)
    for (const track of stream.getTracks()) track.stop()
    if (audioContext && audioContext.state !== 'closed') {
      void audioContext.close().catch(() => {})
    }
  }

  const timerId = window.setInterval(() => {
    const elapsed = Math.floor((Date.now() - startedAt) / 1000)
    callbacks.onElapsed?.(elapsed)
    if (elapsed >= MAX_RECORDING_SECONDS && recorder.state === 'recording') {
      stopped = true
      recorder.stop()
    }
  }, 250)

  recorder.ondataavailable = (event) => {
    if (event.data && event.data.size > 0) chunks.push(event.data)
  }

  recorder.onerror = () => {
    cleanup()
    rejectClip(new Error('Audio recording failed. Please try again or type your symptoms.'))
  }

  recorder.onstop = () => {
    cleanup()
    if (cancelled) return
    const blob = new Blob(chunks, { type: resolvedMime })
    const durationSeconds = Math.max(1, Math.round((Date.now() - startedAt) / 1000))
    const clip: RecordedClip = {
      blob,
      mimeType: resolvedMime,
      filename: `symptom-note.${extensionForMimeType(resolvedMime)}`,
      durationSeconds,
    }
    resolveClip(clip)
    if (stopped) callbacks.onAutoStop?.(clip)
  }

  recorder.start(250)

  return {
    mimeType: resolvedMime,
    stop() {
      if (recorder.state !== 'inactive') {
        stopped = false
        recorder.stop()
      }
      return clipPromise
    },
    cancel() {
      cancelled = true
      if (recorder.state !== 'inactive') recorder.stop()
      else cleanup()
    },
  }
}
