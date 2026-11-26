import assert from 'node:assert/strict'
import { test } from 'node:test'

import { assessmentStorageKey, makeLocalAssessmentRepository } from '../src/features/assessment/assessment-repository.ts'
import { demoQuestionEngine as engine } from '../src/features/assessment/demo-engine.ts'

const date = '2026-11-27T10:00:00.000Z'

function complete(id: string, completedAt = date) {
  const start = engine.start(id, date)
  const focus = engine.answer(start, start.questionId, 'eye', date)
  if (focus.status !== 'in-progress') assert.fail('Expected a follow-up question')
  const session = engine.answer(focus, focus.questionId, 'unsure', completedAt)
  if (session.status !== 'completed') assert.fail('Expected a completed session')
  return session
}

function memoryStorage() {
  const data = new Map<string, string>()
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => { data.set(key, value) },
    removeItem: (key: string) => { data.delete(key) },
  }
}

test('reset removes demo assessments and preserves other browser data', async () => {
  const storage = memoryStorage()
  const repository = makeLocalAssessmentRepository(() => storage)
  storage.setItem('unrelated-setting', 'keep')
  await repository.save(complete('first'))
  await repository.reset()
  assert.deepEqual(await repository.list(), [])
  assert.equal(storage.getItem(assessmentStorageKey), null)
  assert.equal(storage.getItem('unrelated-setting'), 'keep')
  await repository.reset()
  assert.deepEqual(await repository.list(), [])
})

test('completed sessions round-trip across repository instances and retry by ID', async () => {
  const storage = memoryStorage()
  const repository = makeLocalAssessmentRepository(() => storage)
  assert.deepEqual(await repository.list(), [])
  const first = complete('first')
  const second = complete('second', '2026-11-27T11:00:00.000Z')
  await repository.save(second)
  await repository.save(first)
  await repository.save(second)
  const reloaded = makeLocalAssessmentRepository(() => storage)
  assert.deepEqual(await reloaded.list(), [second, first])
  assert.equal((await reloaded.list())[0].result.rule.id, 'eye-topic')
})

test('invalid local records are ignored and a bad payload does not block saving', async () => {
  const storage = memoryStorage()
  const repository = makeLocalAssessmentRepository(() => storage)
  const valid = complete('valid')
  storage.setItem(assessmentStorageKey, JSON.stringify([valid, { ...valid, id: 'bad', completedAt: 'invalid' }]))
  assert.deepEqual(await repository.list(), [valid])

  storage.setItem(assessmentStorageKey, '{broken json')
  assert.deepEqual(await repository.list(), [])
  await repository.save(valid)
  assert.deepEqual(await repository.list(), [valid])
})

test('storage access failures are surfaced for the UI to handle', async () => {
  const unavailable = makeLocalAssessmentRepository(() => { throw new Error('storage unavailable') })
  await assert.rejects(unavailable.list(), /storage unavailable/)
  await assert.rejects(unavailable.save(complete('valid')), /storage unavailable/)
})
