import assert from 'node:assert/strict'
import { test } from 'node:test'

import { extensionForMimeType, pickSupportedAudioMimeType } from '../src/features/symptom-intake/audio-recorder.ts'
import {
  detectClientRedFlags,
  detectSymptomLanguage,
  runMockSymptomIntake,
} from '../src/features/symptom-intake/fallback-engine.ts'

test('audio MIME probe selects Opus WebM first and falls back to MP4 on legacy iOS Safari', () => {
  const androidChrome = pickSupportedAudioMimeType((mime) => mime === 'audio/webm;codecs=opus' || mime === 'audio/webm')
  assert.equal(androidChrome, 'audio/webm;codecs=opus')
  assert.equal(extensionForMimeType(androidChrome), 'webm')

  const legacyIos = pickSupportedAudioMimeType((mime) => mime === 'audio/mp4')
  assert.equal(legacyIos, 'audio/mp4')
  assert.equal(extensionForMimeType(legacyIos), 'm4a')

  const none = pickSupportedAudioMimeType(() => false)
  assert.equal(none, undefined)
})

test('language detection distinguishes English, Bangla, and Banglish', () => {
  assert.equal(detectSymptomLanguage('My eyes feel blurry on screens'), 'en')
  assert.equal(detectSymptomLanguage('আমার চোখে ব্যথা করছে'), 'bn')
  assert.equal(detectSymptomLanguage('amar 3 din dhore fever ar matha betha'), 'mixed')
})

test('bilingual red flags trigger immediate safety escalation without clarifying steps', () => {
  assert.equal(detectClientRedFlags('আমার বুকে ব্যথা এবং শ্বাসকষ্ট হচ্ছে').triggered, true)
  const response = runMockSymptomIntake({
    patientId: 'demo-alex',
    transcript: 'I have sudden chest pain and shortness of breath',
    inputChannel: 'voice_verified',
    asrModel: 'faster-whisper-large-v3-turbo',
    clarifyingAnswers: [],
    finalize: false,
  })
  assert.equal(response.status, 'completed')
  assert.equal(response.assessment.intakeMode, 'safety_escalation')
  assert.equal(response.assessment.intakeTrace?.redFlagsTriggered, true)
  assert.equal(response.assessment.result.rule.id, 'safety-urgent-escalation')
  assert.match(response.assessment.intakeTrace?.explanationEn ?? '', /999/)
})

test('mock symptom intake asks clarifying questions first and grounds category on completion', () => {
  const step1 = runMockSymptomIntake({
    patientId: 'demo-alex',
    transcript: 'amar chokhe jhapsa lagche',
    inputChannel: 'text',
    clarifyingAnswers: [],
    finalize: false,
  })
  assert.equal(step1.status, 'needs-clarification')
  assert.equal(step1.preliminaryCategory?.id, 'eye')
  assert.ok(step1.clarifyingQuestions.length >= 1)

  const step2 = runMockSymptomIntake({
    patientId: 'demo-alex',
    transcript: 'ত্বকে খুব চুলকানি আর লাল র‍্যাশ',
    inputChannel: 'text',
    clarifyingAnswers: [
      {
        questionId: 'symptom-duration',
        questionLabel: 'How long have you noticed this?',
        answerValue: 'few-days',
        answerLabel: 'A few days (2–7 days)',
      },
    ],
    finalize: true,
  })
  assert.equal(step2.status, 'completed')
  assert.equal(step2.assessment.result.category.id, 'skin')
  assert.equal(step2.assessment.result.rule.id, 'ai-skin-navigation')
  assert.equal(step2.assessment.intakeTrace?.redFlagsTriggered, false)
})
