import assert from 'node:assert/strict'
import { test } from 'node:test'

import { demoQuestionEngine as engine } from '../src/features/assessment/demo-engine.ts'
import { demoQuestionnaire } from '../src/features/assessment/demo-questionnaire.ts'
import type { ActiveAssessment, AssessmentSession, QuestionTransition } from '../src/features/assessment/models.ts'
import { createQuestionEngine } from '../src/features/assessment/question-engine.ts'

const now = '2026-11-27T09:00:00.000Z'
const start = () => engine.start('test-session', now)

function choose(session: ActiveAssessment, option: string) {
  return engine.answer(session, session.questionId, option, now)
}

function active(session: AssessmentSession): ActiveAssessment {
  if (session.status !== 'in-progress') assert.fail('Expected another question')
  return session
}

function withTarget(questionId: string, optionValue: string, target: QuestionTransition['target']) {
  return createQuestionEngine({
    ...demoQuestionnaire,
    transitions: demoQuestionnaire.transitions.map((transition) =>
      transition.questionId === questionId && transition.optionValue === optionValue
        ? { ...transition, target }
        : transition,
    ),
  })
}

test('the ten-question bank branches twice within each consultation pathway', () => {
  assert.equal(demoQuestionnaire.questions.length, 10)
  const cases = [
    ['eye', 'eye-focus', 'vision', 'eye-vision', 'comfort', 'eye-comfort'],
    ['skin', 'skin-focus', 'appearance', 'skin-appearance', 'routine', 'skin-routine'],
    ['general', 'general-focus', 'checkup', 'general-checkup', 'follow-up', 'general-follow-up'],
  ]

  for (const [concern, focusId, firstOption, firstFollowUp, secondOption, secondFollowUp] of cases) {
    const focus = active(choose(start(), concern))
    assert.equal(focus.questionId, focusId)
    assert.equal(active(choose(focus, firstOption)).questionId, firstFollowUp)
    assert.equal(active(choose(focus, secondOption)).questionId, secondFollowUp)
  }
})

test('rejects an invalid option and answers submitted for a different question', () => {
  const session = active(choose(start(), 'eye'))
  assert.throws(() => choose(session, 'appearance'), { code: 'invalid-option' })
  assert.throws(() => engine.answer(session, 'skin-focus', 'appearance', now), { code: 'invalid-transition' })
  assert.deepEqual(session.answers.map(({ value }) => value), ['eye'])
})

test('back preserves the selected answer and discards dependent answers only after a change', () => {
  const initial = start()
  assert.equal(engine.back(initial), initial)
  const oldBranch = active(choose(active(choose(initial, 'eye')), 'vision'))
  const previous = engine.back(oldBranch)
  assert.equal(engine.current(previous).selected, 'vision')
  assert.deepEqual(choose(previous, 'vision'), oldBranch)

  const newBranch = active(choose(previous, 'comfort'))
  assert.equal(newBranch.questionId, 'eye-comfort')
  assert.deepEqual(newBranch.answers.map(({ value }) => value), ['eye', 'comfort'])
  assert.throws(() => engine.answer(newBranch, 'eye-vision', 'check', now), { code: 'invalid-transition' })

  const atConcern = engine.back(engine.back(newBranch))
  assert.equal(engine.current(atConcern).selected, 'eye')
  const skinBranch = active(choose(atConcern, 'skin'))
  assert.equal(skinBranch.questionId, 'skin-focus')
  assert.deepEqual(skinBranch.answers.map(({ value }) => value), ['skin'])
})

test('completion records three validated answers, category, concern, and rule evidence', () => {
  const followUp = active(choose(active(choose(start(), 'skin')), 'routine'))
  const result = choose(followUp, 'products')
  if (result.status !== 'completed') assert.fail('Expected a completed session')
  assert.equal(result.completedAt, now)
  assert.equal(result.result.kind, 'mock-navigation')
  assert.equal(result.result.category.id, 'skin')
  assert.equal(result.result.concern?.label, 'Skin care')
  assert.equal(result.result.rule.id, 'skin-topic')
  assert.deepEqual(result.result.relevantAnswers.map(({ value }) => value), ['routine', 'products'])
  assert.deepEqual(result.answers.map(({ value }) => value), ['skin', 'routine', 'products'])
  assert.deepEqual(choose(followUp, 'products'), result)
  assert.throws(() => engine.answer(result, 'skin-routine', 'products', now), { code: 'invalid-transition' })
})

test('not sure can use the general pathway or finish a previously selected pathway early', () => {
  const unsureFocus = active(choose(start(), 'unsure'))
  assert.equal(unsureFocus.questionId, 'general-focus')
  const generalResult = choose(unsureFocus, 'unsure')
  if (generalResult.status !== 'completed') assert.fail('Expected a completed session')
  assert.equal(generalResult.result.category.id, 'general')
  assert.equal(generalResult.result.rule.id, 'general-topic')
  assert.equal(generalResult.result.concern?.label, 'Not sure')

  const eyeResult = choose(active(choose(start(), 'eye')), 'unsure')
  if (eyeResult.status !== 'completed') assert.fail('Expected a completed session')
  assert.equal(eyeResult.result.category.id, 'eye')
  assert.equal(eyeResult.answers.length, 2)
})

test('a missing transition and an unmatched rule both use the configured fallback', () => {
  const missing = createQuestionEngine({
    ...demoQuestionnaire,
    transitions: demoQuestionnaire.transitions.filter(({ questionId, optionValue }) =>
      questionId !== 'concern' || optionValue !== 'skin',
    ),
  })
  const missingResult = missing.answer(start(), 'concern', 'skin', now)

  const mismatch = withTarget('concern', 'eye', { kind: 'result', id: 'skin-topic' })
  const mismatchResult = mismatch.answer(start(), 'concern', 'eye', now)

  for (const result of [missingResult, mismatchResult]) {
    if (result.status !== 'completed') assert.fail('Expected a completed fallback session')
    assert.equal(result.result.category.id, 'general')
    assert.equal(result.result.rule.id, 'general-fallback')
    assert.equal(result.answers.length, 1)
  }
})

test('unknown rule and question references stop instead of producing a misleading result', () => {
  const unknownRule = withTarget('concern', 'eye', { kind: 'result', id: 'missing-rule' })
  assert.throws(() => unknownRule.answer(start(), 'concern', 'eye', now), { code: 'unknown-rule' })
  const unknownQuestion = withTarget('concern', 'eye', { kind: 'question', id: 'missing-question' })
  assert.throws(() => unknownQuestion.answer(start(), 'concern', 'eye', now), { code: 'invalid-transition' })
})

test('a self-loop and a multi-question cycle are rejected at the point of re-entry', () => {
  const loop = withTarget('concern', 'eye', { kind: 'question', id: 'concern' })
  assert.throws(() => loop.answer(start(), 'concern', 'eye', now), { code: 'cycle' })

  const cycle = withTarget('eye-vision', 'glasses', { kind: 'question', id: 'concern' })
  const onVision = active(choose(active(choose(start(), 'eye')), 'vision'))
  assert.throws(() => cycle.answer(onVision, 'eye-vision', 'glasses', now), { code: 'cycle' })
  assert.equal(onVision.answers.length, 2)
})

test('duplicate transitions are rejected instead of relying on definition order', () => {
  assert.throws(() => createQuestionEngine({
    ...demoQuestionnaire,
    transitions: [...demoQuestionnaire.transitions, demoQuestionnaire.transitions[0]],
  }), { code: 'invalid-definition' })
})
