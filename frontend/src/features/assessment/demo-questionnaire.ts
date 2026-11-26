import type { Question, QuestionOption, QuestionnaireDefinition, QuestionTransition } from './models.ts'

const unsure: QuestionOption = {
  value: 'unsure', label: 'Not sure', detail: 'Keep the details open in this sample assessment.',
}

export const consultationCategories = [
  { id: 'eye', label: 'Eye care', specialty: 'Ophthalmology' },
  { id: 'skin', label: 'Skin care', specialty: 'Dermatology' },
  { id: 'general', label: 'General consultation', specialty: 'General medicine' },
] as const

const questions: Question[] = [
  {
    id: 'concern', title: 'What would you like to discuss?',
    description: 'Choose a topic for a fictional visit.',
    options: [
      { value: 'eye', label: 'Eye care', detail: 'Vision, eyewear, or eye comfort.' },
      { value: 'skin', label: 'Skin care', detail: 'Skin appearance, routines, or products.' },
      { value: 'general', label: 'General health', detail: 'A routine visit or a conversation about overall health.' },
      unsure,
    ],
  },
  {
    id: 'eye-focus', title: 'Which eye care topic fits this visit?',
    description: 'Choose the focus of the conversation.',
    options: [
      { value: 'vision', label: 'Vision or eyewear', detail: 'Discuss vision or eyewear needs.' },
      { value: 'comfort', label: 'Eye comfort', detail: 'Discuss comfort during everyday activities.' },
      unsure,
    ],
  },
  {
    id: 'eye-vision', title: 'What would you like to discuss about vision or eyewear?',
    description: 'Pick a topic for the visit summary.',
    options: [
      { value: 'glasses', label: 'Glasses or contact lenses', detail: 'Talk through eyewear options.' },
      { value: 'check', label: 'A routine vision check', detail: 'Ask what a routine appointment involves.' },
      unsure,
    ],
  },
  {
    id: 'eye-comfort', title: 'When would you like to discuss eye comfort?',
    description: 'Choose an example from the fictional patient’s day.',
    options: [
      { value: 'screens', label: 'While using screens', detail: 'Discuss screen use and everyday comfort.' },
      { value: 'outdoors', label: 'During outdoor activities', detail: 'Discuss comfort away from screens.' },
      unsure,
    ],
  },
  {
    id: 'skin-focus', title: 'Which skin care topic fits this visit?',
    description: 'Choose the focus of the conversation.',
    options: [
      { value: 'appearance', label: 'Skin appearance', detail: 'Discuss what the fictional patient has noticed.' },
      { value: 'routine', label: 'Skin care routine', detail: 'Talk through products or daily habits.' },
      unsure,
    ],
  },
  {
    id: 'skin-appearance', title: 'What would you like to discuss about skin appearance?',
    description: 'Pick a topic for the visit summary.',
    options: [
      { value: 'texture', label: 'Skin texture', detail: 'Include texture as a discussion topic.' },
      { value: 'tone', label: 'Skin tone', detail: 'Include tone as a discussion topic.' },
      unsure,
    ],
  },
  {
    id: 'skin-routine', title: 'What would you like to discuss about a skin care routine?',
    description: 'Pick a topic for the visit summary.',
    options: [
      { value: 'products', label: 'Products already in use', detail: 'Talk through the current routine.' },
      { value: 'habits', label: 'Daily skin care habits', detail: 'Bring everyday habits to the conversation.' },
      unsure,
    ],
  },
  {
    id: 'general-focus', title: 'What kind of general visit would you like to explore?',
    description: 'Choose a starting point for the fictional visit.',
    options: [
      { value: 'checkup', label: 'Routine checkup', detail: 'Start a general wellness conversation.' },
      { value: 'follow-up', label: 'Follow-up conversation', detail: 'Revisit an earlier discussion.' },
      unsure,
    ],
  },
  {
    id: 'general-checkup', title: 'What would you like to cover in a routine checkup?',
    description: 'Pick a topic for the visit summary.',
    options: [
      { value: 'wellness', label: 'Everyday wellbeing', detail: 'Start with general health and daily habits.' },
      { value: 'preparation', label: 'Preparing for a first visit', detail: 'Ask what to bring or expect.' },
      unsure,
    ],
  },
  {
    id: 'general-follow-up', title: 'What would you like to revisit?',
    description: 'Pick a topic for the visit summary.',
    options: [
      { value: 'notes', label: 'Notes from an earlier visit', detail: 'Revisit topics from a previous conversation.' },
      { value: 'questions', label: 'Questions for the next visit', detail: 'Bring a new list of discussion topics.' },
      unsure,
    ],
  },
]

const transitions: QuestionTransition[] = [
  { questionId: 'concern', optionValue: 'eye', target: { kind: 'question', id: 'eye-focus' } },
  { questionId: 'concern', optionValue: 'skin', target: { kind: 'question', id: 'skin-focus' } },
  { questionId: 'concern', optionValue: 'general', target: { kind: 'question', id: 'general-focus' } },
  { questionId: 'concern', optionValue: 'unsure', target: { kind: 'question', id: 'general-focus' } },
  { questionId: 'eye-focus', optionValue: 'vision', target: { kind: 'question', id: 'eye-vision' } },
  { questionId: 'eye-focus', optionValue: 'comfort', target: { kind: 'question', id: 'eye-comfort' } },
  { questionId: 'eye-focus', optionValue: 'unsure', target: { kind: 'result', id: 'eye-topic' } },
  { questionId: 'skin-focus', optionValue: 'appearance', target: { kind: 'question', id: 'skin-appearance' } },
  { questionId: 'skin-focus', optionValue: 'routine', target: { kind: 'question', id: 'skin-routine' } },
  { questionId: 'skin-focus', optionValue: 'unsure', target: { kind: 'result', id: 'skin-topic' } },
  { questionId: 'general-focus', optionValue: 'checkup', target: { kind: 'question', id: 'general-checkup' } },
  { questionId: 'general-focus', optionValue: 'follow-up', target: { kind: 'question', id: 'general-follow-up' } },
  { questionId: 'general-focus', optionValue: 'unsure', target: { kind: 'result', id: 'general-topic' } },
  ...([
    ['eye-vision', 'eye-topic', ['glasses', 'check', 'unsure']],
    ['eye-comfort', 'eye-topic', ['screens', 'outdoors', 'unsure']],
    ['skin-appearance', 'skin-topic', ['texture', 'tone', 'unsure']],
    ['skin-routine', 'skin-topic', ['products', 'habits', 'unsure']],
    ['general-checkup', 'general-topic', ['wellness', 'preparation', 'unsure']],
    ['general-follow-up', 'general-topic', ['notes', 'questions', 'unsure']],
  ] as const).flatMap(([questionId, id, optionValues]): QuestionTransition[] =>
    optionValues.map((optionValue) => ({ questionId, optionValue, target: { kind: 'result', id } })),
  ),
]

export const demoQuestionnaire: QuestionnaireDefinition = {
  firstQuestionId: 'concern',
  concernQuestionId: 'concern',
  fallbackRuleId: 'general-fallback',
  questions,
  transitions,
  categories: consultationCategories,
  rules: [
    {
      id: 'eye-topic', categoryId: 'eye',
      when: [{ questionId: 'concern', optionValues: ['eye'] }],
      evidenceQuestionIds: ['eye-focus', 'eye-vision', 'eye-comfort'],
      explanation: 'An Eye care selection in the initial question maps to Eye care. The follow-up answers provide topics for the visit summary.',
    },
    {
      id: 'skin-topic', categoryId: 'skin',
      when: [{ questionId: 'concern', optionValues: ['skin'] }],
      evidenceQuestionIds: ['skin-focus', 'skin-appearance', 'skin-routine'],
      explanation: 'A Skin care selection in the initial question maps to Skin care. The follow-up answers provide topics for the visit summary.',
    },
    {
      id: 'general-topic', categoryId: 'general',
      when: [{ questionId: 'concern', optionValues: ['general', 'unsure'] }],
      evidenceQuestionIds: ['general-focus', 'general-checkup', 'general-follow-up'],
      explanation: 'General health and Not sure selections in the initial question map to General consultation.',
    },
    {
      id: 'general-fallback', categoryId: 'general', when: [],
      evidenceQuestionIds: ['eye-focus', 'skin-focus', 'general-focus'],
      explanation: 'The selected option has no matching demo transition or category rule. General consultation is the configured fallback.',
    },
  ],
}
