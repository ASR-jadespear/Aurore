
# Project Aurore — Development Instructions

## Project

Aurore is a database-first patient care navigation
and medical record management academic prototype.

Current milestone: v0.1 — functional patient navigator.

## Tech stack

- React, TypeScript, Vite
- Tailwind CSS and shadcn/ui
- FastAPI
- PostgreSQL
- No AI dependency in v0.1

## Current features

1. Patient dashboard
2. Adaptive questionnaire
3. Consultation-category mapping
4. Doctor discovery
5. Assessment history

## Engineering rules

- Use clean, reusable React components.
- Use TypeScript types for all domain entities.
- Separate UI components from data access.
- Keep medical decision rules outside UI components.
- Use deterministic branching.
- Never hardcode final doctor recommendations.
- Never invent a real medical diagnosis.
- Use only synthetic patient and doctor information.
- Clearly label mock medical pathways.
- Keep the application functional without Ollama.
- Do not introduce unnecessary dependencies.
- Keep the design responsive and accessible.
- Implement actual button behavior.
- Never report functionality as working without testing it.

## Database rules

- PostgreSQL will be the source of truth.
- Enforce foreign keys and data constraints.
- Keep assessment answers and sessions persistent.
- Use migrations and reproducible seed scripts.
- Prevent conflicting appointment reservations
  when appointment booking is implemented.

## Completion requirements

After each implementation task:

1. Run the available build and tests.
2. Fix introduced errors.
3. Summarize the changed files.
4. State what is working and what is still mocked.
5. Provide exact commands to run the result.
