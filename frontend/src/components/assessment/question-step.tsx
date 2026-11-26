import { Check } from 'lucide-react'
import type { Ref } from 'react'

import type { Question } from '@/features/assessment/models'
import { cn } from '@/lib/utils'

type QuestionStepProps = {
  question: Question
  selection?: string
  disabled: boolean
  onSelect: (value: string) => void
  headingRef: Ref<HTMLHeadingElement>
}

export function QuestionStep({ question, selection, disabled, onSelect, headingRef }: QuestionStepProps) {
  return (
    <div className="demo-step">
      <h2 id="question-title" tabIndex={-1} ref={headingRef} className="scroll-mt-24 text-balance text-2xl font-semibold tracking-[-0.035em] outline-none">
        {question.title}
      </h2>
      <p id="question-description" className="mt-2 text-base text-muted-foreground">{question.description}</p>
      <fieldset aria-labelledby="question-title" aria-describedby="question-description" disabled={disabled} className="mt-6 grid gap-3">
        {question.options.map((option, index) => (
          <label
            key={option.value}
            className={cn(
              'flex items-center gap-3 rounded-xl border p-3.5 transition-colors has-focus-visible:ring-2 has-focus-visible:ring-ring has-focus-visible:ring-offset-2 sm:gap-4 sm:p-4',
              disabled ? 'cursor-wait' : 'cursor-pointer hover:border-primary/50 hover:bg-secondary/60',
              selection === option.value && 'border-primary bg-secondary',
            )}
          >
            <input
              className="sr-only"
              type="radio"
              name={question.id}
              value={option.value}
              checked={selection === option.value}
              aria-label={option.label}
              aria-describedby={`option-detail-${index}`}
              onChange={() => onSelect(option.value)}
            />
            <span className="flex-1">
              <span className="block text-base font-semibold">{option.label}</span>
              <span id={`option-detail-${index}`} className="mt-0.5 block text-sm leading-6 text-muted-foreground">{option.detail}</span>
            </span>
            <span aria-hidden="true" className={cn(
              'grid size-5 shrink-0 place-items-center rounded-full border border-muted-foreground',
              selection === option.value && 'border-primary bg-primary text-white',
            )}>
              {selection === option.value && <Check className="size-3" />}
            </span>
          </label>
        ))}
      </fieldset>
    </div>
  )
}
