# Supervised group sharing

This optional workflow lets an instance owner assign an adult moderator to one group portfolio at a time. It is not a separate school environment and does not isolate a group from the rest of the instance.

## Operator responsibilities

- Enable or disable the feature with `NEXOVIA_SUPERVISED_SHARING` (`1` by default, `0` to disable).
- Confirm the moderator's identity and authority through an independent, trusted channel. Do not collect identity documents in chat.
- Agree how the group will handle concerns, moderator availability, permissions and removal requests.
- Keep personal contact details, schedules and sensitive information out of group content.
- Maintain encrypted, independently controlled backups and verify recovery in an isolated environment.
- Review the deployment's privacy notice, reporting, data retention and account-deletion behavior before inviting people.

## Sharing behavior

- Only one selected group receives the additional restrictions. When no group is selected, ordinary group visibility and permissions are unchanged.
- The moderator must accept the role. The moderator can review the latest 100 group messages sent since accepting; this is not live monitoring or a complete history.
- New account activation is paused for the supervised group. The moderator must approve existing-account member invitations.
- Approval shares only the portfolio title and short summary. Files, projects, membership details and other portfolio fields are excluded.
- Read-only links can be forwarded. Public summaries can be indexed, copied or redistributed; hiding them cannot recall copies.
- Changes to the title or summary require a fresh review. The owner or moderator can pause supervision or withdraw sharing.

Upgrading from the old FTC pilot migrates its supervision record, but its old summary approvals and read-only links are not valid for the generic summary. Review and approve the summary again before sharing.
