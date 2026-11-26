import { demoQuestionnaire } from './demo-questionnaire.ts'
import { createQuestionEngine } from './question-engine.ts'

export const demoQuestionEngine = createQuestionEngine(demoQuestionnaire)
