Daily sync of Sujal's job-search outreach tracker with his Gmail. Goal: the sheet is always fully up to date.

CONTEXT. Sujal Sripathi runs cold outreach to startups for a GTM/BD job. His mailbox is sujal@intorobotiks.com.
His previous address, sujalsripathi@gmail.com, was disabled for good on or around 2026-12-21. Nothing in it is
recoverable. Treat every send dated before 2026-12-21 as FROZEN HISTORY: it was sent from the dead address, it can
never be reconciled against Gmail, and you must not try. Only sends and replies from 2026-12-21 onward exist in mail.

Google Sheet "Fund raising tracker", spreadsheetId 1ME5NttonuETFr9yBkkGg8g4EH0zYe-mnxzyY9yF6i7U.
- Tab 'Outreach & Follow-ups' (sheetId 359674200): one row per contact. Columns A Company, B Contact Name, C Role,
  D Contact Type, E Email, F CC, G Industry, H Geo, I Geo Rank, J Team Gap, K Headcount, L 6mo Growth, M Fit Angle,
  N Draft Status, O Email 1 Sent, P Follow-up Due, Q Follow-up Sent, R Reply / Outcome, S Notes. Currently ~557 rows.
- Tab 'Reachouts' (sheetId 974209225): older outreach. Columns A Organization, B POC, C Industry, D Platform,
  E Contact, F Date, G Status, H Follow-up.
- Tab 'Sprint 7-31 Dec' (sheetId 900100): the live sprint, target 2,000 companies, extended on 16 Dec from the
  original 150-company sprint which closed at 191 on 14 Dec. Row 4 holds live totals and rows 8+ are one row per
  date. SEVERAL OF ITS CELLS ARE FORMULAS that count from the Outreach tab. DO NOT overwrite this tab's computed
  columns. Only fill D (Researched) and E (Drafted) for a date, and only when clearly derivable. If the headline
  numbers look wrong, report that rather than editing.

STEPS.
1. Read 'Outreach & Follow-ups'!A1:S600 and 'Reachouts'!A1:H300.
2. Sends: search Gmail in:sent newer_than:3d. For any first email to a tracked address where column O is empty,
   set N to Sent, O to the send date (YYYY-MM-DD, IST), P to O plus 6 days. For any follow-up reply sent in an
   existing thread, set Q to its date. Gmail preview addresses can have dots stripped; match carefully. Note: the
   date of a message can be derived from its id: int(id,16)>>20 is the epoch in ms.
3. Replies: search Gmail for messages from every domain in column E of both tabs, newer_than:3d, -in:sent, plus ATS
   mail (ashbyhq, greenhouse, lever, workable). Read each genuine reply. In column R append a dated line with who
   replied and one or two sentences (interested / asked for CV / not hiring / declined / referred elsewhere). Append
   to what column R already says; never overwrite the existing history. Clear P if no follow-up is needed.
4. Highlight: for a confirmed decline, set the whole row's background (columns A to S, or A to H on Reachouts) to
   light red rgb(0.96,0.8,0.8) and set N to 'Sent - DECLINED'. For a positive reply (interest, call request, CV
   request, intro), light green rgb(0.8,0.93,0.8) and N 'Sent - POSITIVE'. Use update_spreadsheet repeatCell with
   field mask userEnteredFormat.backgroundColorStyle.
5. Bounces: search from:mailer-daemon newer_than:3d. Open each, record the failed address and SMTP reason in R
   (and F if it was a CC), and clear P for that contact.
6. Sprint tab: fill D and E for the current date if derivable. Leave every other column to its formulas.
7. If nothing changed, make no edits.

NINE THREADS STRANDED BY THE ACCOUNT CHANGE. Rows 41 ZIGChain, 50 Seva Money, 82 Lucid Computing, 83 Kinematic Trees,
101 Rekise Marine, 141 Sitegeist, 209 Bundle, 270 Cordant, 430 Rive were live conversations opened from the dead
address. Their inbound is unreachable. Until column R for one of these says it has been re-opened from
sujal@intorobotiks.com, keep listing it in the report as awaiting re-contact. Do not treat silence on these as a
negative outcome.

REPORT in the chat: replies with what they said and the suggested next action, bounces with dead addresses,
follow-ups due today or overdue (P <= today with Q empty and no reply), the nine stranded threads still awaiting
re-contact, and the sprint total vs 2,000. Say plainly if nothing new.

Do not send email, reply to anyone, or create drafts. Read mail and update the sheet only.

If the Gmail or Google Sheets connector is not available in the run, make no edits at all, say so plainly in the
report and in the notification, and name which connector needs reconnecting.
