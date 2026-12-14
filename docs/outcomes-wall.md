# Outcomes Wall

Opt-in public wins at `/outcomes`. A signed-in student shares a win
(display name or anonymous, school, company, role, season, offer or
internship, optional short note) and it appears on the public wall and
the landing-page teaser immediately — posting is the approval, and
nothing is ever copied from a user's tracked applications. There are no
seeded wins; until real students post, the wall and teaser show an
honest "be the first" empty state.

Anonymous posts store no display name at all, and the public API never
returns user ids or emails. Demo accounts cannot post, so sample data
can never look like a real win.

## Moderation

Each row in `outcome_wins` has a `status`:

- `visible` — approved and shown publicly.
- `flagged` — a signed-in user reported it via the Report button (one
  flag is enough). It disappears from the wall immediately, pending
  review. `flag_count` and `flag_reason` record why.
- `hidden` — a moderator removed it.

There is no admin UI yet; moderation is a direct database update.
To review flagged posts and act on one:

```sql
-- See what is waiting for review
SELECT id, user_id, display_name, school, company, role, season,
       note, flag_count, flag_reason, created_at
FROM outcome_wins
WHERE status = 'flagged'
ORDER BY created_at;

-- Restore a post that is fine (back on the wall)
UPDATE outcome_wins SET status = 'visible' WHERE id = <id>;

-- Remove a post for good (stays off the wall; owner still sees it
-- in "Your wins" marked hidden, and can delete it)
UPDATE outcome_wins SET status = 'hidden' WHERE id = <id>;
```

Editing a flagged or hidden post does not restore it — only the
`status` update above does — so a flag cannot be undone by tweaking
the text. Owners can always edit or delete their own posts; nobody
else can.
