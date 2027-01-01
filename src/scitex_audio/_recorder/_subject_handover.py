"""Prepare subject files from authenticated review selections."""

from datetime import datetime
from pathlib import Path

from ._subject_notes import append_approved_subject_note


def archive_selected_subject_notes(rows, selected, subject_directories):
    """Record approved routes with explicit, screened passage metadata.

    Call after handover dispatch. Existing plans without passage metadata
    still dispatch normally. Subject directories come from private operations
    configuration, never from a review reply or recording.
    """
    by_number = {row["number"]: row for row in rows}
    entries = []
    for number, recipient, body in selected:
        row = by_number[number]
        passages = row.get("subject_notes", {}).get(recipient, [])
        if not passages:
            continue
        if body != row["routes"][recipient]:
            raise ValueError("The selected handover differs from the approved plan.")
        for passage in passages:
            summary = passage["summary"].strip()
            excerpt = passage["excerpt"].strip()
            if not summary or summary not in body or not excerpt or excerpt not in body:
                raise ValueError(
                    "The subject note is missing from the approved handover."
                )
            subject = passage["subject_id"]
            if subject not in subject_directories:
                raise ValueError("The subject has no configured private directory.")
            entries.append(
                (
                    Path(subject_directories[subject]),
                    subject,
                    number,
                    datetime.fromisoformat(passage["started_at"]),
                    summary,
                    excerpt,
                )
            )

    written = 0
    for directory, subject, number, started_at, summary, excerpt in entries:
        written += append_approved_subject_note(
            directory,
            subject,
            recording_id=number,
            started_at=started_at,
            summary=summary,
            excerpt=excerpt,
        )
    return written
