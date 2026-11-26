import type {
  ActiveAssessment,
  AssessmentAnswer,
  AssessmentResult,
  AssessmentSession,
  QuestionnaireDefinition,
  QuestionTransition,
} from './models.ts'

type ErrorCode = 'invalid-definition' | 'invalid-transition' | 'invalid-option' | 'unknown-rule' | 'cycle'

export class QuestionnaireError extends Error {
  readonly code: ErrorCode

  constructor(code: ErrorCode, message: string) {
    super(message)
    this.name = 'QuestionnaireError'
    this.code = code
  }
}

function indexById<T extends { id: string }>(items: readonly T[]) {
  const index = new Map(items.map((item) => [item.id, item]))
  if (index.size !== items.length) throw new QuestionnaireError('invalid-definition', 'Duplicate definition IDs')
  return index
}

function currentIndex(session: ActiveAssessment) {
  const index = session.answers.findIndex((answer) => answer.questionId === session.questionId)
  return index === -1 ? session.answers.length : index
}

export function createQuestionEngine(definition: QuestionnaireDefinition) {
  const questions = indexById(definition.questions)
  const rules = indexById(definition.rules)
  const categories = indexById(definition.categories)
  const transitions = new Map<string, Map<string, QuestionTransition['target']>>()

  for (const transition of definition.transitions) {
    const byOption = transitions.get(transition.questionId) ?? new Map()
    if (byOption.has(transition.optionValue)) {
      throw new QuestionnaireError('invalid-definition', 'Multiple transitions for the same question and option')
    }
    byOption.set(transition.optionValue, transition.target)
    transitions.set(transition.questionId, byOption)
  }

  function getQuestion(id: string) {
    const question = questions.get(id)
    if (!question) throw new QuestionnaireError('invalid-transition', `Unknown question: ${id}`)
    return question
  }

  function getRule(id: string) {
    const rule = rules.get(id)
    if (!rule) throw new QuestionnaireError('unknown-rule', `Unknown consultation rule: ${id}`)
    return rule
  }

  function resolveResult(ruleId: string, answers: readonly AssessmentAnswer[]): AssessmentResult {
    const recorded = new Map(answers.map((answer) => [answer.questionId, answer]))
    const matches = (rule: ReturnType<typeof getRule>) => rule.when.every(({ questionId, optionValues }) => {
      const answer = recorded.get(questionId)
      return answer !== undefined && optionValues.includes(answer.value)
    })
    const requested = getRule(ruleId)
    const rule = matches(requested) ? requested : getRule(definition.fallbackRuleId)
    const category = categories.get(rule.categoryId)
    if (!category || !matches(rule)) {
      throw new QuestionnaireError('invalid-definition', `Invalid category or conditions for rule: ${rule.id}`)
    }
    return {
      kind: 'mock-navigation',
      category,
      concern: recorded.get(definition.concernQuestionId) ?? null,
      relevantAnswers: answers.filter((answer) => rule.evidenceQuestionIds.includes(answer.questionId)),
      rule: { id: rule.id, explanation: rule.explanation },
    }
  }

  function start(id: string, startedAt: string): ActiveAssessment {
    return { id, startedAt, status: 'in-progress', questionId: getQuestion(definition.firstQuestionId).id, answers: [] }
  }

  function current(session: ActiveAssessment) {
    const index = currentIndex(session)
    return {
      question: getQuestion(session.questionId),
      number: index + 1,
      selected: session.answers[index]?.value,
      canGoBack: index > 0,
    }
  }

  function back(session: ActiveAssessment): ActiveAssessment {
    const previous = session.answers[currentIndex(session) - 1]
    return previous ? { ...session, questionId: previous.questionId } : session
  }

  function answer(session: AssessmentSession, questionId: string, optionValue: string, answeredAt: string): AssessmentSession {
    if (session.status !== 'in-progress' || session.questionId !== questionId) {
      throw new QuestionnaireError('invalid-transition', 'Only the current question can be answered')
    }
    const question = getQuestion(questionId)
    const option = question.options.find(({ value }) => value === optionValue)
    if (!option) throw new QuestionnaireError('invalid-option', 'Select an allowed option for this question')

    const index = currentIndex(session)
    const prefix = session.answers.slice(0, index)
    const recorded = { questionId, question: question.title, value: option.value, label: option.label }
    const answered = [...prefix, recorded]
    const target = transitions.get(questionId)?.get(optionValue)

    if (target?.kind === 'question') {
      if (answered.some((item) => item.questionId === target.id)) {
        throw new QuestionnaireError('cycle', `Transition revisits question: ${target.id}`)
      }
      const next = getQuestion(target.id)
      const answers = session.answers[index]?.value === optionValue ? session.answers : answered
      return { ...session, questionId: next.id, answers }
    }

    return {
      id: session.id,
      startedAt: session.startedAt,
      status: 'completed',
      completedAt: answeredAt,
      answers: answered,
      result: resolveResult(target?.id ?? definition.fallbackRuleId, answered),
    }
  }

  return { start, current, back, answer }
}
