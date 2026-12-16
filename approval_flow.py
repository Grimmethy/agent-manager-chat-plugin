"""Approval flow for Cletus relay conversations.

Handles brief approval with 95% threshold tracking. The owner starts each
conversation and approves the opening brief. Once 95% of briefs go through
unchanged, the system can auto-approve (but this task keeps approval manual
until that threshold is reached).
"""


class ApprovalFlow:
    """Manages brief approval with threshold tracking.

    Attributes:
        approved_count: number of briefs approved unchanged
        total_count: total number of briefs submitted
        threshold: ratio (0.0-1.0) at which auto-approval kicks in
    """

    def __init__(self, threshold=0.95):
        self.approved_count = 0
        self.total_count = 0
        self.threshold = threshold

    def approval_rate(self):
        """Return the current approval rate as a ratio (0.0-1.0)."""
        if self.total_count == 0:
            return 0.0
        return self.approved_count / self.total_count

    def should_auto_approve(self):
        """Check if we've reached the threshold for auto-approval.

        Returns:
            bool: True if approval rate >= threshold
        """
        return self.approval_rate() >= self.threshold

    async def approve_brief(self, brief, owner_approved=True):
        """Record an approval decision for a brief.

        Args:
            brief: the brief dict being approved
            owner_approved: True if the owner approved, False if rejected

        Returns:
            dict: the approved brief (may be modified) or None if rejected
        """
        self.total_count += 1
        if owner_approved:
            self.approved_count += 1
            return brief
        return None

    def reset(self):
        """Reset counters (for tests)."""
        self.approved_count = 0
        self.total_count = 0
