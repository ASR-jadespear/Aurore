# Aurore v0.1 patient journey QA checklist

Start the API and frontend according to the [README](README.md). Use the seeded Alex Taylor profile. Repeat in explicit mock mode where indicated. Run reset only on synthetic demo data.

## Opening and navigation

- [ ] Open Overview. Check that the hero, primary action, recent assessments, and **DEMO MODE** are visible.
- [ ] Expand and collapse **How Aurore works** with Enter or Space. Check the order: Concern, Questions, Consultation Category, Doctor Matching.
- [ ] Tab to **Skip to content**, activate it, and check that focus moves into the main content.
- [ ] At mobile widths, open the navigation drawer. Check that Escape closes it and restores focus to the menu button. Open a route and check that focus moves to the destination.
- [ ] Check Overview, Assessment, Recommendations, and History at 320, 390, 768, and desktop widths. Verify that the document does not scroll sideways.

## Assessment and result

- [ ] Start an assessment. Verify that Continue is disabled before selecting an answer.
- [ ] Select **Eye care → Vision or eyewear**. Verify that the vision question appears. Go Back, confirm the previous answer is selected, change it to **Eye comfort**, then verify the new question and updated answer summary.
- [ ] Use Tab, arrow keys, Space, and Enter to complete a second run. Check that focus is visible and that each new question heading is visible under the sticky header.
- [ ] With reduced motion enabled, confirm questions change without animation. With reduced motion off, check that the transition does not interfere with controls or reading.
- [ ] Complete an assessment. Check the saved confirmation, mock category, and explanation. Open recommendations and verify that the displayed category corresponds to the new result.

## Discovery and history

- [ ] Open a doctor card’s **Convenience ranking**. Check the three factors, fictional label, district, and slot times.
- [ ] Apply district, specialty, and availability filters. Set a preferred district, verify the ranking can change, and check that search and **Reset filters** work.
- [ ] Search for an unmatched term. Verify the empty-state explanation and recovery button.
- [ ] Select a slot. Verify the selected styling and preview message. Confirm that the preview appears in History and Overview and clears on reload.
- [ ] Open the new assessment in History and expand **Answer summary**. Reload in API mode, then repeat in mock mode and verify that each mode retains only its own completed history.

## Recovery and reset

- [ ] In API mode, interrupt the history, assessment, or directory request. Check that loading and failure messages are distinct, retry works after service recovery, and fixtures do not appear in place of failed API responses.
- [ ] Open **Reset demo data**, verify that Cancel has initial focus, and cancel with Escape. Check that history and slot preview remain intact.
- [ ] Confirm reset. Verify the success message, original sample history, and cleared slot preview. Reload and confirm the reset persisted. Repeat in explicit mock mode.
