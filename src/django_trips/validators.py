from django.core.exceptions import ValidationError

REFUND_SCHEDULE_MALFORMED = (
    'Give a list of steps like {"label": "7+ days before departure", '
    '"min_hours_before_departure": 168, "refund_percent": 100}. The hours are '
    "0 or more, and the percent is 0 to 100, both whole numbers."
)


def validate_refund_schedule(refund_schedule):
    """
    Reject refund steps a booking couldn't use.

    Each booking keeps a copy of its trip's steps, so a mistake has to be
    stopped where the steps are typed in.
    """
    if not isinstance(refund_schedule, list) or not all(
        is_refund_step(step) for step in refund_schedule
    ):
        raise ValidationError(REFUND_SCHEDULE_MALFORMED)


def is_refund_step(step):
    """Whether `step` has a label, hours of 0 or more and a percent up to 100."""
    if not isinstance(step, dict):
        return False
    label = step.get("label")
    hours = step.get("min_hours_before_departure")
    percent = step.get("refund_percent")
    return (
        isinstance(label, str)
        and bool(label.strip())
        and is_whole_number(hours)
        and hours >= 0
        and is_whole_number(percent)
        and 0 <= percent <= 100
    )


def is_whole_number(value):
    """Whether `value` is an int. True and False don't count."""
    return isinstance(value, int) and not isinstance(value, bool)
