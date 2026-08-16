from django import template

from billing.services import indian_number_format

register = template.Library()


@register.filter
def billing_number_format(value):
    """Format with Indian/Nepali grouping: 136723.54 -> 1,36,723.54."""
    try:
        return indian_number_format(value)
    except (TypeError, ValueError):
        return "0.00"