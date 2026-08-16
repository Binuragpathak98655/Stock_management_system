from datetime import date

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse

from .services import bs_date_string


@login_required
def convert_date(request):
    """Two-way date conversion used by the bill-entry screens.

    - ?date=2026-07-05  -> {"bs": "2083/03/21"}   (AD to BS)
    - ?bs=2083/03/21    -> {"ad": "2026-07-05"}   (BS to AD)

    The conversion itself always runs server-side (company.nepali_calendar);
    invalid input returns an empty string so the client can show an error.
    """
    value = request.GET.get("date", "").strip()
    if value:
        try:
            ad_date = date.fromisoformat(value)
        except ValueError:
            return JsonResponse({"bs": ""})
        return JsonResponse({"bs": bs_date_string(ad_date)})

    bs_value = request.GET.get("bs", "").strip()
    if bs_value:
        from company.nepali_calendar import bs_to_ad, parse_bs_date

        try:
            year, month, day = parse_bs_date(bs_value)
        except ValueError:
            return JsonResponse({"ad": ""})
        return JsonResponse({"ad": bs_to_ad(year, month, day).isoformat()})

    return JsonResponse({"bs": "", "ad": ""})